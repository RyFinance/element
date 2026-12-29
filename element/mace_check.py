"""Separately installed, checksum-pinned MACE-MP re-evaluation. Run in verification/.venv."""

from __future__ import annotations

import argparse
import json
import sys
from functools import cache
from pathlib import Path

from . import crystals as xt
from . import storage as st

PIN = "2ddb079cee0e131eaaf6912ba581b394551ead283e95c99cfe78c605d10b5736"
URL = "https://github.com/ACEsuit/mace-mp/releases/download/mace_mp_0/2023-12-10-mace-128-L0_energy_epoch-249.model"


def weights(fetch=False):
    path = st.home() / "archives" / "mace-small.model"
    if fetch and not path.is_file():
        import requests

        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".partial")
        with requests.get(URL, stream=True, timeout=60) as r, tmp.open("wb") as stream:
            r.raise_for_status()
            for chunk in r.iter_content(65536):
                stream.write(chunk)
                if stream.tell() > 32581838:
                    raise ValueError("Unexpected checkpoint size")
        if st.checksum(tmp) != PIN:
            raise ValueError("MACE checkpoint failed verification")
        tmp.replace(path)
    if not path.exists() or st.checksum(path) != PIN:
        raise ValueError("Require verified small MACE-MP-0 checkpoint. Use --fetch for first download.")
    return path


@cache
def calculator():
    import torch

    torch.set_num_threads(1)
    from mace.calculators import mace_mp

    return mace_mp(model=str(weights()), device="cpu", default_dtype="float64", dispersion=False)


def check(mid, *, elastic=False):
    from .physics import evaluate

    material = st.material(mid)
    a = xt.atoms_from(material)
    s = {
        "calculator": "mace",
        "device": "cpu",
        "relax_ions": True,
        "optimizer": "BFGS",
        "fmax": 0.03,
        "stress_tol": 0.2,
        "steps": 80,
        "variable_cell": True,
        "eos": not elastic,
        "elastic": elastic,
    }
    original = st.result(material["source_id"]) if material["kind"] == "relaxed" else {}
    row = {
        "id": mid,
        "name": material["name"],
        "input": material,
        "started": st.now(),
        "settings": s,
        "primary_density": material["density"],
        "primary_bulk": original.get("bulk_modulus"),
    }
    data = evaluate(a, s)
    row.update(status=data["status"], calculation=data, finished=st.now())
    if data["status"] == "converged":
        b = a.copy()
        last = data["frames"][-1]
        b.set_cell(last["cell"])
        b.positions = last["positions"]
        row.update(
            density=xt.density(b),
            bulk=(data["eos"] or {}).get("bulk_modulus"),
            matches=xt.matches(a, b),
        )
        if elastic:
            row["young_gpa"] = data["elastic"].get("young_vrh")
            row["energy_per_atom"] = last["energy_per_atom"]
        if row["bulk"] and row["primary_bulk"]:
            row["bulk_difference_pct"] = 100 * (row["bulk"] / row["primary_bulk"] - 1)
    return row


def register(r):
    if st.material(r["id"]) != r["input"]:
        raise ValueError("MACE starting material mismatch")
    value = f"{r.get('bulk')} GPa bulk"
    if r["settings"].get("elastic"):
        value = f"{r.get('young_gpa')} GPa clamped Young's modulus"
    st.register_check(
        r["id"],
        {
            "method": "MACE-MP-0 small",
            "summary": f"{r['status']} · {value}. Shared MPtrj data.",
            **r,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="+")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument(
        "--elastic", action="store_true", help="Compute clamped elasticity instead of EOS"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    weights(args.fetch)
    obj = dict(
        model=URL,
        sha256=PIN,
        license="MIT",
        limitations="Separately trained neural potential with overlapping MPtrj data. No thermodynamic energy mixing or physical validation.",
        rows=[],
    )
    for mid in args.ids:
        r = check(mid, elastic=args.elastic)
        obj["rows"].append(r)
        if r["input"]["kind"] == "relaxed":
            register(r)
        print(
            {k: v for k, v in r.items() if k not in ("input", "calculation", "settings")},
            file=sys.stderr,
            flush=True,
        )
        args.out.write_text(json.dumps(obj, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
