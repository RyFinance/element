import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from ase import Atoms
from ase.io import write

from element import crystals as c
from element import sources, wbm


@pytest.mark.parametrize(
    "name,n,sg,rho",
    [
        ("Si-diamond", 2, 227, 2.329),
        ("MgO-rocksalt", 2, 225, 3.584),
        ("Al-fcc", 1, 225, 2.699),
        ("Mg-hcp", 2, 194, 1.737),
        ("Al2O3-corundum", 10, 167, 3.983),
        ("SiO2-quartz", 9, 154, 2.649),
    ],
)
def test_references(name, n, sg, rho):
    atoms = c.references()[name]
    body = c.describe(atoms)
    assert body["space_group_number"] == sg and len(atoms) == n
    assert body["density"] == pytest.approx(rho, abs=0.001)
    assert body["formula"] == name.split("-")[0]
    assert body["equivalent_atoms"] == list(map(int, body["equivalent_atoms"]))
    np.testing.assert_allclose(np.array(body["fractional"]) @ body["cell"], atoms.positions, atol=1e-12)
    copy = c.atoms_from(json.loads(json.dumps(body, allow_nan=False)))
    np.testing.assert_allclose(copy.positions, atoms.positions, atol=1e-12)
    if body["source"] == "COD":
        raw = next(
            c.read_structures(
                Path(__file__).resolve().parents[1] / "examples" / (body["source_id"] + ".cif")
            )
        )
        assert raw.info["sha256"] == body["sha256"]
        assert raw.info["version"] == body["version"]
        assert c.matches(raw, atoms)
        assert c.density(raw) == pytest.approx(body["reference"]["density"], abs=0.001)


def test_natural_mass_and_volume_conversion():
    a = c.references()["MgO-rocksalt"]
    assert sum(a.get_masses()) == pytest.approx(40.304, abs=1e-5)
    assert a.get_volume() == pytest.approx(4.2113**3 / 4)
    assert c.density(a) == pytest.approx(40.304 / (6.02214076e23 * 4.2113**3 * 1e-24 / 4), rel=1e-7)


def test_relabel_rotate_repeat_and_match():
    a = c.references()["Si-diamond"]
    b = a.repeat((2, 2, 1))[::-1]
    b.rotate(41, "z", rotate_cell=True)
    b.translate([1.0, 2.0, 3.0])
    assert c.matches(a, b)
    bank = c.prototypes()
    assert not c.matches(bank["MgO-rocksalt"], bank["MgO-zincblende"])
    assert c.matches(bank["MgO-rocksalt"], c.mutate(bank["MgO-rocksalt"], 77, 0.3))


@pytest.mark.parametrize(
    "file",
    ["a.cif", "POSCAR", "a.xyz", "a.extxyz", "a.json", "a.csv", "a.parquet", "a.element", "a.traj"],
)
def test_roundtrip(tmp_path, file):
    atoms = c.references()["SiO2-quartz"]
    original = atoms.positions.copy()
    path = tmp_path / file
    c.write_structure(atoms, path)
    (copy,) = list(c.read_structures(path))
    assert c.matches(atoms, copy)
    assert c.density(copy) == pytest.approx(c.density(atoms), rel=1e-7)
    np.testing.assert_array_equal(atoms.positions, original)
    np.testing.assert_allclose(
        copy.get_all_distances(mic=True), atoms.get_all_distances(mic=True), atol=2e-7
    )


def test_multiframe_and_unbounded_xyz(tmp_path):
    a = c.references()["Al-fcc"]
    out = tmp_path / "multi.traj"
    write(out, [a, c.mutate(a, 42)], format="traj")
    first, second = c.read_structures(out)
    assert not np.allclose(first.cell, second.cell)
    naked = tmp_path / "unsupported.xyz"
    naked.write_text("1\nNo lattice\nAl 0 0 0\n")
    with pytest.raises(ValueError, match="periodic"):
        list(c.read_structures(naked))


def test_reject_overlap_including_self_images_and_skew():
    a = Atoms("Si2", scaled_positions=[[0, 0, 0], [0.98, 0.98, 0.98]], cell=[4, 4, 4], pbc=True)
    with pytest.raises(ValueError, match="overlap"):
        c.validate(a)
    b = Atoms("Al", cell=[[5, 0, 0], [4.9, 0.9, 0], [0, 0, 5]], pbc=True)
    with pytest.raises(ValueError, match="overlap"):
        c.validate(b)
    b.cell[1, 1] *= -1
    with pytest.raises(ValueError, match="volume"):
        c.validate(b)
    a.positions[0, 0] = float("nan")
    with pytest.raises(ValueError, match="Nonfinite"):
        c.validate(a)


def test_ordered_sites_and_scope():
    for s in ("C", "Fe", "O", "Mg2Si"):
        with pytest.raises(ValueError, match="Unsupported"):
            c.validate(Atoms(s, cell=[4, 4, 4], pbc=True))
    a = c.references()["MgO-rocksalt"]
    a.info["occupancy"] = {"1": {"Mg": 0.5, "Al": 0.5}}
    with pytest.raises(ValueError, match="occupancy"):
        c.validate(a)


def test_prototype_compositions_and_seed_reproducibility():
    for label, atoms in c.prototypes().items():
        assert c.describe(atoms)["formula"] == label.split("-")[0]
        child = c.mutate(atoms, 10)
        assert child == c.mutate(atoms, 10)
        assert child != c.mutate(atoms, 11)
        assert child.info["parent"] == atoms.info["source_id"]
        assert "reference" not in child.info
    b = c.substitute(c.references()["Al-fcc"].repeat((2, 2, 2)), 0, "Mg")
    assert b.get_chemical_symbols() == ["Mg"] * 8


def test_offline_cache_rejects_changes_and_escapes(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        sources.download("cod", "../9005513", tmp_path)
    monkeypatch.delenv("MP_API_KEY", raising=False)
    with pytest.raises(ValueError, match="MP_API_KEY"):
        sources.download("mp", "mp-149", tmp_path)
    body = (Path(__file__).resolve().parents[1] / "examples" / "9005513.cif").read_bytes()
    partial = tmp_path / ".partial-9005513.cif"
    partial.write_bytes(body[:100])

    class Response:
        status_code = 206
        headers = {"Content-Range": f"bytes 100-{len(body) - 1}/{len(body)}"}

        def raise_for_status(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, chunk_size):
            yield body[100:]

    def get(url, headers, **kwargs):
        assert headers["Range"] == "bytes=100-"
        return Response()

    monkeypatch.setattr(sources.requests, "get", get)
    record = sources.download("cod", "9005513", tmp_path)
    assert record["checksum"] == hashlib.sha256(body).hexdigest()
    assert sources.download("cod", "9005513", tmp_path)["cached"]
    Path(record["path"]).write_bytes(body[:-1])
    with pytest.raises(ValueError, match="checksum"):
        sources.download("cod", "9005513", tmp_path)


def test_wbm_alignment_integral_grid_and_missing():
    ref = pd.DataFrame(
        {
            wbm.HULL: [0.0, 0.04, -0.1, -0.1],
            wbm.FORM: [-0.2, -0.9, -0.3, -0.3],
            "unique_prototype": [True, False, True, True],
        },
        index=["a", "b", "c", "d"],
    )
    pred = pd.Series({"c": 8.0, "a": -0.19999999, "b": -0.94})
    metrics = wbm.score(ref, pred)
    full = metrics["full_test_set"]
    assert [full[k] for k in ("TP", "FP", "TN", "FN")] == [1, 1, 0, 2]
    assert full["masked_outliers"] == 1 and full["raw_missing"] == 1
    assert full["MAE"] == pytest.approx(0.02)
    assert metrics["unique_prototypes"]["MAE"] == 0
    with pytest.raises(ValueError, match="Duplicate"):
        wbm.score(ref, pd.Series([0, 1], index=["a", "a"]))
