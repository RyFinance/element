"""Long-wavelength acoustic cross-check from completed, archived DFPT force constants."""

import argparse
import hashlib
import io
import re
import tempfile
from itertools import product
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from scipy.constants import c

from . import abinitio as d
from . import dispersion
from . import quantum_study as study

# Cycles/angstrom (not radians/angstrom), matched across different c-axis repeats.
K = np.array([0.0005, 0.001, 0.0015, 0.002])
GRID = 12


def axial(text, natoms, alat):
    """Read each signed wavevector and check polarization of the acoustic triplet."""
    lines = iter(text.splitlines())
    points = []
    for k in np.concatenate([K, -K]):
        q = next((line for line in lines if line.strip().startswith("q =")), "")
        qvec = np.array(q.partition("=")[2].split(), dtype=float)
        if qvec.shape != (3,) or not np.allclose(qvec, [0, 0, k * alat], atol=1e-7, rtol=0):
            raise ValueError("Unexpected axial wavevector")
        modes = []
        for i in range(3):
            line = next((line for line in lines if "freq (" in line), "")
            m = re.search(r"freq\s*\(\s*(\d+)\)\s*=.*?=\s*([-+.0-9]+)\s*\[cm-1\]", line)
            if not m or int(m[1]) != i + 1 or not np.isfinite(float(m[2])):
                raise ValueError("Missing or nonfinite acoustic branch")
            v = np.array([next(lines, "").strip(" ()").split() for _ in range(natoms)], dtype=float)
            if v.shape != (natoms, 6) or not np.isfinite(v).all() or not np.any(v):
                raise ValueError("Incomplete mode displacement")
            weight = np.sum(v[:, 4:] ** 2) / np.sum(v**2)
            modes.append((float(m[2]), float(weight)))
        modes.sort(key=lambda pair: pair[1])
        if modes[2][1] < 0.99 or modes[1][1] > 0.01:
            raise ValueError("Ambiguous c-axis polarization")
        points.append(
            {
                "cycles_per_angstrom": float(k),
                "la_cm_inverse": modes[2][0],
                "ta_mean_cm_inverse": (modes[0][0] + modes[1][0]) / 2,
                "ta_min_cm_inverse": min(modes[0][0], modes[1][0]),
                "la_z_fraction": modes[2][1],
            }
        )
    result = {"points": points}
    for branch in ("la", "ta_mean"):
        # Convert spectroscopic wavenumber to Hz and divide by cycles per metre.
        f = np.array([p[branch + "_cm_inverse"] for p in points]).reshape(2, -1)
        if not np.allclose(f[0], f[1], atol=1e-4, rtol=0):
            raise ValueError("Opposite directions disagree")
        if np.any(f <= 0) or (branch == "ta_mean" and any(p["ta_min_cm_inverse"] <= 0 for p in points)):
            result[branch + "_km_s"] = None
            result[branch + "_withheld"] = "Nonpositive mode in long-wave fit"
            continue
        v = f.mean(axis=0) * c * 1e-11 / K
        result[branch + "_km_s"] = float(np.dot(v, K**2) / np.dot(K, K))
        result[branch + "_range_km_s"] = [float(min(v)), float(max(v))]
    return result


def analyze(archive, row):
    geometry = row["checks"]["cutoff"]["geometry"]
    cell = np.array(geometry["cell"])
    if not np.allclose(cell[:2, 2], 0) or not np.allclose(cell[2, :2], 0):
        raise ValueError("Expected basal plane normal to z")
    n = len(geometry["symbols"])
    with ZipFile(archive) as z:
        result = axial(z.read("axial.modes").decode(), n, np.linalg.norm(cell[0]))
        grid = np.array(list(product(range(GRID), repeat=3))) / GRID
        freq = dispersion.frequencies(z.read("grid.freq").decode(), n, grid)
    j = int(freq[1:].min(axis=1).argmin()) + 1
    result.update(
        grid_shape=[GRID] * 3,
        minimum_cm_inverse=float(freq.min()),
        negative_count=int(np.sum(freq < 0)),
        minimum_away_from_gamma_cm_inverse=float(freq[j].min()),
        minimum_away_from_gamma_q=grid[j].tolist(),
        elastic_la_km_s=row["axial_km_s"],
        elastic_ta_km_s=float(np.sqrt(row["tensor"]["stiffness"][3][3] / row["density"])),
    )
    return result


def interpolate(z, name, fc, points, rule="crystal"):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "element.fc").write_bytes(fc)
        source = (
            "&input\n flfrc='element.fc', flfrq='modes.freq', asr='crystal',\n"
            " q_in_cryst_coord=.true., q_in_band_form=.false.,\n/\n"
        )
        if rule not in ("simple", "crystal", "all"):
            raise ValueError("Unexpected acoustic sum rule")
        source = source.replace("asr='crystal'", f"asr='{rule}'")
        if rule == "all":
            source = source.replace("&input", "&input\n read_lr=.true., huang=.true.,")
        source += str(len(points)) + "\n" + "".join(" ".join(map(str, q)) + "\n" for q in points)
        dispersion.run_tool(work, "matdyn", source, 600)
        for suffix in ("in", "out"):
            z.writestr(name + "." + suffix, (work / ("matdyn." + suffix)).read_bytes())
        z.writestr(name + ".freq", (work / "modes.freq").read_bytes())
        if name == "axial":
            z.writestr("axial.modes", (work / "matdyn.modes").read_bytes())


def directions():
    """Sample a hemisphere, using time reversal to omit opposite directions."""
    vectors = [[0.0, 0.0, 1.0]]
    for tilt in range(10, 91, 10):
        for az in range(0, 180 if tilt == 90 else 360, 15):
            t, phi = np.deg2rad([tilt, az])
            vectors.append([np.sin(t) * np.cos(phi), np.sin(t) * np.sin(phi), np.cos(t)])
    return np.array(vectors)


RADII = [0.001, 0.003, 0.01, 0.02]


def near_gamma(archive, row, output, rule="crystal"):
    """Probe long-wave instabilities that can hide between path samples."""
    geometry = row["checks"]["cutoff"]["geometry"]
    cell = np.array(geometry["cell"])
    points = np.vstack([r * directions() @ cell.T for r in RADII])
    with ZipFile(archive) as z:
        fc = z.read("element.fc")
    if not output.exists():
        buf = io.BytesIO()
        with ZipFile(buf, "w", compression=ZIP_DEFLATED) as z:
            interpolate(z, "angular", fc, points, rule)
            z.writestr("fc.sha256", hashlib.sha256(fc).hexdigest())
        output.write_bytes(buf.getvalue())
    with ZipFile(output) as z:
        if z.read("fc.sha256").decode() != hashlib.sha256(fc).hexdigest():
            raise ValueError("Force constants changed")
        if f"asr='{rule}'" not in z.read("angular.in").decode():
            raise ValueError("Sum rule mismatch")
        count, coords = z.read("angular.in").split(b"\n/\n", 1)[1].split(b"\n", 1)
        if int(count) != len(points):
            raise ValueError("Angular sample count changed")
        saved = np.loadtxt(io.BytesIO(coords))
        if not np.allclose(saved, points, rtol=0, atol=1e-10):
            raise ValueError("Angular probe locations changed")
        f = dispersion.frequencies(z.read("angular.freq").decode(), len(geometry["symbols"]), points)
    i = int(np.argmin(f.min(axis=1)))
    return {
        "directions": len(directions()),
        "radii_cycles_per_angstrom": RADII,
        "minimum_cm_inverse": float(f.min()),
        "worst_q_crystal": points[i].tolist(),
        "negative_modes": int(np.sum(f < 0)),
        "negative_points_by_radius": [
            int(np.sum(block.min(axis=1) < 0)) for block in np.split(f, len(RADII))
        ],
    }


def sensitivity(src, key, row, folder):
    """Retain all sum rules, including any unstable predictions."""
    coarse = folder / (key + ".zip")
    expanded = folder / (key + "-lr.zip")
    if not expanded.exists():
        buf = io.BytesIO()
        with tempfile.TemporaryDirectory() as tmp, ZipFile(buf, "w", compression=ZIP_DEFLATED) as z:
            work = Path(tmp)
            for path in sorted(src.glob("element.dyn[0-9]*")):
                raw = path.read_bytes()
                (work / path.name).write_bytes(raw)
                z.writestr(path.name, raw)
            source = "&input\n fildyn='element.dyn', flfrc='element.fc', zasr='crystal', write_lr=.true.,\n/\n"
            dispersion.run_tool(work, "q2r", source, 600)
            for name in ("element.fc", "q2r.in", "q2r.out"):
                z.writestr(name, (work / name).read_bytes())
        expanded.write_bytes(buf.getvalue())
    with ZipFile(expanded) as z:
        for path in sorted(src.glob("element.dyn[0-9]*")):
            if z.read(path.name) != path.read_bytes():
                raise ValueError("Dynamical matrix changed")
    return {
        rule: near_gamma(archive, row, folder / (key + "-" + rule + ".zip"), rule)
        for rule, archive in [("simple", coarse), ("all", expanded)]
    }


def run(key, row, folder, *, src=None, rule="crystal"):
    """Run only inexpensive Fourier interpolation. Keep original QE workspaces untouched."""
    if "phonons" not in row["checks"] or row.get("tensor", {}).get("status") != "ok":
        raise ValueError("Requires completed phonons and an accepted stiffness tensor")
    src = src or d.root(key) / "cutoff"
    if rule == "all":
        with ZipFile(folder / (key + "-lr.zip")) as z:
            fc = z.read("element.fc")
    else:
        fc = (src / "element.fc").read_bytes()
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / (key + ("-constrained" if rule == "all" else "") + ".zip")
    if archive.exists():
        with ZipFile(archive) as z:
            if z.read("element.fc") != fc:
                raise ValueError("Archived force constants differ")
        return analyze(archive, row)
    c_len = row["checks"]["cutoff"]["geometry"]["cell"][2][2]
    samples = {
        "axial": [[0, 0, k * c_len] for k in np.concatenate([K, -K])],
        "grid": np.array(list(product(range(GRID), repeat=3))) / GRID,
    }
    buf = io.BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("element.fc", fc)
        for name, points in samples.items():
            interpolate(z, name, fc, points, rule)
    archive.write_bytes(buf.getvalue())
    return analyze(buf, row)


def controls(key, row, folder, result, src):
    result["near_gamma"] = near_gamma(folder / (key + ".zip"), row, folder / (key + "-angular.zip"))
    result["sensitivity"] = sensitivity(src, key, row, folder)
    result["constrained_sum_rules"] = run(key, row, folder, src=src, rule="all")


def compare(results):
    for item in results.values():
        for method in (None, "constrained_sum_rules"):
            ref = results["aln"] if not method else results["aln"][method]
            rec = item if not method else item[method]
            if rec.get("la_km_s") and ref.get("la_km_s"):
                rec["la_gain_pct"] = 100 * (rec["la_km_s"] / ref["la_km_s"] - 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = study.report()["rows"]
    results = {k: run(k, rows[k], args.out) for k in d.TARGETS if "phonons" in rows[k]["checks"]}
    for k, rec in results.items():
        controls(k, rows[k], args.out, rec, d.root(k) / "cutoff")
    if "aln" in results:
        compare(results)
    study.write(args.out / "acoustic.json", results)
    for key, record in results.items():
        print(key, {k: v for k, v in record.items() if k != "points"})
