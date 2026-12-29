"""Double the axial DFPT mesh using complete dynamical matrices shared by both grids."""

import argparse
import fcntl
import re
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np

from . import abinitio as d
from . import dispersion as ph
from . import phonon_check as pc
from . import quantum_study as study
from . import storage as st


def vectors(path, dims):
    lines = path.read_text().splitlines()
    xyz = np.array([list(map(float, r.split())) for r in lines[2:]])
    if tuple(map(int, lines[0].split())) != dims or xyz.shape != (int(lines[1]), 3):
        raise ValueError("Wrong mesh or incomplete grid")
    return xyz


def mapping(coarse, fine):
    matches = {}
    for i, q in enumerate(coarse, 1):
        (j,) = np.flatnonzero(np.all(np.isclose(fine, q, atol=1e-9, rtol=0), axis=1))
        matches[int(j) + 1] = i
    if len(matches) != len(coarse):
        raise ValueError("Duplicate input point")
    return matches


def matrix_min(path, q, n):
    text = path.read_text()
    coords = re.search(r"q\s*=\s*\(([^)]*)\)", text)
    modes = re.findall(r"freq\s*\(\s*\d+\).*?=\s*([-+.0-9]+)\s*\[cm-1\]", text)
    if (
        not coords
        or not np.allclose(list(map(float, coords[1].split())), q, atol=1e-8, rtol=0)
        or len(modes) != 3 * n
    ):
        raise ValueError(f"Unexpected or incomplete matrix {path}")
    return min(map(float, modes))


def refine(key, row, folder):
    original = d.root(key) / "cutoff"
    if "phonons" not in row["checks"] or not ph.completed(original, "ph"):
        raise ValueError("Need a complete coarse dispersion")
    work = st.home() / "axial-refinement" / key
    work.mkdir(parents=True, exist_ok=True)
    source = (original / "ph.in").read_text().replace("nq3=2,", "nq3=4,")
    if "nq3=4," not in source or "recover" in source:
        raise ValueError("Check phonon grid input")
    original_q = vectors(original / "element.dyn0", (2, 2, 2))
    n = len(row["checks"]["cutoff"]["geometry"]["symbols"])
    # For these two hexagonal cells QE orders the new q points second and fifth.
    for i in (2, 5):
        chunk = work / f"q{i}"
        if not chunk.exists():
            if shutil.disk_usage(work).free < 4_000_000_000:
                raise OSError("Insufficient local storage")
            shutil.copytree(
                original / "scratch", chunk / "scratch", ignore=shutil.ignore_patterns("_ph0")
            )
        print(st.now(), key, i, flush=True)
        ph.run_tool(chunk, "ph", source.replace("nq3=4,", f"nq3=4, start_q={i}, last_q={i},"), 172800)
    fine = vectors(work / "q2/element.dyn0", (2, 2, 4))
    if not np.array_equal(fine, vectors(work / "q5/element.dyn0", (2, 2, 4))):
        raise ValueError("Inconsistent subgrids")
    shared = mapping(original_q, fine)
    if set(range(1, len(fine) + 1)) - shared.keys() != {2, 5}:
        raise ValueError("Unexpected additional q points")
    if not (work / "element.dyn0").exists():
        shutil.copyfile(work / "q2/element.dyn0", work / "element.dyn0")
    elif not np.array_equal(vectors(work / "element.dyn0", (2, 2, 4)), fine):
        raise ValueError("Refinement grid changed")
    minima = []
    for i, q in enumerate(fine, 1):
        src = original / f"element.dyn{shared[i]}" if i in shared else work / f"q{i}/element.dyn{i}"
        minima.append(matrix_min(src, q, n))
        target = work / f"element.dyn{i}"
        if not target.exists():
            shutil.copyfile(src, target)
        elif target.read_bytes() != src.read_bytes():
            raise ValueError("Refinement input changed")
    ph.run_tool(work, "q2r", (original / "q2r.in").read_text(), 600)
    result = pc.run(key, row, folder, src=work)
    pc.controls(key, row, folder, result, work)
    result.update(raw_min_cm_inverse=minima, mesh=[2, 2, 4], shared_with_coarse=shared)
    with ZipFile(folder / (key + "-matrices.zip"), "w", compression=ZIP_DEFLATED) as z:
        paths = [
            *work.glob("element.dyn*"),
            work / "q2r.in",
            work / "q2r.out",
            *work.glob("q*/ph.in"),
            *work.glob("q*/ph.out"),
        ]
        for path in sorted(paths):
            raw = path.read_bytes().replace(str(st.home() / "archives").encode(), b"../../archives")
            if b"/Users/" in raw or b"/home/" in raw:
                raise ValueError("Local paths in archive")
            z.writestr(str(path.relative_to(work)), raw)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    root = st.home() / "axial-refinement"
    root.mkdir(exist_ok=True)
    with (root / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = study.report()["rows"]
        records = {}
        for key in ("aln", "alternate"):
            r = records[key] = refine(key, rows[key], args.out)
            pc.compare(records)
            study.write(args.out / "acoustic.json", records)
            print(key, r, flush=True)
