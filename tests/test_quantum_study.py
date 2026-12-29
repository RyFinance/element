import json

import numpy as np
import pytest

from element import abinitio as d
from element import abresponse as ar
from element import crystals as xt
from element import dispersion, mcp_server
from element import quantum_study as q


def test_status_uses_one_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    checks = {
        "relax": {"fmax": 0.01, "max_stress_gpa": 0.2},
        "dense": {"diagnostics": ["IEEE_UNDERFLOW_FLAG", "other"]},
        "phonons": {"minimum_cm_inverse": -12, "status": "review", "limits": "coarse"},
    }
    monkeypatch.setattr(q, "report", lambda: {"rows": {"lead": {"checks": checks}}})
    monkeypatch.setattr(q, "check", lambda *_: pytest.fail("re-read live solver output"))
    row = q.status()["rows"]["lead"]
    assert row["checks"] == list(checks)
    assert row["solver_flags"] == ["IEEE_UNDERFLOW_FLAG"]
    assert row["phonons"] == checks["phonons"]
    assert row["fmax_ev_angstrom"] == 0.01


def test_local_campaign(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    assert len(set(q.jobs())) == len(list(q.jobs())) == 78
    assert q.status()["parsed"] == 0
    assert q.ready("lead", "relax", set())
    assert not q.ready("lead", "zz_plus", set())
    assert not q.ready("lead", "coherent", {("lead", "relax")})
    assert q.ready("lead", "coherent", {("lead", "relax"), ("aln", "relax")})
    assert not q.ready("lead", "phonons", {("lead", "relax")})
    with pytest.raises(ValueError):
        d.root("../../bad")
    with pytest.raises(ValueError):
        mcp_server.quantum_study_evidence("aln", "coherent")
    assert mcp_server.quantum_study_evidence("aln", "zz_minus")["state"] == "incomplete"


@pytest.mark.parametrize(("key", "rank"), [("lead", 6), ("aln", 5), ("alternate", 6), ("sic", 5)])
def test_symmetry_tensor(key, rank):
    a = d.start_atoms(key)
    basis = ar.symmetric_basis(a)
    assert len(basis) == rank
    # A trigonal crystal has off-axis normal/shear coupling. Recover all independent moduli.
    c = np.einsum("ijk,i->jk", basis, np.arange(1, rank + 1))
    values = {axis: c[:, i] for axis, i in d.AXES.items()}
    np.testing.assert_allclose(ar.tensor(a, values)["stiffness"], c, atol=1e-7)
    with pytest.raises(ValueError, match="Underdetermined"):
        ar.tensor(a, {"zz": values["zz"]})


def test_stress_response_guard():
    a = d.start_atoms("lead")
    data = {}
    for sign, label in [(1, "plus"), (-1, "minus")]:
        data["zz_" + label] = {
            "fmax": 0.0001,
            "grid": list(d.mesh(a)),
            "cutoff_ry": 46,
            "kind": "relax",
            "stress_gpa": [0, 0, sign * d.STEP * 360 + 0.03, 0, 0, 0],
            "geometry": {"cell": d.strain(a, "zz", sign).cell.tolist()},
        }
    r = ar.response(a, data)
    assert r["c33_gpa"] == pytest.approx(360)
    assert r["axial_km_s"] == pytest.approx((360 / xt.density(a)) ** 0.5)
    assert not ar.response(a, {"zz_plus": data["zz_plus"]})
    data["zz_minus"]["grid"] = [3, 3, 1]
    with pytest.raises(ValueError, match="Unmatched"):
        ar.response(a, data)
    data["zz_minus"]["grid"] = list(d.mesh(a))
    data["zz_plus"]["geometry"] = data["zz_minus"]["geometry"]
    with pytest.raises(ValueError, match="mismatch"):
        ar.response(a, data)


def test_controls_and_mixture():
    formulas = {"a": {"Al": 1, "N": 1}, "b": {"Si": 1, "C": 1}, "c": {"Si": 1, "C": 1}}
    result = ar.mixture(xt.composition(d.start_atoms("lead")), {"a": -2, "b": -1, "c": -3}, formulas)
    assert result["atomic_weights"] == pytest.approx({"a": 2 / 3, "c": 1 / 3})
    assert result["energy_per_atom"] == pytest.approx(-7 / 3)
    assert ar.mixture({"Si": 1, "N": 1}, {"a": -1}, formulas) is None
    m, n = map(d.start_atoms, d.MIXED)
    assert len(m) == len(n) == 24 and xt.composition(m) == xt.composition(n) == xt.composition(
        d.start_atoms("lead")
    )
    assert not xt.matches(m, n)
    assert not xt.matches(m, d.start_atoms("lead"))


def test_only_complete_dispersion():
    qs, ticks = dispersion.path()
    assert qs[0] == [0, 0, 0] and ticks[16] == "M"
    raw = " &plot nbnd= 3, nks= 1 /\n 0.000 0.000 0.000\n -1.00 120.00 350.00\n"
    assert dispersion.frequencies(raw, 1, qs[:1]).tolist() == [[-1, 120, 350]]
    weighted = raw.replace("0.000\n", "0.000 0.000000\n")
    assert dispersion.frequencies(weighted, 1, qs[:1]).tolist() == [[-1, 120, 350]]
    with pytest.raises(ValueError):
        dispersion.frequencies(weighted.replace("350.00", "***"), 1, qs[:1])
    with pytest.raises(ValueError):
        dispersion.frequencies(raw, 1, qs)


def test_checkpoint_rejects_truncation(tmp_path):
    a = d.start_atoms("aln")
    path = tmp_path / "pw.out"
    path.write_text("CELL_PARAMETERS (angstrom)\n1 1 1\nATOMIC_POSITIONS (crystal)\nAl 0 0 0\n")
    assert q.checkpoint(tmp_path, a) is a
    cell = "\n".join(" ".join(map(str, row)) for row in a.cell)
    pos = "\n".join(
        f"{s} {x} {y} {z}"
        for s, (x, y, z) in zip(a.get_chemical_symbols(), a.get_scaled_positions(), strict=True)
    )
    path.write_text(f"CELL_PARAMETERS (angstrom)\n{cell}\nATOMIC_POSITIONS (crystal)\n{pos}\n")
    assert xt.matches(q.checkpoint(tmp_path, a), a)
    path.write_text(path.read_text().replace("Al ", "Si "))
    with pytest.raises(ValueError):
        q.checkpoint(tmp_path, a)


def test_multiple_outputs(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    folder = d.root("lead") / "relax"
    folder.mkdir(parents=True)
    (folder / "pw.out").write_text("bfgs converged\n")
    assert q.check("lead", "relax") is None
    q.export(tmp_path / "out")
    r = json.loads((tmp_path / "out/report.json").read_text())
    assert r["parsed"] == 0 and not r["rows"]["lead"]["checks"]


def test_long_wavelength_reference():
    def ref(key, c):
        a = d.start_atoms(key)
        return {
            "density": xt.density(a),
            "c33_gpa": c,
            "checks": {"relax": {"geometry": d.st.geometry(a)}},
        }

    a, b = ref("aln", 350), ref("sic", 530)
    trial = ar.laminate(xt.composition(d.start_atoms("lead")), a, b)
    assert trial["aln_volume_fraction"] == pytest.approx(2 / 3, abs=0.015)
    assert (350 / a["density"]) ** 0.5 < trial["axial_km_s"] < (530 / b["density"]) ** 0.5
    with pytest.raises(ValueError):
        ar.laminate({"Al": 2, "Si": 2, "C": 1, "N": 2}, a, b)


def test_published_relaxations_and_strain_pairs():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "benchmarks/abinitio"
    published = json.loads((folder / "report.json").read_text())["rows"]
    rows = {k: {"checks": r["checks"]} for k, r in published.items()}
    ar.assess(rows)
    for key in d.TARGETS:
        r = rows[key]
        relaxed = r["checks"]["relax"]
        assert relaxed["kind"] == "vc-relax"
        assert r["residuals_ok"] and r["solver_review"]
        assert xt.matches(
            next(xt.read_structures(folder / (key + ".cif"))), xt.atoms_from(relaxed["geometry"])
        )
        assert abs(r["curvature_difference_pct"]) < 1.1
        assert r["axial_km_s"] == pytest.approx(published[key]["axial_km_s"])
        if key in q.PRIMARY:
            assert r["within_acoustic_targets"] == (key == "alternate")
            assert r["gain_over_series_pct"] > 0
            assert r["dense_competition"]["excess_mev_atom"] > 0


def test_extra_convergence_checks_and_fine_pair():
    a = d.start_atoms("alternate")
    n = len(a)
    h = 0.005
    records = {"relax": {"energy_per_atom": -450}}
    for sign, label in [(1, "plus"), (-1, "minus")]:
        records["zz_" + label] = {
            "fmax": 0.0001,
            "grid": [8, 8, 3],
            "cutoff_ry": 57.5,
            "kind": "relax",
            "energy_per_atom": -450 + 0.5 * 420 * h * h * a.get_volume() * d.units.GPa / n,
            "stress_gpa": [0, 0, sign * h * 420 + 0.03, 0, 0, 0],
            "geometry": {"cell": d.strain(a, "zz", sign, h).cell.tolist()},
        }
    r = ar.response(a, records, step=h, cutoff=57.5, n=8)
    assert r["curvature_c33_gpa"] == pytest.approx(420)
    assert r["c33_gpa"] == pytest.approx(420)
    with pytest.raises(ValueError):
        ar.response(a, records)


def test_portable_records_and_readout(tmp_path):
    import hashlib
    from pathlib import Path
    from zipfile import ZipFile

    folder = Path(__file__).resolve().parents[1] / "benchmarks/abinitio"
    data = json.loads((folder / "report.json").read_text())
    with ZipFile(folder / "solver-logs.zip") as archive:
        manifest = json.loads(archive.read("sha256.json"))
        assert len(manifest) + 1 == len(archive.namelist())
        for name, hashes in manifest.items():
            raw = archive.read(name)
            assert hashlib.sha256(raw).hexdigest() == hashes["portable"]
            assert b"/Users/" not in raw
            if name.endswith("pw.out"):
                key, stage, _ = name.split("/")
                assert hashes["original"] == data["rows"][key]["checks"][stage]["output_sha256"]
        for key, row in data["rows"].items():
            for stage in row["checks"]:
                if stage == "phonons":
                    assert f"{key}/cutoff/ph.out" in manifest
                else:
                    assert f"{key}/{stage}/pw.out" in manifest
        for name in ("pw.in", "pw.out"):
            (tmp_path / name).write_bytes(archive.read("alternate/fine_cell/" + name))
        record = d.result(tmp_path)
        assert record["geometry"] == data["rows"]["alternate"]["checks"]["fine_cell"]["geometry"]
        assert xt.matches(
            next(xt.read_structures(folder / "alternate-fine.cif")), xt.atoms_from(record["geometry"])
        )
    assert q.findings(data) == (folder / "findings.md").read_text()
    ph = data["rows"]["aln"]["checks"]["phonons"]
    assert len(ph["frequency_cm_inverse"]) == len(ph["q_crystal"]) == 363
    ph["minimum_cm_inverse"] = ph["frequency_cm_inverse"][1][0] = -100
    assert "Investigate possible instability" in q.findings(data)


def test_archive_rejects_changed_input(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEMENT_HOME", str(tmp_path))
    job = q.directory() / "aln/relax"
    job.mkdir(parents=True)
    (job / "pw.in").write_text("changed")
    data = q.report()
    data["rows"]["aln"]["checks"]["relax"] = {"input_sha256": "bad", "output_sha256": "bad"}
    with pytest.raises(ValueError, match="Changed since parsing"):
        q.archive_logs(tmp_path, data)
    assert not (tmp_path / "solver-logs.zip").exists()


def test_predicted_reflections_follow_bragg_law():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "benchmarks/abinitio"
    report = json.loads((folder / "report.json").read_text())["rows"]
    diffraction = json.loads((folder / "diffraction.json").read_text())
    for trial, sticks in diffraction["patterns"].items():
        key, stage = trial.split("/")
        c = np.linalg.norm(report[key]["checks"][stage]["geometry"]["cell"][2])
        assert sticks
        for line in sticks:
            wave = 2 * c * np.sin(np.radians(line["two_theta_deg"] / 2)) / line["l"]
            assert wave == pytest.approx(diffraction["wavelength_angstrom"])
