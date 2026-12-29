"""Conservative interpretation of the existing spacer experiment."""


def assess(row, reference):
    reasons = []
    if not row.get("within_acoustic_targets"):
        reasons.append("Original acoustic targets missed or incomplete")
    base = row.get("max_mismatch_pct")
    fine = row.get("fine_mismatch_pct")
    margin = shift = None
    if fine is None or base is None:
        reasons.append("Missing denser lattice check")
    else:
        margin = 0.5 - max(base, fine)
        shift = abs(base - fine)
        if margin <= shift:
            reasons.append("Lattice margin no larger than numerical shift")
    for field, label in (("fine", "Tighter settings"), ("film", "Constrained film")):
        if row.get(field, {}).get("gain_pct", -float("inf")) < 2:
            reasons.append(f"{label} gain below 2% or incomplete")
    mix = row.get("dense_competition", {})
    if not mix or mix.get("resolution_unverified"):
        reasons.append("Competing energies incomplete")
    if mix.get("excess_mev_atom", 0) > 0:
        reasons.append("Lower-energy competing mixture")
    for label, data in (("Candidate", row), ("AlN", reference)):
        if data.get("tensor", {}).get("status") != "ok":
            reasons.append(f"{label} tensor missing or rejected")
        if data.get("solver_review") or not data.get("residuals_ok"):
            reasons.append(f"{label} solver review needed")
        phonons = data.get("checks", {}).get("phonons")
        if not phonons or phonons.get("minimum_cm_inverse", -float("inf")) < -10:
            reasons.append(f"{label} vibrations missing or suspect")
    return dict(
        status="hold" if reasons else "review",
        reasons=reasons,
        margin_pp=margin,
        settings_shift_pp=shift,
        scope="Computational screen only",
    )
