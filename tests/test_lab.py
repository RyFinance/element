import hashlib
import json
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from element import api, benchmark, lab, phase, search
from element import crystals as xt
from element import storage as st
from element.reports import package
from element.schema import Campaign, Settings


@pytest.fixture()
def registry(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    st.init()
    return tmp_path


def phase_entry(symbols, e, i, method="model A"):
    return {
        "id": str(i),
        "formula": str(i),
        "composition": symbols,
        "energy_per_atom": float(e),
        "method": method,
    }


def test_binary_formation_and_reference_abstention():
    entries = [
        phase_entry({"Al": 1}, -3, 0),
        phase_entry({"Mg": 1}, -2, 1),
        phase_entry({"Al": 1, "Mg": 1}, -3, 2),
        phase_entry({"Al": 3, "Mg": 1}, -2.82, 3),
    ]
    p = phase.hull(entries, ["Al", "Mg"])
    assert p["points"][2]["formation_energy"] == pytest.approx(-0.5)
    assert p["points"][3]["above_hull"] == pytest.approx(0.18)
    assert {v["id"] for v in p["points"][3]["products"]} == {"0", "2"}
    assert sorted(p["edges"]) == [(0, 2), (2, 1)]
    with pytest.raises(ValueError, match="elemental"):
        phase.hull(entries[1:], ["Al", "Mg"])
    with pytest.raises(ValueError, match="incompatible"):
        phase.hull(entries + [phase_entry({"Al": 1}, -1, 4, "different")], ["Al", "Mg"])
    with pytest.raises(ValueError, match="Nonfinite"):
        phase.hull([phase_entry({"Al": 1}, np.inf, 4)], ["Al"])


def test_ternary_tie_lines_and_products():
    entries = [phase_entry({s: 1}, 0, i) for i, s in enumerate(("Mg", "Al", "O"))]
    entries.extend(
        [
            phase_entry({"Mg": 1, "Al": 1, "O": 1}, -0.6, 4),
            phase_entry({"Mg": 2, "Al": 1, "O": 1}, -0.4, 5),
        ]
    )
    d = phase.hull(entries, ["Mg", "Al", "O"])
    assert d["points"][4]["above_hull"] == pytest.approx(0.05)
    assert len(d["edges"]) == 6
    assert sum(x["atom_fraction"] for x in d["points"][4]["products"]) == pytest.approx(1)


def test_front_and_penalty():
    assert search.pareto([[1, -1], [2, -2], [3, -2], [2, -2]]) == [True, True, False, True]
    with pytest.raises(ValueError):
        search.pareto([[2, float("nan")]])
    rows = [
        dict(status="converged", density=3.0, bulk_modulus=b, uncertainty=u)
        for b, u in [(86, 0), (88, 8)]
    ]
    valid = search.rank(rows, Campaign())
    assert valid[0]["meets"] and valid[0]["pareto"]
    assert not valid[1]["meets"] and not valid[1]["pareto"]
    assert benchmark.hypervolume(valid) == 172
    for kwargs in (
        {"elements": ["H"]},
        {"budget": -2},
        {"bulk_min": np.nan},
        {"random": True},
        {"settings": {"fixed": [2]}},
    ):
        with pytest.raises(ValueError):
            Campaign(**kwargs)


def test_persistent_roundtrip_and_cache(registry):
    a = xt.references()["Al-fcc"]
    s = Settings(calculator="emt").model_dump()
    assert lab.cache_key(a, s) != lab.cache_key(a, {**s, "stress_tol": 0.1})
    assert lab.cache_key(a, s) != lab.cache_key(a, {**s, "calculator": "chgnet"})
    first = lab.cached(a, s)
    second = lab.cached(a.copy(), s)
    assert first["status"] == "converged" and not first["cache_hit"] and second["cache_hit"]
    assert first["frames"] == second["frames"]
    path = st.ROOT / "examples/9005513.cif"
    m = st.ingest(path)[0]
    assert m["source_id"] == "9005513" and m["source"] == "COD"
    assert st.ingest(path)[0]["id"] == m["id"]
    assert st.material(m["id"])["checksum"] == st.checksum(path)


def options(**kw):
    return {
        "settings": {"calculator": "emt"},
        "elements": ["Al"],
        "prototypes": ["Al-fcc", "Al-hcp"],
        "budget": 2,
        "verify": False,
        "policy": "enumerate",
        "bulk_min": 500,
        **kw,
    }


def test_worker_controls_failures_and_reproduction(registry):
    r = lab.create(options())
    rid = r["id"]
    assert lab.change(rid, "run")["status"] == "queued"
    lab.change(rid, "pause")
    lab.worker()
    assert st.run(rid)["status"] == "paused"
    lab.change(rid, "resume")
    lab.worker()
    r = st.run(rid)
    assert r["status"] == "completed" and r["summary"]["hits"] == 0
    assert r["summary"]["attempted"] == 2 and r["summary"]["converged"] >= 1
    replay = lab.change(rid, "reproduce")
    assert replay["pool"] == r["pool"] and not replay["config"]["reuse_cache"]
    lab.change(replay["id"], "run")
    lab.worker()
    after = st.run(replay["id"])
    for a, b in zip(r["results"], after["results"]):
        assert a["material_id"] == b["material_id"]
        assert st.result(a["id"])["frames"] == st.result(b["id"])["frames"]
    rollback = st.rollback(r["policy_id"])
    assert rollback["decision"] == "rollback" and len(rollback["training"]) == 1
    rr = lab.create(options(learn_from=rollback["id"]))
    lab.change(rr["id"], "cancel")
    with pytest.raises(ValueError):
        lab.change(rr["id"], "resume")
    failed = lab.execute(options(memory_gb=0.25))
    if lab.psutil.Process().memory_info().rss > 0.25e9:
        assert failed["status"] == "failed" and failed["error"]
    with pytest.raises(ValueError, match="cold"):
        Campaign(stage="confirmatory", learn_from="x")


def test_interrupted_checkpoint(registry, monkeypatch):
    run = lab.create(options(budget=1))
    rid = run["id"]
    evaluate = lab.physics.evaluate

    def pause(a, settings, callback):
        def cb(frame):
            callback(frame)
            if frame["step"] == 0:
                lab.change(rid, "pause")

        return evaluate(a, settings, cb)

    monkeypatch.setattr(lab.physics, "evaluate", pause)
    lab.change(rid, "run")
    lab.worker()
    first = st.run(rid)
    assert first["status"] == "paused"
    assert len(st.result(first["results"][0]["id"])["frames"]) == 1
    monkeypatch.setattr(lab.physics, "evaluate", evaluate)
    lab.change(rid, "resume")
    lab.worker()
    second = st.run(rid)
    assert second["status"] == "completed"
    assert second["results"][0]["id"] == first["results"][0]["id"]
    assert "Resumed" in str(st.result(first["results"][0]["id"])["warnings"])


def test_duplicate_elimination(registry):
    run = lab.execute(options(prototypes=["Al-fcc", "Al-fcc"]))
    assert run["results"][1]["status"] == "duplicate"
    assert run["summary"]["attempted"] == 1


def test_api_and_report(registry):
    with TestClient(api.app) as client:
        assert client.get("/api/materials").status_code == 200
        mid = client.get("/api/materials").json()[0]["id"]
        assert client.get("/api/materials/" + mid + "/export?format=cif").status_code == 200
        assert client.post("/api/campaigns", json={"budget": 0}).status_code == 422
        assert (
            client.post(
                "/api/campaigns", headers={"origin": "https://invalid.example"}, json={}
            ).status_code
            == 403
        )
        assert client.post("/api/generate", json={"prototype": "Si-diamond", "seed": 8}).json()[
            "parent_id"
        ]
        rid = client.post("/api/campaigns", json=options(budget=1)).json()["id"]
        lab.change(rid, "run")
        lab.worker()
        run = client.get("/api/campaigns/" + rid).json()
        row = run["results"][0]
        assert client.get("/api/results/" + row["id"]).json()["frames"]
        path = package(rid, registry)
        with zipfile.ZipFile(path) as z:
            assert z.read("report.pdf").startswith(b"%PDF")
            assert rid in z.read("report.html").decode()
            manifest = json.loads(z.read("manifest.json"))
            for name, checksum in manifest.items():
                assert hashlib.sha256(z.read(name)).hexdigest() == checksum
            assert json.loads(z.read("project.element"))["run"]["id"] == rid
