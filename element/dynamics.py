"""Local harmonic checks on a 2×2×2 periodic cell and strain-relaxed elastic response."""

import sys
from itertools import product

import numpy as np
from scipy.constants import atomic_mass, electron_volt, h, k

from . import crystals as xt
from . import physics
from . import storage as st


def mode_heat(frequencies, temperature):
    """Harmonic Cv in units of kB, zero-frequency limit included."""
    x = np.asarray(frequencies) * 1e12 * h / (temperature * k)
    return np.sinc(1j * x / (2 * np.pi)).real ** -2


def phonons(a, delta=0.01):
    """Central differences at commensurate q. ASE repeat order has z changing fastest."""
    n = len(a)
    supercell = a.repeat((2, 2, 2))
    supercell.calc = a.calc
    force_constants = np.zeros((8, 3 * n, 3 * n))
    for j in range(3 * n):
        for sign in (-1, 1):
            sample = supercell.copy()
            sample.calc = a.calc
            sample.positions[j // 3, j % 3] += sign * delta
            force_constants[:, :, j] -= sign * sample.get_forces().reshape(8, 3 * n) / (2 * delta)
    masses = np.repeat(a.get_masses(), 3)
    scale = np.sqrt(electron_volt / atomic_mass) * 1e-2 / (2 * np.pi)
    project = np.kron(np.eye(n) - np.ones((n, n)) / n, np.eye(3))
    grid = np.array(list(product((0, 1), repeat=3)))
    modes = []
    all_freq = []
    for index in grid:
        mat = np.einsum("i,ijk->jk", (-1.0) ** (grid @ index), force_constants)
        asym = np.linalg.norm(mat - mat.T) / max(np.linalg.norm(mat), 1.0e-12)
        mat = (mat + mat.T) / 2
        gamma = not index.any()
        if gamma:
            corrected = project @ mat @ project
            drift = np.linalg.norm(corrected - mat) / max(np.linalg.norm(mat), 1.0e-12)
            mat = corrected
        eigen = np.linalg.eigvalsh(mat / np.sqrt(np.outer(masses, masses)))
        freq = np.sign(eigen) * np.sqrt(abs(eigen)) * scale
        if gamma:
            freq = np.delete(freq, np.argsort(abs(freq))[:3])
        all_freq.extend(freq)
        modes.append(
            {"q": (index / 2).tolist(), "frequency_thz": freq.tolist(), "asymmetry": float(asym)}
        )
    low = float(min(all_freq))
    status = (
        "soft mode"
        if low < -0.1
        else "review"
        if low <= 0 or drift > 0.02 or max(m["asymmetry"] for m in modes) > 0.05
        else "sampled pass"
    )
    cv = {}
    if status == "sampled pass":
        for t in (100, 300, 600):
            cv[str(t)] = float(
                k * mode_heat(all_freq, t).sum() / (8 * atomic_mass * a.get_masses().sum())
            )
    return {
        "status": status,
        "min_thz": low,
        "delta_angstrom": delta,
        "gamma_projection": float(drift),
        "cv_j_kg_k": cv,
        "modes": modes,
        "scope": "Eight commensurate q points only, no polar nonanalytic term. Three Gamma translations omitted from Cv. No inference of full stability or conductivity.",
    }


def evaluate(result_id, model="chgnet"):
    r = st.result(result_id)
    if r["status"] != "converged" or not r.get("phase_method"):
        raise ValueError("Require a converged free cell")
    a = xt.atoms_from(st.material(r["relaxed_id"]))
    xt.validate(a, max_atoms=12)
    cfg = physics.DEFAULTS | {
        "calculator": model,
        "steps": 140,
        "eos": False,
        "fmax": 0.00025,
        "stress_tol": 0.01,
    }
    data = physics.evaluate(a, cfg)
    if data["status"] != "converged":
        raise ValueError(f"Failed to tighten relaxation for {result_id}")
    last = data["frames"][-1]
    b = a.copy()
    b.set_cell(last["cell"])
    b.positions = last["positions"]
    if not xt.matches(a, b):
        raise ValueError("Changed topology under tightening")
    b = physics._prepare(b, cfg)
    vibration = phonons(b)
    elastic = physics._elastic(b, relax=True)
    report = {
        "method": model + " lattice dynamics",
        "id": result_id,
        "settings": cfg,
        "calculator": data["calculator"],
        "geometry": st.geometry(b),
        "density": xt.density(b),
        "energy_ev_atom": last["energy_per_atom"],
        "phonons": vibration,
        "elastic": elastic,
        "status": "review",
        "summary": f"{model} · {vibration['status']} · relaxed elasticity {elastic['status']}",
    }
    if vibration["status"] == "sampled pass" and elastic["status"] == "ok":
        report["status"] = "sampled pass"
    st.register_check(r["relaxed_id"], report)
    return report


if __name__ == "__main__":
    for rid in sys.argv[2:]:
        report = evaluate(rid, sys.argv[1])
        print(
            rid,
            report["summary"],
            report["phonons"]["min_thz"],
            report["phonons"]["cv_j_kg_k"],
            report["elastic"].get("reason"),
            flush=True,
        )
