"""Export completed acoustic screens with controls, evidence and re-importable CIFs."""

import argparse
import json
import re
from pathlib import Path

from element import acoustic, assessment, prior
from element import crystals as xt
from element import storage as st


def write(path, data):
    payload = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
    path.write_text(payload.replace(str(st.home()), "$ELEMENT_HOME") + "\n")


def excess(energies, composition):
    """All three energies in eV/atom. Require the AlN-SiC tie line."""
    al, si = composition["Al"], composition["Si"]
    if composition != {"Al": al, "N": al, "Si": si, "C": si}:
        raise ValueError("Outside the AlN-SiC tie line")
    trial, aln, sic = energies
    return 1000 * (trial - (al * aln + si * sic) / (al + si))


def compare_energy(result, references):
    inputs = [result, *references]
    gaps = {}
    for model in ("chgnet", "mace"):
        data = [acoustic._measurement(r, model) for r in inputs]
        if all(data) and all(
            d["calculator"] == data[0]["calculator"] and d["settings"] == data[0]["settings"]
            for d in data
        ):
            gaps[model] = excess([d["energy_ev_atom"] for d in data], result["composition"])
    dft = [next((f for f in reversed(r["followups"]) if f["method"] == "QE-PBE"), None) for r in inputs]
    # Diagnostic only, on primary geometries. Explicitly require this study's pinned settings.
    if all(d and d["resolution_passed"] for d in dft):
        stages = [d["steps"][-1] for d in dft]
        if all(s["ecutwfc_ry"] == 57.5 and s["k_grid"][:2] == [8, 8] for s in stages):
            gaps["fixed_geometry_pbe_review_only"] = excess(
                [s["energy_per_atom"] for s in stages], result["composition"]
            )
    return gaps


def export(run_ids, folder):
    folder.mkdir(parents=True, exist_ok=True)
    evidence = {}
    reports = [acoustic.report(rid) for rid in run_ids]
    refs = [st.result(r["id"]) for r in reports[0]["rows"][:2]]
    for report in reports:
        rid = report["run_id"]
        report["config"] = st.run(rid, compact=True)["config"]
        rows = report["rows"]
        controls = rows[:2]
        for ref, row in zip(refs, controls, strict=True):
            if st.material(row["relaxed_id"])["checksum"] != st.material(ref["relaxed_id"])["checksum"]:
                raise ValueError("Control geometry changed. Export studies separately.")
        for row in rows:
            if row["status"] != "converged":
                continue
            rid = row["id"]
            result = st.result(rid)
            a = xt.atoms_from(st.material(row["relaxed_id"]))
            row["energy_ev_atom"] = result["energy_per_atom"]
            row["jarvis"] = prior.search(a)["jarvis"]
            row["wbm"] = assessment.formula_check(result["composition"])
            if (
                row["role"] != "control"
                and rid not in report["clamped_hits"]
                and rid not in report["tested_both"]
            ):
                continue
            record = {
                "audit": assessment.audit(rid),
                "checks": [
                    f for f in result["followups"] if "phonons" in f or f["method"].startswith("QE-PBE")
                ],
            }
            evidence[rid] = record
            if row["role"] == "control":
                continue
            row["selected_by"] = (
                "clamped screen" if rid in report["clamped_hits"] else "additional check"
            )
            if not re.fullmatch(r"[ABC]+-[ASB]+", row["name"]):
                raise ValueError("Unexpected bilayer name")
            cif = folder / (row["name"] + ".cif")
            xt.write_structure(a, cif)
            if not xt.matches(a, next(xt.read_structures(cif))):
                raise ValueError(f"CIF round trip failed for {rid}")
            row["primary_cif"] = cif.name
            if "B" not in result["composition"]:
                row["control_result_ids"] = [r["id"] for r in refs]
                row["excess_mev_atom"] = compare_energy(result, refs)
            cohort = sorted(
                (r for r in rows[3:] if r["formula"] == row["formula"] and r["status"] == "converged"),
                key=lambda r: st.result(r["id"])["energy_per_atom"],
            )
            alternatives = [r for r in cohort if r["id"] != rid]
            row["same_formula"] = {
                "count": len(cohort),
                "rank": cohort.index(row) + 1,
                "matches": [
                    r["id"]
                    for r in alternatives
                    if xt.matches(a, xt.atoms_from(st.material(r["relaxed_id"])))
                ],
            }
            if alternatives:
                record["challenge"] = acoustic.challenge(rid)
            peers = controls + alternatives[:1]
            record["xrd"] = [
                assessment.diffraction(rid, [r["id"] for r in peers], sep) for sep in (0.15, 0.5)
            ]
            print(
                row["name"],
                row["same_formula"],
                row.get("excess_mev_atom"),
                [len(x["candidate_lines"]) for x in record["xrd"]],
                flush=True,
            )
    write(folder / "screens.json", reports)
    write(folder / "evidence.json", evidence)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run_id", nargs="+")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    export(args.run_id, args.out)
