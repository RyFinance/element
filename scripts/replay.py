"""Fresh rerun of the selected adaptive study with the original reference snapshot."""

import json
from pathlib import Path

import numpy as np

from element import lab
from element import storage as st

st.init()
src = st.run("208cf4905e404349")
rep = lab.change(src["id"], "reproduce")
lab.change(rep["id"], "run")
lab.worker(only=rep["id"])
out = st.run(rep["id"])
rows = []
for x, y in zip(src["results"], out["results"], strict=True):
    a, b = st.result(x["id"]), st.result(y["id"])
    row = {
        "name": x["name"],
        "status": x["status"],
        "same_input": x["material_id"] == y["material_id"],
        "same_status": x["status"] == y["status"],
        "frame_count": len(a["frames"]),
        "replay_frame_count": len(b["frames"]),
        "same_front": x["pareto"] == y["pareto"],
        "same_hit": x["meets"] == y["meets"],
        "from_cache": b.get("cache_hit"),
    }
    for prop in ("energy", "fmax", "positions", "cell", "forces", "stress"):
        if len(a["frames"]) == len(b["frames"]) and a["frames"]:
            row["max_abs_delta_" + prop] = float(
                np.max(
                    np.abs(
                        np.array([k[prop] for k in a["frames"]])
                        - np.array([k[prop] for k in b["frames"]])
                    )
                )
            )
    if a.get("bulk_modulus") and b.get("bulk_modulus"):
        row["bulk_delta_gpa"] = abs(a["bulk_modulus"] - b["bulk_modulus"])
    rows.append(row)
Path("benchmarks/replay.json").write_text(
    json.dumps(
        {"source": src["id"], "replay": out["id"], "status": out["status"], "rows": rows}, indent=2
    )
)
print(out["id"], out["summary"])
