"""Bounded local DFT campaign. Keep raw jobs under ELEMENT_HOME, separate from ML evidence."""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import psutil

from . import abinitio as d
from . import abresponse, dispersion
from . import crystals as xt
from . import storage as st

PRIMARY = ("lead", "alternate", "peer")
CONTROL = ("aln", "sic")


def jobs():
    for key in (*CONTROL, *PRIMARY):
        yield key, "relax"
    for stage in d.STRAINS[:2]:
        for key in (*PRIMARY, *CONTROL):
            yield key, stage
    for key in d.PHASES:
        yield key, "relax"
    for stage in ("dense", "cutoff"):
        for key in (*PRIMARY, *CONTROL):
            yield key, stage
    yield "sic", "extra"
    for key in ("aln", "alternate"):
        for label in ("fine_plus", "fine_minus", "fine_cell"):
            yield key, label
    yield "aln", "phonons"
    for key in d.PHASES:
        for stage in ("cutoff", "dense"):
            yield key, stage
    yield "cubic", "extra"
    for key in ("alternate", "lead", "peer"):
        for stage in ("coherent", "film_plus", "film_minus"):
            yield key, stage
    yield "alternate", "phonons"
    for key in d.MIXED:
        yield key, "relax"
    for stage in d.STRAINS[2:]:
        for key in ("alternate", "aln", "sic", "lead", "peer"):
            yield key, stage

    for key in ("lead", "peer", "sic"):
        yield key, "phonons"


def directory():
    return st.home() / "abinitio"


def write(path, data):
    tmp = path.with_name(path.name + "." + st.uid() + ".tmp")
    tmp.write_text(st.dumps(data))
    tmp.replace(path)


@lru_cache(maxsize=256)
def _parse(folder, source_hash, output_hash):
    return d.result(folder)


def check(key, label):
    folder = d.root(key) / label
    if label == "phonons":
        path = d.root(key) / "cutoff/phonons.json"
        return json.loads(path.read_text()) if path.is_file() else None
    output = folder / "pw.out"
    if not output.is_file() or "JOB DONE." not in output.read_text(errors="replace"):
        return None
    return _parse(folder, st.checksum(folder / "pw.in"), st.checksum(output))


def report():
    rows = {key: {"checks": {}} for key in d.ALL_KEYS}
    failures = {}
    for key, label in jobs():
        try:
            data = check(key, label)
            if data:
                rows[key]["checks"][label] = data
        except (ValueError, KeyError, OSError) as e:
            failures[key + "/" + label] = str(e)
    abresponse.assess(rows)
    for key in ("aln", "alternate"):
        r = rows[key]
        data = r["checks"]
        if all(x in data for x in ("fine_plus", "fine_minus", "dense", "relax")):
            a = xt.atoms_from(data["relax"]["geometry"])
            paired = {"zz_" + sign: data["fine_" + sign] for sign in ("plus", "minus")}
            try:
                r["fine"] = abresponse.response(
                    a, paired | {"relax": data["dense"]}, step=0.005, cutoff=57.5, n=8
                )
                if (
                    key == "alternate"
                    and rows["aln"].get("fine", {}).get("axial_km_s")
                    and r["fine"].get("axial_km_s")
                ):
                    r["fine"]["gain_pct"] = 100 * (
                        r["fine"]["axial_km_s"] / rows["aln"]["fine"]["axial_km_s"] - 1
                    )
            except ValueError as e:
                failures[key + "/fine"] = str(e)
    if all("fine_cell" in rows[k]["checks"] for k in ("aln", "alternate")):
        ref, sample = [rows[k]["checks"]["fine_cell"] for k in ("aln", "alternate")]
        if all(r["fmax"] <= 0.02 and r["max_stress_gpa"] <= 0.2 for r in (ref, sample)):
            metric = abresponse.acoustic.metric(
                sample["geometry"]["cell"], None, None, ref["geometry"]["cell"]
            )
            rows["alternate"]["fine_mismatch_pct"] = metric["max_mismatch_pct"]
    for key in PRIMARY:
        r = rows[key]
        data = r["checks"]
        if "coherent" in data:
            film = data["coherent"]
            a = xt.atoms_from(film["geometry"])
            if film["fmax"] <= 0.02 and abs(film["stress_gpa"][2]) <= 0.2:
                paired = {
                    "zz_" + sign: data["film_" + sign]
                    for sign in ("plus", "minus")
                    if "film_" + sign in data
                }
                try:
                    r["film"] = abresponse.response(a, paired)
                    if rows["aln"].get("axial_km_s") and r["film"].get("axial_km_s"):
                        r["film"]["gain_pct"] = 100 * (
                            r["film"]["axial_km_s"] / rows["aln"]["axial_km_s"] - 1
                        )
                except ValueError as e:
                    failures[key + "/film"] = str(e)
    from . import spacer_review

    for key in PRIMARY:
        rows[key]["application"] = spacer_review.assess(rows[key], rows["aln"])
    return {
        "method": "Quantum ESPRESSO, PBE scalar-relativistic PAW, spin-paired. Screening only.",
        "pseudopotentials": {el: d.electronic.PINS[el] for el in ("Al", "Si", "C", "N")},
        "planned": len(list(jobs())),
        "parsed": sum(len(r["checks"]) for r in rows.values()),
        "rows": rows,
        "errors": failures,
        "limits": "Residuals, energy deltas, solver flags and model completeness require review. No novelty, stability, growth or device conclusion.",
    }


def summary(data):
    return {
        **data,
        "rows": {key: {**r, "checks": list(r["checks"])} for key, r in data["rows"].items()},
    }


def ready(key, label, done):
    if label == "relax":
        return True
    if (key, "relax") not in done:
        return False
    if label == "phonons":
        return (key, "cutoff") in done
    if label in ("extra", "fine_plus", "fine_minus", "fine_cell"):
        return (key, "dense") in done
    if label == "coherent":
        return ("aln", "relax") in done
    if label.startswith("film_"):
        return (key, "coherent") in done
    return True


def checkpoint(folder, original):
    """Use the last complete proposed vc-relax cell, never its previous energy."""
    import numpy as np
    from ase import Atoms

    text = (folder / "pw.out").read_text(errors="replace")
    if "CELL_PARAMETERS (angstrom)" not in text:
        return original
    for block in reversed(text.split("CELL_PARAMETERS (angstrom)")[1:]):
        if "ATOMIC_POSITIONS (crystal)" not in block:
            continue
        lines = block.split("ATOMIC_POSITIONS (crystal)")[1].strip().splitlines()[: len(original)]
        if len(lines) != len(original) or any(len(line.split()) < 4 for line in lines):
            continue
        cell = np.array([line.split() for line in block.strip().splitlines()[:3]], float)
        a = Atoms(
            [v.split()[0] for v in lines],
            scaled_positions=[[float(n) for n in v.split()[1:4]] for v in lines],
            cell=cell,
            pbc=True,
        )
        if not xt.matches(a, original):
            raise ValueError("Checkpoint topology changed")
        return a
    return original


def worker(key, label):
    if shutil.disk_usage(directory()).free < 5_000_000_000:
        raise OSError("Local storage reserve reached")
    if label == "phonons":
        return dispersion.calculate(key)
    folder = d.root(key) / label
    if folder.exists():
        if not (folder / "pw.in").exists() or not (folder / "pw.out").exists():
            raise ValueError("Missing local inputs or output")
        if "Error in routine" in (folder / "pw.out").read_text(errors="replace"):
            raise ValueError("Inspect QE error before retrying")
        archive = folder.with_name("interrupted-" + label + "-" + st.uid())
        folder.rename(archive)
        if label == "relax":
            a = checkpoint(archive, d.start_atoms(key))
            d.run_pw(folder, a, "vc-relax", d.mesh(a))
            return d.result(folder)
    return d.task(key, label)


def running_jobs():
    """Map local QE children to their own study directory, even if a queue exited."""
    active = {}
    for proc in psutil.process_iter(["name"]):
        name = proc.info["name"]
        if name not in {"pw.x", "ph.x", "q2r.x", "matdyn.x"}:
            continue
        try:
            rel = Path(proc.cwd()).relative_to(directory())
        except (ValueError, psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if len(rel.parts) == 2:
            key, stage = rel.parts
            if key in d.ALL_KEYS:
                active[(key, stage if name == "pw.x" else "phonons")] = proc.pid
    return active


def status():
    # Use the same parsed outputs for both the counters and the diagnostics.
    # A queue worker may finish or restart a calculation during this request.
    snapshot = report()
    data = summary(snapshot)
    state = directory() / "queue.json"
    if state.is_file():
        record = json.loads(state.read_text())
        data["queue"] = {
            "updated": record["updated"],
            "worker_alive": psutil.pid_exists(record["pid"]),
            "errors": record["errors"],
        }
    processes = running_jobs()
    data["active"] = ["/".join(j) for j, pid in sorted(processes.items()) if is_active(pid)]
    data["paused"] = ["/".join(j) for j, pid in sorted(processes.items()) if not is_active(pid)]
    data["as_of"] = st.now()
    for key, r in data["rows"].items():
        if "relax" not in r["checks"]:
            continue
        checks = snapshot["rows"][key]["checks"]
        relaxed = checks["relax"]
        r["fmax_ev_angstrom"] = relaxed["fmax"]
        r["max_stress_gpa"] = relaxed["max_stress_gpa"]
        r["solver_flags"] = sorted(
            {
                v
                for stage in checks.values()
                for v in stage.get("diagnostics", [])
                if "IEEE_" in v
            }
        )
        if "phonons" in r["checks"]:
            ph = checks["phonons"]
            r["phonons"] = {k: ph[k] for k in ("minimum_cm_inverse", "status", "limits")}
    return data


def is_active(pid):
    try:
        return psutil.Process(pid).status() not in (psutil.STATUS_STOPPED, psutil.STATUS_ZOMBIE)
    except psutil.NoSuchProcess:
        return False


def run(workers):
    """External jobs may already be processing. Their outputs are read only after normal exit."""

    directory().mkdir(exist_ok=True, parents=True)
    with (
        (directory() / "queue.lock").open("a") as lock,
        ThreadPoolExecutor(max_workers=workers) as pool,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        external = running_jobs()
        # Resume only explicitly parked child processes from this study.
        parked_file = directory() / "parked.json"
        parked = json.loads(parked_file.read_text()) if parked_file.is_file() else []
        active = {}
        errors = {}
        done = set()
        planned = list(jobs())
        last_export = -1
        while True:
            for job, f in list(active.items()):
                if not f.done():
                    continue
                del active[job]
                if f.exception():
                    errors[job] = str(f.exception())
                else:
                    done.add(job)
            for job in planned:
                if job in done or job in errors or job in active:
                    continue
                key, label = job
                try:
                    if check(key, label):
                        done.add(job)
                        continue
                except (ValueError, OSError, KeyError, IndexError) as e:
                    errors[job] = str(e)
                    continue
                live = sum(
                    is_active(pid)
                    for (k, stage), pid in external.items()
                    if (k, stage) not in done and (k, stage) not in errors
                )
                if job in external and psutil.pid_exists(external[job]):
                    pid = external[job]
                    if (
                        pid in parked
                        and not is_active(pid)
                        and len(active) + live < workers
                        and ready(key, label, done)
                    ):
                        proc = psutil.Process(pid)
                        if proc.status() == psutil.STATUS_STOPPED and running_jobs().get(job) == pid:
                            proc.resume()
                    continue
                if len(active) + live >= workers or not ready(key, label, done):
                    continue
                if label == "phonons" and sum(n == "phonons" for _, n in active) >= 2:
                    continue
                active[job] = pool.submit(worker, key, label)
            watching = (
                {k for k, pid in external.items() if psutil.pid_exists(pid)} - done - errors.keys()
            )
            state = {
                "updated": st.now(),
                "pid": os.getpid(),
                "active": list(active),
                "watching": sorted(watching),
                "completed": len(done),
                "planned": len(planned),
                "errors": {"/".join(k): v for k, v in errors.items()},
            }
            if len(done) != last_export:
                export(directory() / "results")
                last_export = len(done)
            write(directory() / "queue.json", state)
            if not active and not watching:
                if any(j not in done and j not in errors and ready(*j, done) for j in planned):
                    continue
                break
            time.sleep(15)
        write(directory() / "report.json", report())
        return len(done) == len(planned)


def findings(data):
    """Keep the acoustic, elastic, dynamic and energetic tests separate."""
    lines = [
        "# Ordered spacer evidence",
        "",
        f"Element parsed {data['parsed']} of {data['planned']} planned calculations.",
        (
            "The screening targets apply to the axial response and basal match only. "
            "None of these calculations establishes experimental existence or novelty."
        ),
        "",
    ]
    for key in ("alternate", "lead", "peer", *CONTROL):
        row = data["rows"][key]
        checks = row["checks"]
        lines += [f"## {key}", ""]
        if "axial_km_s" in row:
            lines.append(f"- Axial estimate {row['axial_km_s']:.4f} km/s.")
        if gate := row.get("application"):
            lines.append(f"- Application assessment {gate['status']}.")
            lines.extend(f"  - {reason}" for reason in gate["reasons"])
        if "within_acoustic_targets" in row:
            outcome = "Meets" if row["within_acoustic_targets"] else "Misses"
            lines.append(
                f"- {outcome} the original screen with {row['gain_pct']:+.2f}% speed "
                f"and {row['max_mismatch_pct']:.4f}% basal mismatch."
            )
        if "fine_mismatch_pct" in row:
            lines.append(f"- Dense cell mismatch {row['fine_mismatch_pct']:.4f}%.")
        for stage, name in [("fine", "Tighter axial check"), ("film", "In-plane constraint")]:
            if "gain_pct" in row.get(stage, {}):
                lines.append(f"- {name} gives {row[stage]['gain_pct']:+.2f}% versus AlN.")
        if "dense_competition" in row:
            comp = row["dense_competition"]
            delta = comp["excess_mev_atom"]
            result = "A mixture is favored" if delta > 0 else "No lower mixture found"
            lines.append(f"- {result} in the restricted set. Excess energy {delta:+.2f} meV/atom.")
            if comp["resolution_unverified"]:
                lines.append(
                    "- Energy resolution needs review for "
                    + ", ".join(comp["resolution_unverified"])
                    + "."
                )
        if "tensor" in row:
            t = row["tensor"]
            lines.append(
                f"- Tensor status {t['status']}. Minimum stiffness eigenvalue "
                f"{t['min_eigenvalue_gpa']:.2f} GPa, relative fit residual {t['fit_residual']:.4f}."
            )
        else:
            lines.append("- Full elastic response unavailable.")
        if "phonons" in checks:
            ph = checks["phonons"]
            i = min(range(len(ph["q_crystal"])), key=lambda j: min(ph["frequency_cm_inverse"][j]))
            low = ph["minimum_cm_inverse"]
            note = (
                "Investigate possible instability"
                if low < -10
                else "No mode below the screening threshold"
            )
            lines.append(
                f"- {note}. Minimum interpolated frequency {low:.2f} cm⁻¹ at "
                f"fractional q = {ph['q_crystal'][i]}. Check a denser grid."
            )
        else:
            lines.append("- Phonon result unavailable.")
        if row.get("solver_review"):
            lines.append("- QE reported floating-point flags. Review the raw logs.")
        lines.append("")
    for key in d.MIXED:
        row = data["rows"][key]
        delta = row.get("relative_to_lead_mev_atom", {}).get("relax")
        if delta is not None:
            lines.append(f"- {key} versus ordered lead at fixed composition {delta:+.2f} meV/atom.")
    missing = [f"{k}/{stage}" for k, stage in jobs() if stage not in data["rows"][k]["checks"]]
    if missing:
        lines += ["", "## Unavailable checks", "", ", ".join(missing)]
    if data["errors"]:
        lines += ["", "## Analysis errors", "", *data["errors"].keys()]
    return "\n".join(lines).rstrip() + "\n"


def archive_logs(folder, data):
    """Bundle only completed solver records, with portable pseudopotential paths."""
    path = folder / "solver-logs.zip"
    tmp = path.with_suffix("." + st.uid() + ".tmp")
    originals = {}
    pseudo = str(st.home() / "archives").encode()
    try:
        with ZipFile(tmp, "w") as archive:

            def add(name, raw):
                archive.writestr(ZipInfo(name), raw, compress_type=ZIP_DEFLATED)

            for key, stage in jobs():
                rec = data["rows"][key]["checks"].get(stage)
                if not rec:
                    continue
                if stage == "phonons":
                    stage = "cutoff"
                    files = {s + ".out": h for s, h in rec["output_sha256"].items()}
                    files.update({s + ".in": None for s in ("ph", "q2r", "matdyn")})
                    files["modes.freq"] = None
                else:
                    files = {"pw.in": rec["input_sha256"], "pw.out": rec["output_sha256"]}
                for name, expected in files.items():
                    relative = f"{key}/{stage}/{name}"
                    raw = (directory() / relative).read_bytes()
                    digest = hashlib.sha256(raw).hexdigest()
                    if expected and expected != digest:
                        raise ValueError(f"Changed since parsing {relative}")
                    portable = raw.replace(pseudo, b"../../archives")
                    if any(marker in portable for marker in (b"/Users/", b"/home/", b"/private/")):
                        raise ValueError(f"Local path in {relative}")
                    originals[relative] = {
                        "original": digest,
                        "portable": hashlib.sha256(portable).hexdigest(),
                    }
                    add(relative, portable)
            add("sha256.json", json.dumps(originals, indent=2).encode())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def export(folder, *, logs=False):
    data = report()
    folder.mkdir(exist_ok=True, parents=True)
    for key, r in data["rows"].items():
        if key not in d.TARGETS or not r.get("residuals_ok"):
            continue
        for stage, suffix in (("relax", ""), ("fine_cell", "-fine")):
            if stage not in r["checks"]:
                continue
            a = xt.atoms_from(r["checks"][stage]["geometry"])
            path = folder / (key + suffix + ".cif")
            xt.write_structure(a, path)
            if not xt.matches(a, next(xt.read_structures(path))):
                raise ValueError("Failed structure round trip")
    if logs:
        archive_logs(folder, data)
    write(folder / "report.json", data)
    (folder / "findings.md").write_text(findings(data))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "report", "export", "status"))
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--after-run", action="store_true", help="Export after the active coordinator releases its lock"
    )
    args = parser.parse_args()
    if args.after_run:
        if args.action != "export" or not args.out:
            parser.error("--after-run needs export --out PATH")
        with (directory() / "queue.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            print(json.dumps(summary(export(args.out, logs=True)), indent=2))
        raise SystemExit(0)
    if args.action == "status":
        print(json.dumps(status(), indent=2))
        raise SystemExit(0)
    if args.action == "run":
        raise SystemExit(not run(args.workers))
    if args.action == "export" and not args.out:
        parser.error("export needs --out")
    print(
        json.dumps(
            summary(export(args.out, logs=True) if args.action == "export" else report()), indent=2
        )
    )
