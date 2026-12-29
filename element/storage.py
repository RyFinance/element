"""Local registry. Geometry, experiment data and evidence remain separate."""

import hashlib
import importlib.metadata as md
import json
import os
import platform
import sqlite3
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def home():
    return Path(os.environ.get("ELEMENT_HOME", ROOT / ".element")).expanduser().resolve()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def uid():
    return uuid.uuid4().hex[:16]


def dumps(v):
    return json.dumps(v, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(v):
    return hashlib.sha256(dumps(v).encode()).hexdigest()


def checksum(file):
    with Path(file).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@lru_cache
def environment():
    import psutil

    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "cpu_count": os.cpu_count(),
        "ram_bytes": psutil.virtual_memory().total,
        "packages": {
            k: md.version(k)
            for k in [
                "ase",
                "torch",
                "chgnet",
                "numpy",
                "scipy",
                "pymatgen",
                "spglib",
                "scikit-learn",
                "pyarrow",
            ]
        },
        "source": {f.name: checksum(f) for f in sorted((ROOT / "element").glob("*.py"))},
        "lock": checksum(ROOT / "uv.lock") if (ROOT / "uv.lock").exists() else None,
    }


@contextmanager
def db(write=False):
    con = sqlite3.connect(home() / "lab.sqlite", timeout=45, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        if write:
            con.execute("BEGIN IMMEDIATE")
        yield con
        if write:
            con.commit()
    finally:
        con.close()


def init(seed=True):
    home().mkdir(parents=True, exist_ok=True, mode=0o700)
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS materials(id TEXT PRIMARY KEY, key TEXT UNIQUE, formula TEXT, kind TEXT, body TEXT);
        CREATE INDEX IF NOT EXISTS material_formula ON materials(formula,kind);
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,status TEXT,priority INTEGER,created TEXT,updated TEXT,owner INTEGER,body TEXT);
        CREATE TABLE IF NOT EXISTS results(id TEXT PRIMARY KEY,run TEXT,seq INTEGER,body TEXT,payload TEXT, UNIQUE(run,seq));
        CREATE TABLE IF NOT EXISTS cache(id TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS policies(id TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS workers(pid INTEGER PRIMARY KEY,heartbeat REAL,run TEXT);
        CREATE TABLE IF NOT EXISTS checks(id TEXT PRIMARY KEY, result_id TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS events(run TEXT,time TEXT,message TEXT);
        CREATE INDEX IF NOT EXISTS event_run ON events(run);
        """)
    if seed:
        from .crystals import references

        from .series import controls

        for name, a in (references() | controls()).items():
            save(a, name, "reference", a.info)


def geometry(a):
    return {
        "symbols": a.get_chemical_symbols(),
        "positions": a.positions.tolist(),
        "cell": a.cell.array.tolist(),
        "pbc": a.pbc.tolist(),
    }


def save(a, name, kind, meta=None, parent_id=None):
    from .crystals import describe, validate

    validate(a)
    meta = meta or {}
    record = {
        k: meta.get(k, default)
        for k, default in {
            "source": "Element",
            "source_id": name,
            "version": "1",
            "reference": {},
            "checksum": digest(geometry(a)),
            "method": kind,
        }.items()
    }
    key = digest([geometry(a), record, kind, parent_id])
    with db() as c:
        row = c.execute("SELECT body FROM materials WHERE key=?", (key,)).fetchone()
        if row:
            return json.loads(row[0])
    body = {
        **describe(a),
        **record,
        "id": key[:20],
        "name": name,
        "parent_id": parent_id,
        "kind": kind,
        "created": now(),
    }
    with db(True) as c:
        c.execute(
            "INSERT OR IGNORE INTO materials VALUES(?,?,?,?,?)",
            (body["id"], key, body["formula"], kind, dumps(body)),
        )
    return material(body["id"])


def material(mid):
    with db() as c:
        row = c.execute("SELECT body FROM materials WHERE id=?", (mid,)).fetchone()
        if not row:
            raise KeyError("Unknown material " + mid)
        return json.loads(row[0])


def materials(q="", kind=None):
    with db() as c:
        rows = c.execute(
            "SELECT body FROM materials WHERE (? IS NULL OR kind=?) ORDER BY rowid DESC", (kind, kind)
        )
        return [
            r
            for row in rows
            if (r := json.loads(row[0]))
            and all(
                term.lower()
                in " ".join(
                    str(r.get(k))
                    for k in (
                        "name",
                        "id",
                        "formula",
                        "symbols",
                        "source",
                        "source_id",
                        "crystal_system",
                        "space_group",
                        "space_group_number",
                    )
                ).lower()
                for term in q.split()
            )
        ]


def ingest(path, meta=None):
    from .crystals import read_structures

    path = Path(path)
    provenance = {"checksum": checksum(path), **(meta or {})}
    return [
        save(a, f"{path.name} #{i + 1}", "imported", {**a.info, **provenance})
        for i, a in enumerate(read_structures(path))
    ]


def event(c, rid, message):
    c.execute("INSERT INTO events VALUES(?,?,?)", (rid, now(), message))


def run(rid, compact=False):
    with db() as c:
        c.execute("BEGIN")
        row = c.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
        if not row:
            raise KeyError("Unknown experiment " + rid)
        r = dict(row)
        r.update(json.loads(r.pop("body")))
        if compact:
            r.pop("pool", None)
            r.pop("references", None)
        r["results"] = [
            json.loads(b[0])
            for b in c.execute("SELECT body FROM results WHERE run=? ORDER BY seq", (rid,))
        ]
        r["events"] = [
            dict(b)
            for b in c.execute("SELECT time,message FROM events WHERE run=? ORDER BY rowid", (rid,))
        ]
        return r


def runs(compact=False):
    with db() as c:
        ids = [x[0] for x in c.execute("SELECT id FROM runs ORDER BY rowid DESC")]
    return [run(i, compact=compact) for i in ids]


def result(cid):
    with db() as c:
        row = c.execute("SELECT body,payload FROM results WHERE id=?", (cid,)).fetchone()
        if not row:
            raise KeyError("Unknown result " + cid)
        checks = [
            json.loads(x[0])
            for x in c.execute("SELECT body FROM checks WHERE result_id=? ORDER BY rowid", (cid,))
        ]
        return {**json.loads(row[1]), **json.loads(row[0]), "followups": checks}


def policies():
    with db() as c:
        return [json.loads(x[0]) for x in c.execute("SELECT body FROM policies ORDER BY rowid DESC")]


def snapshot(pid):
    with db() as c:
        row = c.execute("SELECT body FROM policies WHERE id=?", (pid,)).fetchone()
        if not row:
            raise KeyError("Unknown policy snapshot")
        return json.loads(row[0])


def rollback(pid):
    old = snapshot(pid)
    if not old["previous_id"]:
        raise ValueError("No earlier version")
    prior = snapshot(old["previous_id"])
    new = {
        **prior,
        "id": uid(),
        "created": now(),
        "previous_id": pid,
        "decision": "rollback",
        "restored": prior["id"],
    }
    with db(True) as c:
        c.execute("INSERT INTO policies VALUES(?,?)", (new["id"], dumps(new)))
    return new


def register_check(mid, data):
    m = material(mid)
    if m["kind"] != "relaxed":
        raise ValueError("Follow-up requires an existing relaxed result")
    cid = m["source_id"]
    original = result(cid)
    if original["relaxed_id"] != mid:
        raise ValueError("Result and material disagree")
    key = digest([cid, data])
    with db(True) as c:
        cur = c.execute("INSERT OR IGNORE INTO checks VALUES(?,?,?)", (key, cid, dumps(data)))
        if cur.rowcount:
            event(c, original["run"], "Follow-up · " + data["method"] + " · " + original["name"])
    return key
