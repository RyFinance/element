"""Record the independent follow-up against the archived seed-42 search."""

import json
from pathlib import Path

from ase.io import read
from ase.spacegroup import crystal

from element import crystals as xt
from element import storage as st
from element.mace_check import register
from element.qe import parse_output

st.init()
for row in json.loads(Path("benchmarks/mace.json").read_text())["rows"]:
    register(row)

p = Path("examples/9002844.cif")
raw = read(p, store_tags=True)
try:
    next(xt.read_structures(p))
except ValueError as error:
    reason = str(error)
else:
    raise ValueError("Partial occupancy gate failed")
# A named, deliberately idealized ordered proxy. Not an imported measurement.
proxy = crystal(
    ["Mg", "Al", "O"],
    [(0.125,) * 3, (0.5,) * 3, (float(raw.info["_atom_site_fract_x"][-1]),) * 3],
    spacegroup=227,
    setting=2,
    cellpar=[raw.cell.lengths()[0]] * 3 + [90] * 3,
    primitive_cell=True,
)
m = st.material("22997d02b1f4ec9f8855")
match = xt.matches(xt.atoms_from(m), proxy)
assert match
record = {
    "method": "COD 9002844 · ordered proxy",
    "summary": "Spinel family matched. The COD record has mixed Mg/Al sites. This comparison idealizes site ordering.",
    "source": "Levy, Pavese & Hanfland, American Mineralogist 88, 93–98 (2003). COD 9002844 revision 291351, zero pressure.",
    "checksum": st.checksum(p),
    "import_rejected": reason,
    "site_occupancies": raw.info["_atom_site_occupancy"],
    "assumptions": "Full Mg tetrahedral and Al octahedral occupation. Lattice and oxygen coordinate from COD. No exact disordered match is claimed.",
    "structure_match": match,
    "match_settings": xt.MATCH,
    "proxy": xt.describe(proxy),
    "material_id": m["id"],
}
st.register_check(m["id"], record)
Path("benchmarks/spinel.json").write_text(json.dumps(record, indent=2))
qe = Path(".element/qe-si")
data = json.loads((qe / "manifest.json").read_text())
data["resolution_checks_passed"] = data["status"] == "passed"
for stage in data["stages"]:
    parsed = parse_output(qe / stage["name"] / "pw.out", stage["kind"])
    assert parsed["output_sha256"] == stage["output_sha256"]
    stage.update(parsed)
data["status"] = "review"
data["review_note"] = (
    "All three SCF calculations exited normally. Floating-point exception flags in the Fortran runtime summary require investigation. Do not promote these energies."
)
Path("benchmarks/qe-si.json").write_text(json.dumps(data, indent=2))
