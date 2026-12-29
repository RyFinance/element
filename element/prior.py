"""Offline structural search and local literature index. Only installer calls public services."""

import argparse
import io
import json
import re
import zipfile
from collections import Counter
from functools import lru_cache
from math import gcd

import requests
from ase import Atoms

from . import crystals as xt
from . import storage as st

URL = "https://api.figshare.com/v2/file/download/38521619"
PIN = "d4c64660e9e1fa45c82bd8868a96ec10162195eed69636445972c05550d8d0d6"
QUERIES = {
    "SiC AlN": "SiC AlN wurtzite phase diagram layer superlattice",
    "AlN": "AlN bulk acoustic resonators",
    "BN AlN": "boron aluminum nitride wurtzite alloy",
    "MgAl2O4 SiO2": "Si disordering MgAl2O4 spinel",
    "Mg2SiO4 Al2O3": "Al incorporation forsterite olivine",
}


def key(symbols):
    counts = Counter(symbols)
    divisor = gcd(*counts.values())
    return "-".join(f"{s}{n // divisor}" for s, n in sorted(counts.items()))


def _records(stream):
    # The pinned array has bare NaN values outside atoms. Decode one object at
    # a time using the stdlib, retaining only the geometry, which must be finite.
    decoder = json.JSONDecoder()
    pending = ""
    with io.TextIOWrapper(stream, encoding="utf8") as source:
        if source.read(1) != "[":
            raise ValueError("Expected JSON array")
        while True:
            chunk = source.read(1024 * 1024)
            pending += chunk
            i = 0
            while i < len(pending):
                if pending[i] in " ,\r\n\t":
                    i += 1
                    continue
                if pending[i] == "]":
                    return
                try:
                    row, i = decoder.raw_decode(pending, i)
                except json.JSONDecodeError:
                    break
                yield row
            pending = pending[i:]
            if not chunk or len(pending) > 4 * 1024 * 1024:
                raise ValueError("Incomplete or oversized record")


def install(fetch=False):
    folder = st.home() / "archives"
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / "jarvis.zip"
    if fetch and not archive.exists():
        tmp = archive.with_suffix(".part")
        with requests.get(URL, stream=True, timeout=60) as r, tmp.open("wb") as f:
            r.raise_for_status()
            for data in r.iter_content(1024 * 128):
                f.write(data)
                if f.tell() > 150_000_000:
                    raise ValueError("Archive exceeds limit")
        if st.checksum(tmp) != PIN:
            raise ValueError("Unexpected archive digest")
        tmp.replace(archive)
    if st.checksum(archive) != PIN:
        raise ValueError("Expected pinned JARVIS-DFT 3D archive")
    index = {}
    count = 0
    with zipfile.ZipFile(archive) as z, z.open("jdft_3d-12-12-2022.json") as f:
        for record in _records(f):
            count += 1
            a = record["atoms"]
            if set(a["elements"]) <= set(xt.ELEMENTS):
                index.setdefault(key(a["elements"]), []).append(
                    [
                        record["jid"],
                        {k: a[k] for k in ("lattice_mat", "coords", "elements", "cartesian")},
                    ]
                )
    data = {"total": count, "source": URL, "sha256": PIN, "index": index}
    (folder / "jarvis-index.json").write_text(st.dumps(data))
    return count, sum(map(len, index.values()))


def references(fetch=False):
    """Build a bibliography from predefined public subject searches. No local inputs transmitted."""
    path = st.home() / "archives" / "crossref.json"
    if fetch:
        papers = {}
        for tag, question in QUERIES.items():
            r = requests.get(
                "https://api.crossref.org/works",
                params={"query.title": question, "select": "DOI,title", "rows": 12},
                timeout=20,
            )
            r.raise_for_status()
            papers[tag] = [
                {"title": row["title"][0], "doi": row["DOI"]}
                for row in r.json()["message"]["items"]
                if row.get("title")
            ]
        path.write_text(st.dumps({"retrieved": st.now(), "papers": papers}))
    return json.loads(path.read_text()) if path.exists() else {}


@lru_cache(maxsize=2)
def _read(path, mtime):
    data = json.loads(path.read_text())
    if data["sha256"] != PIN:
        raise ValueError("Unexpected JARVIS index version")
    return data


def search(a):
    path = st.home() / "archives" / "jarvis-index.json"
    report = {
        "jarvis": {"status": "not installed"},
        "scope": "Computed structures and related titles. Neither constitutes an exhaustive novelty or patent search.",
    }
    if path.is_file():
        data = _read(path, path.stat().st_mtime_ns)
        rows = data["index"].get(key(a.get_chemical_symbols()), [])
        hits = []
        for jid, v in rows:
            coords = {"positions" if v["cartesian"] else "scaled_positions": v["coords"]}
            other = Atoms(v["elements"], cell=v["lattice_mat"], pbc=True, **coords)
            if xt.matches(a, other):
                hits.append(jid)
        report["jarvis"] = {
            "status": "checked",
            "total": data["total"],
            "same_formula": len(rows),
            "matches": hits,
            "source": URL,
        }
    bib = references()
    symbols = set(a.get_chemical_symbols())
    related = {}
    for tag, papers in bib.get("papers", {}).items():
        if set(re.findall("[A-Z][a-z]?", tag)) <= symbols:
            related[tag] = papers[:4]
    report["literature"] = {"retrieved": bib.get("retrieved"), "related_titles": related}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    print(install(args.fetch))
    print(len(references(args.fetch).get("papers", {})), "literature topics")
