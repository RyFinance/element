"""Reference, conservation, convergence and numerical failure cases."""

import json

import numpy as np
import pytest
from ase import units
from ase.build import bulk

from element.physics import evaluate, fit_eos, identity, singlepoint


def test_eos_analytic_birch_murnaghan():
    # Third-order Eulerian finite strain energy, independent of ASE's fit implementation.
    v0, b0, derivative = 17.4, 0.70, 4.6
    v = v0 * np.linspace(0.95, 1.05, 9)
    strain = ((v0 / v) ** (2 / 3) - 1) / 2
    e = -4.8 + 4.5 * v0 * b0 * strain**2 * (1 + (derivative - 4) * strain)
    fit = fit_eos(v[::-1], e[::-1])
    assert fit["status"] == "ok", fit
    assert fit["volume0"] == pytest.approx(v0, abs=1e-6)
    assert fit["bulk_modulus"] == pytest.approx(0.70 * 160.2176634, rel=1e-6)
    assert fit["rmse"] < 1.0e-8


@pytest.mark.parametrize(
    "v,e",
    [
        ([1, 2, 3], [1, 2, 3]),
        ([1] * 10, [2] * 10),
        (np.arange(10, 19), np.arange(9)),
        (np.arange(10, 19), np.ones(9)),
        (np.arange(10, 19), [6, 5, 7, 1, 0, 5, 1, 7, 4]),
    ],
)
def test_reject_invalid_eos(v, e):
    fit = fit_eos(v, e)
    assert fit["status"] == "rejected" and fit["bulk_modulus"] is None
    assert fit["reason"]


def test_eos_nonfinite():
    with pytest.raises(ValueError):
        fit_eos([1, 2, 3], [1, np.nan, 3])


def test_energy_and_stress_units():
    assert 1 / units.GPa == pytest.approx(160.2176634, rel=1.0e-7)
    s = {"calculator": "emt"}
    a = bulk("Al", "fcc", a=4.1)
    ref = singlepoint(a, s)
    twice = singlepoint(a.repeat((2, 1, 1)), s)
    assert twice["energy"] == pytest.approx(2 * ref["energy"])
    assert twice["energy_per_atom"] == pytest.approx(ref["energy"])
    np.testing.assert_allclose(twice["stress"], ref["stress"], atol=1e-8)
    values = []
    for shift in (-1.0e-4, 1.0e-4):
        sample = a.copy()
        sample.set_cell(a.cell * np.cbrt(1 + shift), scale_atoms=True)
        values.append(singlepoint(sample, s)["energy"])
    derivative = (values[1] - values[0]) / (2.0e-4 * a.get_volume())
    assert np.trace(ref["stress"]) / 3 == pytest.approx(derivative * 160.2176634, rel=1.0e-4)


def test_stress_gate_and_iteration_limit():
    a = bulk("Al", "fcc", a=4.25)
    result = evaluate(a, dict(calculator="emt", steps=0))
    assert result["force_converged"] and not result["stress_converged"]
    assert result["status"] == "unconverged" and result["iterations"] == 0
    assert len(result["frames"]) == 1 and result["eos"] is None
    fixed = evaluate(a, dict(calculator="emt", steps=0, variable_cell=False, eos=False))
    assert fixed["status"] == "converged" and not fixed["stress_converged"]


@pytest.mark.parametrize("optimizer", ["FIRE", "BFGS"])
def test_fixed_atom_and_frames(optimizer):
    a = bulk("Al", "fcc", a=4.05, cubic=True)
    a.positions[1, 0] += 0.10
    original = a.positions.copy()
    frames = []
    opts = dict(calculator="emt", optimizer=optimizer, fixed=[1], variable_cell=False, eos=False)
    result = evaluate(a, opts, frames.append)
    assert result["status"] == "converged" and result["iterations"] > 0, result["warnings"]
    assert frames == result["frames"]
    assert frames[0]["energy"] > frames[-1]["energy"]
    assert frames[-1]["fmax"] <= result["settings"]["fmax"]
    for i, frame in enumerate(frames):
        assert frame["step"] == i
        np.testing.assert_array_equal(frame["positions"][1], original[1])
        np.testing.assert_array_equal(frame["cell"], a.cell.array)
    np.testing.assert_array_equal(a.positions, original)
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_control_signal_propagates():
    def callback(_):
        raise RuntimeError("stop")

    with pytest.raises(RuntimeError, match="stop"):
        evaluate(bulk("Al"), dict(calculator="emt"), callback)


def test_invalid_states():
    a = bulk("Al")
    wrong = evaluate(a, dict(calculator="tersoff"))
    assert wrong["status"] == "failed" and not wrong["frames"]
    overlap = a.repeat((2, 1, 1))
    overlap.positions[1] = overlap.positions[0] + overlap.cell[0]
    with pytest.raises(ValueError, match="overlap"):
        singlepoint(overlap, dict(calculator="emt"))
    with pytest.raises(ValueError):
        evaluate(a, dict(steps=-1))
    with pytest.raises(ValueError):
        identity(dict(calculator="emt", device="mps"))


@pytest.mark.parametrize(
    "calc,name,kind,a0,target",
    [
        ("emt", "Al", "fcc", 4.05, 79.4),
        ("tersoff", "Si", "diamond", 5.43, 99.2),
        ("chgnet", "Al", "fcc", 4.05, 79.4),
        ("chgnet", "Si", "diamond", 5.43, 99.2),
        ("chgnet", "MgO", "rocksalt", 4.212, 165.0),
    ],
)
def test_reference_solids(calc, name, kind, a0, target):
    """Broad unit and order-of-magnitude regression gate, not a validation claim."""
    a = bulk(name, kind, a=a0 * 1.015)
    result = evaluate(a, dict(calculator=calc, elastic=calc == "emt"))
    assert result["status"] == "converged", result["warnings"]
    final = result["frames"][-1]
    assert final["stress_max"] <= result["settings"]["stress_tol"]
    assert final["energy"] <= result["frames"][0]["energy"]
    fit = result["eos"]
    assert fit["status"] == "ok", fit
    # EMT fails to reproduce Al compressibility. Preserve the disagreement and
    # test the implementation against an independent calculation, not the target.
    if calc == "emt":
        from ase.calculators.emt import EMT
        from ase.eos import calculate_eos

        a.set_cell(final["cell"])
        a.positions = final["positions"]
        a.calc = EMT()
        _, _, b_sj = calculate_eos(a, eps=0.05, npoints=13).fit()
        assert fit["bulk_modulus"] == pytest.approx(b_sj / units.GPa, rel=0.01)
        assert fit["bulk_modulus"] < 0.55 * target
    else:
        assert fit["bulk_modulus"] == pytest.approx(target, rel=0.45)
    assert fit["volume0"] == pytest.approx(final["volume"], rel=0.01)
    if calc == "emt":
        elastic = result["elastic"]
        assert elastic["status"] == "ok" and elastic["positive_definite"]
        assert elastic["k_vrh"] == pytest.approx(fit["bulk_modulus"], rel=0.05)
        assert elastic["young_vrh"] > 0
    if calc == "chgnet":
        assert len(final["magmoms"]) == len(a)
        assert len(result["calculator"]["checkpoint_sha256"]) == 64
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_fixed_volume_ionic_response():
    from element.crystals import prototypes

    quartz = prototypes()["SiO2-quartz"]
    clamped = evaluate(quartz, {"relax_ions": False})
    relaxed = evaluate(quartz, {"relax_ions": True})
    assert clamped["status"] == relaxed["status"] == "converged"
    fixed_scan, ionic_scan = clamped["eos"], relaxed["eos"]
    assert fixed_scan["status"] == "ok"
    assert 140 < fixed_scan["bulk_modulus"] < 190
    assert ionic_scan["relax_ions"] and not fixed_scan["relax_ions"]
    assert len(ionic_scan["samples"]) == 9
    np.testing.assert_allclose(ionic_scan["volumes"], fixed_scan["volumes"], rtol=1.0e-6)
    assert all(x["frames"][-1]["fmax"] <= 0.005 for x in ionic_scan["samples"])
    # The relaxed crystal accommodates volume change by shifting its basis.
    assert np.ptp(ionic_scan["energies"]) < np.ptp(fixed_scan["energies"]) / 2
    if ionic_scan["status"] == "rejected":
        assert ionic_scan["bulk_modulus"] is None and ionic_scan["reason"]
    else:
        assert ionic_scan["bulk_modulus"] < 0.5 * fixed_scan["bulk_modulus"]


def test_failed_sample_stops_scan():
    a = bulk("Al", "fcc", a=4.05, cubic=True)
    a.positions[0, 0] += 0.03
    result = evaluate(a, dict(calculator="emt", steps=0, fmax=0.25, variable_cell=False))
    assert result["status"] == "converged"
    scan = result["eos"]
    assert scan["status"] == "rejected" and scan["bulk_modulus"] is None
    assert scan["samples"][0]["status"] == "unconverged"
    assert len(scan["samples"][0]["frames"]) == 1
