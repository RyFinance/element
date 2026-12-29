"""Isolated, local-only research follow-ups requested by result ID."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import storage as st


def directory(ticket):
    if not re.fullmatch("[0-9a-f]{16}", ticket):
        raise ValueError("Unknown follow-up")
    return st.home() / "followups" / ticket


def save(folder, data):
    tmp = folder / "status.tmp"
    tmp.write_text(st.dumps(data))
    tmp.replace(folder / "status.json")


def status(ticket):
    data = json.loads((directory(ticket) / "status.json").read_text())
    if data["status"] == "running" and data.get("pid"):
        import psutil

        try:
            proc = psutil.Process(data["pid"])
            alive = proc.status() != psutil.STATUS_ZOMBIE and ticket in proc.cmdline()
        except psutil.NoSuchProcess:
            alive = False
        except psutil.AccessDenied:
            return data
        if not alive:
            # The worker may have committed a terminal state between the two reads.
            data = json.loads((directory(ticket) / "status.json").read_text())
            if data["status"] == "running":
                data.update(status="failed", reason="Worker exited without recording completion")
    return data


def start(result_id, kind):
    if kind not in ("chgnet", "mace", "dft", "dft_optical"):
        raise ValueError("Unsupported check")
    r = st.result(result_id)
    if r["status"] != "converged" or not r.get("phase_method"):
        raise ValueError("Needs a relaxed, unconstrained variable-cell result")
    m = st.material(r["relaxed_id"])
    if m["n_atoms"] > 12:
        raise ValueError("Limited to 12-site cells")
    if kind.startswith("dft"):
        from .electronic import pseudo

        if max(m["lengths"]) > 16 or m["volume"] > 350:
            raise ValueError("Cell exceeds local plane-wave limit")
        tools = ["pw.x", "ph.x"] if kind == "dft_optical" else ["pw.x"]
        if not all((st.home() / "qe-env" / "bin" / name).is_file() for name in tools):
            raise ValueError("Missing local QE environment")
        for symbol in m["composition"]:
            spec = pseudo(symbol)
            if not Path(spec["path"]).is_file() or st.checksum(spec["path"]) != spec["sha256"]:
                raise ValueError("Install verified UPFs before launching")
    executable = Path(sys.executable)
    if kind == "mace":
        from .mace_check import weights

        weights()
        executable = st.ROOT / "verification/.venv/bin/python"
        if not executable.is_file():
            raise ValueError("Install the verification environment")
    ticket = st.uid()
    folder = directory(ticket)
    folder.mkdir(parents=True, exist_ok=False)
    data = {
        "ticket": ticket,
        "result_id": result_id,
        "kind": kind,
        "created": st.now(),
        "status": "queued",
    }
    save(folder, data)
    with (folder / "worker.log").open("w") as log:
        subprocess.Popen(
            [str(executable), "-m", "element.followup", ticket],
            cwd=st.ROOT,
            env={**os.environ, "ELEMENT_HOME": str(st.home())},
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            stdout=log,
            stderr=log,
        )
    return data


def work(ticket):
    folder = directory(ticket)
    data = status(ticket)
    data.update(status="running", started=st.now(), pid=os.getpid())
    save(folder, data)
    try:
        if data["kind"].startswith("dft"):
            from .electronic import run

            out = run(data["result_id"], folder / "electronic", data["kind"] == "dft_optical")
        else:
            from .dynamics import evaluate

            out = evaluate(data["result_id"], data["kind"])
        data.update(status="completed", summary=out["summary"], assessment=out["status"])
    except Exception as exc:
        data.update(status="failed", reason=str(exc))
        raise
    finally:
        data.update(finished=st.now())
        save(folder, data)


if __name__ == "__main__":
    work(sys.argv[1])
