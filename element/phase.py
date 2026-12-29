"""Zero-pressure, zero-K restricted phase comparisons in eV/atom."""

import json
from itertools import combinations

import numpy as np
from scipy.optimize import linprog
from scipy.spatial import ConvexHull

from . import storage as st

COVERAGE = "Incomplete local competing phases. Restricted 0 K hull only. Missing lower phases can raise distances. No finite-temperature or dynamical stability inference."


def hull(entries, elements):
    """Minimize mixture energy under atom-fraction conservation (also fixes total weight)."""
    elements = list(elements)
    if not elements or len(set(elements)) != len(elements):
        raise ValueError("Invalid element list")
    rows = [e for e in entries if set(e["composition"]) <= set(elements)]
    if not rows or any(not e.get("method") for e in rows) or len({e["method"] for e in rows}) != 1:
        raise ValueError("Missing or incompatible energy reference methods")
    if any(not e["composition"] or min(e["composition"].values()) <= 0 for e in rows):
        raise ValueError("Composition must have positive counts")
    count = np.array([[e["composition"].get(k, 0) for k in elements] for e in rows], float)
    x = count / count.sum(axis=1, keepdims=True)
    energies = np.array([e["energy_per_atom"] for e in rows], float)
    if not np.isfinite(x).all() or not np.isfinite(energies).all():
        raise ValueError("Nonfinite phase entry")
    refs = []
    for j, k in enumerate(elements):
        ix = np.flatnonzero(x[:, j] == 1)
        if not len(ix):
            raise ValueError("No compatible elemental reference for " + k)
        refs.append(ix[energies[ix].argmin()])
    points = []
    formation = energies - x @ energies[refs]
    for i, e in enumerate(rows):
        lp = linprog(formation, A_eq=x.T, b_eq=x[i], bounds=(0, None), method="highs")
        if not lp.success or np.max(np.abs(x.T @ lp.x - x[i])) > 1.0e-7:
            raise ArithmeticError("Hull solve failed")
        delta = max(0.0, float(formation[i] - lp.fun))
        points.append(
            {
                **e,
                "fractions": x[i].tolist(),
                "formation_energy": float(formation[i]),
                "above_hull": delta,
                "stable": delta < 1.0e-7,
                "products": [
                    {"id": rows[j]["id"], "formula": rows[j]["formula"], "atom_fraction": float(w)}
                    for j, w in enumerate(lp.x)
                    if w > 1e-7
                ]
                if delta >= 1e-7
                else [],
            }
        )
    indices = [i for i, p in enumerate(points) if p["stable"]]
    edges = set()
    if len(elements) == 2:
        indices = sorted({x[i, 1]: i for i in indices}.values(), key=lambda i: x[i, 1])
        edges.update(zip(indices, indices[1:]))
    elif len(elements) == 3:
        vertices = np.column_stack([x[:, :-1], formation])
        if len(rows) > 3 and np.linalg.matrix_rank(vertices - vertices[0]) == 3:
            facets = ConvexHull(vertices)
            for tri, plane in zip(facets.simplices, facets.equations):
                if plane[-2] < -1e-10:
                    edges.update(combinations(sorted(map(int, tri)), 2))
        else:
            edges.update(combinations(map(int, refs), 2))
    return {
        "elements": elements,
        "method": rows[0]["method"],
        "points": points,
        "edges": sorted(edges),
        "references": [rows[i]["id"] for i in refs],
        "coverage": COVERAGE,
    }


def compatibility(calc, settings):
    return (
        calc["name"]
        + " "
        + str(calc.get("checkpoint", calc["version"]))
        + " · "
        + st.digest([calc, settings])[:12]
    )


def entries():
    with st.db() as c:
        rows = c.execute("""SELECT body FROM results WHERE json_extract(body,'$.status')='converged'
                       AND json_extract(body,'$.phase_method') IS NOT NULL ORDER BY rowid""")
        unique = {}
        for row in rows:
            r = json.loads(row[0])
            p = {
                "method": r["phase_method"],
                "formula": r["formula"],
                "energy_per_atom": r["energy_per_atom"],
                "composition": r["composition"],
                "id": r["relaxed_id"],
            }
            unique[(p["method"], p["id"])] = p
    return list(unique.values())


def diagrams():
    data = entries()
    out = []
    for method in sorted(set(r["method"] for r in data)):
        rows = [r for r in data if r["method"] == method]
        elements = sorted({next(iter(p["composition"])) for p in rows if len(p["composition"]) == 1})
        for n in [2, 3]:
            for group in combinations(elements, n):
                if any(1 < len(p["composition"]) and set(p["composition"]) <= set(group) for p in rows):
                    out.append(hull(rows, group))
    return out


def assess(result, reference_set):
    if not result.get("phase_method"):
        return {
            "status": "withheld",
            "reason": "Requires a converged unconstrained variable-cell calculation",
        }
    query = {
        "id": result["relaxed_id"],
        "composition": result["composition"],
        "formula": result["formula"],
        "energy_per_atom": result["energy_per_atom"],
        "method": result["phase_method"],
    }
    rows = [
        r
        for r in reference_set
        if r["method"] == query["method"]
        and r["id"] != query["id"]
        and set(r["composition"]) <= set(query["composition"])
    ]
    if not rows:
        return {
            "status": "withheld",
            "reason": "No compatible competing entries in the starting registry",
        }
    if len(query["composition"]) == 1 and not any(
        r["composition"] == query["composition"] for r in rows
    ):
        return {"status": "withheld", "reason": "No elemental comparison"}
    try:
        diagram = hull([*rows, query], sorted(query["composition"]))
    except ValueError as exc:
        return {"status": "withheld", "reason": str(exc)}
    return {
        **diagram["points"][-1],
        "status": "restricted",
        "coverage": COVERAGE,
        "reference_ids": [r["id"] for r in rows],
        "elemental_ids": diagram["references"],
    }


def mixture_gap(query, controls):
    """Signed energy vs the lowest balanced mixture of supplied controls, excluding self.

    Elemental references cancel by atom conservation. This is a reaction, not a hull.
    """
    method = query.get("phase_method")
    if not method or query["status"] != "converged":
        return {"status": "withheld", "reason": "Needs an unconstrained converged cell"}
    elements = sorted(query["composition"])
    rows = [
        r
        for r in controls
        if r["id"] != query["id"]
        and r["status"] == "converged"
        and r.get("phase_method") == method
        and set(r["composition"]) <= set(elements)
    ]
    if not rows:
        return {"status": "withheld", "reason": "No compatible control energies"}

    def fractions(r):
        c = r["composition"]
        return [c.get(k, 0) / sum(c.values()) for k in elements]

    matrix = np.array([fractions(r) for r in rows]).T
    target = np.array(fractions(query))
    fit = linprog([r["energy_per_atom"] for r in rows], A_eq=matrix, b_eq=target, bounds=(0, None))
    if not fit.success or np.max(np.abs(matrix @ fit.x - target)) > 1e-7:
        return {"status": "withheld", "reason": "Controls cannot balance this composition"}
    return {
        "status": "balanced",
        "gap_mev_atom": 1000 * (query["energy_per_atom"] - fit.fun),
        "products": [
            {"id": r["id"], "formula": r["formula"], "atom_fraction": float(w)}
            for r, w in zip(rows, fit.x)
            if w > 1e-7
        ],
    }
