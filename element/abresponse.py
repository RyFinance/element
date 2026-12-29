"""Interpret the acoustic study without accepting unconverged or mixed-method data."""

from itertools import combinations_with_replacement

import numpy as np
import spglib
from ase import units
from scipy.optimize import linprog

from . import abinitio as d
from . import acoustic
from . import crystals as xt


def symmetric_basis(a):
    """Project elastic moduli onto the actual point group in Cartesian coordinates."""
    symmetry = spglib.get_symmetry((a.cell, a.get_scaled_positions(), a.numbers), symprec=0.001)
    if not symmetry:
        raise ValueError("No symmetry dataset")
    sym = np.unique(symmetry["rotations"], axis=0)
    rotation = a.cell.T @ sym @ np.linalg.inv(a.cell.T)
    if not np.allclose(rotation @ rotation.transpose(0, 2, 1), np.eye(3), atol=1e-5):
        raise ValueError("Invalid crystal rotations")
    voigt = np.array([[0, 5, 4], [5, 1, 3], [4, 3, 2]])
    indices = np.array([(0, 0), (1, 1), (2, 2), (1, 2), (0, 2), (0, 1)])
    # Transform Cartesian stresses. By work conjugacy C' = T C T^T for engineering strains.
    stress_basis = np.eye(6)[:, voigt]
    transforms = rotation[:, None] @ stress_basis @ rotation[:, None].transpose(0, 1, 3, 2)
    transforms = transforms[:, :, indices[:, 0], indices[:, 1]].transpose(0, 2, 1)
    projected = []
    for i, j in combinations_with_replacement(range(6), 2):
        c = np.zeros((6, 6))
        c[i, j] = c[j, i] = 1
        projected.append((transforms @ c @ transforms.transpose(0, 2, 1)).mean(axis=0).ravel())
    _, s, v = np.linalg.svd(projected, full_matrices=False)
    return v[s > 1e-5].reshape(-1, 6, 6)


def tensor(a, columns):
    basis = symmetric_basis(a)
    idx = [d.AXES[k] for k in columns]
    design = basis[:, :, idx].reshape(len(basis), -1).T
    values = np.column_stack(list(columns.values())).ravel()
    coeff, _, rank, _ = np.linalg.lstsq(design, values, rcond=None)
    if rank != len(basis):
        raise ValueError("Underdetermined tensor")
    c = np.einsum("i,ijk->jk", coeff, basis)
    residual = float(np.linalg.norm(design @ coeff - values) / max(np.linalg.norm(values), 1e-8))
    eig = np.linalg.eigvalsh(c)
    return {
        "stiffness": c.tolist(),
        "independent": int(rank),
        "min_eigenvalue_gpa": float(min(eig)),
        "fit_residual": residual,
        "status": "ok" if min(eig) > 0 and residual <= 0.05 else "review",
    }


def response(a, records, *, step=d.STEP, cutoff=46, n=6):
    columns = {}
    response = {}
    for axis in d.AXES:
        pair = [records.get(axis + "_" + s) for s in ("plus", "minus")]
        if not all(pair):
            continue
        for sign, r in zip((1, -1), pair, strict=True):
            if (
                r["fmax"] > 0.002
                or r["kind"] != "relax"
                or r["grid"] != list(d.mesh(a, n))
                or r["cutoff_ry"] != cutoff
            ):
                raise ValueError("Unmatched strain settings or residual forces")
            if not np.allclose(
                d.strain(a, axis, sign, step).cell, r["geometry"]["cell"], rtol=0, atol=3e-5
            ):
                raise ValueError("Strain cell mismatch")
        plus, minus = [np.array(r["stress_gpa"]) for r in pair]
        columns[axis] = (plus - minus) / (2 * step)
    if "zz" in columns:
        c33 = float(columns["zz"][2])
        response["c33_gpa"] = c33
        if "relax" in records:
            e_plus, e_minus, e0 = (
                records[s]["energy_per_atom"] for s in ("zz_plus", "zz_minus", "relax")
            )
            curvature = (e_plus + e_minus - 2 * e0) * len(a) / a.get_volume() / step**2 / units.GPa
            response["curvature_c33_gpa"] = float(curvature)
            if c33 > 0:
                response["curvature_difference_pct"] = float(100 * (curvature / c33 - 1))
        if c33 > 0:
            response["axial_km_s"] = float(np.sqrt(c33 / xt.density(a)))
    if len(columns) == 3:
        response["tensor"] = tensor(a, columns)
    return response


def mixture(comp, energies, formulas):
    """Restricted competing phases, with weights given as fractions of atoms."""
    elements = sorted(comp)

    def fraction(c):
        return np.array([c.get(el, 0) for el in elements]) / sum(c.values())

    keys = [k for k in energies if set(formulas[k]) <= set(comp)]
    if not keys:
        return None
    matrix = np.column_stack([fraction(formulas[k]) for k in keys])
    x = linprog(
        [energies[k] for k in keys], A_eq=matrix, b_eq=fraction(comp), bounds=(0, None), method="highs"
    )
    if not x.success:
        return None
    return {
        "energy_per_atom": float(x.fun),
        "atomic_weights": {k: float(w) for k, w in zip(keys, x.x, strict=True) if w > 1e-8},
    }


def laminate(comp, aln, sic):
    """Low-frequency 1D comparison to serial AlN/SiC slabs without interface terms."""
    if comp != {"Al": comp["Al"], "Si": comp["Si"], "C": comp["Si"], "N": comp["Al"]}:
        raise ValueError("Off the AlN / SiC composition line")
    phases = (aln, sic)
    volumes = []
    for name, control in zip(("Al", "Si"), phases, strict=True):
        a = xt.atoms_from(control["checks"]["relax"]["geometry"])
        volumes.append(comp[name] * a.get_volume() / a.get_chemical_symbols().count(name))
    weights = np.array(volumes) / sum(volumes)
    compliance = sum(w / row["c33_gpa"] for w, row in zip(weights, phases, strict=True))
    density = sum(w * row["density"] for w, row in zip(weights, phases, strict=True))
    return {
        "aln_volume_fraction": float(weights[0]),
        "axial_km_s": float((density * compliance) ** -0.5),
    }


def assess(rows):
    """Use same-resolution comparisons only. Never pool training model energies."""
    for key, r in rows.items():
        if "relax" not in r["checks"]:
            continue
        data = r["checks"]
        calc = data["relax"]
        a = xt.atoms_from(calc["geometry"])
        r.update(
            composition=xt.composition(a), density=xt.density(a), lengths=a.cell.lengths().tolist()
        )
        r["residuals_ok"] = calc["fmax"] <= 0.02 and calc["max_stress_gpa"] <= 0.2
        if "cutoff" in data and "dense" in data:
            diff = [
                1000 * abs(data[i]["energy_per_atom"] - data[j]["energy_per_atom"])
                for i, j in [("relax", "cutoff"), ("cutoff", "dense")]
            ]
            r.update(energy_deltas_mev_atom=diff, energy_resolution_ok=max(diff) <= 2)
        if "extra" in data and "dense" in data:
            r["extra_delta_mev_atom"] = 1000 * abs(
                data["extra"]["energy_per_atom"] - data["dense"]["energy_per_atom"]
            )
        r["solver_review"] = any(
            "IEEE_" in line for stage in data.values() for line in stage.get("diagnostics", [])
        )
        if key in d.TARGETS and r["residuals_ok"]:
            try:
                r.update(response(a, data))
            except ValueError as err:
                r["response_error"] = str(err)
    ref = rows.get("aln", {})
    for key, r in rows.items():
        if key not in ("lead", "peer", "alternate", *d.MIXED) or "composition" not in r:
            continue
        if ref.get("residuals_ok") and r.get("residuals_ok") and key not in d.MIXED:
            r.update(
                acoustic.metric(
                    r["checks"]["relax"]["geometry"]["cell"],
                    r["density"],
                    r.get("tensor"),
                    ref["checks"]["relax"]["geometry"]["cell"],
                )
            )
            if "axial_km_s" in ref and "axial_km_s" in r:
                gain = 100 * (r["axial_km_s"] / ref["axial_km_s"] - 1)
                r["gain_pct"] = gain
                r["within_acoustic_targets"] = gain >= 2 and r["max_mismatch_pct"] <= 0.5
                sic = rows.get("sic", {})
                if sic.get("axial_km_s") and sic.get("residuals_ok"):
                    baseline = laminate(r["composition"], ref, sic)
                    r["ideal_series_layers"] = baseline
                    r["gain_over_series_pct"] = 100 * (r["axial_km_s"] / baseline["axial_km_s"] - 1)
        for level in ("relax", "dense"):
            if level not in r["checks"] or not r["residuals_ok"]:
                continue
            pool = [
                k
                for k in ("aln", "sic", *d.PHASES)
                if level in rows.get(k, {}).get("checks", {}) and rows[k].get("residuals_ok")
            ]
            if not {"aln", "sic"} <= set(pool):
                continue
            mix = mixture(
                r["composition"],
                {k: rows[k]["checks"][level]["energy_per_atom"] for k in pool},
                {k: rows[k]["composition"] for k in pool},
            )
            if mix:
                r[level + "_competition"] = mix | {
                    "excess_mev_atom": 1000
                    * (r["checks"][level]["energy_per_atom"] - mix["energy_per_atom"]),
                    "considered": pool,
                    "resolution_unverified": [
                        name for name in [key, *pool] if not rows[name].get("energy_resolution_ok")
                    ],
                    "diagnostic_only": True,
                }
    lead = rows.get("lead", {})
    for key in ("peer", *d.MIXED):
        row = rows.get(key, {})
        if not (lead.get("residuals_ok") and row.get("residuals_ok")):
            continue
        if lead["composition"] != row["composition"]:
            raise ValueError("Ordering composition mismatch")
        row["relative_to_lead_mev_atom"] = {
            level: 1000
            * (row["checks"][level]["energy_per_atom"] - lead["checks"][level]["energy_per_atom"])
            for level in ("relax", "dense")
            if level in lead["checks"] and level in row["checks"]
        }
    return rows
