"""Compare idealized stiffness-limited parts and audit the evidence behind a result."""

import csv
import gzip
import math
import re
from functools import lru_cache

from . import crystals as xt
from . import phase, prior, series, wbm
from . import storage as st


def mechanical(row):
    """Use only checked tensors. The EOS is a separate hydrostatic measurement."""
    elastic = row.get("elastic") or {}
    if row["status"] != "converged" or not row.get("phase_method") or elastic.get("status") != "ok":
        return {
            "status": "withheld",
            "reason": elastic.get("reason")
            or row.get("reason")
            or "Requires a free variable-cell relaxation and accepted elastic tensor",
        }
    e = elastic["young_vrh"]
    rho = row["density"]
    return {
        "status": "screened",
        "density_g_cm3": rho,
        "young_gpa": e,
        "beam": math.sqrt(e) / rho,
        "axial": e / rho,
    }


def observation(row, model):
    """Project one calculation into the comparison, never filling MACE gaps with CHGNet."""
    result = st.result(row["id"])
    if model == "primary":
        return {**row, "elastic": result.get("elastic")}
    if model != "mace":
        raise ValueError("Unknown observation source")
    from .mace_check import PIN

    base = {k: row[k] for k in ("id", "material_id", "name", "formula", "meets")}
    for item in reversed(result["followups"]):
        data = item.get("calculation", {})
        calc = data.get("calculator", {})
        cfg = data.get("settings", {})
        if (
            calc.get("checkpoint_sha256") != PIN
            or not cfg.get("elastic")
            or item.get("id") != row.get("relaxed_id")
        ):
            continue
        if (
            row["status"] != "converged"
            or data["status"] != "converged"
            or not item.get("matches")
            or not cfg.get("variable_cell")
            or cfg.get("fixed")
        ):
            return {
                **base,
                "status": "withheld",
                "reason": "Unconverged, constrained or changed geometry",
            }
        return {
            **base,
            "status": "converged",
            "composition": row["composition"],
            "phase_method": phase.compatibility(calc, cfg),
            "elastic": data["elastic"],
            "energy_per_atom": data["frames"][-1]["energy_per_atom"],
            "density": item["density"],
        }
    return {**base, "status": "missing", "reason": "No pinned MACE elastic follow-up"}


def compare(run_id, control_material_ids, model="primary"):
    run = st.run(run_id, compact=True)
    if run["status"] != "completed":
        raise ValueError("Inspect the run and wait for completion before comparing")
    results = [observation(r, model) for r in run["results"]]
    controls = [r for r in results if r["material_id"] in control_material_ids]
    if (
        not controls
        or {r["material_id"] for r in controls} != set(control_material_ids)
        or len(set(control_material_ids)) != len(control_material_ids)
        or len(controls) != len(control_material_ids)
    ):
        raise ValueError("Supply distinct control material IDs evaluated once in this run")
    scores = {r["id"]: mechanical(r) for r in results}
    rows = []
    for r in results:
        properties = scores[r["id"]]
        row = {
            "id": r["id"],
            "material_id": r["material_id"],
            "name": r["name"],
            "formula": r["formula"],
            "role": "control" if r in controls else "trial",
            "status": r["status"],
            "primary_bulk_density_hit": r["meets"],
            "energy_ev_atom": r.get("energy_per_atom") if r["status"] == "converged" else None,
            "method": r.get("phase_method"),
            "mechanics": properties,
        }
        if r not in controls:
            row["reaction"] = phase.mixture_gap(r, controls)
            gains = {}
            for key in ("axial", "beam"):
                if key not in properties or not all(
                    key in scores[c["id"]] and r["phase_method"] == c["phase_method"] for c in controls
                ):
                    continue
                best = max(controls, key=lambda c: scores[c["id"]][key])
                gains[key] = {
                    "control_id": best["id"],
                    "control_name": best["name"],
                    "mass_saving_pct": 100 * (1 - scores[best["id"]][key] / properties[key]),
                }
            row["versus_best"] = gains
            row["application"] = application_gate(row)
        rows.append(row)
    return {
        "run_id": run_id,
        "method": run["calculator"]["name"] if model == "primary" else "MACE-MP-0 small",
        "summary": {
            "trials": len(rows) - len(controls),
            "compared": sum(bool(r.get("versus_best")) for r in rows),
            "positive_gap": sum(r.get("reaction", {}).get("gap_mev_atom", 0) > 0 for r in rows),
            "application_review": [
                r["id"] for r in rows if r.get("application", {}).get("status") == "review"
            ],
            "lighter_than_best": {
                key: [
                    r["id"]
                    for r in rows
                    if r.get("versus_best", {}).get(key, {}).get("mass_saving_pct", 0) > 0
                ]
                for key in ("beam", "axial")
            },
        },
        "rows": rows,
        "interpretation": [
            "Higher index is better. Positive savings mean lower mass than the best supplied control at equal stiffness.",
            "Fixed length, free area for axial E/ρ or geometrically similar beam sections for bending √E/ρ.",
            "Clamped-ion Voigt-Reuss-Hill isotropic estimates only. Strength, toughness, defects and temperature untested.",
            "Positive reaction gap means a lower-energy balanced control mixture at model 0 K. This is not a full hull.",
            "Missing controls or rejected tensors withhold comparisons. Local library misses do not establish novelty.",
        ],
    }


@lru_cache(maxsize=2)
def _wbm_formulas(path, size, mtime_ns):
    if st.checksum(path) != wbm.FILES["summary"][1]:
        return None
    index = {}
    with gzip.open(path, "rt") as stream:
        for row in csv.DictReader(stream):
            formula = row["formula"].replace(" ", "")
            parts = re.findall(r"(Mg|Al|Si|O|B|C|N)([0-9]*)", formula)
            if not parts or "".join(a + b for a, b in parts) != formula:
                continue
            counts = {a: int(b or 1) for a, b in parts}
            divisor = math.gcd(*counts.values())
            key = tuple(sorted((a, v // divisor) for a, v in counts.items()))
            index.setdefault(key, []).append(row["material_id"])
    return index


def formula_check(composition):
    path = st.home() / "archives" / "summary.csv.gz"
    if not path.is_file():
        return {"status": "unavailable"}
    stat = path.stat()
    index = _wbm_formulas(path, stat.st_size, stat.st_mtime_ns)
    if index is None:
        return {"status": "unverified file"}
    ids = index.get(tuple(sorted(composition.items())), [])
    return {
        "status": "checked",
        "count": len(ids),
        "example_ids": ids[:10],
        "scope": "Pinned WBM summary, integer formulas only. No geometry or experimental inference.",
    }


def audit(result_id):
    r = st.result(result_id)
    if r["status"] != "converged" or not r.get("relaxed_id"):
        return {"status": "withheld", "reason": r.get("reason") or r["status"]}
    cell = st.material(r["relaxed_id"])
    source = st.material(r["material_id"])
    a = xt.atoms_from(cell)
    bank = xt.prototypes() | {series.OLIVINE: series.forsterite()}
    same = [name for name, b in bank.items() if xt.composition(b) == cell["composition"]]
    hits = [name for name in same if xt.matches(a, bank[name])]
    registry = st.run(r["run"], compact=True)["library"]
    external = prior.search(a)
    return {
        "prior_art": external,
        "id": result_id,
        "run_id": r["run"],
        "formula": r["formula"],
        "space_group": cell["space_group"],
        "input": {k: source.get(k) for k in ("name", "id", "parent_id", "info")},
        "relaxed_id": r["relaxed_id"],
        "original_library_size": len(registry),
        "original_assessment": r["novelty"],
        "original_matches": r["matches"],
        "prototype_count": len(bank),
        "same_composition_prototypes": same,
        "prototype_matches": hits,
        "matching": xt.MATCH,
        "wbm_formula": formula_check(r["composition"]),
        "conclusion": "Matches JARVIS geometry"
        if external["jarvis"].get("matches")
        else "Matches a built-in geometry"
        if hits
        else "Matches local record"
        if r["matches"]
        else "Unresolved. Check published structures, disorder, databases and patents.",
        "phase": r["phase"],
        "mechanics": mechanical(r),
        "bulk_gpa": r.get("bulk_modulus"),
        "fit_sensitivity_gpa": r.get("uncertainty"),
        "warnings": r["warnings"],
        "settings": r["settings"],
        "method": r.get("phase_method"),
        "followups": [
            {k: c.get(k) for k in ("method", "status", "summary", "matches", "bulk", "young_gpa")}
            for c in r["followups"]
        ],
    }


def diffraction(result_id, control_result_ids, separation_deg):
    """Ideal powder lines from relaxed primary geometries. Screen for overlap, not phase identity."""
    from pymatgen.analysis.diffraction.xrd import XRDCalculator
    from pymatgen.core import Structure

    if result_id in control_result_ids or len(set(control_result_ids)) != len(control_result_ids):
        raise ValueError("Candidate and controls must be distinct")
    calc = XRDCalculator(wavelength="CuKa1")
    trial = st.result(result_id)

    def lines(row):
        if (
            row["status"] != "converged"
            or not row.get("phase_method")
            or row["phase_method"] != trial.get("phase_method")
        ):
            raise ValueError("Use compatible converged variable-cell results")
        m = st.material(row["relaxed_id"])
        pattern = calc.get_pattern(
            Structure(m["cell"], m["symbols"], m["fractional"]), two_theta_range=(8, 82)
        )
        return [(float(x), float(y)) for x, y in zip(pattern.x, pattern.y)]

    peaks = lines(trial)
    references = [(x, rid) for rid in control_result_ids for x, y in lines(st.result(rid)) if y >= 1]
    selected = []
    for angle, intensity in sorted(peaks, key=lambda p: -p[1]):
        if intensity < 5 or not 10 <= angle <= 80:
            continue
        nearest, ref_id = min(references, key=lambda p: abs(p[0] - angle))
        if abs(angle - nearest) <= separation_deg or any(
            abs(angle - p["two_theta_deg"]) <= separation_deg for p in selected
        ):
            continue
        selected.append(
            {
                "two_theta_deg": angle,
                "relative_intensity": intensity,
                "nearest_control_deg": nearest,
                "nearest_control_id": ref_id,
            }
        )
        if len(selected) == 10:
            break
    return {
        "result_id": result_id,
        "controls": control_result_ids,
        "wavelength_angstrom": calc.wavelength,
        "separation_deg": separation_deg,
        "candidate_lines": selected,
        "scope": "Ideal Cu Kα1 primary-model sticks. Each phase normalized to its strongest line over 8–82°. Report up to ten 10–80° lines ≥5% separated from control lines ≥1% and stronger reported lines. No broadening, texture or thermal effects. Model lattice errors can mimic extra lines. Not unique identifiers.",
    }


def application_gate(row):
    """Distinct from bulk and density targets. Only compare the supplied controls."""
    gains = row["versus_best"]
    problems = []
    if len(gains) != 2:
        problems.append("Incomplete stiffness comparison")
    elif max(v["mass_saving_pct"] for v in gains.values()) <= 0:
        problems.append("No equal-stiffness mass saving")
    reaction = row["reaction"]
    if reaction["status"] != "balanced":
        problems.append("No balanced competing mixture")
    elif reaction["gap_mev_atom"] > 0:
        problems.append("Lower-energy control mixture")
    return dict(status="hold" if problems else "review", reasons=problems)


@lru_cache(maxsize=1)
def control_checksums():
    return {name: st.digest(st.geometry(a)) for name, a in series.controls().items()}


@lru_cache(maxsize=64)
def _controls_for(home, run_id, updated):
    run = st.run(run_id, compact=True)
    known = control_checksums()
    controls = {}
    for r in run["results"]:
        if r.get("name") not in known or not r.get("material_id"):
            continue
        source = st.material(r["material_id"])
        if source["checksum"] == known[r["name"]]:
            if r["name"] in controls:
                return {}
            controls[r["name"]] = r["material_id"]
    if controls.keys() != known.keys() or len(run["results"]) <= len(controls):
        return {}
    comparisons = compare(run_id, list(controls.values()))
    return {
        row["id"]: row.get("application", {"status": "control", "reasons": []})
        for row in comparisons["rows"]
    }


def annotate(run):
    """Read-time annotation also covers historical runs without editing frozen results."""
    if run["status"] != "completed" or not set(control_checksums()).issubset(
        {r.get("name") for r in run["results"]}
    ):
        return run
    annotations = _controls_for(str(st.home()), run["id"], run["updated"])
    for r in run["results"]:
        if r["id"] in annotations:
            r["application"] = annotations[r["id"]]
    return run
