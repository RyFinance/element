import json
from pathlib import Path

import pytest

from element import stability

ROOT = Path(__file__).parents[1] / "benchmarks/abinitio"


def test_translation_projection():
    for key, n in (("aln", 4), ("alternate", 12)):
        folder = ROOT / "gamma" / key
        raw = (folder / "element.dyn1").read_text()
        corrected = (folder / "gamma.modes").read_text()
        rec = stability.gamma_analysis(raw, corrected, n)
        assert min(rec["raw_translation_fraction"][:3]) > 0.998
        assert max(rec["raw_translation_fraction"][3:]) < 0.5
        assert max(rec["raw_cm_inverse"][:3]) < 0
        assert rec["lowest_internal_cm_inverse"] > 100
        with pytest.raises(ValueError):
            stability.gamma_analysis(raw, raw, n)
        with pytest.raises(ValueError):
            stability.gamma_analysis(raw, corrected[:-1000], n)
        # A genuine negative internal mode must never be discarded by position.
        freq = f"{rec['lowest_internal_cm_inverse']:.6f}"
        imaginary = corrected.replace(freq + " [cm-1]", "-" + freq + " [cm-1]")
        trial = stability.gamma_analysis(raw, imaginary, n)
        assert trial["negative_internal_modes"] > 0


def test_screen_cannot_hide_instability():
    data = json.loads((ROOT / "report.json").read_text())
    row = data["rows"]["alternate"]
    row["checks"]["phonons"] = {"minimum_cm_inverse": -75}
    text = stability.conclusion(data, {"gamma": {}, "coherent": {}})
    assert "Hold the candidate" in text
    assert "No confirmed discovery" in text


def test_coherent_control_rejects_free_binary():
    rows = json.loads((ROOT / "report.json").read_text())["rows"]
    aln = rows["aln"]["checks"]["relax"]
    sic = rows["sic"]["checks"]["relax"]
    film = rows["alternate"]["checks"]["coherent"]
    with pytest.raises(ValueError, match="Mismatched coherent"):
        stability.coherent_excess(aln, sic, film)
    sic["geometry"]["cell"][:2] = aln["geometry"]["cell"][:2]
    expected = 1000 * (
        film["energy_per_atom"] - (5 * aln["energy_per_atom"] + sic["energy_per_atom"]) / 6
    )
    assert stability.coherent_excess(aln, sic, film)["excess_mev_atom"] == pytest.approx(expected)


def test_archived_supplement():
    from element import abinitio as d

    rows = json.loads((ROOT / "report.json").read_text())["rows"]
    supplement = json.loads((ROOT / "supplement.json").read_text())
    sic = d.result(ROOT / "sic/coherent")
    assert sic["energy_per_atom"] == pytest.approx(supplement["sic_control"]["energy_per_atom"])
    result = stability.coherent_excess(
        rows["aln"]["checks"]["relax"], sic, rows["alternate"]["checks"]["coherent"]
    )
    assert result == pytest.approx(supplement["coherent"]["alternate"])
    assert result["excess_mev_atom"] == pytest.approx(25.594, abs=0.001)
    for key in d.TARGETS:
        assert rows[key]["tensor"]["min_eigenvalue_gpa"] > 0
        assert rows[key]["tensor"]["status"] == "ok"
