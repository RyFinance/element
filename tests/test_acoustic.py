import io
import json
import zipfile

import numpy as np
import pytest
from ase import Atoms
from ase.calculators.calculator import Calculator, all_changes
from ase.units import Hartree

from element import acoustic, dynamics, electronic, followup, physics, prior, search
from element import crystals as xt
from element import storage as st


@pytest.mark.parametrize("extended", [False, True])
def test_bilayers(extended):
    items = list(acoustic.bank(extended))
    assert len(items) == len(dict(items)) == 33
    assert [n for n, _ in items[:3]] == acoustic.CONTROLS
    for _, a in items[3:]:
        xt.validate(a)
        assert len(a) <= 12
        comp = xt.composition(a)
        assert comp["C"] == comp["Si"]
        assert comp["N"] == comp["Al"] + comp.get("B", 0)
        assert len(search.features(a, True)) == 11
    assert len(search.features(xt.references()["Si-diamond"])) == 8


def test_principal_mismatch_and_christoffel():
    baseline = np.eye(3, dtype=int)
    c = np.diag([150.0, 150.0, 200.0, 50.0, 50.0, 50.0])
    elastic = {"status": "ok", "stiffness": c.tolist()}
    exact = acoustic.metric(baseline, 2, elastic, baseline)
    assert exact["impedance_mrayl"] == pytest.approx(20)
    assert exact["velocity_km_s"] == pytest.approx(10)
    assert exact["max_mismatch_pct"] == pytest.approx(0)
    # Equal vector lengths alone would miss the shear.
    shear = np.array([[1, 0, 0], [0.1, np.sqrt(0.99), 0], [0, 0, 1]])
    assert acoustic.metric(shear, 2, elastic, baseline)["max_mismatch_pct"] > 5
    assert "velocity_km_s" not in acoustic.metric(baseline, 2, {"status": "rejected"}, baseline)


class Springs(Calculator):
    implemented_properties = ("forces",)

    def __init__(self, ref, sign):
        super().__init__()
        self.ref = ref
        self.sign = sign

    def calculate(self, atoms, properties=("forces",), system_changes=all_changes):
        super().calculate(atoms, properties, system_changes)
        displ = (atoms.positions - self.ref).reshape(2, 2, 2, 3)
        laplacian = sum(
            2 * displ - np.roll(displ, 1, axis) - np.roll(displ, -1, axis) for axis in range(3)
        )
        self.results = {"forces": -self.sign * laplacian.reshape(-1, 3)}


def test_commensurate_modes_and_heat():
    a = Atoms("Al", cell=[3, 3, 3], pbc=True)
    for sign in (1, -1):
        a.calc = Springs(a.repeat((2, 2, 2)).positions, sign)
        result = dynamics.phonons(a)
        assert len(result["modes"]) == 8
        assert result["modes"][0]["frequency_thz"] == []
        if sign == 1:
            assert result["status"] == "sampled pass"
            assert result["min_thz"] == pytest.approx(6.019, rel=0.002)
            assert result["cv_j_kg_k"]["300"] < result["cv_j_kg_k"]["600"]
        else:
            assert result["status"] == "soft mode"
            assert not result["cv_j_kg_k"]
    assert dynamics.mode_heat([0.0], 300)[0] == pytest.approx(1.0)


def test_strain_relaxed_tensor():
    a = physics._prepare(xt.references()["Al-fcc"], physics.DEFAULTS | {"calculator": "emt"})
    fixed = physics._elastic(a)
    free = physics._elastic(a, relax=True)
    assert len(free["samples"]) == 24
    np.testing.assert_allclose(free["stiffness"], fixed["stiffness"], atol=1.0e-5)
    assert free["response"].startswith("relaxed-ion")


def test_gap_distinguishes_direct_and_indirect(tmp_path):
    xml = tmp_path / "data.xml"
    xml.write_text("""<root><output><band_structure><nelec>2</nelec>
        <ks_energies><eigenvalues>0.1 0.4</eigenvalues></ks_energies>
        <ks_energies><eigenvalues>0.0 0.2</eigenvalues></ks_energies>
        </band_structure></output></root>""")
    data = electronic.bands(xml)
    assert data["sampled_gap_ev"] == pytest.approx(0.1 * Hartree)
    assert data["min_vertical_gap_ev"] == pytest.approx(0.2 * Hartree)
    xml.write_text(xml.read_text().replace("<nelec>2", "<nelec>4"))
    with pytest.raises(ValueError, match="empty"):
        electronic.bands(xml)


def test_archive_and_title_matching(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    folder = tmp_path / "archives"
    folder.mkdir()
    archive = folder / "jarvis.zip"
    a = acoustic.layers("AA", "AB")
    row = {
        "jid": "test",
        "irrelevant": float("nan"),
        "atoms": {
            "elements": a.get_chemical_symbols(),
            "cartesian": False,
            "lattice_mat": a.cell.tolist(),
            "coords": a.get_scaled_positions().tolist(),
        },
    }
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("jdft_3d-12-12-2022.json", json.dumps([row]))
    with pytest.raises(ValueError, match="pinned"):
        prior.install()
    monkeypatch.setattr(prior, "PIN", st.checksum(archive))
    assert prior.install() == (1, 1)
    assert prior.search(a)["jarvis"]["matches"] == ["test"]
    assert prior.search(acoustic.layers("AS", "AB"))["jarvis"]["same_formula"] == 0
    with pytest.raises(ValueError):
        list(prior._records(io.BytesIO(b'[{"bad"')))


def test_ticket_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    st.init()
    with pytest.raises(ValueError):
        followup.status("../bad")
    ticket = st.uid()
    folder = followup.directory(ticket)
    folder.mkdir(parents=True)
    followup.save(folder, {"kind": "chgnet", "result_id": "missing", "status": "queued"})
    with pytest.raises(KeyError):
        followup.work(ticket)
    assert followup.status(ticket)["status"] == "failed"


def test_optical_rejects_partial_and_asymmetric_tensor(tmp_path):
    path = tmp_path / "ph.out"
    tensor = "Dielectric constant in cartesian axis\n(4 0 0)\n(0 4 0)\n(0 0 9)\n"
    path.write_text(tensor)
    with pytest.raises(ValueError, match="Incomplete"):
        electronic.read_optical(path)
    path.write_text(tensor + "JOB DONE.\nIEEE_INVALID_FLAG")
    result = electronic.read_optical(path)
    assert result["principal_index_estimates"] == [2, 2, 3]
    assert result["review"]
    path.write_text(tensor.replace("(4 0 0)", "(4 1 0)") + "JOB DONE.")
    with pytest.raises(ValueError, match="Invalid"):
        electronic.read_optical(path)


def test_calibration_keeps_missing_values_absent():
    measured = acoustic.calibration(
        [
            {"name": "AlN-2H", "mace": {"velocity_km_s": 10.97}},
            {"name": "SiC-4H", "chgnet": {"velocity_km_s": 6.55}},
        ]
    )
    assert measured[0]["error_pct"] == {"mace": 0}
    assert measured[1]["error_pct"] == {"chgnet": -50}


def test_lost_worker(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    ticket = st.uid()
    folder = followup.directory(ticket)
    folder.mkdir(parents=True)
    followup.save(folder, {"status": "running", "pid": 2123456789})
    assert followup.status(ticket)["status"] == "failed"


def test_ordering_challenge_filters_formula_and_uses_other_minimum(monkeypatch):
    rows = [
        {
            "id": str(i),
            "formula": formula,
            "role": "trial",
            "name": str(i),
            "reaction": {"gap_mev_atom": energy * 1000},
            "energy_per_atom": energy,
            "status": "converged",
            "run": "example",
            "clamped": {},
        }
        for i, (formula, energy) in enumerate([("X", 0.04), ("X", 0.045), ("Y", 0.01), ("X", 0.05)])
    ]
    monkeypatch.setattr(st, "result", lambda rid: rows[int(rid)])
    monkeypatch.setattr(acoustic, "report", lambda run: {"rows": rows, "control_calibration": []})
    data = acoustic.challenge("0")
    assert data["peer_id"] == "1"
    assert data["comparisons"]["clamped"]["target_minus_peer_mev_atom"] == pytest.approx(-5)
    assert acoustic.challenge("3")["peer_id"] == "0"
    with pytest.raises(ValueError, match="No other"):
        acoustic.challenge("2")


def test_published_screen_and_cif_consistency():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "benchmarks/acoustic"
    reports = json.loads((folder / "screens.json").read_text())
    evidence = json.loads((folder / "evidence.json").read_text())
    assert sum(r["trials"] for r in reports) == 60
    assert sum(len(r["clamped_hits"]) for r in reports) == 5
    assert sum(len(r["both_relaxed_hits"]) for r in reports) == 4
    for report in reports:
        for row in report["rows"]:
            if "primary_cif" not in row:
                continue
            item = evidence[row["id"]]
            assert item["audit"]["formula"] == row["formula"]
            structure = next(xt.read_structures(folder / row["primary_cif"]))
            assert xt.describe(structure)["formula"] == row["formula"]
            assert all(x["result_id"] == row["id"] for x in item["xrd"])
            for model in ("chgnet", "mace"):
                d = row[model]
                assert d["gain_pct"] == pytest.approx(
                    100 * (d["velocity_km_s"] / report["rows"][0][model]["velocity_km_s"] - 1)
                )
                assert d["meets_screen"] == (
                    d["phonon_status"] == "sampled pass"
                    and d["gain_pct"] >= 2
                    and d["max_mismatch_pct"] <= 0.5
                )


def test_recovered_optical_needs_field_and_normal_exit(tmp_path):
    out = tmp_path / "resume.out"
    folder = tmp_path / "scratch/_ph0/element.phsave"
    folder.mkdir(parents=True)
    field = folder / "tensors.xml"
    field.write_text(
        "<Root><EF_TENSORS><DONE_ELECTRIC_FIELD>true</DONE_ELECTRIC_FIELD>"
        "<DIELECTRIC_CONSTANT>4 0 0 0 4 0 0 0 9</DIELECTRIC_CONSTANT></EF_TENSORS></Root>"
    )
    out.write_text("unfinished")
    with pytest.raises(ValueError, match="Incomplete"):
        electronic.read_optical(out)
    out.write_text("JOB DONE.")
    assert electronic.read_optical(out)["tensor_sha256"] == st.checksum(field)
    field.write_text(field.read_text().replace("true", "false"))
    with pytest.raises(ValueError, match="electric field"):
        electronic.read_optical(out)
