import asyncio
import gzip
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from element import assessment, lab, mcp_server, phase, series, wbm
from element import crystals as xt
from element import storage as st


@pytest.fixture()
def registry(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    st.init()
    return tmp_path


@pytest.mark.parametrize(
    ("family", "formula", "size"),
    [("spinel", "Mg3Al2SiO8", 2), ("spinel_2x", "Mg5Al6SiO16", 15), ("olivine", "Mg7Al2Si3O16", 6)],
)
def test_symmetry_reduction(registry, family, formula, size):
    result = series.prepare(family)
    assert result == series.prepare(family)
    assert len({r["id"] for r in result["candidates"]}) == size
    for record in result["candidates"]:
        child = st.material(record["id"])
        assert child["formula"] == formula
        assert child["parent_id"] in result["controls"].values()
        assert sum({"Mg": 2, "Al": 3, "Si": 4, "O": -2}[s] for s in child["symbols"]) == 0
    a = series.forsterite()
    assert len(a) == 28 and xt.describe(a)["space_group_number"] == 62


def test_reaction_energy_and_missing_endmembers():
    def entry(name, comp, energy):
        return {
            "id": name,
            "formula": name,
            "phase_method": "a",
            "composition": comp,
            "energy_per_atom": energy,
            "status": "converged",
        }

    spinel = entry("sp", {"Mg": 1, "Al": 2, "O": 4}, -7)
    olivine = entry("fo", {"Mg": 2, "Si": 1, "O": 4}, -6)
    query = entry("trial", {"Mg": 7, "Al": 2, "Si": 3, "O": 16}, -6.23)
    out = phase.mixture_gap(query, [spinel, olivine, query])
    assert out["gap_mev_atom"] == pytest.approx(20)
    assert [p["atom_fraction"] for p in out["products"]] == pytest.approx([0.25, 0.75])
    assert phase.mixture_gap({**query, "energy_per_atom": -6.26}, [spinel, olivine])[
        "gap_mev_atom"
    ] == pytest.approx(-10)
    for bad in ({"phase_method": "b"}, {"status": "failed"}):
        assert phase.mixture_gap(query, [spinel, {**olivine, **bad}])["status"] == "withheld"


def test_comparison_units_and_rejections(monkeypatch):
    def row(mid, rho, e):
        return {
            "id": mid,
            "material_id": mid,
            "name": mid,
            "formula": "Al",
            "meets": True,
            "density": rho,
            "elastic": {"status": "ok", "young_vrh": e},
            "phase_method": "m",
            "status": "converged",
            "composition": {"Al": 1},
            "energy_per_atom": -3.0,
            "followups": [],
        }

    rows = [row("a", 2, 100), row("b", 3, 225)]
    monkeypatch.setattr(
        st,
        "run",
        lambda *a, **k: {"status": "completed", "results": rows, "calculator": {"name": "chgnet"}},
    )
    monkeypatch.setattr(st, "result", lambda rid: next(r for r in rows if r["id"] == rid))
    report = assessment.compare("run", ["a"])["rows"][1]
    assert report["versus_best"]["beam"]["mass_saving_pct"] == pytest.approx(0)
    assert report["versus_best"]["axial"]["mass_saving_pct"] == pytest.approx(100 / 3)
    with pytest.raises(ValueError):
        assessment.compare("run", ["a", "absent"])
    assert assessment.compare("run", ["a"], "mace")["rows"][1]["status"] == "missing"
    rows[0]["elastic"]["status"] = "rejected"
    assert assessment.compare("run", ["a"])["rows"][1]["versus_best"] == {}
    assert assessment.mechanical({**rows[1], "phase_method": None})["status"] == "withheld"


def test_coverage_and_digest(registry, monkeypatch):
    comp = {"Mg": 1, "Al": 2, "O": 4}
    assert assessment.formula_check(comp)["status"] == "unavailable"
    path = registry / "archives" / "summary.csv.gz"
    path.parent.mkdir()
    with gzip.open(path, "wt") as f:
        f.write("formula,material_id\nAl4 O8 Mg2,test\nAl4 O8 Mg2 Fe1,other\n")
    assert assessment.formula_check(comp)["status"] == "unverified file"
    monkeypatch.setitem(wbm.FILES, "summary", ("test", st.checksum(path)))
    assessment._wbm_formulas.cache_clear()
    assert assessment.formula_check(comp)["example_ids"] == ["test"]


def test_worker_scope_and_prototype_audit(registry, monkeypatch):
    ids = series.prepare("spinel")["controls"]
    launched = []
    monkeypatch.setattr(lab, "launch", lambda only: launched.append(only))
    mid = ids[series.SPINEL]
    with pytest.raises(ValueError):
        mcp_server.screen([mid, mid], "bad")
    rid = mcp_server.screen([mid], "Test")["run_id"]
    assert launched == [rid]
    with pytest.raises(ValueError, match="completion"):
        assessment.compare(rid, [mid])
    lab.worker(only=rid)
    r = st.run(rid)["results"][0]
    audit = assessment.audit(r["id"])
    assert audit["prototype_matches"] == [series.SPINEL]
    assert audit["mechanics"]["status"] == "screened"
    with pytest.raises(ValueError):
        assessment.diffraction(r["id"], [r["id"]], 0.5)


def test_stdio_roundtrip(tmp_path):
    async def check():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "element.mcp_server"],
            env={"ELEMENT_HOME": str(tmp_path)},
        )
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert tools["audit_result"].annotations.readOnlyHint
            assert not tools["screen"].annotations.readOnlyHint
            prepared = await client.call_tool("prepare_series", {"family": "spinel"})
            assert len(prepared.structuredContent["candidates"]) == 2
            found = await client.call_tool("inventory", {"query": "Mg3Al2SiO8"})
            assert found.structuredContent["total_matches"] == 2
            invalid = await client.call_tool("screen", {"material_ids": [], "name": "bad"})
            assert invalid.isError
            assert (await client.call_tool("inventory", {"limit": 1})).structuredContent[
                "recent_runs"
            ] == []

    asyncio.run(check())


def test_no_spurious_diffraction_peaks_for_same_geometry(registry, monkeypatch):
    cell = st.materials("MgO-rocksalt")[0]

    def result(rid):
        return {"status": "converged", "relaxed_id": cell["id"], "phase_method": "model"}

    monkeypatch.setattr(st, "result", result)
    assert not assessment.diffraction("trial", ["copy"], 0.5)["candidate_lines"]


def test_mace_geometry_change_blocks_comparison(monkeypatch):
    from element.mace_check import PIN

    check = {
        "id": "relaxed",
        "matches": False,
        "calculation": {
            "calculator": {"checkpoint_sha256": PIN, "name": "mace", "version": "test"},
            "status": "converged",
            "settings": {"elastic": True, "variable_cell": True},
        },
    }
    monkeypatch.setattr(st, "result", lambda rid: {"followups": [check]})
    row = {
        "id": "r",
        "material_id": "start",
        "relaxed_id": "relaxed",
        "name": "trial",
        "formula": "MgO",
        "meets": True,
        "status": "converged",
    }
    assert assessment.observation(row, "mace")["status"] == "withheld"
