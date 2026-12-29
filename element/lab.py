"""Research lifecycle. One process per worker, atomic reservations, checkpointed frames."""

import json
import os
import subprocess
import sys
import time
import traceback

import psutil

from . import crystals as xt
from . import phase, physics, search
from . import storage as st
from .schema import Campaign


def create(config, repeat=None):
    cfg = Campaign.model_validate(config)
    rid = st.uid()
    pool = repeat["pool"] if repeat else search.make_pool(cfg)
    if not pool:
        raise ValueError("No eligible structures for these constraints and calculator")
    previous = st.snapshot(cfg.learn_from) if cfg.learn_from else None
    if previous:
        original = st.run(previous["campaign_id"])["config"]
        for field in (
            "settings",
            "density_weight",
            "density_max",
            "bulk_min",
            "uncertainty_penalty",
            "elements",
        ):
            if cfg.model_dump()[field] != original[field]:
                raise ValueError("Incompatible policy field " + field)
        if original["stage"] != "exploratory":
            raise ValueError("Cannot train on a confirmatory benchmark")
    library = (
        repeat["library"]
        if repeat
        else [
            {k: m[k] for k in ("id", "version", "source_id", "source", "checksum")}
            for m in st.materials()
            if m["kind"] in ("reference", "imported")
        ]
    )
    refs = repeat["references"] if repeat else phase.entries()
    body = {
        "config": cfg.model_dump(),
        "pool": pool,
        "library": library,
        "references": refs,
        "summary": {},
        "policy_id": cfg.learn_from,
        "environment": st.environment(),
        "seconds": 0,
        "calculator": physics.identity(cfg.settings.model_dump()),
        "reproduction_of": repeat["id"] if repeat else None,
    }
    now = st.now()
    with st.db(True) as c:
        c.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
            (rid, "draft", cfg.priority, now, now, None, st.dumps(body)),
        )
        st.event(c, rid, f"Registered {len(pool)} eligible inputs and {len(library)} library entries")
    return st.run(rid)


def change(rid, action):
    if action == "reproduce":
        prev = st.run(rid)
        return create({**prev["config"], "reuse_cache": False}, repeat=prev)
    legal = {
        "run": ("queued", ["draft"]),
        "pause": ("paused", ["queued", "running"]),
        "resume": ("queued", ["paused"]),
        "cancel": ("cancelled", ["draft", "queued", "running", "paused"]),
    }
    if action not in legal:
        raise ValueError("Unknown campaign action")
    new, allowed = legal[action]
    with st.db(True) as c:
        recover(c)
        row = c.execute("SELECT status,owner FROM runs WHERE id=?", (rid,)).fetchone()
        if not row:
            raise KeyError("Unknown campaign")
        if row[0] not in allowed:
            raise ValueError(f"Cannot {action} a {row[0]} campaign")
        if action == "resume" and row[1]:
            new = "running"
        c.execute("UPDATE runs SET status=?,updated=? WHERE id=?", (new, st.now(), rid))
        st.event(c, rid, action.capitalize() + " requested")
        if action == "cancel":
            _body(c, rid, finished=st.now())
            c.execute(
                "UPDATE results SET body=json_set(body,'$.status','cancelled','$.reason','Cancelled by user') WHERE run=? AND json_extract(body,'$.status')='running'",
                (rid,),
            )
    return st.run(rid)


def cache_key(a, settings):
    return st.digest(
        {
            "structure": st.geometry(a),
            "settings": settings,
            "model": physics.identity(settings),
            "kernel": st.environment()["source"]["physics.py"],
            "schema": 2,
        }
    )


def cached(a, settings, callback=None, reuse=True):
    key = cache_key(a, settings)
    if reuse:
        with st.db() as c:
            row = c.execute("SELECT value FROM cache WHERE id=?", (key,)).fetchone()
        if row:
            return {**json.loads(row[0]), "cache_hit": True, "cache_key": key}
    data = physics.evaluate(a, settings, callback)
    if data["status"] == "converged":
        with st.db(True) as c:
            c.execute("INSERT OR IGNORE INTO cache VALUES(?,?)", (key, st.dumps(data)))
    return {**data, "cache_key": key, "cache_hit": False}


def alternative(a, cfg):
    kinds = {("Al",): "emt", ("Si",): "tersoff"}
    alt = kinds.get(tuple(sorted(set(a.get_chemical_symbols()))))
    if cfg.settings.calculator != "chgnet":
        alt = "chgnet"
    if not alt:
        return {
            "status": "unavailable",
            "reason": "No in-process alternative for this composition. MACE-MP is an optional separate workflow.",
        }
    settings = {**cfg.settings.model_dump(), "calculator": alt, "device": "cpu", "elastic": False}
    return cached(a, settings, reuse=cfg.reuse_cache)


class Stop(Exception):
    pass


class Limit(Exception):
    pass


def _persist(c, rid, seq, r, payload):
    c.execute(
        """INSERT INTO results VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE
        SET body=excluded.body,payload=excluded.payload""",
        (r["id"], rid, seq, st.dumps(r), st.dumps(payload)),
    )


def _body(c, rid, **fields):
    body = json.loads(c.execute("SELECT body FROM runs WHERE id=?", (rid,)).fetchone()[0])
    body.update(fields)
    c.execute("UPDATE runs SET body=?,updated=? WHERE id=?", (st.dumps(body), st.now(), rid))


def _check(c, rid):
    status, owner = c.execute("SELECT status,owner FROM runs WHERE id=?", (rid,)).fetchone()
    if owner != os.getpid() or status != "running":
        raise Stop(status)
    c.execute("UPDATE workers SET heartbeat=? WHERE pid=?", (time.time(), owner))


def _run(rid):
    record = st.run(rid)
    cfg = Campaign.model_validate(record["config"])
    start = time.monotonic()
    proc = psutil.Process()
    peak = proc.memory_info().rss

    def elapsed():
        return time.monotonic() - start + record["seconds"]

    def limits():
        nonlocal peak
        peak = max(peak, proc.memory_info().rss)
        if peak > cfg.memory_gb * 1e9:
            raise Limit("Worker RSS exceeded memory budget")
        if elapsed() > cfg.minutes * 60:
            raise Limit("Time budget reached")

    results = record["results"]
    memory = st.snapshot(cfg.learn_from)["training"] if cfg.learn_from else []
    library = [st.material(m["id"]) for m in record["library"]]
    previous = record["policy_id"]
    options = cfg.settings.model_dump()
    if record["calculator"] != physics.identity(options):
        raise ValueError("Calculator changed since registration")
    while True:
        with st.db(True) as c:
            _check(c, rid)
        limits()
        resume = results and results[-1]["status"] == "running"
        if not resume:
            summary = search.summary(results)
            if summary["attempted"] >= cfg.budget:
                break
            if cfg.stop_after_hits and summary["hits"] >= cfg.stop_after_hits:
                break
            pick = search.choose(record["pool"], cfg, results, memory)
            if pick is None:
                break
            p, a, decision = pick
            r = {
                "id": st.uid(),
                "run": rid,
                "pool_key": p["key"],
                "name": p["name"],
                "formula": p["formula"],
                "features": p["features"],
                "decision": decision,
                "status": "running",
                "started": st.now(),
                "material_id": p["material_id"],
                "relaxed_id": None,
                "pareto": False,
                "meets": False,
                "validation": "Geometry",
                "attempted": False,
            }
            payload = {"frames": [], "warnings": [], "calculator": record["calculator"], "eos": None}
            try:
                xt.validate(a, cfg.max_atoms)
                if not p["material_id"]:
                    base = xt.atoms_from({**p["base"], "info": p["origin"]})
                    ancestor = next(
                        (m for m in library if m["name"] == p["name"] and m["kind"] == "reference"),
                        None,
                    )
                    if not ancestor:
                        ancestor = st.save(base, p["name"], "generated", p["origin"])
                    r["material_id"] = st.save(
                        a,
                        p["name"] + " · seed " + str(decision["seed"]),
                        "generated",
                        a.info,
                        ancestor["id"],
                    )["id"]
                r["initial_density"] = xt.density(a)
                for old in results:
                    if (
                        old.get("material_id")
                        and old["formula"] == r["formula"]
                        and xt.matches(a, xt.atoms_from(st.material(old["material_id"])))
                    ):
                        r.update(status="duplicate", reason="Initial structure matches " + old["id"])
                        break
            except ValueError as exc:
                r.update(status="rejected", reason=str(exc))
                payload["invalid_geometry"] = st.geometry(a)
            results.append(r)
            with st.db(True) as c:
                _check(c, rid)
                _persist(c, rid, len(results), r, payload)
                st.event(c, rid, f"{len(results)} · {r['name']} · {r['status']}")
        else:
            r = results[-1]
            payload = {k: v for k, v in st.result(r["id"]).items() if k not in r}
            a = xt.atoms_from(st.material(r["material_id"]))
        if r["status"] == "running":
            r.update(attempted=True, validation="Single point")
            started = time.monotonic()
            prior = list(payload["frames"])

            def progress(frame):
                limits()
                local = {**frame, "step": frame["step"] + max(len(prior) - 1, 0)}
                if prior and frame["step"] == 0:
                    payload["frames"][-1] = local
                else:
                    payload["frames"].append(local)
                r.update(
                    step=local["step"],
                    fmax=frame["fmax"],
                    energy_per_atom=frame["energy_per_atom"],
                    validation="Relaxation",
                )
                with st.db(True) as c:
                    _check(c, rid)
                    _persist(c, rid, len(results), r, payload)
                    _body(c, rid, seconds=elapsed(), peak_rss=peak)

            try:
                if prior:
                    a.set_cell(prior[-1]["cell"])
                    a.positions = prior[-1]["positions"]
                    data = physics.evaluate(
                        a, {**options, "steps": max(0, options["steps"] - len(prior) + 1)}, progress
                    )
                    data["frames"] = payload["frames"]
                    data["iterations"] = len(payload["frames"]) - 1
                    data["warnings"].append("Resumed from saved geometry with fresh optimizer state")
                else:
                    data = cached(a, options, progress, cfg.reuse_cache)
                payload = data
                r.update(status=data["status"], cache_hit=data.get("cache_hit", False))
                if data["frames"]:
                    last = data["frames"][-1]
                    a.set_cell(last["cell"])
                    a.positions = last["positions"]
                    r.update(
                        fmax=last["fmax"], energy_per_atom=last["energy_per_atom"], step=last["step"]
                    )
                if r["status"] == "converged":
                    xt.validate(a, cfg.max_atoms)
                    a.info = {}
                    final = st.save(
                        a,
                        r["name"] + " · relaxed",
                        "relaxed",
                        {"method": data["calculator"], "source_id": r["id"]},
                        r["material_id"],
                    )
                    r.update(
                        relaxed_id=final["id"],
                        density=final["density"],
                        composition=final["composition"],
                        validation="Relaxed",
                        **search.novelty(a, library),
                    )
                    for other in results[:-1]:
                        if (
                            other["status"] == "converged"
                            and other["formula"] == r["formula"]
                            and xt.matches(a, xt.atoms_from(st.material(other["relaxed_id"])))
                        ):
                            r.update(
                                status="duplicate", reason="Relaxed structure matches " + other["id"]
                            )
                            break
                    if r["status"] == "converged":
                        if options["variable_cell"] and not options["fixed"]:
                            r["phase_method"] = phase.compatibility(data["calculator"], options)
                        r["phase"] = phase.assess(r, record["references"])
                        eos = data["eos"]
                        if eos and eos["status"] == "ok":
                            r.update(
                                bulk_modulus=eos["bulk_modulus"],
                                uncertainty=eos["sensitivity_gpa"],
                                validation="EOS",
                            )
                        elif eos:
                            r["reason"] = eos.get("reason", "EOS rejected")
                        search.rank(results, cfg)
                        if cfg.verify and r["pareto"] and (r["meets"] or r["matches"]):
                            limits()
                            check = alternative(a, cfg)
                            payload["verification"] = check
                            r["verification_status"] = check["status"]
                            if (
                                check["status"] == "converged"
                                and (check.get("eos") or {}).get("status") == "ok"
                            ):
                                other_b = check["eos"]["bulk_modulus"]
                                b = a.copy()
                                b.set_cell(check["frames"][-1]["cell"])
                                b.positions = check["frames"][-1]["positions"]
                                r.update(
                                    validation="Second model",
                                    independent_bulk=other_b,
                                    disagreement=abs(other_b - r["bulk_modulus"]),
                                    corroborated=bool(
                                        xt.matches(a, b)
                                        and abs(other_b / r["bulk_modulus"] - 1) <= 0.15
                                        and abs(xt.density(b) / r["density"] - 1) <= 0.05
                                    ),
                                )
                else:
                    r["reason"] = " | ".join(data["warnings"])[:600]
            except (Limit, Stop):
                raise
            except Exception as exc:
                payload["error"] = traceback.format_exc()
                r.update(status="failed", reason=f"{type(exc).__name__}: {exc}")
            r.update(elapsed=time.monotonic() - started)
            if r.get("relaxed_id"):
                ratio = a.get_volume() / st.material(r["material_id"])["volume"]
                r["domain_flags"] = []
                if ratio < 0.75 or ratio > 1.25:
                    r["domain_flags"].append(
                        "Cell volume shifted by more than 25%. Review topology and transferability."
                    )
                if not r.get("matches"):
                    r["domain_flags"].append(
                        "No library structure match. Model transfer has not been calibrated."
                    )
                if r["domain_flags"]:
                    payload["warnings"].extend(r["domain_flags"])
        r.update(finished=st.now(), campaign_seconds=elapsed())
        valid = search.rank(results, cfg)
        metrics = search.summary(results)
        version = {
            "id": st.uid(),
            "campaign_id": rid,
            "previous_id": previous,
            "created": st.now(),
            "policy": cfg.policy,
            "config": cfg.model_dump(),
            "decision": "recorded · no promotion",
            "metrics": metrics,
            "training": [
                {k: q[k] for k in ("id", "features", "score", "status", "meets", "pareto")}
                for q in memory + valid
            ],
        }
        previous = version["id"]
        with st.db(True) as c:
            _check(c, rid)
            _persist(c, rid, len(results), r, payload)
            for old in results[:-1]:
                c.execute("UPDATE results SET body=? WHERE id=?", (st.dumps(old), old["id"]))
            c.execute("INSERT INTO policies VALUES(?,?)", (previous, st.dumps(version)))
            _body(c, rid, summary=metrics, policy_id=previous, seconds=elapsed(), peak_rss=peak)
            st.event(c, rid, f"{r['name']} · {r['status']} · " + r.get("reason", r["validation"]))
    with st.db(True) as c:
        _check(c, rid)
        _body(c, rid, seconds=elapsed(), finished=st.now(), summary=summary, peak_rss=peak)
        c.execute("UPDATE runs SET status='completed',owner=NULL WHERE id=?", (rid,))
        st.event(
            c,
            rid,
            f"Finished · {summary['hits']} passing both bounds"
            if cfg.settings.eos
            else "Relaxation series finished without property screening",
        )


def recover(c):
    for row in c.execute("SELECT DISTINCT owner FROM runs WHERE owner IS NOT NULL").fetchall():
        pid = row[0]
        if not psutil.pid_exists(pid):
            for item in c.execute("SELECT id FROM runs WHERE owner=?", (pid,)).fetchall():
                st.event(c, item[0], "Worker exited. Preserved trajectory checkpoint for recovery.")
            c.execute(
                "UPDATE runs SET owner=NULL,status=CASE WHEN status='running' THEN 'queued' ELSE status END WHERE owner=?",
                (pid,),
            )
    for row in c.execute("SELECT pid FROM workers").fetchall():
        if not psutil.pid_exists(row[0]):
            c.execute("DELETE FROM workers WHERE pid=?", (row[0],))


def worker(once=False, only=None, watch=False):
    pid = os.getpid()
    while True:
        with st.db(True) as c:
            recover(c)
            row = c.execute(
                """SELECT id FROM runs WHERE status='queued' AND owner IS NULL AND (? IS NULL OR id=?)
               ORDER BY priority DESC,created LIMIT 1""",
                (only, only),
            ).fetchone()
            count = c.execute(
                "SELECT count(*) FROM workers WHERE pid<>? AND run IS NOT NULL", (pid,)
            ).fetchone()[0]
            blocked = bool(row and (count >= 2 or (count and psutil.virtual_memory().available < 3e9)))
            if blocked:
                row = None
            if row:
                rid = row[0]
                c.execute(
                    "UPDATE runs SET status='running',owner=?,updated=? WHERE id=?",
                    (pid, st.now(), rid),
                )
                c.execute("INSERT OR REPLACE INTO workers VALUES(?,?,?)", (pid, time.time(), rid))
                st.event(c, rid, "Worker " + str(pid) + " claimed experiment")
            else:
                c.execute("DELETE FROM workers WHERE pid=?", (pid,))
        if not row:
            if watch or blocked:
                time.sleep(1)
                continue
            return
        try:
            _run(rid)
        except Stop:
            pass
        except Exception as exc:
            message = str(exc) if isinstance(exc, Limit) else traceback.format_exc()
            with st.db(True) as c:
                if c.execute("SELECT status FROM runs WHERE id=?", (rid,)).fetchone()[0] == "running":
                    c.execute("UPDATE runs SET status='failed',updated=? WHERE id=?", (st.now(), rid))
                    c.execute(
                        "UPDATE results SET body=json_set(body,'$.status','failed','$.reason',?) WHERE run=? AND json_extract(body,'$.status')='running'",
                        (str(exc), rid),
                    )
                    _body(c, rid, finished=st.now(), error=message)
                    st.event(c, rid, message)
        finally:
            with st.db(True) as c:
                c.execute(
                    "UPDATE runs SET owner=NULL,status=CASE WHEN status='running' THEN 'queued' ELSE status END WHERE id=? AND owner=?",
                    (rid, pid),
                )
                c.execute("DELETE FROM workers WHERE pid=?", (pid,))
        if once or only:
            if st.run(rid)["status"] == "queued":
                continue
            return


def launch(only=None):
    with (st.home() / "worker.log").open("a") as log:
        subprocess.Popen(
            [sys.executable, "-m", "element.lab", *([only] if only else [])],
            cwd=st.ROOT,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            env={**os.environ, "ELEMENT_HOME": str(st.home())},
        )


def execute(cfg):
    rid = create(cfg)["id"]
    change(rid, "run")
    worker(only=rid)
    return st.run(rid)


def system():
    with st.db(True) as c:
        recover(c)
        workers = [dict(r) for r in c.execute("SELECT * FROM workers")]
    mem = psutil.virtual_memory()
    import torch

    return dict(
        cpu_percent=psutil.cpu_percent(interval=0.05),
        memory_percent=mem.percent,
        memory_gb=mem.total / 1e9,
        available_gb=mem.available / 1e9,
        workers=workers,
        model="CHGNet 0.3.0",
        platform=st.environment()["platform"],
        mps=torch.backends.mps.is_available(),
    )


if __name__ == "__main__":
    st.init()
    worker(only=sys.argv[1] if len(sys.argv) > 1 else None)
