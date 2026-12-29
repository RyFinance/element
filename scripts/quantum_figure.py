"""Create the offline study graphic from completed strained-cell records."""

import json
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "benchmarks/abinitio"


def data(folder):
    records = json.loads((folder / "report.json").read_text())["rows"]
    earlier = json.loads((folder.parent / "acoustic/screens.json").read_text())[1]["rows"]
    names = {"lead": "ABABAC-AAAASS", "peer": "ABABAC-SAAAAS", "alternate": "ABABAC-AAAASA"}
    result = []
    for k in ("alternate", "lead", "peer"):
        r = records[k]
        source = next(v for v in earlier if v["name"] == names[k])
        result.append(
            {
                "formula": source["formula"].translate(str.maketrans("25", "₂₅")),
                "code": names[k],
                "models": [
                    [source[m]["gain_pct"], source[m]["max_mismatch_pct"]] for m in ("chgnet", "mace")
                ]
                + [[r["gain_pct"], r["max_mismatch_pct"]]],
                "km": r["axial_km_s"],
                "excess": r["relax_competition"]["excess_mev_atom"],
                "layer": r["gain_over_series_pct"],
            }
        )
    return result


def diffraction(folder):
    """Ideal powder model. Retain the 00l subset to show overlaps and weak satellites."""
    from pymatgen.analysis.diffraction.xrd import XRDCalculator
    from pymatgen.core import Structure

    calc = XRDCalculator(wavelength="CuKa1")
    rows = json.loads((folder / "report.json").read_text())["rows"]
    result = {
        "wavelength_angstrom": calc.wavelength,
        "scope": "00l subset of ideal powder sticks, 4–90° in 2θ. Each pattern is normalized "
        "to its own strongest powder peak. These are not measured film intensities.",
        "patterns": {},
    }
    for key, stage in [
        ("alternate", "fine_cell"),
        ("alternate", "coherent"),
        ("lead", "coherent"),
        ("peer", "coherent"),
        ("aln", "relax"),
        ("sic", "relax"),
    ]:
        geom = rows[key]["checks"][stage]["geometry"]
        crystal = Structure(geom["cell"], geom["symbols"], geom["positions"], coords_are_cartesian=True)
        sticks = calc.get_pattern(crystal, two_theta_range=(4, 90))
        pattern = []
        for x, y, families in zip(sticks.x, sticks.y, sticks.hkls, strict=True):
            if len(families) != 1 or any(families[0]["hkl"][:-1]):
                continue
            pattern.append(
                {
                    "l": int(families[0]["hkl"][-1]),
                    "two_theta_deg": float(x),
                    "relative_intensity": float(y),
                }
            )
        result["patterns"][f"{key}/{stage}"] = pattern
    return result


if __name__ == "__main__":
    (FOLDER / "diffraction.json").write_text(json.dumps(diffraction(FOLDER), indent=2) + "\n")
    path = FOLDER / "comparison.html"
    template = path.with_suffix(".template").read_text()
    path.write_text(template.replace("__RECORDS__", json.dumps(data(FOLDER), ensure_ascii=False)))
