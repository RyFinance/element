"""Post-hoc local robustness study on the passing seed-42 structures."""

import json
from pathlib import Path

from element import crystals as xt
from element import physics
from element import storage as st

st.init()
jobs = st.run("208cf4905e404349")
rows = []
for result in jobs["results"]:
    if not result["meets"]:
        continue
    mid = result["relaxed_id"]
    m = st.material(mid)
    a = xt.atoms_from(m)
    s = {
        **jobs["config"]["settings"],
        "fmax": 0.008,
        "stress_tol": 0.05,
        "volume_span": 0.04,
        "volume_points": 11,
        "elastic": True,
        "steps": 120,
    }
    data = physics.evaluate(a, s)
    final = data["frames"][-1]
    a.set_cell(final["cell"])
    a.positions = final["positions"]
    fit = data["eos"] or {}
    b = fit.get("bulk_modulus")
    msg = (
        f"At 0.008 eV/Å and 0.05 GPa, B = {b:.1f} GPa."
        if b
        else "Tighter tolerances yielded no accepted modulus."
    )
    case = {
        "method": "CHGNet · sensitivity",
        "summary": msg,
        "material": mid,
        "starting_prototype": result["name"],
        "density": xt.density(a),
        "space_group": xt.describe(a)["space_group"],
        "original_bulk": result["bulk_modulus"],
        "tightened_bulk": b,
        "elastic_status": (data["elastic"] or {}).get("status"),
        "calculation": data,
    }
    rows.append(case)
    st.register_check(mid, case)
    print({k: v for k, v in case.items() if k != "calculation"}, flush=True)
Path("benchmarks/sensitivity.json").write_text(json.dumps(rows, allow_nan=False, indent=2))
