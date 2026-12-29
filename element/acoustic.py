"""Ordered tetrahedral bilayers for passive bulk acoustic resonator spacers."""

from itertools import product

import numpy as np
from ase import Atoms

from . import storage as st

PAIRS = {"A": ("Al", "N"), "S": ("Si", "C"), "B": ("B", "N")}
CONTROLS = ["AlN-2H", "SiC-4H", "BN-hex"]
GOAL = "Passive c-axis acoustic spacer. Seek ≥2% higher longitudinal velocity than AlN and ≤0.5% basal mismatch. Compare with 4H-SiC."


def layers(code, stack):
    if len(code) != len(stack) or any(x == y for x, y in zip(stack, stack[1:] + stack[:1])):
        raise ValueError("Unequal or eclipsed bilayers")
    sites = {"A": (0, 0), "B": (1 / 3, 2 / 3), "C": (2 / 3, 1 / 3)}
    a = np.mean([{"A": 3.112, "S": 3.075, "B": 2.55}[s] for s in code])
    h = sum({"A": 2.49, "S": 2.52, "B": 2.11}[s] for s in code)
    frac = []
    symbols = []
    for i, s in enumerate(code):
        symbols.extend(PAIRS[s])
        frac.extend(
            [
                (*sites[stack[i]], i / len(code)),
                (*sites[stack[(i + 1) % len(code)]], (i + 0.25) / len(code)),
            ]
        )
    return Atoms(
        symbols,
        scaled_positions=frac,
        cell=[a, a, h, 90, 90, 120],
        pbc=True,
        info={
            "source": "Element",
            "methodology": "Ideal tetrahedral bilayers, estimated dimensions",
            "mutation": {"pairs": code, "stack": stack},
        },
    )


def bank(extended=False):
    yield CONTROLS[0], layers("AA", "AB")
    yield CONTROLS[1], layers("SSSS", "ABAC")
    yield (
        CONTROLS[2],
        Atoms(
            "BNBN",
            scaled_positions=[[0, 0, 0], [1 / 3, 2 / 3, 0], [1 / 3, 2 / 3, 0.5], [0, 0, 0.5]],
            cell=[2.50, 2.50, 6.66, 90, 90, 120],
            pbc=True,
            info={"methodology": "AA-prime hBN, estimated dimensions"},
        ),
    )
    if extended:
        # Keep the same goal. Try AlN-rich 6-layer cells in two stackings.
        for stack in ("ABCACB", "ABABAC"):
            for seq in product("AS", repeat=6):
                code = "".join(seq)
                if not 1 <= code.count("S") <= 2:
                    continue
                if stack == "ABCACB" and code[3:] + code[:3] <= code:
                    continue
                yield f"{stack}-{code}", layers(code, stack)
        return
    for stack in ("AB", "ABAB", "ABAC"):
        for seq in product("ASB", repeat=len(stack)):
            code = "".join(seq)
            if not {"A", "S"} <= set(seq) or code.count("B") > 1:
                continue
            # Rotations by one (2H) or two (4H) bilayers preserve the stacking up to a lateral isometry.
            stride = 2 if stack == "ABAC" else 1
            if any(code[i:] + code[:i] < code for i in range(stride, len(code), stride)):
                continue
            if stack == "ABAB" and code[:2] == code[2:]:
                continue
            yield f"{stack}-{code}", layers(code, stack)


def prepare(extended=False):
    out = []
    for name, a in bank(extended):
        a.info["source_id"] = name
        m = st.save(a, name, "generated", a.info)
        out.append({k: m[k] for k in ("id", "formula", "name", "n_atoms")})
    return {"goal": GOAL, "controls": out[:3], "trials": out[3:]}


def launch(extended=False):
    from . import lab

    plan = prepare(extended)
    ids = [m["id"] for m in plan["controls"] + plan["trials"]]
    run = lab.create(
        {
            "material_ids": ids,
            "elements": ["Al", "Si", "B", "C", "N"],
            "name": "Acoustic spacers · " + ("six layers" if extended else "ordered bilayers"),
            "question": GOAL,
            "hypothesis": "Tetrahedral stacking can raise sound speed while retaining basal match.",
            "budget": len(ids),
            "policy": "enumerate",
            "verify": False,
            "settings": {
                "elastic": True,
                "eos": False,
                "fmax": 0.002,
                "stress_tol": 0.025,
                "steps": 140,
            },
        }
    )
    lab.change(run["id"], "run")
    lab.launch(only=run["id"])
    return {"run_id": run["id"], "count": len(ids), "goal": GOAL}


def metric(cell, density, elastic, reference):
    """Principal in-plane stretches and quasi-longitudinal speed normal to the basal plane."""
    from scipy.linalg import eigvalsh

    lattice = np.asarray(cell, dtype=float)[:2]
    base = np.asarray(reference, dtype=float)[:2]
    strain = np.sqrt(eigvalsh(lattice @ lattice.T, base @ base.T)) - 1
    out = {
        "max_mismatch_pct": float(100 * np.abs(strain).max()),
        "principal_strain_pct": (100 * strain).tolist(),
    }
    if not elastic or elastic["status"] != "ok":
        return {**out, "withheld": (elastic or {}).get("reason", "No accepted stiffness")}
    normal = np.cross(*lattice)
    normal /= np.linalg.norm(normal)
    voigt = np.array([[0, 5, 4], [5, 1, 3], [4, 3, 2]])
    c = np.array(elastic["stiffness"])[voigt[:, :, None, None], voigt[None, None, :, :]]
    gamma = np.einsum("ijkl,j,l->ik", c, normal, normal)
    eigen, vectors = np.linalg.eigh(gamma)
    projection = float(abs(vectors[:, -1] @ normal))
    if eigen[0] <= 0 or projection < 0.9:
        return {**out, "withheld": "Unstable or mixed polarization"}
    velocity = float(np.sqrt(eigen[-1] / density))
    return {
        **out,
        "velocity_km_s": velocity,
        "impedance_mrayl": density * velocity,
        "longitudinal_projection": projection,
    }


def _measurement(result, model):
    if model == "clamped":
        return {
            "geometry": st.material(result["relaxed_id"]),
            "elastic": result.get("elastic"),
            "density": result["density"],
            "status": "primary",
        }
    return next(
        (f for f in reversed(result["followups"]) if f["method"] == model + " lattice dynamics"), None
    )


def calibration(rows):
    """External sanity checks only. Keep thresholds relative to same-model AlN."""
    out = []
    for row, speed, material in zip(rows[:2], (10.97, 13.1), ("AlN", "SiC"), strict=True):
        out.append(
            {
                "control": row["name"],
                "reference_km_s": speed,
                "source": f"https://www.ioffe.ru/SVA/NSM/Semicond/{material}/mechanic.html",
                "error_pct": {
                    model: 100 * (row[model]["velocity_km_s"] / speed - 1)
                    for model in ("clamped", "chgnet", "mace")
                    if "velocity_km_s" in row.get(model, {})
                },
            }
        )
    return out


def report(run_id):
    from . import phase

    run = st.run(run_id, compact=True)
    if run["status"] != "completed" or [r["name"] for r in run["results"][:3]] != CONTROLS:
        raise ValueError("Need a completed acoustic campaign with its original controls")
    controls = run["results"][:3]
    if any(r["status"] != "converged" for r in controls):
        raise ValueError("Incomplete controls")
    reference = st.result(controls[0]["id"])
    rows = []
    for i, r in enumerate(run["results"]):
        row = {k: r[k] for k in ("id", "name", "formula", "status", "relaxed_id")}
        rows.append(row)
        row["role"] = "control" if i < 3 else "trial"
        if r["status"] != "converged":
            row["reason"] = r.get("reason")
            continue
        if i >= 3:
            row["reaction"] = phase.mixture_gap(r, controls)
        result = st.result(r["id"])
        for model in ("clamped", "chgnet", "mace"):
            trial = _measurement(result, model)
            base = _measurement(reference, model)
            if not trial or not base:
                continue
            if model != "clamped" and (
                trial["calculator"] != base["calculator"] or trial["settings"] != base["settings"]
            ):
                continue
            cell = base["geometry"]["cell"]
            v0 = metric(cell, base["density"], base["elastic"], cell)
            stats = metric(trial["geometry"]["cell"], trial["density"], trial["elastic"], cell)
            if "phonons" in trial:
                p = trial["phonons"]
                stats.update(
                    phonon_status=p["status"], lowest_thz=p["min_thz"], cv_j_kg_k=p["cv_j_kg_k"]
                )
            if "velocity_km_s" in v0 and "velocity_km_s" in stats:
                gain = 100 * (stats["velocity_km_s"] / v0["velocity_km_s"] - 1)
                z, z0 = stats["impedance_mrayl"], v0["impedance_mrayl"]
                stats.update(
                    gain_pct=gain,
                    scalar_power_reflection_pct=100 * ((z - z0) / (z + z0)) ** 2,
                    meets_screen=gain >= 2
                    and stats["max_mismatch_pct"] <= 0.5
                    and trial["status"] == base["status"]
                    and trial["status"] in ("primary", "sampled pass"),
                )
            row[model] = stats
        row["dft"] = [f for f in result["followups"] if f["method"] == "QE-PBE"]
    trials = rows[3:]

    def passes(row, key):
        return row.get(key, {}).get("meets_screen", False)

    return {
        "run_id": run_id,
        "goal": GOAL,
        "trials": len(trials),
        "control_calibration": calibration(rows),
        "clamped_hits": [r["id"] for r in trials if passes(r, "clamped")],
        "tested_both": [r["id"] for r in trials if "chgnet" in r and "mace" in r],
        "both_relaxed_hits": [r["id"] for r in trials if passes(r, "chgnet") and passes(r, "mace")],
        "limits": "Clamped is CHGNet. Other speeds use separately relaxed ions. Reflection assumes an ideal scalar normal-incidence AlN interface. No film, loss, temperature or growth model. Positive reaction gaps favor the supplied mixture. hBN has rejected stiffness. No novelty or device inference.",
        "rows": rows,
    }


def challenge(result_id):
    """Check the lowest-energy alternative (or runner-up) at fixed formula."""
    target = st.result(result_id)
    data = report(target["run"])
    if target["status"] != "converged" or target["name"] in CONTROLS:
        raise ValueError("Choose a converged trial")
    alternatives = sorted(
        (
            row
            for row in data["rows"]
            if row["role"] == "trial"
            and row["formula"] == target["formula"]
            and row["status"] == "converged"
        ),
        key=lambda row: row["reaction"]["gap_mev_atom"],
    )
    selected = next(row for row in alternatives if row["id"] == result_id)
    peer = next((row for row in alternatives if row["id"] != result_id), None)
    if not peer:
        raise ValueError("No other converged ordering in this campaign")
    other = st.result(peer["id"])
    contrasts = {}
    for model in ("clamped", "chgnet", "mace"):
        if model not in selected or model not in peer:
            continue
        left, right = selected[model], peer[model]
        if model == "clamped":
            delta = target["energy_per_atom"] - other["energy_per_atom"]
        else:
            delta = (
                _measurement(target, model)["energy_ev_atom"]
                - _measurement(other, model)["energy_ev_atom"]
            )
        contrasts[model] = {
            "target_minus_peer_mev_atom": 1000 * delta,
            "target": left,
            "peer": right,
        }
    return {
        "formula": target["formula"],
        "target_id": result_id,
        "target_name": target["name"],
        "peer_id": peer["id"],
        "peer_name": peer["name"],
        "rank_by_primary_energy": alternatives.index(selected) + 1,
        "converged_same_formula": len(alternatives),
        "comparisons": contrasts,
        "control_calibration": data["control_calibration"],
        "scope": "Lowest primary-energy alternative in this run. Negative differences favor the target. Gains reference AlN. Missing follow-ups stay absent. Small splittings may fall within model error.",
    }
