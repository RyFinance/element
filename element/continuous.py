"""One resumable low-priority batch of exploratory acoustic screens per timer tick."""

import fcntl
import shutil
from itertools import combinations, islice, product

import psutil

from . import acoustic, lab
from . import storage as st

PREFIX = "Acoustic follow-up · "


def designs():
    # Fix the lateral origin and orientation with AB. For each cell translate
    # both sequences together and relabel the sites in order of appearance.
    for n in range(8, 17, 2):
        for tail in product("ABC", repeat=n - 2):
            stack = "AB" + "".join(tail)
            if any(a == b for a, b in zip(stack, stack[1:] + "A")):
                continue
            rotations = []
            for i in range(1, n):
                rot = stack[i:] + stack[:i]
                labels = dict(zip(dict.fromkeys(rot), "ABC"))
                normalized = "".join(labels[x] for x in rot)
                if normalized < stack:
                    break
                if normalized == stack:
                    rotations.append(i)
            else:
                for k in range(1, n // 3 + 1):
                    for sites in combinations(range(n), k):
                        code = "".join("S" if j in sites else "A" for j in range(n))
                        if all(code < code[i:] + code[:i] for i in rotations):
                            yield f"{stack}-{code}", code, stack


def prepare(seen):
    batch = list(islice((d for d in designs() if d[0] not in seen), 8))
    if not batch:
        return
    items = list(islice(acoustic.bank(), 3))
    items.extend((name, acoustic.layers(code, stack)) for name, code, stack in batch)
    ids = []
    for name, atoms in items:
        atoms.info["source_id"] = name
        ids.append(st.save(atoms, name, "generated", atoms.info)["id"])
    run = lab.create(
        {
            "name": PREFIX + batch[0][0],
            "question": acoustic.GOAL,
            "hypothesis": "AlN-rich longer-period stacking can raise sound speed while retaining basal match.",
            "material_ids": ids,
            "elements": ["Al", "Si", "B", "C", "N"],
            "max_atoms": 32,
            "budget": len(ids),
            "priority": -5,
            "policy": "enumerate",
            "verify": False,
            "settings": {
                "elastic": True,
                "eos": False,
                "fmax": 0.002,
                "stress_tol": 0.025,
                "steps": 140,
            },
        }
    )
    return run["id"]


def save_report(folder, rid):
    dest = folder / f"{rid}.json"
    if not dest.exists():
        data = acoustic.report(rid)
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(st.dumps(data))
        tmp.replace(dest)


def tick(folder):
    battery = psutil.sensors_battery()
    if (folder / "pause").exists() or (battery and not battery.power_plugged):
        return "paused"
    if (
        shutil.disk_usage(folder).free < 15.5 * 2**30
        or psutil.virtual_memory().available < 3e9
        or (st.home() / "lab.sqlite").stat().st_size >= 2**30
    ):
        return "resource hold"
    with st.db(True) as db:
        lab.recover(db)
        row = db.execute(
            """SELECT id,status FROM runs WHERE json_extract(body,'$.config.name')
            LIKE ? ORDER BY rowid DESC LIMIT 1""",
            (PREFIX + "%",),
        ).fetchone()
        seen = {x[0] for x in db.execute("SELECT json_extract(body,'$.name') FROM results")}
        if db.execute(
            "SELECT 1 FROM runs WHERE status IN ('queued','running') AND id!=?",
            (row[0] if row else "",),
        ).fetchone():
            return "yield to active work"
    if row and row[1] == "completed":
        save_report(folder, row[0])
    if not row or row[1] == "completed":
        rid = prepare(seen)
        if not rid:
            return "designs exhausted"
        lab.change(rid, "run")
    elif row[1] in ("draft", "queued"):
        rid = row[0]
        if row[1] == "draft":
            lab.change(rid, "run")
    else:
        return row[1]
    print(st.now(), rid, "starting", flush=True)
    lab.worker(only=rid)
    status = st.run(rid, compact=True)["status"]
    if status == "completed":
        save_report(folder, rid)
    return f"{rid} {status}"


def main():
    folder = st.home() / "continuous"
    folder.mkdir(exist_ok=True, mode=0o700)
    with (folder / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        result = tick(folder)
        print(st.now(), result, flush=True)


if __name__ == "__main__":
    main()
