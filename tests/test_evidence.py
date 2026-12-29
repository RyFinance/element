"""Independent evidence checks, including regression cases caught in the study."""

import json
from pathlib import Path

import numpy as np
import pytest

from element import crystals as xt
from element import lab, qe
from element import storage as st

ROOT = Path(__file__).resolve().parents[1]


def test_mass_density_units():
    a = xt.references()["MgO-rocksalt"]
    # One formula unit per primitive cell. Independent formula mass and Avogadro number.
    assert len(a) == 2
    assert a.get_masses().sum() == pytest.approx(24.305 + 15.999, abs=0.0001)
    assert xt.density(a) == pytest.approx(
        (24.305 + 15.999) / 6.02214076e23 / (4.2113e-8**3 / 4), rel=2e-8
    )
    assert xt.density(a.repeat((2, 3, 1))) == pytest.approx(xt.density(a))


def test_dft_gate(tmp_path):
    job = qe.Job.model_validate_json((ROOT / "examples/qe-si.json").read_text())
    stages = qe.stages(job)
    assert [s[2:] for s in stages] == [(48.0, 8), (60.0, 8), (60.0, 10)]
    with pytest.raises(ValueError, match="SHA-256"):
        qe.check_upf(b"", "Si", job.pseudos["Si"], job)
    f = tmp_path / "pw.out"
    f.write_text("Program PWSCF v.7.6\nconvergence NOT achieved\nJOB DONE.")
    with pytest.raises(ValueError, match="convergence"):
        qe.parse_output(f, "scf")
    actual = json.loads((ROOT / "benchmarks/qe-si.json").read_text())
    assert actual["status"] == "review" and actual["resolution_checks_passed"]
    for stage in actual["stages"]:
        assert stage.get("change_mev_atom", 0) < actual["settings"]["energy_tolerance_mev_atom"]
        assert np.isfinite(stage["energy_ev"])
        assert stage["energy_per_atom"] == pytest.approx(stage["energy_ev"] / 2)


def test_disorder():
    with pytest.raises(ValueError, match="occupancy"):
        list(xt.read_structures(ROOT / "examples/9002844.cif"))


def test_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    st.init()
    record = lab.create({"settings": {"calculator": "emt"}, "budget": 1})
    with st.db(True) as c:
        c.execute("UPDATE runs SET owner=123456789,status='running' WHERE id=?", (record["id"],))
        lab.recover(c)
    assert st.run(record["id"])["status"] == "queued"
    lab.worker(once=True)
    assert st.run(record["id"])["status"] == "completed"


def test_portable_roundtrip(tmp_path, monkeypatch):
    import zipfile

    from element import reports

    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    st.init()
    r = lab.execute({"settings": {"calculator": "emt"}, "budget": 1, "verify": False})
    path = reports.package(r["id"], tmp_path)
    with zipfile.ZipFile(path) as bundle:
        p = tmp_path / "test.element"
        p.write_bytes(bundle.read("project.element"))
        assert len(list(xt.read_structures(p))) >= 6
        row = r["results"][0]
        q = tmp_path / "final.cif"
        q.write_bytes(bundle.read(f"01-{row['id']}/final.cif"))
        assert xt.matches(xt.atoms_from(st.material(row["relaxed_id"])), next(xt.read_structures(q)))


def test_mattergen_unsupported_conditions_and_unverified_files(tmp_path):
    from element.mattergen import conditions, sample

    assert conditions("chemical_system", {"chemical_system": "Mg-O"})
    with pytest.raises(ValueError):
        conditions("ml_bulk_modulus", {"density": 2})
    with pytest.raises(ValueError):
        conditions("mattergen_base", {"chemical_system": "Mg-O"})
    with pytest.raises(ValueError):
        conditions("chemical_system", {"chemical_system": "Cu-O"})
    m = tmp_path / "mattergen_base"
    m.mkdir()
    (m / "config.yaml").write_text("unverified")
    with pytest.raises(ValueError, match="registered"):
        sample(m, {})
