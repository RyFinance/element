"""Additional controls for the AlN spacer study. No inference from unfinished q points."""

import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import abinitio as d
from . import crystals as xt
from . import storage as st


def gamma_modes(text, natoms):
    """Rigid-translation projection in the Euclidean norm of QE displacement vectors."""
    modes = []
    lines = iter(text.splitlines())
    for line in lines:
        m = re.search(r"freq\s*\(\s*(\d+)\)\s*=.*?=\s*([-+.0-9]+)\s*\[cm-1\]", line)
        if not m:
            continue
        if int(m[1]) != len(modes) + 1:
            raise ValueError("Inconsistent mode numbers")
        raw = [next(lines, "").strip(" ()").split() for _ in range(natoms)]
        vectors = np.array(raw, dtype=float)
        if vectors.shape != (natoms, 6) or not np.isfinite(vectors).all():
            raise ValueError("Incomplete mode")
        norm = np.sum(vectors**2)
        if norm <= 0:
            raise ValueError("Zero eigenvector")
        overlap = natoms * np.sum(vectors.mean(axis=0) ** 2) / norm
        modes.append((float(m[2]), float(overlap)))
    if len(modes) != 3 * natoms:
        raise ValueError("Incomplete Gamma eigensystem")
    return modes


def gamma_analysis(text, corrected, natoms):
    original = gamma_modes(text, natoms)
    modes = gamma_modes(corrected, natoms)
    translations = [v for v, w in modes if w > 0.9999]
    if len(translations) != 3 or max(map(abs, translations)) > 0.01:
        raise ValueError("Expected three rigid translations at zero frequency")
    internal = [v for v, w in modes if w <= 0.9999]
    return {
        "raw_cm_inverse": [v for v, _ in original],
        "raw_translation_fraction": [w for _, w in original],
        "corrected_cm_inverse": [v for v, _ in modes],
        "translations_cm_inverse": translations,
        "lowest_internal_cm_inverse": min(internal),
        "negative_internal_modes": sum(v < 0 for v in internal),
    }


def gamma(key, dest):
    source = d.root(key) / "cutoff/element.dyn1"
    if not source.exists():
        return None
    text = source.read_text()
    if not text.rstrip().endswith("*" * 20):
        return None
    match = re.search(r"q\s*=\s*\(([^)]*)\)", text)
    if not match or list(map(float, match[1].split())) != [0.0] * 3:
        raise ValueError("Non-Gamma matrix")
    n = len(d.start_atoms(key))
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "element.dyn1").write_text(text)
        inp = "&input\n fildyn='element.dyn1', asr='crystal', filout='gamma.modes',\n/\n"
        result = subprocess.run(
            [str(st.home() / "qe-env/bin/dynmat.x")],
            input=inp,
            text=True,
            env=d.ENV,
            cwd=folder,
            capture_output=True,
            timeout=90,
            check=True,
        )
        if "JOB DONE." not in result.stdout:
            raise ValueError("Incomplete dynmat output")
        corrected = (folder / "gamma.modes").read_text()
        rec = gamma_analysis(text, corrected, n)
        dest.mkdir(exist_ok=True, parents=True)
        for name, data in [("dynmat.in", inp), ("element.dyn1", text), ("gamma.modes", corrected)]:
            (dest / name).write_text("\n".join(s.rstrip() for s in data.splitlines()) + "\n")
        return rec


def coherent_excess(aln, sic, film):
    """Energy against separate, equally constrained AlN and SiC, ignoring interfaces."""
    base = np.array(aln["geometry"]["cell"])[:2]
    for rec in (aln, sic, film):
        a = xt.atoms_from(rec["geometry"])
        if (
            rec["kind"] != "vc-relax"
            or rec["cutoff_ry"] != 46
            or rec["grid"] != list(d.mesh(a))
            or rec["fmax"] > 0.02
            or abs(rec["stress_gpa"][2]) > 0.2
            or not np.allclose(a.cell[:2], base, atol=1e-6, rtol=0)
        ):
            raise ValueError("Mismatched coherent reference or excessive residuals")
    if xt.composition(xt.atoms_from(aln["geometry"])) != {"Al": 1, "N": 1} or xt.composition(
        xt.atoms_from(sic["geometry"])
    ) != {"Si": 1, "C": 1}:
        raise ValueError("Wrong binary controls")
    a = xt.atoms_from(film["geometry"])
    c = xt.composition(a)
    if c != {"Al": c.get("N"), "N": c.get("Al"), "Si": c.get("C"), "C": c.get("Si")}:
        raise ValueError("Off the AlN-SiC composition line")
    x = c["Si"] / (c["Al"] + c["Si"])
    excess = film["energy_per_atom"] - ((1 - x) * aln["energy_per_atom"] + x * sic["energy_per_atom"])
    area = np.linalg.norm(np.cross(*base))
    return {
        "excess_mev_atom": 1000 * excess,
        "excess_j_m2_per_repeat": float(excess * len(a) * 16.02176634 / area),
        "repeat_nm": float(a.get_volume() / area / 10),
        "sic_fraction": x,
    }


def supplement(rows, folder):
    """Export independent Gamma and coherent controls outside the original 78 stages."""
    from . import quantum_study as study

    results = {"gamma": {}, "coherent": {}}
    for key in d.TARGETS:
        modes = gamma(key, folder / "gamma" / key)
        if modes:
            results["gamma"][key] = modes
    sic = study.check("sic", "coherent")
    if sic is not None:
        aln = rows["aln"]["checks"]["relax"]
        for k in study.PRIMARY:
            film = rows[k]["checks"].get("coherent")
            if film:
                results["coherent"][k] = coherent_excess(aln, sic, film)
        results["sic_control"] = sic
        for name in ("pw.in", "pw.out"):
            raw = (d.root("sic") / "coherent" / name).read_text()
            portable = raw.replace(str(st.home() / "archives"), "../../archives")
            if "/Users/" in portable or "/home/" in portable:
                raise ValueError("Local paths in reference")
            out = folder / "sic" / "coherent"
            out.mkdir(exist_ok=True, parents=True)
            (out / name).write_text(
                "\n".join(s.rstrip() for s in portable.splitlines()).rstrip() + "\n"
            )
    results.update(phonon_supplement(rows, folder))
    study.write(folder / "supplement.json", results)
    return results


def phonon_supplement(rows, folder):
    results = {}
    for label, relative in (("coarse", "acoustic.json"), ("refined", "refined/acoustic.json")):
        source = folder / "phonon-check" / relative
        if source.is_file():
            checks = json.loads(source.read_text())
            if not {"aln", "alternate"} <= checks.keys():
                raise ValueError("Incomplete acoustic comparison")
            for k, entry in checks.items():
                if "phonons" not in rows[k]["checks"] or not np.isclose(
                    entry["elastic_la_km_s"], rows[k]["axial_km_s"], rtol=1e-10, atol=0
                ):
                    raise ValueError("Incompatible study for phonon checks")
            results.setdefault("phonon_checks", {})[label] = checks["alternate"]
    return results


def conclusion(data, extra):
    rows = data["rows"]
    specimen = rows["alternate"]
    messages = [
        "# Al₅SiCN₅ · ABABAC-AAAASA",
        "",
        f"Completed {data['parsed']} of {data['planned']} study stages. Additional controls are counted separately.",
        "",
        "**No confirmed discovery.** Neither formation in the laboratory nor novelty has been demonstrated.",
        "",
    ]
    if "fine_mismatch_pct" in specimen and "gain_pct" in specimen.get("film", {}):
        messages.append(
            f"- Dense mismatch {specimen['fine_mismatch_pct']:.4f}%. Estimated constrained axial speed gain {specimen['film']['gain_pct']:.2f}%."
        )
    if "alternate" in extra["coherent"]:
        c = extra["coherent"]["alternate"]
        messages.append(
            f"- Excess energy {c['excess_mev_atom']:+.2f} meV/atom against separately constrained 5 AlN + SiC. This comparison omits interfaces."
        )
    if "alternate" in extra["gamma"]:
        g = extra["gamma"]["alternate"]
        messages.append(
            f"- Lowest internal Γ frequency after the translation sum rule {g['lowest_internal_cm_inverse']:.2f} cm⁻¹. No directional LO correction."
        )
    t = specimen.get("tensor")
    if t:
        messages.append(
            f"- Elastic fit residual {t['fit_residual']:.3%}. Minimum eigenvalue {t['min_eigenvalue_gpa']:.2f} GPa."
        )
    else:
        messages.append("- Full elastic check unavailable.")
    p = specimen["checks"].get("phonons")
    if p:
        messages.append(
            f"- Minimum on the initial grid and paths {p['minimum_cm_inverse'] + 0.0:.2f} cm⁻¹."
        )
    else:
        messages.append(
            "- Full phonon check unavailable. A Γ result cannot establish dynamical stability."
        )
    probes = extra.get("phonon_checks", {})
    for label, record in probes.items():
        minimum = record["near_gamma"]["minimum_cm_inverse"]
        corrected = record["sensitivity"]["all"]["minimum_cm_inverse"]
        gain = record.get("la_gain_pct")
        note = f"{gain:+.2f}%" if gain is not None else "withheld"
        messages.append(
            f"- {label.capitalize()} axial phonon speed gain {note}. Minimum near Γ "
            f"{minimum:.2f} cm⁻¹ with translation constraints and {corrected:.2f} cm⁻¹ with all sum rules."
        )
    messages.append("")
    if (
        (t and t["status"] != "ok")
        or (p and p["minimum_cm_inverse"] < -10)
        or extra["gamma"].get("alternate", {}).get("negative_internal_modes")
    ):
        messages.append(
            "Hold the candidate for investigation of a possible instability or failed elastic fit."
        )
    elif any(
        rec["near_gamma"]["minimum_cm_inverse"] < -10
        or any(probe["minimum_cm_inverse"] < -10 for probe in rec["sensitivity"].values())
        or rec["minimum_cm_inverse"] < -10
        or rec["constrained_sum_rules"]["minimum_cm_inverse"] < -10
        for rec in probes.values()
    ):
        messages.append(
            "**Hold for independent phonon validation.** Negative modes appear under at least one set of constraints. Test denser in-plane grids and tighter force convergence in both the candidate and controls before claiming dynamical stability."
        )
    elif not t or not p or not rows["aln"].get("tensor") or not rows["aln"]["checks"].get("phonons"):
        messages.append("The candidate or control stability checks are incomplete.")
    elif (
        rows["aln"]["tensor"]["status"] != "ok"
        or rows["aln"]["checks"]["phonons"]["minimum_cm_inverse"] < -10
    ):
        messages.append("Check the AlN reference before interpreting the comparison.")
    else:
        messages.append(
            "No large instability detected in this coarse screen. Check small negative modes, grid convergence, residuals and floating-point diagnostics independently."
        )
    messages += [
        "",
        "The disorder samples have a 2:1 AlN to SiC ratio. Their energy differences cannot establish preferred ordering at 5:1. See [individual checks](findings.md) for other compounds, missing stages and numerical limitations.",
    ]
    return "\n".join(messages) + "\n"


def package(folder):
    from . import quantum_study as study

    data = study.export(folder, logs=True)
    extra = supplement(data["rows"], folder)
    (folder / "decision.md").write_text(conclusion(data, extra))
    return data


if __name__ == "__main__":
    import argparse

    from . import quantum_study as study

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--sic-control",
        action="store_true",
        help="Run the additional coherent SiC relaxation if absent",
    )
    args = parser.parse_args()
    if args.sic_control and not study.check("sic", "coherent"):
        d.task("sic", "coherent")
    package(args.out)
    print((args.out / "decision.md").read_text())
