"""Ordered, fully periodic ceramic and elemental structures. Lengths in Å, densities in g/cm³."""

import csv
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np
import spglib
from ase import Atoms
from ase.build import bulk
from ase.data import atomic_masses, covalent_radii
from ase.geometry import minkowski_reduce
from ase.io import iread, write
from ase.spacegroup import crystal
from scipy.constants import atomic_mass

LEGACY = ("Mg", "Al", "Si", "O")
ELEMENTS = LEGACY + ("B", "C", "N")
SYMPREC = 0.01
MATCH = dict(ltol=0.10, stol=0.15, angle_tol=3.0, scale=True, primitive_cell=True)
COD_DIGESTS = {
    "9005017": "0a3b264cd99a4f78729cb77191fe326b460d3da5c26eb1a90452bc79c5b7e48e",
    "9005513": "d3458a2d5978e94975d8bab81e91a4b827537c90926eeed7f4e269b13ae1a600",
    "9009678": "4b6b50d0e4b16ba6169b957c75f41d8505211a990e3e4844d8575f4eb9664597",
}
META = (
    "source",
    "source_id",
    "version",
    "reference",
    "sha256",
    "methodology",
    "parent",
    "mutation",
    "doi",
)


def density(atoms: Atoms) -> float:
    """Natural isotopic composition, using ASE atomic masses and SciPy CODATA u."""
    return float(atomic_masses[atoms.numbers].sum() * atomic_mass * 1e27 / atoms.get_volume())


def composition(atoms: Atoms) -> dict:
    counts = Counter(atoms.get_chemical_symbols())
    divisor = math.gcd(*counts.values())
    return {k: counts[k] // divisor for k in ELEMENTS if k in counts}


def _distances(atoms):
    # Pair MIC alone misses self-images in small or skew primitive lattices.
    cell, _ = minkowski_reduce(atoms.cell)
    shortest = np.linalg.norm(cell, axis=1).min()
    distances = atoms.get_all_distances(mic=True)
    np.fill_diagonal(distances, shortest)
    return distances


def validate(atoms: Atoms, max_atoms=64):
    if not 1 <= len(atoms) <= max_atoms:
        raise ValueError(f"Expected 1–{max_atoms} ordered sites")
    if not atoms.pbc.all():
        raise ValueError("A crystal requires three periodic axes and explicit lattice vectors")
    if not np.isfinite(atoms.cell).all() or not np.isfinite(atoms.positions).all():
        raise ValueError("Nonfinite lattice or coordinates")
    if np.linalg.det(atoms.cell) <= 1e-5 or np.linalg.cond(atoms.cell) > 50:
        raise ValueError("Degenerate or left-handed cell, expected a positive volume")
    if atoms.cell.lengths().max() > 100 or np.abs(atoms.positions).max() > 1e4:
        raise ValueError("Geometry exceeds the small-cell domain")
    symbols = set(atoms.get_chemical_symbols())
    legacy = symbols <= set(LEGACY) and symbols not in ({"O"}, {"Mg", "Si"})
    ceramic = (
        symbols <= {"Al", "Si", "B", "C", "N"} and symbols & {"C", "N"} and symbols & {"Al", "Si", "B"}
    )
    if not (legacy or ceramic):
        raise ValueError("Unsupported composition for the ordered solids library")
    if not np.allclose(atoms.get_masses(), atomic_masses[atoms.numbers], rtol=1e-7):
        raise ValueError("Isotope-specific or custom masses are unsupported")
    for occ in atoms.info.get("occupancy", {}).values():
        if len(occ) != 1 or not math.isclose(float(next(iter(occ.values()))), 1.0, abs_tol=1e-6):
            raise ValueError("Partial or mixed site occupancy is unsupported")
    if not 0.2 <= density(atoms) <= 8:
        raise ValueError("Implausible density for this research domain (0.2–8 g/cm³)")
    radii = covalent_radii[atoms.numbers]
    if np.any(_distances(atoms) < 0.62 * np.add.outer(radii, radii)):
        raise ValueError("Atomic overlap at periodic minimum image or self-image")


def _symmetry(atoms, symprec):
    if not np.isfinite(symprec) or not 0 < symprec <= 0.5:
        raise ValueError("Symmetry tolerance must be in (0, 0.5] Å")
    dataset = spglib.get_symmetry_dataset(
        (atoms.cell.array, atoms.get_scaled_positions(), atoms.numbers), symprec=symprec
    )
    if dataset is None:
        raise ValueError("Unable to determine symmetry for these coordinates")
    return dataset


def describe(atoms: Atoms, symprec: float = SYMPREC) -> dict:
    validate(atoms)
    dataset = _symmetry(atoms, symprec)
    system = next(
        name
        for upper, name in (
            (2, "triclinic"),
            (15, "monoclinic"),
            (74, "orthorhombic"),
            (142, "tetragonal"),
            (167, "trigonal"),
            (194, "hexagonal"),
            (230, "cubic"),
        )
        if dataset.number <= upper
    )
    counts = composition(atoms)
    info = {k: atoms.info[k] for k in META if k in atoms.info}
    return dict(
        symbols=atoms.get_chemical_symbols(),
        positions=atoms.positions.tolist(),
        fractional=atoms.get_scaled_positions(wrap=False).tolist(),
        cell=atoms.cell.tolist(),
        pbc=atoms.pbc.tolist(),
        lengths=atoms.cell.lengths().tolist(),
        angles=atoms.cell.angles().tolist(),
        volume=float(atoms.get_volume()),
        density=density(atoms),
        composition=counts,
        formula="".join(k + (str(v) if v > 1 else "") for k, v in counts.items()),
        crystal_system=system,
        space_group=dataset.international,
        space_group_number=int(dataset.number),
        equivalent_atoms=dataset.equivalent_atoms.tolist(),
        wyckoffs=list(dataset.wyckoffs),
        symmetry_tolerance=symprec,
        min_distance=float(_distances(atoms).min()),
        n_atoms=len(atoms),
        info=info,
        **info,
    )


def atoms_from(data: dict) -> Atoms:
    coords = (
        {"positions": data["positions"]}
        if "positions" in data
        else {"scaled_positions": data["fractional"]}
    )
    info = {key: data.get("info", {})[key] for key in META if key in data.get("info", {})}
    info.update({key: data[key] for key in META if key in data})
    atoms = Atoms(data["symbols"], cell=data["cell"], pbc=data.get("pbc", True), info=info, **coords)
    validate(atoms)
    return atoms


def matches(a: Atoms, b: Atoms, **tolerances) -> bool:
    from pymatgen.analysis.structure_matcher import StructureMatcher
    from pymatgen.core import Structure

    if composition(a) != composition(b):
        return False

    def convert(x):
        return Structure(x.cell.array, x.get_chemical_symbols(), x.get_scaled_positions())

    return bool(StructureMatcher(**(MATCH | tolerances)).fit(convert(a), convert(b), symmetric=True))


def references() -> dict[str, Atoms]:
    refs = {}

    def register(name, atoms, source, source_id, version, **values):
        atoms.info = dict(
            source=source,
            source_id=source_id,
            version=version,
            reference=values,
            methodology="Reconstructed ordered crystal from tabulated crystallography",
        )
        if source_id in COD_DIGESTS:
            atoms.info.update(sha256=COD_DIGESTS[source_id], doi=values["doi"])
        refs[name] = atoms

    def web(name, atoms, element, **values):
        register(
            name,
            atoms,
            "WebElements",
            f"https://www.webelements.com/{element}/crystal_structure.html",
            "snapshot 2026-12",
            conditions="Tabulated lattice parameters, conditions unspecified",
            **values,
        )

    benchmark = "https://arxiv.org/pdf/1610.00775#page=7 (Table II, experimental column, GPa)"
    web(
        "Si-diamond",
        bulk("Si", "diamond", a=5.4309),
        "silicon",
        a=5.4309,
        bulk_modulus=99.2,
        bulk_source=benchmark,
    )
    web(
        "Al-fcc",
        bulk("Al", "fcc", a=4.0495),
        "aluminium",
        a=4.0495,
        bulk_modulus=79.4,
        bulk_source=benchmark,
    )
    web("Mg-hcp", bulk("Mg", "hcp", a=3.2094, c=5.2108), "magnesium", a=3.2094, c=5.2108)
    register(
        "MgO-rocksalt",
        bulk("MgO", "rocksalt", a=4.2113),
        "COD",
        "9005513",
        "291351",
        a=4.2113,
        bulk_modulus=165.0,
        bulk_source=benchmark,
        density=3.584,
        doi="10.1127/0935-1221/2001/0013/0871",
        conditions="Synthetic periclase, Boiocchi et al. (2001)",
    )
    corundum = crystal(
        ["Al", "O"],
        [(0, 0, 0.35216), (0.30610, 0, 0.25)],
        spacegroup=167,
        cellpar=[4.7607, 4.7607, 12.9947, 90, 90, 120],
        primitive_cell=True,
    )
    register(
        "Al2O3-corundum",
        corundum,
        "COD",
        "9009678",
        "291735",
        a=4.7607,
        c=12.9947,
        density=3.983,
        doi="10.1063/1.324598",
        conditions="0.001 kbar, Finger & Hazen (1978), ruby represented as Al2O3 in COD",
    )
    # The COD loop has (x−y,−y,−z). ASE 154 uses (x−y,−y,1/3−z).
    # Shift both independent sites by c/6 so Si occupies a threefold orbit.
    quartz = crystal(
        ["Si", "O"],
        [(0.46970, 0, 1 / 6), (0.41330, 0.26720, 0.11880 + 1 / 6)],
        spacegroup=154,
        cellpar=[4.9137, 4.9137, 5.4047, 90, 90, 120],
    )
    register(
        "SiO2-quartz",
        quartz,
        "COD",
        "9005017",
        "291351",
        a=4.9137,
        c=5.4047,
        density=2.649,
        doi="10.1127/ejm/2/1/0063",
        conditions="298 K, Kihara (1990)",
    )
    return refs


def _child(child, parent, method, **details):
    child.info = dict(
        source="Element", version="1", parent=parent, methodology=method, mutation=details
    )
    return child


def substitute(atoms, site, symbol):
    """Substitute one complete equivalent-site orbit in the parent group."""
    validate(atoms)
    if symbol not in ELEMENTS or not 0 <= site < len(atoms):
        raise ValueError("Invalid substitution")
    orbits = _symmetry(atoms, SYMPREC).equivalent_atoms
    child = atoms.copy()
    selected = np.flatnonzero(orbits == orbits[site])
    for i in selected:
        child[i].symbol = symbol
    _child(
        child, atoms.info.get("source_id"), "orbit substitution", sites=selected.tolist(), symbol=symbol
    )
    validate(child)
    return child


def prototypes() -> dict[str, Atoms]:
    """Reference structures plus alternative packings and ordered decorations."""
    pool = references()
    for symbol in ["Al", "Mg", "Si"]:
        parent = next(a for a in pool.values() if set(a.get_chemical_symbols()) == {symbol})
        for packing in ["fcc", "bcc", "hcp"]:
            label = f"{symbol}-{packing}"
            if label in pool:
                continue
            candidate = bulk(symbol, packing, a=3.0)
            v = parent.get_volume() / len(parent)
            candidate.set_cell(
                candidate.cell * np.cbrt(v * len(candidate) / candidate.get_volume()), scale_atoms=True
            )
            pool[label] = _child(
                candidate, parent.info["source_id"], "alternate packing at parent atomic volume"
            )
    for packing, a in [("wurtzite", 3.28), ("zincblende", 4.62), ("cesiumchloride", 2.62)]:
        candidate = bulk("MgO", packing, a=a)
        pool["MgO-" + ("cscl" if packing == "cesiumchloride" else packing)] = _child(
            candidate, "9005513", "alternate binary packing", a=a
        )
    pool["Si-lonsdaleite"] = _child(bulk("SiSi", "wurtzite", a=3.84), "Si-diamond", "hexagonal diamond")
    pool["SiO2-stishovite"] = _child(
        crystal(
            ["Si", "O"],
            [(0, 0, 0), (0.306, 0.306, 0)],
            spacegroup=136,
            cellpar=[4.18, 4.18, 2.67, 90, 90, 90],
        ),
        "9005017",
        "rutile topology, estimated starting geometry",
    )
    pool["MgSiO3-perovskite"] = _child(
        crystal(
            ["Mg", "Si", "O"],
            [(0, 0, 0), (0.5,) * 3, (0.5, 0.5, 0)],
            spacegroup=221,
            cellpar=[3.55] * 3 + [90] * 3,
        ),
        ["9005513", "9005017"],
        "ideal cubic perovskite, estimated starting geometry",
    )
    pool["MgAl2O4-spinel"] = _child(
        crystal(
            ["Mg", "Al", "O"],
            [(1 / 8,) * 3, (0.5,) * 3, (0.262,) * 3],
            spacegroup=227,
            setting=2,
            cellpar=[8.09] * 3 + [90] * 3,
            primitive_cell=True,
        ),
        ["9005513", "9009678"],
        "normal spinel, estimated starting geometry",
    )
    # B2 and L1₂ have distinct, fully occupied Wyckoff orbits. Decorate both.
    for left, right in (("Mg", "Al"), ("Al", "Si")):

        def volume(symbol):
            primitive = pool[f"{symbol}-fcc"]
            return primitive.get_volume() / len(primitive)

        label = f"{left}{right}-B2"
        pool[label] = _child(
            bulk(left + right, "cesiumchloride", a=np.cbrt(volume(left) + volume(right))),
            [left + "-fcc", right + "-fcc"],
            "B2, additive atomic volumes",
        )
        for x, y in [(left, right), (right, left)]:
            a = np.cbrt(3 * volume(x) + volume(y))
            candidate = crystal(
                [y, x], [(0, 0, 0), (0.5, 0.5, 0)], spacegroup=221, cellpar=[a, a, a, 90, 90, 90]
            )
            label = (f"{x}3{y}" if x == left else f"{y}{x}3") + "-L12"
            pool[label] = _child(candidate, [x + "-fcc", y + "-fcc"], "L12, additive atomic volumes")
    for label, atoms in pool.items():
        atoms.info.setdefault("source_id", label)
    return pool


def mutate(atoms: Atoms, seed: int, strength: float = 1.0) -> Atoms:
    """Seeded symmetric strain and zero-mean Cartesian displacements, before screening."""
    if not np.isfinite(strength) or not 0 <= strength <= 5:
        raise ValueError("Mutation strength outside [0,5]")
    rng = np.random.default_rng(seed)
    child = atoms.copy()
    delta = rng.uniform(-0.022, 0.022, (3, 3)) * strength
    strain = (delta + delta.T) / 2
    child.set_cell(child.cell @ (np.eye(3) + strain), scale_atoms=True)
    displacements = rng.uniform(-0.04, 0.04, (len(child), 3)) * strength
    child.positions += displacements - displacements.mean(axis=0)
    return _child(
        child,
        atoms.info.get("source_id"),
        "symmetric strain and internal displacement",
        seed=int(seed),
        strength=float(strength),
        strain=strain.tolist(),
    )


def _format(path):
    if path.name.lower() in ("poscar", "contcar"):
        return "vasp"
    key = path.suffix.lower().lstrip(".")
    key = {"poscar": "vasp", "contcar": "vasp", "xyz": "extxyz"}.get(key, key)
    if key not in ("vasp", "cif", "extxyz", "json", "csv", "parquet", "element", "traj"):
        raise ValueError(f"Unsupported crystal format: {path.name}")
    return key


def _from_mp(row):
    """Accept plain MP JSON without invoking dynamic Monty object deserialization."""
    structure = row["structure"]
    sites = structure["sites"]
    if any(len(s["species"]) != 1 or s["species"][0].get("occu") != 1 for s in sites):
        raise ValueError("MP structure has fractional occupancy")
    return atoms_from(
        dict(
            symbols=[s["species"][0]["element"] for s in sites],
            cell=structure["lattice"]["matrix"],
            fractional=[s["abc"] for s in sites],
            pbc=structure["lattice"].get("pbc", True),
            source="Materials Project",
            source_id=row["material_id"],
            version=row["last_updated"],
            methodology="Materials Project summary structure, published computation",
        )
    )


def _read_raw(path, fmt):
    if fmt in ("json", "element"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if fmt == "element" and (
            not isinstance(data, dict) or data.get("schema") != "element.crystals/1"
        ):
            raise ValueError("Unsupported Element structure schema")
        if isinstance(data, dict) and "data" in data and isinstance(data["data"], list):
            for row in data["data"]:
                yield _from_mp(row)
            return
        if isinstance(data, dict):
            data = data.get("structures", [data])
        for row in data:
            yield atoms_from(row)
    elif fmt == "csv":
        with path.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                yield atoms_from(
                    {k: json.loads(row[k]) for k in ("symbols", "positions", "cell", "pbc", "info")}
                )
    elif fmt == "parquet":
        import pyarrow.parquet as pq

        for batch in pq.ParquetFile(path).iter_batches(batch_size=128):
            for row in batch.to_pylist():
                row["info"] = json.loads(row.pop("metadata_json"))
                yield atoms_from(row)
    else:
        if fmt == "traj":
            with path.open("rb") as stream:
                if stream.read(8) not in (b"- of Ulm", b"AFFormat"):
                    raise ValueError("Only modern ULM ASE trajectories are accepted")
        options = {"store_tags": True, "fractional_occupancies": True} if fmt == "cif" else {}
        yield from iread(path, index=":", format=fmt, do_not_split_by_at_sign=True, **options)


def read_structures(path):
    """Stream validated geometries. Do not treat embedded energies as certified results."""
    path = Path(path)
    fmt = _format(path)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        header = stream.read(1024) if fmt == "cif" else b""
    revision = re.search(rb"\$Revision:\s*(\d+)", header)
    count = 0
    for count, atoms in enumerate(_read_raw(path, fmt), 1):
        validate(atoms)
        info = {key: atoms.info[key] for key in META if key in atoms.info}
        if fmt == "cif" and atoms.info.get("_cod_database_code"):
            info.update(
                source="COD",
                source_id=str(atoms.info["_cod_database_code"]),
                methodology="Imported CIF, external record",
                doi=atoms.info.get("_journal_paper_doi"),
            )
        info.setdefault("source", "local import")
        info.setdefault("source_id", f"{path.name}#{count}")
        info.setdefault("version", revision.group(1).decode() if revision else digest)
        info["sha256"] = digest
        atoms.info = info
        atoms.calc = None
        yield atoms
    if not count:
        raise ValueError("No crystal structures found")


def write_structure(atoms, path):
    """Write one validated ordered structure. XYZ uses a lattice-bearing comment."""
    path = Path(path)
    fmt = _format(path)
    desc = describe(atoms)
    if fmt in ("json", "element"):
        data = desc if fmt == "json" else dict(schema="element.crystals/1", structures=[desc])
        path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    elif fmt in ("csv", "parquet"):
        keys = (
            "formula",
            "space_group_number",
            "volume",
            "density",
            "cell",
            "positions",
            "symbols",
            "pbc",
        )
        values = {k: desc[k] for k in keys}
        if fmt == "csv":
            values.update(info=desc["info"])
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=values.keys())
                writer.writeheader()
                writer.writerow(
                    {
                        k: json.dumps(v, allow_nan=False) if isinstance(v, (dict, list)) else v
                        for k, v in values.items()
                    }
                )
        else:
            import pyarrow as pa
            import pyarrow.parquet as pq

            values.update(metadata_json=json.dumps(desc["info"], allow_nan=False))
            pq.write_table(pa.Table.from_pylist([values]), path)
    else:
        clean = Atoms(atoms.numbers, positions=atoms.positions, cell=atoms.cell, pbc=True)
        if fmt == "traj":
            clean.info = desc["info"]
        kwargs = {"direct": True, "vasp5": True} if fmt == "vasp" else {}
        write(path, clean, format=fmt, **kwargs)
