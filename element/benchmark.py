"""Controlled, cold-policy experiments. No reference error or hidden labels in acquisition."""

import json
import resource
import statistics
import sys
import time

import numpy as np
import psutil

from . import crystals as xt
from . import lab, phase
from . import storage as st


def load(name):
    return json.loads((st.ROOT / "examples" / (name + ".json")).read_text())


def write(name, obj):
    path = st.ROOT / "benchmarks" / (name + ".json")
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    return obj


def storage_bytes():
    return sum(p.stat().st_size for p in st.home().glob("lab.sqlite*") if p.exists())


def run_reference():
    for n in ["9005017", "9005513", "9009678"]:
        st.ingest(st.ROOT / "examples" / (n + ".cif"))
    config = load("reference")
    config["name"] = "Reference calibration · relaxed ions"
    config["question"] = (
        "How do relaxed geometries and fixed-shape, internally relaxed moduli compare with documented crystals?"
    )
    data = lab.execute(config)
    return reference_report(data)


def reference_report(data):
    ref = xt.references()
    rows = []
    for r in data["results"]:
        if r["name"] not in ref:
            continue
        a = ref[r["name"]]
        values = a.info["reference"]
        record = st.result(r["id"])
        row = dict(
            name=r["name"],
            id=r["id"],
            reference=values,
            reference_density=xt.density(a),
            status=r["status"],
            eos=(record.get("eos") or {}).get("status"),
            density=r.get("density"),
            bulk_modulus=r.get("bulk_modulus"),
            reason=r.get("reason"),
        )
        if r["status"] == "converged":
            b = xt.atoms_from(st.material(r["relaxed_id"]))
            row.update(
                matches=xt.matches(a, b),
                reference_cell=a.cell.cellpar().tolist(),
                final_cell=b.cell.cellpar().tolist(),
                volume_error_pct=100 * (b.get_volume() / a.get_volume() - 1),
                density_error_pct=100 * (xt.density(b) / xt.density(a) - 1),
            )
            if values.get("bulk_modulus") and r.get("bulk_modulus"):
                row["equivalent_cubic_a"] = values["a"] * (b.get_volume() / a.get_volume()) ** (1 / 3)
                row["bulk_error_pct"] = 100 * (r["bulk_modulus"] / values["bulk_modulus"] - 1)
                check = lab.alternative(b, lab.Campaign.model_validate(data["config"]))
                row["independent"] = check.get("status")
                row["independent_modulus"] = (check.get("eos") or {}).get("bulk_modulus")
                if check.get("frames"):
                    write("control-" + r["name"], check)
        rows.append(row)
    return write(
        "reference",
        dict(
            id=data["id"],
            rows=rows,
            config=data["config"],
            summary=data["summary"],
            limits="Experimental conditions vary. Effective cubic a is volume-equivalent. Reference density uses tabulated lattice and natural masses. CHGNet may have seen these structures. No accuracy calibration inferred.",
        ),
    )


def hypervolume(rows):
    edge = 0.0
    area = 0.0
    for row in sorted(rows, key=lambda x: x["density"]):
        height = max(0, row["conservative_bulk"])
        area += max(0, height - edge) * max(0, 5 - row["density"])
        edge = max(edge, height)
    return area


def metrics(run, wall, cpu, stored):
    records = run["results"]
    accepted = [r for r in records if r["status"] == "converged" and r.get("score") is not None]
    n = len(records)
    hits = [r for r in accepted if r["meets"]]
    valid = sum(r["status"] != "rejected" for r in records)
    duplicates = sum(r["status"] == "duplicate" for r in records)
    matched = sum(bool(r.get("matches")) for r in accepted)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        "id": run["id"],
        "policy": run["config"]["policy"],
        "seed": run["config"]["seed"],
        "status": run["status"],
        **run["summary"],
        "valid": valid,
        "valid_fraction": valid / n if n else None,
        "duplicates": duplicates,
        "duplicate_fraction": duplicates / n if n else None,
        "matched": matched,
        "distinct_formula_space_groups": len(
            {(r["formula"], st.material(r["relaxed_id"])["space_group_number"]) for r in accepted}
        ),
        "first_hit_seconds": hits[0]["campaign_seconds"] if hits else None,
        "hypervolume": hypervolume(accepted),
        "wall_s": wall,
        "cpu_s": cpu,
        "cpu_pct_one_core": cpu * 100 / wall,
        "db_growth_bytes": stored,
        "peak_process_rss_bytes": rss if sys.platform == "darwin" else rss * 1024,
        "failure_fraction": 1 - len(accepted) / n if n else None,
    }


def comparison():
    plan = load("comparison")
    baseline = load("lightweight")
    rows = []
    references = phase.entries()
    proc = psutil.Process()
    for seed in plan["seeds"]:
        for policy in plan["policies"]:
            cfg = {
                **baseline,
                "stage": "confirmatory",
                "policy": policy,
                "seed": seed,
                "budget": plan["budget"],
                "name": f"Lightweight solids · {policy} · {seed}",
                "learn_from": None,
                "reuse_cache": False,
            }
            before = storage_bytes()
            start = time.perf_counter()
            cpu = proc.cpu_times()
            rid = lab.create(cfg)["id"]
            with st.db(True) as c:
                lab._body(c, rid, references=references)
            lab.change(rid, "run")
            lab.worker(only=rid)
            run = st.run(rid)
            after = proc.cpu_times()
            row = metrics(
                run,
                time.perf_counter() - start,
                after.user + after.system - cpu.user - cpu.system,
                storage_bytes() - before,
            )
            rows.append(row)
            write("comparison", {"plan": plan, "runs": rows, "completed": False})
            print(
                policy,
                seed,
                row["status"],
                row.get("hits"),
                row.get("wall_s"),
                file=sys.stderr,
                flush=True,
            )
            if run["status"] != "completed":
                raise RuntimeError(str(run["events"][-1]))
    aggregate = {}
    for policy in plan["policies"]:
        batch = [r for r in rows if r["policy"] == policy]
        aggregate[policy] = {}
        for k in ("hits", "attempted", "corroborated", "front", "hypervolume", "wall_s", "fits"):
            v = [r[k] for r in batch]
            aggregate[policy][k] = {
                "mean": statistics.mean(v),
                "min": min(v),
                "max": max(v),
                "sample_sd": statistics.stdev(v),
            }
    delta = [
        a["hits"] - b["hits"]
        for a, b in zip(
            [x for x in rows if x["policy"] == "adaptive"], [x for x in rows if x["policy"] == "random"]
        )
    ]
    boot = np.random.default_rng(812).choice(delta, size=(10000, len(delta)), replace=True).mean(axis=1)
    return write(
        "comparison",
        {
            "plan": plan,
            "runs": rows,
            "aggregate": aggregate,
            "completed": True,
            "paired_hit_differences": delta,
            "bootstrap_percentiles_2.5_97.5": np.percentile(boot, [2.5, 97.5]).tolist(),
            "limitations": "Three pairs; very unstable interval. Runtime includes other system load. CPU utilization relative to one core. Peak RSS cumulative high-water mark. GPU activity unavailable. No promotion.",
        },
    )


if __name__ == "__main__":
    st.init()
    print(run_reference()["summary"], flush=True)
    print(comparison()["aggregate"], flush=True)
