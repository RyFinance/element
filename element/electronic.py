"""Bounded local PBE follow-ups with pinned PSLibrary PAW files."""

import os
import re
import subprocess
import sys
from xml.etree import ElementTree

import numpy as np
from ase.units import Hartree

from . import crystals as xt
from . import qe
from . import storage as st

PINS = {
    "Mg": "c6420b82107b1fe96a798a0232093dacb0e0917dbb49bccbff5f845525b2810a",
    "O": "6d4f573d1f5d8fab1d334ed76fefbac21fdbb2c406af7f85ab8c6aab0e84ccc0",
    "Al": "450c947cbbf30c33a5a77685bbe9a270947816f8a93837c02c749d0ee4e3ab4a",
    "Si": "8f630aadb55097e3b456a4a7c49b0aabafb5c4b8ef586ff15fe247f98361d39e",
    "C": "8a25fbf64c4fa257c68c01dc9a96e5b23c6a5ac0b09f45f271e1c946a65ed657",
    "N": "abe5bd581a36b8873ea610a60244f5609cc3c8f2044ae382b8bff0142616fd2c",
    "B": "4a41b06dfc361efde113fc033a06b9103e6d09df58f6f167c44b47e5ed082135",
}


def pseudo(k):
    variant = "spnl" if k == "Mg" else "n"
    name = f"{k}.pbe-{variant}-kjpaw_psl.1.0.0.UPF"
    path = st.home() / "archives" / ("Si.UPF" if k == "Si" else name)
    return {
        "source": f"https://pseudopotentials.quantum-espresso.org/upf_files/{name}",
        "path": str(path),
        "version": "PSLibrary 1.0.0",
        "sha256": PINS[k],
    }


def bands(path):
    band = ElementTree.parse(path).find("./output/band_structure")
    n = float(band.findtext("nelec"))
    if n % 2 or not n > 0:
        raise ValueError("Expected a spin-paired insulator")
    edge = int(n / 2)
    data = (
        np.array(
            [[float(v) for v in k.findtext("eigenvalues").split()] for k in band.findall("ks_energies")]
        )
        * Hartree
    )
    if data.ndim != 2 or data.shape[1] <= edge or not np.isfinite(data).all():
        raise ValueError("Missing empty bands")
    v, c = data[:, edge - 1], data[:, edge]
    return {
        "k_points": len(data),
        "sampled_gap_ev": float(c.min() - v.max()),
        "min_vertical_gap_ev": float((c - v).min()),
        "xml_sha256": st.checksum(path),
    }


def optical(folder):
    source = folder / "ph.in"
    source.write_text(
        "Electronic dielectric tensor\n&inputph\n prefix='element', outdir='./scratch', epsil=.true., trans=.false., zeu=.false., tr2_ph=1.0d-12\n/\n0 0 0\n"
    )
    dest = folder / "ph.out"
    with dest.open("wb") as stream:
        subprocess.run(
            [str(st.home() / "qe-env/bin/ph.x"), "-in", "ph.in"],
            cwd=folder,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=900,
            env={**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
        )
    return read_optical(dest)


def read_optical(dest):
    text = dest.read_text()
    if "JOB DONE." not in text or "convergence NOT achieved" in text:
        raise ValueError("Incomplete dielectric calculation")
    block = text.split("Dielectric constant in cartesian axis")[-1]
    rows = re.findall(r"\(\s*([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s*\)", block)
    hashes = {"output_sha256": st.checksum(dest)}
    if block != text and len(rows) >= 3:
        eps = np.array(rows[:3], float)
    else:
        # A resumed ph.x run may read the converged field without printing it again.
        saved = dest.parent / "scratch/_ph0/element.phsave/tensors.xml"
        if not saved.exists():
            raise ValueError("Missing dielectric tensor")
        field = ElementTree.parse(saved).find("./EF_TENSORS")
        if field is None or field.findtext("DONE_ELECTRIC_FIELD") != "true":
            raise ValueError("Incomplete electric field")
        eps = np.array(field.findtext("DIELECTRIC_CONSTANT", "").split(), float).reshape(3, 3)
        hashes["tensor_sha256"] = st.checksum(saved)
    if (
        not np.isfinite(eps).all()
        or not np.allclose(eps, eps.T, atol=0.001)
        or np.min(np.linalg.eigvalsh(eps)) < 1
    ):
        raise ValueError("Invalid dielectric tensor")
    return {
        "epsilon_electronic": eps.tolist(),
        "principal_index_estimates": np.sqrt(np.linalg.eigvalsh(eps)).tolist(),
        "review": "IEEE_" in text,
        **hashes,
    }


def run(result_id, folder, dielectric=True, mesh=6):
    r = st.result(result_id)
    if (
        r["status"] != "converged"
        or not r.get("phase_method")
        or not set(r["composition"]) <= PINS.keys()
    ):
        raise ValueError("Needs a relaxed cell with pinned PAWs")
    a = xt.atoms_from(st.material(r["relaxed_id"]))
    xt.validate(a, max_atoms=12)
    folder.mkdir(parents=True, exist_ok=False)
    xt.write_structure(a, folder / "start.json")
    config = folder / "job.json"
    config.write_text(
        st.dumps(
            {
                "structure": "start.json",
                "pseudos": {s: pseudo(s) for s in r["composition"]},
                "occupations": "fixed",
                "cutoff_ry": 60 if set(r["composition"]) & {"O", "Mg"} else 46,
                "mesh": mesh,
                "mesh_z": max(2, round(mesh * a.cell.lengths()[0] / a.cell.lengths()[2]))
                if a.cell.lengths()[2] > 2 * a.cell.lengths()[0]
                else None,
                "empty_bands": 6,
                "timeout_seconds": 1500,
            }
        )
    )
    root = folder / "qe"
    job, record = qe.prepare(config, root)
    qe.execute(job, record, root, str(st.home() / "qe-env/bin/pw.x"))
    report = {
        "method": "QE-PBE",
        "status": record["status"],
        "result_id": result_id,
        "resolution_passed": record["resolution_checks_passed"],
        "steps": [],
    }
    for step in record["stages"]:
        xml = root / step["name"] / "scratch/element.save/data-file-schema.xml"
        report["steps"].append(
            {
                **{
                    k: step[k]
                    for k in (
                        "name",
                        "energy_per_atom",
                        "fmax",
                        "k_grid",
                        "ecutwfc_ry",
                        "diagnostics",
                        "output_sha256",
                    )
                },
                **bands(xml),
            }
        )
    if report["steps"][-1]["sampled_gap_ev"] <= 0:
        report.update(status="review", warning="Bands overlap or touch. Fixed occupations need review.")
    elif dielectric:
        try:
            report["optical"] = optical(root / "mesh")
            if report["optical"]["review"]:
                report["status"] = "review"
        except subprocess.TimeoutExpired:
            report.update(status="review", optical_error="DFPT exceeded 900 seconds")
        except (ValueError, subprocess.SubprocessError, OSError) as exc:
            report.update(status="review", optical_error=str(exc))
    if report["steps"][-1]["fmax"] > job.force_tolerance_ev_angstrom:
        report["status"] = "review"
    report["summary"] = f"{report['status']} · fixed-geometry PBE, sampled Kohn-Sham gaps only"
    (folder / "report.json").write_text(st.dumps(report))
    st.register_check(r["relaxed_id"], report)
    return report


def install():
    import requests

    for symbol in PINS:
        spec = pseudo(symbol)
        from pathlib import Path

        path = Path(spec["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with requests.get(spec["source"], stream=True, timeout=60) as response:
                response.raise_for_status()
                raw = response.raw.read(32 * 1024 * 1024 + 1)
            if qe._digest(raw) != spec["sha256"]:
                raise ValueError(f"Unverified UPF for {symbol}")
            path.write_bytes(raw)
        if st.checksum(path) != spec["sha256"]:
            raise ValueError(f"Unexpected UPF for {symbol}")


if __name__ == "__main__":
    if sys.argv[1:] == ["--fetch"]:
        install()
        sys.exit(0)
    for rid in sys.argv[1:]:
        print(run(rid, st.home() / "electronic" / (rid + "-" + st.uid())), flush=True)
