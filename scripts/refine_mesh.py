"""Repeat a failed electronic mesh check at higher resolution, preserving the original failure."""

import argparse
import json
import os
import subprocess

from element import electronic, followup, qe
from element import storage as st


def refine(ticket):
    data = followup.status(ticket)
    root = followup.directory(ticket) / "electronic" / "qe"
    rec = json.loads((root / "manifest.json").read_text())
    if data["kind"] != "dft" or rec.get("error") != "mesh change exceeds configured energy tolerance":
        raise ValueError("Expected failed mesh check")
    last = rec["stages"][-1]
    before = root / "mesh/pw.in"
    if st.checksum(before) != last["input_sha256"]:
        raise ValueError("Input changed")
    for symbol in rec["settings"]["pseudos"]:
        if st.checksum(root / "pseudo" / f"{symbol}.UPF") != electronic.PINS[symbol]:
            raise ValueError("UPF changed")
    x, y, z = last["k_grid"]
    if max(x, y, z) > 8:
        raise ValueError("Resolution exceeds local limit")
    grid = [x + 2, y + 2, z + (1 if z < x else 2)]
    old = f"{x} {y} {z}  0 0 0"
    if before.read_text().count(old) != 1:
        raise ValueError("Cannot identify automatic grid")
    updated = before.read_text().replace(old, " ".join(map(str, grid)) + "  0 0 0")
    target = root / "refine"
    if not target.exists():
        target.mkdir()
        (target / "pw.in").write_text(updated)
        with (target / "pw.out").open("wb") as stream:
            subprocess.run(
                [str(st.home() / "qe-env/bin/pw.x"), "-in", "pw.in"],
                cwd=target,
                stdout=stream,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=750,
                env={**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
            )
    if (target / "pw.in").read_text() != updated:
        raise ValueError("Refinement input mismatch")
    extra = qe.parse_output(target / "pw.out", "scf")
    change = 1000 * abs(extra["energy_per_atom"] - last["energy_per_atom"])
    stages = [
        *rec["stages"],
        dict(extra, name="refine", k_grid=grid, ecutwfc_ry=last["ecutwfc_ry"], change_mev_atom=change),
    ]
    report = {
        "result_id": data["result_id"],
        "original_ticket": ticket,
        "original_error": rec["error"],
        "status": "review",
        "method": "QE-PBE mesh diagnostic",
        "refined_difference_passed": change <= rec["settings"]["energy_tolerance_mev_atom"],
        "steps": [
            {
                k: s[k]
                for k in (
                    "name",
                    "k_grid",
                    "ecutwfc_ry",
                    "fmax",
                    "output_sha256",
                    "diagnostics",
                    "energy_per_atom",
                    "version",
                )
            }
            | {"change_mev_atom": s.get("change_mev_atom")}
            | electronic.bands(root / s["name"] / "scratch/element.save/data-file-schema.xml")
            for s in stages
        ],
        "summary": "Separate mesh sensitivity check on fixed geometry. Original failed check remains excluded.",
    }
    out = target / "report.json"
    if not out.exists():
        st.register_check(st.result(data["result_id"])["relaxed_id"], report)
        out.write_text(st.dumps(report))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ticket")
    check = refine(p.parse_args().ticket)
    print(check["summary"], check["steps"][-1]["change_mev_atom"], "meV/atom")
