import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from element import phonon_check as pc
from element import refinement

ROOT = Path(__file__).resolve().parents[1] / "benchmarks/abinitio"


def test_nonredundant_angular_sample():
    v = pc.directions()
    assert v.shape == (205, 3)
    np.testing.assert_allclose(np.linalg.norm(v, axis=1), 1)
    assert np.max(np.abs(v @ v.T - np.eye(len(v)))) < 1 - 1e-6


def test_matrix_indexing():
    q = np.array([[0.0, 0, 0], [0, 0, -0.1]])
    assert refinement.mapping(q, np.array([q[0], [0, 0, 0.05], q[1]])) == {1: 1, 3: 2}
    with pytest.raises(ValueError):
        refinement.mapping(q, q[:1])
    with pytest.raises(ValueError):
        refinement.mapping(q, np.vstack([q, q]))


@pytest.mark.parametrize("subdir", ["", "refined"])
def test_speed_and_signed_modes(subdir):
    base = ROOT / "phonon-check" / subdir
    rows = json.loads((ROOT / "report.json").read_text())["rows"]
    checks = json.loads((base / "acoustic.json").read_text())
    for key, rec in checks.items():
        for mode, suffix in [(rec, ""), (rec["constrained_sum_rules"], "-constrained")]:
            actual = pc.analyze(base / (key + suffix + ".zip"), rows[key])
            for field in ("negative_count", "la_km_s", "ta_mean_km_s", "minimum_cm_inverse"):
                assert actual[field] == mode[field]
            assert min(p["la_z_fraction"] for p in actual["points"]) > 0.99
        for rule, src, output in [
            ("crystal", "", "-angular"),
            ("simple", "", "-simple"),
            ("all", "-lr", "-all"),
        ]:
            dest = base / (key + output + ".zip")
            assert dest.is_file()
            expected = rec["near_gamma"] if rule == "crystal" else rec["sensitivity"][rule]
            assert pc.near_gamma(base / (key + src + ".zip"), rows[key], dest, rule) == expected
    trial = checks["alternate"]
    assert trial["la_gain_pct"] == pytest.approx(5.15 if subdir else 7.39, abs=0.01)
    assert trial["near_gamma"]["minimum_cm_inverse"] < -10
    assert trial["sensitivity"]["all"]["negative_modes"] == 0
    if subdir:
        assert trial["ta_mean_km_s"] is None
        assert trial["negative_count"] > 0
        assert trial["constrained_sum_rules"]["ta_mean_km_s"] > 0


def test_wrong_wavevector_or_short_record_rejected():
    with ZipFile(ROOT / "phonon-check/alternate.zip") as z:
        modes = z.read("axial.modes").decode()
    with pytest.raises(ValueError):
        pc.axial(modes, 12, 1.0)
    with pytest.raises(ValueError):
        pc.axial(modes[:1000], 12, 3.11756696)


def test_final_decision_accounts_for_negative_modes():
    from element import stability

    data = json.loads((ROOT / "report.json").read_text())
    supplement = json.loads((ROOT / "supplement.json").read_text())
    assert data["parsed"] == data["planned"] == 78 and not data["errors"]
    assert (
        stability.phonon_supplement(data["rows"], ROOT)["phonon_checks"] == supplement["phonon_checks"]
    )
    decision = stability.conclusion(data, supplement)
    assert decision == (ROOT / "decision.md").read_text()
    assert "Hold for independent phonon validation" in decision
    assert "5.15%" in decision


def test_comparison_uses_fitted_values():
    html = (ROOT / "phonons.html").read_text()
    rows = json.loads(html.split("const series=")[1].split(";")[0])
    for subdir, line in zip(["refined", ""], rows, strict=True):
        data = json.loads((ROOT / "phonon-check" / subdir / "acoustic.json").read_text())
        rec = data["alternate"]
        assert line == [
            data["aln"]["la_km_s"],
            rec["la_km_s"],
            rec["la_gain_pct"],
            rec["near_gamma"]["minimum_cm_inverse"],
            rec["sensitivity"]["all"]["minimum_cm_inverse"],
        ]
