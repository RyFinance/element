"""Local calculators, ASE relaxation and clamped-ion material response.

Energies are extensive eV per simulation cell throughout the fit and optimizer.
Frame stresses use the ASE tension-positive convention and are exported in GPa.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import platform
import sys
import time
import warnings
from functools import cache
from importlib.metadata import distribution, version
from threading import Lock

import numpy as np
import psutil
from ase import Atoms, units
from ase.calculators.emt import EMT
from ase.calculators.tersoff import Tersoff, TersoffParameters
from ase.constraints import FixAtoms
from ase.eos import EquationOfState
from ase.filters import FrechetCellFilter
from ase.neighborlist import neighbor_list
from ase.optimize import BFGS, FIRE
from scipy.optimize import OptimizeWarning

from .crystals import validate

DEFAULTS = dict(
    calculator="chgnet",
    device="cpu",
    steps=80,
    fmax=0.03,
    stress_tol=0.2,
    variable_cell=True,
    optimizer="BFGS",
    fixed=[],
    eos=True,
    elastic=False,
    volume_span=0.05,
    volume_points=9,
    relax_ions=True,
)
# PRB 37, 6991 (1988). ASE's elemental silicon example.
_SI = dict(
    m=3.0,
    gamma=1.0,
    lambda3=1.3258,
    c=4.8381,
    d=2.0417,
    h=0.0,
    n=22.956,
    beta=0.33675,
    lambda2=1.3258,
    B=95.373,
    R=3.0,
    D=0.2,
    lambda1=3.2394,
    A=3264.7,
)
_DOMAINS = {"chgnet": ["Al", "Mg", "Si", "O", "B", "C", "N"], "tersoff": ["Si"], "emt": ["Al"]}
_LOAD_LOCK = Lock()


@cache
def _versions():
    return {k: version(k) for k in ("numpy", "scipy", "ase", "torch", "pymatgen", "chgnet")}


@cache
def _checkpoint():
    path = distribution("chgnet").locate_file(
        "chgnet/pretrained/0.3.0/chgnet_0.3.0_e29f68s314m37.pth.tar"
    )
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(settings: dict) -> dict:
    name = settings.get("calculator", "chgnet")
    device = settings.get("device", "cpu")
    if name not in _DOMAINS and name != "mace":
        raise ValueError(f"Unknown calculator {name!r}")
    devices = ["cpu", "mps"] if name == "chgnet" else ["cpu"]
    if device not in devices:
        raise ValueError(f"{name} cannot run on {device}")
    software = (
        _versions()
        if name != "mace"
        else {k: version(k) for k in ("ase", "torch", "numpy", "scipy", "mace-torch", "pymatgen")}
    )
    model = {
        "name": name,
        "version": software["ase"],
        "device": device,
        "hardware": devices,
        "elements": list(_DOMAINS["chgnet" if name == "mace" else name]),
        "domain": "small ordered periodic solids",
        "units": {
            "energy": "eV/cell",
            "energy_per_atom": "eV/atom",
            "positions": "Å",
            "forces": "eV/Å",
            "stress": "GPa",
            "volume": "Å³",
            "bulk_modulus": "GPa",
        },
        "computations": ["energy", "forces", "stress", "relaxation", "eos", "elastic"],
        "software": software.copy(),
        "kernel": "element.physics/2",
        "uncertainty": "uncalibrated",
        "kind": "empirical potential",
    }
    if name == "chgnet":
        model.update(
            version=software["chgnet"],
            checkpoint="0.3.0",
            checkpoint_sha256=_checkpoint(),
            kind="ML potential",
            training="Materials Project MPtrj GGA/GGA+U with MP2020 corrections",
            limitations="Reference crystals may overlap training. Transfer to unusual coordination is uncertain.",
        )
        model["units"]["magmoms"] = "μB/site"
        model["computations"].append("magmoms")
    elif name == "mace":
        from .mace_check import PIN

        model.update(
            version=software["mace-torch"],
            checkpoint="MACE-MP-0 small",
            checkpoint_sha256=PIN,
            kind="ML potential",
            training="MPtrj",
            limitations="CHGNet and MACE-MP share training data. CPU float64.",
        )
    elif name == "tersoff":
        model.update(
            parameters=_SI.copy(),
            training="Tersoff Si, Phys. Rev. B 37, 6991 (1988)",
            limitations="For elemental Si. Benchmark near the diamond structure. Short cutoff.",
        )
    else:
        model.update(
            parameters={"asap_cutoff": False},
            training="ASE effective medium theory metal parameters",
            limitations="Element uses EMT only for metallic Al.",
        )
    return model


@cache
def _model(device: str):
    import torch
    from chgnet.model.model import CHGNet

    if device == "mps" and not torch.backends.mps.is_available():
        raise RuntimeError("MPS is unavailable. Choose CPU explicitly.")
    # Inference for small cells is latency-bound. Avoid saturating all cores.
    torch.set_num_threads(1)
    with contextlib.redirect_stdout(io.StringIO()):
        model = CHGNet.load(model_name="0.3.0", use_device=device, verbose=False)
    if next(model.parameters()).device.type != device:
        raise RuntimeError("CHGNet selected a different device than requested")
    return model.eval()


def _calculator(name, device):
    if name == "mace":
        from .mace_check import calculator

        return calculator()
    if name == "emt":
        return EMT(asap_cutoff=False)
    if name == "tersoff":
        return Tersoff({("Si",) * 3: TersoffParameters(**_SI)})
    from chgnet.model.dynamics import CHGNetCalculator

    # Cache read-only model weights. ASE's mutable result cache is per evaluation.
    with _LOAD_LOCK:
        model = _model(device)
        with contextlib.redirect_stdout(io.StringIO()):
            return CHGNetCalculator(
                model=model, use_device=device, stress_weight=units.GPa, on_isolated_atoms="error"
            )


def _geometry(a: Atoms):
    validate(a)
    if not 3.0 < a.get_volume() / len(a) < 150:
        raise ValueError("Cell collapsed or too dilute")
    if isinstance(a.calc, Tersoff):
        centers = neighbor_list("i", a, _SI["R"] + _SI["D"])
        if len(np.unique(centers)) != len(a):
            raise ValueError("Isolated site beyond Tersoff cutoff")


def _prepare(atoms, s):
    model = identity(s)
    if not set(atoms.get_chemical_symbols()) <= set(model["elements"]):
        raise ValueError(f"{model['name']} supports {model['elements']} in this laboratory")
    if atoms.constraints:
        raise ValueError("Specify fixed site indices explicitly in the simulation settings")
    fixed = s["fixed"]
    if any(type(i) is not int or not 0 <= i < len(atoms) for i in fixed) or len(set(fixed)) != len(
        fixed
    ):
        raise ValueError("Fixed atom indices must be distinct, zero-based and within this cell")
    a = atoms.copy()
    _geometry(a)
    if fixed:
        a.set_constraint(FixAtoms(indices=fixed))
    a.calc = _calculator(s["calculator"], s["device"])
    if isinstance(a.calc, Tersoff):
        _geometry(a)
    return a


def _frame(a, step):
    energy = float(a.get_potential_energy())
    forces = a.get_forces(apply_constraint=False)
    stress = a.get_stress(voigt=False) / units.GPa
    magmoms = a.calc.results.get("magmoms")
    for values in (energy, forces, stress, magmoms):
        if values is not None and not np.isfinite(values).all():
            raise FloatingPointError("Nonfinite energy, force, stress or magnetic moment")
    return {
        "step": step,
        "positions": a.positions.tolist(),
        "cell": a.cell.array.tolist(),
        "volume": float(a.get_volume()),
        "energy": energy,
        "energy_per_atom": energy / len(a),
        "forces": forces.tolist(),
        "fmax": float(np.linalg.norm(a.get_forces(), axis=1).max()),
        "stress": stress.tolist(),
        "stress_max": float(np.max(np.abs(stress))),
        "magmoms": np.asarray(magmoms).tolist() if magmoms is not None else None,
    }


def singlepoint(atoms: Atoms, settings: dict) -> dict:
    """Return the unconstrained force array and the largest *free* force norm."""
    return _frame(_prepare(atoms, DEFAULTS | settings), 0)


def fit_eos(volumes, energies) -> dict:
    """Third-order Birch–Murnaghan with alternate model and inner-window checks."""
    v, e = np.asarray(volumes, dtype=float), np.asarray(energies, dtype=float)
    if v.ndim != 1 or e.shape != v.shape or not np.isfinite([v, e]).all():
        raise ValueError("Expected paired finite 1D energy and volume samples")
    order = np.argsort(v)
    v, e = v[order], e[order]
    out = {
        "status": "rejected",
        "bulk_modulus": None,
        "volumes": v.tolist(),
        "energies": e.tolist(),
        "method": "ASE birchmurnaghan",
        "sensitivity_gpa": None,
        "uncertainty": "uncalibrated; sensitivity reflects numerical settings only",
    }

    def fit(x, y, form):
        eos = EquationOfState(x, y, eos=form)
        v0, e0, b = map(float, eos.fit(warn=False))
        yfit = eos.func(x, *eos.eos_parameters)
        if not np.isfinite(yfit).all() or not np.isfinite([v0, e0, b]).all():
            raise ValueError("Nonfinite equation of state")
        if not x[0] < v0 < x[-1] or not 0.5 < b / units.GPa < 600:
            raise ValueError("Unbracketed minimum or implausible modulus for this domain")
        return v0, e0, b / units.GPa, yfit

    try:
        if len(v) < 7 or (v <= 0).any() or (np.diff(v) <= 0).any():
            raise ValueError("Need ≥7 distinct positive volumes")
        if not 2 <= np.argmin(e) <= len(v) - 3 or np.ptp(e) < 1e-6:
            raise ValueError("Insufficient energy signal or minimum lacks two samples on either side")
        with warnings.catch_warnings(), np.errstate(all="raise"):
            warnings.simplefilter("error", OptimizeWarning)
            v0, e0, b, yfit = fit(v, e, "birchmurnaghan")
            alt = fit(v, e, "vinet")[2]
            inner = fit(v[1:-1], e[1:-1], "birchmurnaghan")[2]
        rmse = float(np.sqrt(np.mean((yfit - e) ** 2)))
        sensitivity = max(abs(alt - b), abs(inner - b))
        out.update(
            volume0=v0,
            energy0=e0,
            rmse=rmse,
            fitted=yfit.tolist(),
            vinet_gpa=alt,
            inner_gpa=inner,
            sensitivity_gpa=sensitivity,
            relative_rmse=float(rmse / np.ptp(e)),
        )
        if rmse / np.ptp(e) > 0.025 or sensitivity / b > 0.20:
            raise ValueError(
                "Residual exceeds 2.5% of energy range or model/window sensitivity exceeds 20%"
            )
        out.update(status="ok", bulk_modulus=b)
    except (ArithmeticError, ValueError, RuntimeError, OptimizeWarning, np.linalg.LinAlgError) as error:
        out["reason"] = str(error)
    return out


def _strained(a, deformation):
    sample = a.copy()
    sample.set_constraint()
    sample.set_cell(a.cell.array @ deformation.T, scale_atoms=True)
    sample.calc = a.calc
    _geometry(sample)
    return sample


def _scan(a, s):
    """Start each volume independently from the same relaxed geometry."""
    relax = bool(s["relax_ions"] and not s["fixed"])
    limit = min(80, s["steps"])
    tol = min(0.005, s["fmax"])
    scan = {
        "status": "rejected",
        "bulk_modulus": None,
        "sensitivity_gpa": None,
        "volumes": [],
        "energies": [],
        "samples": [],
        "relax_ions": relax,
        "response": (
            "isotropic dilation, reoptimized internal coordinates"
            if relax
            else "isotropic dilation, fixed fractional coordinates"
        ),
        "optimizer": "BFGS" if relax else None,
        "force_tolerance": tol if relax else None,
        "step_cap": limit if relax else None,
    }
    try:
        for shift in np.linspace(-s["volume_span"], s["volume_span"], s["volume_points"]):
            sample = _strained(a, np.eye(3) * np.cbrt(1 + shift))
            optimizer = BFGS(sample, logfile=None, maxstep=0.08) if relax else None
            record = {"shift": float(shift), "status": "running", "frames": []}
            scan["samples"].append(record)
            for step in range(limit + 1):
                if step:
                    optimizer.step()
                    _geometry(sample)
                frame = _frame(sample, step)
                record["frames"].append(frame)
                if (
                    frame["fmax"] > 100
                    or frame["energy_per_atom"] > record["frames"][0]["energy_per_atom"] + 2
                ):
                    raise FloatingPointError("Diverging volume-constrained relaxation")
                if not relax or frame["fmax"] <= tol:
                    break
            else:
                record["status"] = "unconverged"
                raise ValueError(f"Internal sites failed to converge at volume change {shift:+.2%}")
            record["status"] = "converged" if relax else "clamped"
            scan["volumes"].append(frame["volume"])
            scan["energies"].append(frame["energy"])
    except (ArithmeticError, ValueError, RuntimeError, np.linalg.LinAlgError) as error:
        if scan["samples"] and scan["samples"][-1]["status"] == "running":
            scan["samples"][-1]["status"] = "failed"
        return scan | {"reason": str(error)}
    return scan | fit_eos(scan["volumes"], scan["energies"])


def _elastic(a, *, relax=False):
    """Stress response to symmetric infinitesimal strains, engineering shear."""
    from ase.stress import voigt_6_to_full_3x3_strain
    from pymatgen.analysis.elasticity.elastic import ElasticTensor

    raw, samples = [], []
    for h in (0.005, 0.0025):
        columns = []
        for strain in np.eye(6) * h:
            stresses = []
            for direction in [-1, 1]:
                vector = direction * strain
                sample = _strained(a, voigt_6_to_full_3x3_strain(vector))
                if relax:
                    optimizer = BFGS(sample, logfile=None, maxstep=0.05)
                    if not optimizer.run(fmax=0.00025, steps=80):
                        return {
                            "status": "rejected",
                            "reason": "Strain relaxation failed",
                            "samples": samples,
                        }
                    _geometry(sample)
                stress = sample.get_stress() / units.GPa
                if not np.isfinite(stress).all():
                    raise FloatingPointError("Nonfinite elastic stress")
                samples.append({"strain": vector.tolist(), "stress": stress.tolist()})
                stresses.append(stress)
            columns.append((stresses[1] - stresses[0]) / (2 * h))
        raw.append(np.array(columns).T)
    c = (raw[1] + raw[1].T) * 0.5
    scale = max(float(np.linalg.norm(c)), 1.0e-8)
    asym = float(np.linalg.norm(raw[1] - raw[1].T) / scale)
    sensitivity = float(np.linalg.norm(raw[1] - raw[0]) / scale)
    eigen = np.linalg.eigvalsh(c)
    out = {
        "status": "rejected",
        "response": ("relaxed-ion" if relax else "experimental clamped-ion")
        + " central stress differences",
        "voigt_order": ["xx", "yy", "zz", "yz", "xz", "xy"],
        "units": "GPa",
        "samples": samples,
        "stiffness": c.tolist(),
        "eigenvalues": eigen.tolist(),
        "relative_asymmetry": asym,
        "relative_sensitivity": sensitivity,
    }
    if max(asym, sensitivity) > 0.10:
        return out | {"reason": "Large strain-step sensitivity or asymmetric stiffness"}
    if eigen[0] <= 0:
        return out | {"reason": "Stiffness tensor not positive definite", "positive_definite": False}
    if eigen[0] < 1:
        return out | {"reason": "Nearly singular stiffness"}
    tensor = ElasticTensor.from_voigt(c)
    moduli = {
        key: float(getattr(tensor, key))
        for key in [
            "k_voigt",
            "k_reuss",
            "k_vrh",
            "g_voigt",
            "g_reuss",
            "g_vrh",
            "universal_anisotropy",
        ]
    }
    k, g = moduli["k_vrh"], moduli["g_vrh"]
    return (
        out | moduli | {"status": "ok", "positive_definite": True, "young_vrh": 9 * k * g / (3 * k + g)}
    )


def evaluate(atoms: Atoms, settings: dict, progress=None) -> dict:
    """Relax a copy and sample selected properties only on force convergence.

    A progress callback can persist a frame and interrupt the experiment by
    raising an exception. It executes outside calculator exception handling.
    """
    start = time.perf_counter()
    s = DEFAULTS | settings
    frames, notes = [], []
    result = {
        "status": "failed",
        "frames": frames,
        "warnings": notes,
        "settings": s,
        "eos": None,
        "elastic": None,
        "calculator": identity(s),
        "iterations": 0,
        "hardware": {
            "machine": platform.machine(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "device": s["device"],
        },
    }
    algos = {"FIRE": FIRE, "BFGS": BFGS}
    if s["optimizer"] not in algos or type(s["steps"]) is not int or not 0 <= s["steps"] <= 5000:
        raise ValueError("Use BFGS or FIRE and 0 to 5000 optimization steps")
    if not (0 < s["fmax"] <= 1 and 0 < s["stress_tol"] <= 10):
        raise ValueError("Force and stress tolerances must be positive and ≤1 eV/Å and ≤10 GPa")
    n = s["volume_points"]
    if type(n) is not int or not (7 <= n <= 31 and n % 2 == 1 and 0.01 <= s["volume_span"] <= 0.1):
        raise ValueError("Choose an odd 7–31 volume count and a 0.01–0.10 volume span")
    with warnings.catch_warnings(record=True) as messages:
        try:
            a = _prepare(atoms, s)
            target = FrechetCellFilter(a) if s["variable_cell"] else a
            optimizer = algos[s["optimizer"]](target, logfile=None, maxstep=0.10)
            if s["fixed"]:
                notes.append(
                    "Forces include constrained atoms. fmax excludes them. Fixed sites follow cell strain."
                )
            for step in range(s["steps"] + 1):
                if step:
                    optimizer.step()
                    _geometry(a)
                frame = _frame(a, step)
                frames.append(frame)
                result["iterations"] = step
                if progress is not None:
                    try:
                        progress(frame)
                    except Exception as error:
                        raise _Interrupted(error) from error
                if frame["energy_per_atom"] > frames[0]["energy_per_atom"] + 2 or frame["fmax"] > 100:
                    raise FloatingPointError("Diverging energy or force")
                force_ok = frame["fmax"] <= s["fmax"]
                stress_ok = frame["stress_max"] <= s["stress_tol"]
                result.update(force_converged=force_ok, stress_converged=stress_ok)
                if force_ok and (stress_ok or not s["variable_cell"]):
                    result["status"] = "converged"
                    break
            else:
                result["status"] = "unconverged"
                notes.append("Iteration limit reached before convergence. Property scans skipped.")
            if result["status"] == "converged":
                if not stress_ok:
                    notes.append("Fixed cell retains stress above tolerance.")
                if s["eos"]:
                    if s["fixed"] and s["relax_ions"]:
                        notes.append("Fixed sites requested. EOS keeps fractional positions clamped.")
                    result["eos"] = _scan(a, s)
                    if result["eos"]["status"] != "ok":
                        notes.append(result["eos"]["reason"])
                if s["elastic"]:
                    if frame["stress_max"] > 0.25 or s["fixed"]:
                        result["elastic"] = {
                            "status": "rejected",
                            "reason": "Requires free sites and stress ≤0.25 GPa",
                        }
                    else:
                        result["elastic"] = _elastic(a)
                    if result["elastic"]["status"] != "ok":
                        notes.append(result["elastic"]["reason"])
        except _Interrupted as interrupt:
            raise interrupt.args[0] from None
        except Exception as error:
            result["status"] = "failed"
            notes.append(f"{type(error).__name__}: {error}")
        notes.extend(dict.fromkeys(str(m.message) for m in messages))
    result["elapsed"] = time.perf_counter() - start
    return result


class _Interrupted(Exception):
    pass


def doctor(benchmark=False):
    import torch
    from ase.build import bulk

    available = torch.backends.mps.is_available()
    out = {
        "architecture": platform.machine(),
        "platform": platform.platform(),
        "python": sys.version,
        "logical_cores": os.cpu_count(),
        "memory_bytes": psutil.virtual_memory().total,
        "available_bytes": psutil.virtual_memory().available,
        "mps": available,
        "software": _versions().copy(),
        "calculators": {k: identity({"calculator": k}) for k in _DOMAINS},
        "benchmark": {},
    }
    if benchmark:
        for device in ["cpu"] + (["mps"] if available else []):
            settings = {"calculator": "chgnet", "device": device}
            try:
                cases = [bulk("Si", "diamond", a=a) for a in (5.40, 5.43, 5.46)]
                singlepoint(cases[0], settings)
                before = time.perf_counter()
                cpu = time.process_time()
                frames = [singlepoint(a, settings) for a in cases]
                if device == "mps":
                    torch.mps.synchronize()
                elapsed = time.perf_counter() - before
                out["benchmark"][device] = {
                    "method": "Three warm CHGNet single points on 2-atom diamond Si at 5.40, 5.43, 5.46 Å",
                    "seconds": elapsed,
                    "cpu_seconds": time.process_time() - cpu,
                    "structures_per_second": len(cases) / elapsed,
                    "energies_per_atom": [f["energy_per_atom"] for f in frames],
                    "rss_bytes": psutil.Process().memory_info().rss,
                    "mps_allocated_bytes": torch.mps.current_allocated_memory()
                    if device == "mps"
                    else None,
                }
            except Exception as error:
                out["benchmark"][device] = {"error": f"{type(error).__name__}: {error}"}
    return out
