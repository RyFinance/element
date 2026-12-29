from element import assessment, spacer_review


def test_hold_until_controls_beat_mixture():
    r = dict(
        versus_best={k: dict(mass_saving_pct=-2) for k in ("axial", "beam")},
        reaction=dict(status="balanced", gap_mev_atom=30),
    )
    assert len(assessment.application_gate(r)["reasons"]) == 2
    r["versus_best"]["beam"]["mass_saving_pct"] = 5
    assert assessment.application_gate(r)["status"] == "hold"
    r["reaction"]["gap_mev_atom"] = -1
    assert assessment.application_gate(r)["status"] == "review"


def test_lattice_uncertainty():
    r = dict(within_acoustic_targets=True, max_mismatch_pct=0.47683, fine_mismatch_pct=0.48974)
    s = spacer_review.assess(r, {})
    assert s["status"] == "hold" and s["margin_pp"] < s["settings_shift_pp"]
