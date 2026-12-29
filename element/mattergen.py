"""Experimental out-of-process sampler for a pinned local MatterGen installation."""

import json
import os
import subprocess
from pathlib import Path

from ase.io import iread

from . import crystals as xt
from . import storage as st

KEYS = {
    "mattergen_base": set(),
    "chemical_system": {"chemical_system"},
    "chemical_system_energy_above_hull": {"chemical_system", "energy_above_hull"},
    "ml_bulk_modulus": {"ml_bulk_modulus"},
}


def conditions(checkpoint, properties):
    if checkpoint not in KEYS or set(properties) != KEYS[checkpoint]:
        raise ValueError("Property set does not match the selected checkpoint")
    if "chemical_system" in properties:
        species = properties["chemical_system"].split("-")
        if (
            not set(species) <= set(xt.ELEMENTS)
            or set(species) in ({"Mg", "Si"}, {"O"})
            or len(set(species)) != len(species)
        ):
            raise ValueError("Out-of-domain chemical system")
    for k, high in (("ml_bulk_modulus", 600), ("energy_above_hull", 1)):
        if k in properties and (
            type(properties[k]) not in (int, float) or not 0 <= properties[k] <= high
        ):
            raise ValueError("Invalid " + k)
    return properties


def sample(model_path: Path, properties: dict, seed=42, batch=1, executable="mattergen-generate"):
    checkpoint = model_path.name
    conditions(checkpoint, properties)
    if not 0 <= seed < 2**32 or batch not in [1, 2]:
        raise ValueError("Use a 32-bit unsigned seed and one or two samples")
    catalog = json.loads((st.ROOT / "verification/mattergen.json").read_text())
    pin = catalog["checkpoints"][checkpoint]
    ckpt = model_path / "checkpoints/last.ckpt"
    if (
        st.checksum(model_path / "config.yaml") != pin["config"]
        or ckpt.stat().st_size != pin["size"]
        or st.checksum(ckpt) != pin["model"]
    ):
        raise ValueError("Checkpoint files do not match the registered MatterGen release")
    out = st.home() / "mattergen" / st.uid()
    out.mkdir(parents=True, mode=0o700)
    args = [
        executable,
        str(out),
        "--model_path=" + str(model_path.resolve()),
        f"--seed={seed}",
        f"--batch_size={batch}",
        "--num_batches=1",
        "--record_trajectories=False",
    ]
    if properties:
        args += [
            "--properties_to_condition_on=" + json.dumps(properties, separators=(",", ":")),
            "--diffusion_guidance_factor=2.0",
        ]
    report = {
        "started": st.now(),
        "revision": catalog["revision"],
        "checkpoint": checkpoint,
        "pins": pin,
        "conditions": properties,
        "seed": seed,
        "batch": batch,
        "accepted": [],
        "rejected": [],
    }
    try:
        with (out / "generation.log").open("wb") as log:
            subprocess.run(
                args,
                timeout=900,
                check=True,
                stdout=log,
                stderr=subprocess.STDOUT,
                env={
                    **os.environ,
                    "HF_HUB_OFFLINE": "1",
                    "PYTORCH_ENABLE_MPS_FALLBACK": "1",
                    "WANDB_MODE": "offline",
                },
            )
        seen = []
        for i, a in enumerate(iread(out / "generated_crystals.extxyz", format="extxyz", index=":")):
            if i >= batch:
                raise ValueError("Unexpected sample count")
            try:
                xt.validate(a, max_atoms=32)
                if "chemical_system" in properties and set(a.get_chemical_symbols()) != set(
                    properties["chemical_system"].split("-")
                ):
                    raise ValueError("Chemical system mismatch")
                if any(xt.matches(a, b) for b in seen):
                    raise ValueError("Duplicate")
            except ValueError as error:
                report["rejected"].append({"index": i, "reason": str(error)})
                continue
            seen.append(a)
            a.info = {}
            entry = st.save(
                a,
                f"MatterGen · {out.name} · {i}",
                "generated",
                {
                    "source": "MatterGen",
                    "source_id": out.name,
                    "version": catalog["revision"],
                    "method": args[2:],
                },
            )
            report["accepted"].append(entry["id"])
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        report["finished"] = st.now()
        (out / "manifest.json").write_text(st.dumps(report))
    return report
