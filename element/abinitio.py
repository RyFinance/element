"""Local PBE relaxations and response for the acoustic investigation."""

import json
import os
import re
import subprocess
from pathlib import Path

import numpy as np
from ase import Atoms, units
from ase.io import read, write
from ase.stress import full_3x3_to_voigt_6_stress, voigt_6_to_full_3x3_strain

from . import crystals as xt
from . import electronic, prior, qe
from . import storage as st

TARGETS = {
    "lead": "647c8799eaa94e8b",
    "peer": "092e4ed7215c4f01",
    "alternate": "5c22cc1c41e247e4",
    "aln": "a29c70f04b2c4a6f",
    "sic": "ff3a72565d7a40c7",
}
ENV = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1"}


PHASES = {
    "cubic": ("SiC", "JVASP-8158"),
    "carbide": ("Al4C3", "JVASP-2145"),
    "nitride": ("Si3N4", "JVASP-9180"),
}
MIXED = ("mixed_1", "mixed_2")
ALL_KEYS = (*TARGETS, *PHASES, *MIXED)


def phase_atoms(key):
    formula, jid = PHASES[key]
    path = st.home() / "archives/jarvis-index.json"
    idx = prior._read(path, path.stat().st_mtime_ns)["index"]
    group = idx[prior.key(Atoms(formula).get_chemical_symbols())]
    v = next(d for name, d in group if name == jid)
    a = Atoms(
        v["elements"],
        cell=v["lattice_mat"],
        pbc=True,
        **{"positions" if v["cartesian"] else "scaled_positions": v["coords"]},
    )
    import spglib
    from ase.spacegroup.symmetrize import refine_symmetry

    original = spglib.get_symmetry_dataset((a.cell, a.get_scaled_positions(), a.numbers), symprec=0.01)
    if original.number != {"cubic": 216, "carbide": 166, "nitride": 176}[key]:
        raise ValueError("Unexpected phase")
    if key == "carbide":
        from ase.build import make_supercell

        cell, xyz, n = spglib.standardize_cell(
            (a.cell, a.get_scaled_positions(), a.numbers), to_primitive=True, symprec=0.01
        )
        compact = make_supercell(
            Atoms(numbers=n, scaled_positions=xyz, cell=cell, pbc=True),
            [[1, -1, 0], [0, 1, -1], [0, 0, 1]],
        )
        if not xt.matches(a, compact):
            raise ValueError("Phase changed on reduction")
        return compact
    refine_symmetry(a, symprec=0.01)
    return a


def mixed_atoms(key):
    # Two seeded finite configurations, not an ensemble free energy.
    from .acoustic import layers

    a = layers("AAAASS", "ABABAC").repeat((2, 1, 1))
    rng = np.random.default_rng(3280 + MIXED.index(key))
    sites = set(rng.choice(12, size=4, replace=False))
    for pair in range(12):
        a[2 * pair].symbol = "Si" if pair in sites else "Al"
        a[2 * pair + 1].symbol = "C" if pair in sites else "N"
    a.info = {}
    return a


def start_atoms(key):
    if key in PHASES:
        return phase_atoms(key)
    if key in MIXED:
        return mixed_atoms(key)
    if key not in TARGETS:
        raise ValueError("Unknown acoustic specimen")
    archive = st.ROOT / "benchmarks/abinitio/starts.json"
    if archive.is_file():
        return xt.atoms_from(json.loads(archive.read_text())[key])
    a = xt.atoms_from(st.material(st.result(TARGETS[key])["relaxed_id"]))
    # Remove sub-microangstrom noise to restore the intended starting symmetry.
    f = a.get_scaled_positions()
    f[:, :2] = np.round(f[:, :2] * 3) / 3
    lengths = a.cell.lengths()
    a.set_cell([lengths[0], lengths[0], lengths[2], 90, 90, 120])
    a.set_scaled_positions(f)
    a.wrap()
    return a


def inputs(a, kind, grid, cutoff=46, fthr=0.00035):
    xt.validate(a, max_atoms=24)
    pseudos = {s: electronic.pseudo(s) for s in sorted(set(a.get_chemical_symbols()))}
    job = qe.Job(structure="cell", pseudos=pseudos, occupations="fixed", cutoff_ry=cutoff)
    files = {}
    for symbol, spec in job.pseudos.items():
        path = Path(spec.path)
        qe.check_upf(path.read_bytes(), symbol, spec, job)
        files[symbol] = path.name
    params = {
        "control": {
            "calculation": kind,
            "prefix": "element",
            "outdir": "./scratch",
            "pseudo_dir": str(st.home() / "archives"),
            "disk_io": "low",
            "tstress": True,
            "tprnfor": True,
        },
        "system": {"ecutwfc": cutoff, "ecutrho": 8 * cutoff, "occupations": "fixed", "nspin": 1},
        "electrons": {"conv_thr": 1e-8, "mixing_beta": 0.65, "electron_maxstep": 100},
    }
    if kind in ("relax", "vc-relax"):
        params["control"].update(nstep=50, forc_conv_thr=fthr, etot_conv_thr=1e-5)
        params["ions"] = {"ion_dynamics": "bfgs"}
    if kind == "vc-relax":
        params["cell"] = {"cell_dynamics": "bfgs", "press": 0.0, "press_conv_thr": 0.5}
    return {"input_data": params, "pseudopotentials": files, "kpts": grid, "crystal_coordinates": True}


def run_pw(folder, a, kind, grid, cutoff=46, fthr=0.00035):
    params = inputs(a, kind, grid, cutoff, fthr)
    if folder.name == "coherent":
        params["input_data"]["cell"]["cell_dofree"] = "z"
    folder.mkdir(parents=True, exist_ok=False)
    write(folder / "pw.in", a, format="espresso-in", **params)
    with (folder / "pw.out").open("wb") as stream:
        subprocess.run(
            [str(st.home() / "qe-env/bin/pw.x"), "-in", "pw.in"],
            cwd=folder,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
            env=ENV,
            timeout=21600,
        )


def mesh(a, n=6):
    if len(a) == 24:
        return (n // 2, n, round(n / 3))
    if len(a) == 14:
        return (round(n / 2), round(n / 2), n)
    if len(a) == 7:
        return (n, n, round(n / 3))
    if len(a) == 2:
        return (n, n, n)
    return (n, n, round(4 * n / len(a)))


def initial(key):
    a = start_atoms(key)
    run_pw(st.home() / "abinitio" / key / "relax", a, "vc-relax", mesh(a))


AXES = {"zz": 2, "xx": 0, "yz": 3}
STEP = 0.008
STRAINS = tuple(f"{axis}_{sign}" for axis in AXES for sign in ("plus", "minus"))


def root(key):
    if key not in ALL_KEYS:
        raise ValueError("Unknown study specimen")
    return st.home() / "abinitio" / key


def result(folder):
    path = folder / "pw.out"
    text = path.read_text(errors="replace")
    source = (folder / "pw.in").read_text()
    kind = re.search(r"calculation\s*=\s*'([^']+)'", source)[1]
    if kind == "vc-relax" and "Final scf calculation at the relaxed structure" not in text:
        raise ValueError("Missing final SCF at the relaxed cell")
    parsed = qe.parse_output(path, "scf" if kind == "scf" else "relax", max_atoms=24)
    stress = full_3x3_to_voigt_6_stress(np.array(parsed["stress_ev_a3"])) / units.GPa
    return {
        "kind": kind,
        "cutoff_ry": float(re.search(r"ecutwfc\s*=\s*([\d.]+)", source)[1]),
        "grid": [int(x) for x in source.split("K_POINTS automatic")[1].split()[:3]],
        "stress_gpa": stress.tolist(),
        "max_stress_gpa": float(abs(stress).max()),
        "input_sha256": st.checksum(folder / "pw.in"),
        "scf_cycles": text.count("convergence has been achieved"),
        **{
            k: parsed[k] for k in ("energy_per_atom", "fmax", "version", "diagnostics", "output_sha256")
        },
        "geometry": st.geometry(xt.atoms_from(parsed["structure"])),
    }


def base(key):
    folder = root(key) / "relax"
    data = result(folder)
    if data["fmax"] > 0.02 or data["max_stress_gpa"] > 0.2:
        raise ValueError("Relaxation residuals need review")
    a = read(folder / "pw.out", format="espresso-out", index=-1)
    if not xt.matches(start_atoms(key), a):
        raise ValueError("Reconstructed under relaxation")
    return a


def strain(a, axis, sign, step=STEP):
    b = a.copy()
    b.set_cell(
        a.cell @ voigt_6_to_full_3x3_strain(np.eye(6)[AXES[axis]] * sign * step), scale_atoms=True
    )
    return b


def task(key, label):
    if label not in {
        "relax",
        "cutoff",
        "dense",
        "extra",
        "coherent",
        "fine_cell",
        "fine_plus",
        "fine_minus",
        "film_plus",
        "film_minus",
        *STRAINS,
    }:
        raise ValueError("Unknown calculation")
    folder = root(key) / label
    if label == "relax":
        initial(key)
    else:
        a = base(key)
        if label == "coherent":
            cell = a.cell.copy()
            cell[:2] = base("aln").cell[:2]
            a.set_cell(cell, scale_atoms=True)
            run_pw(folder, a, "vc-relax", mesh(a))
        elif label == "fine_cell":
            run_pw(folder, a, "vc-relax", mesh(a, 8), 57.5, 0.00012)
        elif label.startswith("fine_"):
            b = strain(a, "zz", 1 if label == "fine_plus" else -1, 0.005)
            run_pw(folder, b, "relax", mesh(a, 8), 57.5, 0.00004)
        elif label.startswith("film_"):
            film = result(root(key) / "coherent")
            if film["fmax"] > 0.02 or abs(film["stress_gpa"][2]) > 0.2:
                raise ValueError("Film residuals too large")
            a = xt.atoms_from(film["geometry"])
            run_pw(
                folder,
                strain(a, "zz", 1 if label == "film_plus" else -1),
                "relax",
                mesh(a),
                fthr=0.00005,
            )
        elif label in ("cutoff", "dense", "extra"):
            run_pw(folder, a, "scf", mesh(a, {"cutoff": 6, "dense": 8, "extra": 10}[label]), 57.5)
        else:
            axis, sign = label.split("_")
            if sign not in {"plus", "minus"}:
                raise ValueError("Bad strain")
            b = strain(a, axis, 1 if sign == "plus" else -1)
            run_pw(folder, b, "relax", mesh(a), fthr=0.00005)
    data = result(folder)
    (folder / "result.json").write_text(st.dumps(data))
    return data
