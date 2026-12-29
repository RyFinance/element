"""Quantum ESPRESSO DFPT and Fourier interpolation for the relaxed hexagonal axes."""

import re
import subprocess
from itertools import pairwise, product

import numpy as np

from . import abinitio as d
from . import storage as st

VERTICES = {
    "G": (0, 0, 0),
    "M": (0.5, 0, 0),
    "K": (1 / 3, 1 / 3, 0),
    "A": (0, 0, 0.5),
    "L": (0.5, 0, 0.5),
    "H": (1 / 3, 1 / 3, 0.5),
}
SEGMENTS = ("GMKGALHA", "LM", "KH")


def path(samples=16):
    points = []
    ticks = {}
    for segment in SEGMENTS:
        for left, right in pairwise(segment):
            ticks[len(points)] = left
            points.extend(
                np.linspace(VERTICES[left], VERTICES[right], samples, endpoint=False).tolist()
            )
        ticks[len(points)] = segment[-1]
        points.append(list(VERTICES[segment[-1]]))
    return points, ticks


def frequencies(raw, natoms, requested):
    header, body = raw.split("/", 1)
    count = int(re.search(r"nks\s*=\s*(\d+)", header)[1])
    modes = int(re.search(r"nbnd\s*=\s*(\d+)", header)[1])
    # Coordinates in the output use 2pi/a even for crystal-coordinate input.
    if count != len(requested) or modes != 3 * natoms:
        raise ValueError("Incomplete matdyn frequencies")
    # QE 7.6 adds a fourth column on the q-point line. Frequency records
    # can wrap after six entries, and adjacent negative fields can touch.
    lines = iter(line for line in body.splitlines() if line.strip())
    rows = []

    def numbers(line):
        fields = re.findall(r"-?\d+\.\d+(?:[Ee][+-]?\d+)?", line)
        if not fields or "".join(line.split()) != "".join(fields):
            raise ValueError("Malformed matdyn output")
        return [float(x) for x in fields]

    for _ in range(count):
        if len(numbers(next(lines, ""))) not in (3, 4):
            raise ValueError("Missing wavevector")
        values = []
        while len(values) < modes:
            values.extend(numbers(next(lines, "")))
        if len(values) != modes:
            raise ValueError("Extra matdyn modes")
        rows.append(values)
    if next(lines, None) is not None or not np.isfinite(rows).all():
        raise ValueError("Malformed matdyn output")
    return np.array(rows)


def completed(folder, name):
    path = folder / (name + ".out")
    if not path.exists():
        return False
    data = path.read_text(errors="replace")
    return "JOB DONE." in data and not any(
        s in data for s in ("Error in routine", "convergence NOT achieved", "Maximum CPU time exceeded")
    )


def run_tool(folder, name, source, timeout):
    if completed(folder, name):
        return
    dest = folder / (name + ".out")
    if dest.exists():
        old = folder / (name + "-" + st.uid() + ".out")
        dest.rename(old)
        if name == "ph" and (folder / "scratch/_ph0/element.phsave/control_ph.xml").is_file():
            source = source.replace("&inputph", "&inputph\n recover=.true.,")
    inp = folder / (name + ".in")
    inp.write_text(source)
    with dest.open("wb") as stream:
        subprocess.run(
            [str(st.home() / "qe-env/bin" / (name + ".x")), "-in", inp.name],
            cwd=folder,
            env=d.ENV,
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=True,
        )
    if not completed(folder, name):
        raise ValueError(f"Inspect {name} diagnostics")


def calculate(key):
    if key not in d.TARGETS:
        raise ValueError("Expected a hexagonal acoustic specimen")
    folder = d.root(key) / "cutoff"
    data = d.result(folder)
    a = d.base(key)
    if data["kind"] != "scf" or data["fmax"] > 0.02 or data["grid"] != list(d.mesh(a)):
        raise ValueError("Missing or high-force phonon reference")
    if not (folder / "scratch/element.save/data-file-schema.xml").exists():
        raise ValueError("SCF restart files unavailable")
    run_tool(
        folder,
        "ph",
        """Element dielectric and lattice response
&inputph
 prefix='element', outdir='./scratch', fildyn='element.dyn',
 tr2_ph=1.0d-12, ldisp=.true., nq1=2, nq2=2, nq3=2,
/
""",
        172800,
    )
    run_tool(
        folder,
        "q2r",
        """&input
 fildyn='element.dyn', flfrc='element.fc', zasr='crystal',
/
""",
        600,
    )
    line, ticks = path()
    grid = (np.array(list(product(range(6), repeat=3))) / 6).tolist()
    points = line + grid
    source = """&input
 flfrc='element.fc', flfrq='modes.freq', asr='crystal',
 q_in_cryst_coord=.true., q_in_band_form=.false.,
/
"""
    source += str(len(points)) + "\n" + "".join(" ".join(map(str, q)) + "\n" for q in points)
    run_tool(folder, "matdyn", source, 600)
    modes = frequencies((folder / "modes.freq").read_text(), len(a), points)
    low = float(modes.min())
    evidence = {
        "method": "DFPT 2x2x2 q grid with Fourier interpolation and acoustic sum rule",
        "minimum_cm_inverse": low,
        "status": "imaginary mode" if low < -10 else "review",
        "path": SEGMENTS,
        "ticks": ticks,
        "q_crystal": points,
        "line_count": len(line),
        "frequency_cm_inverse": modes.tolist(),
        "output_sha256": {
            name: st.checksum(folder / (name + ".out")) for name in ("ph", "q2r", "matdyn")
        },
        "limits": "Interpolated 6x6x6 mesh and paths. Check polar splitting, small negative modes and denser grids independently.",
    }
    (folder / "phonons.json").write_text(st.dumps(evidence))
    return evidence
