"""Ordered trials along the MgAl2O4–Mg2SiO4 join. Separate from the benchmark pool."""

from itertools import permutations, product

import numpy as np
import spglib
from ase.spacegroup import crystal

from . import crystals as xt
from . import storage as st

SPINEL = "MgAl2O4-spinel"
OLIVINE = "Mg2SiO4-forsterite"
ALUMINA = "Al2O3-corundum"


def forsterite():
    # Baur (1972), American Mineralogist 57, 709–731. COD 9000267 r291269.
    # Convert the tabulated Pbnm axes to ASE's standard Pnma setting (b,c,a).
    sites = [
        (0.0945, 0.4078, 0.25),
        (0, 0, 0),
        (0.0056, 0.2632, 0.75),
        (0.2499, 0.0907, 0.75),
        (0.2832, 0.0578, 0.25),
        (0.2312, 0.3370, 0.4707),
    ]
    a = crystal(
        ["Si", "Mg", "Mg", "O", "O", "O"],
        [(y, z, x) for x, y, z in sites],
        spacegroup=62,
        cellpar=[10.19, 5.85, 4.79, 90, 90, 90],
    )
    a.info = {
        "source": "COD",
        "source_id": "9000267",
        "version": "291269",
        "methodology": "Theoretical forsterite, Baur (1972), axes b,c,a",
        "sha256": "41beb45bc87cb831edd6d7da1c6cacceaabfb39a7466a7df8df1f57ffbd0c376",
    }
    return a


def controls():
    pool = xt.prototypes()
    return {SPINEL: pool[SPINEL], OLIVINE: forsterite(), ALUMINA: pool[ALUMINA]}


def variants(parent, doubled=False):
    """Enumerate one formal charge-balanced pair, including tetrahedral Si in spinel."""
    a = parent.repeat((2, 1, 1)) if doubled else parent
    mg = [s.index for s in a if s.symbol == "Mg"]
    al = [s.index for s in a if s.symbol == "Al"]
    si = [s.index for s in a if s.symbol == "Si"]
    if si:
        changes = ({i: "Al", j: "Al"} for i, j in product(mg, si))
    else:
        changes = (
            {i: "Mg", j: "Si"} if k is None else {i: "Mg", j: "Mg", k: "Si"}
            for i, j in permutations(al, 2)
            for k in [None, *mg]
            if k is None or i < j
        )
    # Map edits through all parent symmetries before expensive geometry comparisons.
    frac = a.get_scaled_positions()
    group = spglib.get_symmetry((a.cell.array, frac, a.numbers), symprec=xt.SYMPREC)
    permutations_by_site = []
    for rotation, shift in zip(group["rotations"], group["translations"]):
        delta = (frac @ rotation.T + shift)[:, None, :] - frac
        distances = np.linalg.norm((delta - np.rint(delta)) @ a.cell.array, axis=-1)
        permutations_by_site.append(distances.argmin(axis=1))
    seen = set()
    for edits in changes:
        key = min(tuple(sorted((int(p[i]), v) for i, v in edits.items())) for p in permutations_by_site)
        if key in seen:
            continue
        seen.add(key)
        child = a.copy()
        for site, symbol in edits.items():
            child[site].symbol = symbol
        xt.validate(child)
        child.info = {
            "source": "Element",
            "version": "1",
            "parent": parent.info["source_id"],
            "methodology": "Ordered Mg + Si ↔ 2 Al, formal charge balance",
            "mutation": {
                "repeat": [2 if doubled else 1, 1, 1],
                "sites": {str(i): v for i, v in edits.items()},
            },
        }
        yield child


def prepare(family):
    parents = controls()
    records = {
        k: st.save(a, k, "reference" if k == ALUMINA else "generated", a.info)
        for k, a in parents.items()
    }
    parent = OLIVINE if family == "olivine" else SPINEL
    candidates = []
    for n, a in enumerate(variants(parents[parent], family == "spinel_2x"), 1):
        r = st.save(a, f"{family} · pair {n}", "generated", a.info, records[parent]["id"])
        candidates.append({k: r[k] for k in ("id", "name", "formula", "space_group", "mutation")})
    return {
        "controls": {k: v["id"] for k, v in records.items()},
        "candidates": candidates,
        "scope": "Ordered trials only. Parent symmetry reduces repeats. No novelty inference.",
    }
