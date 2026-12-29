"""Opt-in local Quantum ESPRESSO workflow. No implicit downloads or external workers."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree

import ase
import numpy as np
from ase.io import read, write
from ase.io.espresso import units
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .crystals import describe, read_structures, validate


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Pseudo(Strict):
    path: str
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    source: str = Field(min_length=1)
    version: str = Field(min_length=1)


class Job(Strict):
    structure: str
    pseudos: dict[str, Pseudo]
    cutoff_ry: float = Field(60, ge=20, le=120)
    density_ratio: float = Field(8, ge=4, le=12)
    mesh: int = Field(4, ge=2, le=10)
    mesh_z: int | None = Field(None, ge=1, le=10)
    occupations: Literal["fixed", "smearing"]
    smearing_ry: float = Field(0.01, gt=0, le=0.05)
    empty_bands: int = Field(0, ge=0, le=16)
    relax: bool = False
    ionic_steps: int = Field(16, ge=1, le=60)
    timeout_seconds: int = Field(600, ge=10, le=7200)
    energy_tolerance_mev_atom: float = Field(2, gt=0, le=10)
    force_tolerance_ev_angstrom: float = Field(0.02, gt=0, le=0.1)

    @model_validator(mode="after")
    def bounded(self):
        if not self.pseudos or not set(self.pseudos) <= {"Si", "Mg", "Al", "O", "B", "C", "N"}:
            raise ValueError("Expected at least one permitted element")
        return self


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def check_upf(raw: bytes, element: str, spec: Pseudo, job: Job):
    """Require checksum-pinned, scalar-relativistic PBE UPF v2 files."""
    if len(raw) > 32 * 1024**2 or _digest(raw) != spec.sha256:
        raise ValueError(f"{element} UPF oversized or SHA-256 mismatch")
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("XML declarations with DTDs are unsupported")
    doc = ElementTree.fromstring(raw)
    if (
        doc.tag != "UPF"
        or not doc.get("version", "").startswith("2.")
        or len(doc.findall("PP_HEADER")) != 1
    ):
        raise ValueError("Expected a single header in a UPF v2 file")
    h = doc.find("PP_HEADER").attrib
    if h["element"].strip() != element or h["pseudo_type"].strip() not in {"NC", "US", "USPP", "PAW"}:
        raise ValueError("Mismatched element or unsupported UPF type")
    if h.get("relativistic", "").strip() != "scalar" or h.get("has_so", "false").lower() not in {
        "false",
        "f",
        "0",
    }:
        raise ValueError("Only scalar-relativistic pseudopotentials supported")
    if " ".join(h["functional"].split()).upper() not in {"PBE", "SLA PW PBX PBC"}:
        raise ValueError("PBE functional required for all species")
    for key, cut in (("wfc_cutoff", job.cutoff_ry), ("rho_cutoff", job.cutoff_ry * job.density_ratio)):
        suggested = float(h[key])
        if not 0 < suggested <= cut:
            raise ValueError(f"Check {element} UPF {key} recommendation and lower sweep bound")
    if not 0 < float(h["z_valence"]) <= 14:
        raise ValueError("Invalid valence")
    if any(doc.find(tag) is None for tag in ("PP_MESH", "PP_LOCAL", "PP_NONLOCAL", "PP_RHOATOM")):
        raise ValueError("Incomplete UPF")
    return {**spec.model_dump(), "header": h, "upf_version": doc.get("version")}


def stages(job):
    high = job.cutoff_ry * 1.25
    # Change one parameter per adjacent pair. Relax only after both differences pass.
    plan = [
        ("basis", "scf", job.cutoff_ry, job.mesh),
        ("cutoff", "scf", high, job.mesh),
        ("mesh", "scf", high, job.mesh + 2),
    ]
    if job.relax:
        plan.append(("ions", "relax", high, job.mesh + 2))
    return plan


def prepare(config: Path, outdir: Path):
    job = Job.model_validate_json(config.read_text())
    root = config.parent
    source = root / job.structure
    (a,) = read_structures(source)
    validate(a, max_atoms=12)
    if a.constraints or set(a.get_chemical_symbols()) != set(job.pseudos):
        raise ValueError("Expected unconstrained crystal with exactly one UPF per species")
    if max(a.cell.lengths()) > 16 or a.get_volume() > 350:
        raise ValueError("This worker is restricted to small cells")
    if job.occupations == "fixed" and set(a.get_chemical_symbols()) in ({"Al"}, {"Mg"}):
        raise ValueError("Select smearing for an elemental metal")
    metadata = {}
    valence = 0.0
    files = {}
    for symbol, spec in job.pseudos.items():
        with (root / spec.path).open("rb") as stream:
            raw = stream.read(32 * 1024**2 + 1)
        metadata[symbol] = check_upf(raw, symbol, spec, job)
        files[symbol] = raw
        valence += a.get_chemical_symbols().count(symbol) * float(
            metadata[symbol]["header"]["z_valence"]
        )
    if job.occupations == "fixed" and valence % 2:
        raise ValueError("A closed-shell calculation requires even valence")
    outdir.mkdir(mode=0o700, parents=True, exist_ok=False)
    pseudo = outdir / "pseudo"
    pseudo.mkdir()
    for symbol, data in files.items():
        (pseudo / f"{symbol}.UPF").write_bytes(data)
    record = {
        "settings": job.model_dump(),
        "pseudopotentials": metadata,
        "structure": describe(a),
        "source_sha256": _digest(source.read_bytes()),
        "ase": ase.__version__,
        "status": "prepared",
        "method": "PBE, scalar relativistic, non-spin-polarized, zero net charge",
        "limitations": "Local two-difference resolution check on initial geometry. No independent physical validation.",
        "started": datetime.now(timezone.utc).isoformat(),
        "stages": [],
    }
    for name, kind, cutoff, mesh in stages(job):
        folder = outdir / name
        folder.mkdir()
        system = {
            "ecutwfc": cutoff,
            "ecutrho": cutoff * job.density_ratio,
            "occupations": job.occupations,
            "nspin": 1,
        }
        if job.empty_bands:
            system["nbnd"] = int(np.ceil(valence / 2)) + job.empty_bands
        if job.occupations == "smearing":
            system.update(smearing="mv", degauss=job.smearing_ry)
        control = {
            "calculation": kind,
            "outdir": "./scratch",
            "prefix": "element",
            "pseudo_dir": "../pseudo",
            "tstress": True,
            "tprnfor": True,
            "disk_io": "low",
            "verbosity": "low",
        }
        parameters = {
            "control": control,
            "system": system,
            "electrons": {
                "conv_thr": 1.0e-8,
                "electron_maxstep": 100,
                "mixing_beta": 0.4,
                "scf_must_converge": True,
            },
        }
        if kind == "relax":
            parameters["ions"] = {"ion_dynamics": "bfgs"}
            control.update(
                nstep=job.ionic_steps,
                etot_conv_thr=1.0e-5,
                forc_conv_thr=job.force_tolerance_ev_angstrom * units["Bohr"] / units["Ry"],
            )
        grid = (mesh, mesh, mesh if job.mesh_z is None else job.mesh_z + int(mesh > job.mesh))
        target = folder / "pw.in"
        write(
            target,
            a,
            format="espresso-in",
            input_data=parameters,
            kpts=grid,
            crystal_coordinates=True,
            pseudopotentials={k: f"{k}.UPF" for k in files},
        )
        record["stages"].append(
            {
                "name": name,
                "kind": kind,
                "ecutwfc_ry": cutoff,
                "k_grid": list(grid),
                "input_sha256": _digest(target.read_bytes()),
                "status": "prepared",
            }
        )
    save(outdir, record)
    return job, record


def save(outdir, record):
    temporary = outdir / "manifest.tmp"
    temporary.write_text(json.dumps(record, allow_nan=False, indent=2) + "\n")
    temporary.replace(outdir / "manifest.json")


def parse_output(path: Path, kind: str, *, max_atoms=12):
    text = path.read_text(errors="replace")
    version = re.search(r"Program PWSCF\s+v\.([^\s]+)", text)
    if (
        not version
        or "JOB DONE." not in text
        or "convergence NOT achieved" in text
        or "convergence has been achieved" not in text
    ):
        raise ValueError("QE stopped early or failed the electronic convergence gate")
    if kind == "relax" and "bfgs converged" not in text.lower():
        raise ValueError("QE did not establish BFGS convergence")
    a = read(path, format="espresso-out", index=-1)
    validate(a, max_atoms=max_atoms)
    energy = float(a.get_potential_energy())
    force = np.linalg.norm(a.get_forces(), axis=1).max()
    if not np.isfinite([energy, force]).all():
        raise ValueError("Nonfinite QE result")
    diagnostics = [
        line.strip()
        for line in text.splitlines()
        if any(k in line.lower() for k in ("warning:", "signalling:", "discouraged", "renormalized"))
    ]
    return dict(
        diagnostics=diagnostics,
        energy_ev=energy,
        energy_per_atom=energy / len(a),
        fmax=float(force),
        structure=describe(a),
        version=version[1],
        output_sha256=_digest(path.read_bytes()),
        forces=a.get_forces().tolist(),
        stress_ev_a3=a.get_stress(voigt=False).tolist(),
    )


def execute(job: Job, record: dict, outdir: Path, binary="pw.x"):
    pw = shutil.which(binary)
    start = time.monotonic()
    last = None
    record["status"] = "running"
    try:
        if not pw:
            raise FileNotFoundError("Install Quantum ESPRESSO or pass --binary /path/to/pw.x")
        for step in record["stages"]:
            d = outdir / step["name"]
            (d / "scratch").mkdir()
            dest = d / "pw.out"
            step["status"] = "running"
            save(outdir, record)
            with dest.open("wb") as stream:
                subprocess.run(
                    [pw, "-in", "pw.in"],
                    cwd=d,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    check=True,
                    timeout=max(1, job.timeout_seconds - (time.monotonic() - start)),
                    env={**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
                )
            calc = parse_output(dest, step["kind"])
            step.update(calc)
            if last is not None and step["kind"] == "scf":
                step["change_mev_atom"] = abs(last - step["energy_per_atom"]) * 1000
                if step["change_mev_atom"] > job.energy_tolerance_mev_atom:
                    raise ArithmeticError(f"{step['name']} change exceeds configured energy tolerance")
            if step["kind"] == "relax" and step["fmax"] > job.force_tolerance_ev_angstrom:
                raise ArithmeticError("Final force exceeds configured tolerance")
            last = step["energy_per_atom"]
            step["status"] = "passed"
            save(outdir, record)
        record["status"] = (
            "review"
            if any("IEEE_" in s for stage in record["stages"] for s in stage.get("diagnostics", []))
            else "passed"
        )
        record["resolution_checks_passed"] = True
    except Exception as exc:
        record.update(status="failed", error=str(exc))
        for entry in record["stages"]:
            if entry["status"] == "running":
                entry["status"] = "failed"
        raise
    finally:
        record["elapsed"] = time.monotonic() - start
        record["finished"] = datetime.now(timezone.utc).isoformat()
        save(outdir, record)
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("outdir", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--binary", default="pw.x")
    args = parser.parse_args()
    job, record = prepare(args.config, args.outdir)
    if args.execute:
        execute(job, record, args.outdir, args.binary)
    print(json.dumps(record, indent=2, allow_nan=False))
