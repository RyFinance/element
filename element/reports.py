"""Portable, offline exports generated exclusively from local evidence."""

import base64
import csv
import json
import shutil
import textwrap
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from . import crystals as xt
from . import storage as st

LOCK = Lock()
LIMITS = [
    "Computed estimates for small ordered cells. A converged geometry may be a saddle point.",
    "EOS sensitivity measures fit and window dependence. It is not a calibrated prediction interval.",
    "Uniform strain retains cell shape. No finite-temperature, phonon, hardness or synthesis conclusions.",
    "A match or absence applies only to the recorded library. Named prototypes are known structure types.",
    "Restricted hulls can omit lower phases. Missing compatible references suppress the estimate.",
    "Model training may overlap reference crystals. No experimental discovery or global novelty is established.",
]


def fmt(x, n=2):
    return "—" if x is None else f"{x:.{n}f}"


def _json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def _figures(folder, run, records):
    import numpy as np
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure

    cfg = run["config"]
    rows = run["results"]
    with PdfPages(folder / "report.pdf") as pdf:
        fig = Figure(figsize=(11.7, 8.3), layout="constrained")
        ax, ev = fig.subplots(1, 2)
        fig.suptitle(
            f"Element    /    {cfg['name'][:60]}\n{run['id']}   ·   {cfg['settings']['calculator']}   ·   {cfg['policy']}   ·   seed {cfg['seed']}",
            fontsize=14,
        )
        valid = sorted([r for r in rows if r.get("score") is not None], key=lambda x: x["density"])
        if valid:
            front = [r for r in valid if r["pareto"]]
            ax.plot(
                [r["density"] for r in front],
                [r["conservative_bulk"] for r in front],
                lw=1,
                color="#007260",
            )
            ax.axvline(cfg["density_max"], ls="--", lw=0.8, c="#8a939d")
            ax.axhline(cfg["bulk_min"], ls="--", lw=0.8, c="#8a939d")
        for i, r in enumerate(rows):
            if r.get("score") is not None:
                ax.scatter(
                    r["density"],
                    r["conservative_bulk"],
                    s=38,
                    color="#007260" if r["meets"] else "#5276ab",
                )
                ax.annotate(
                    str(i + 1),
                    (r["density"], r["conservative_bulk"]),
                    xytext=(5, 4),
                    textcoords="offset points",
                )
            fit = records[i].get("eos")
            if fit and fit["volumes"]:
                n = len(st.material(r["material_id"])["symbols"])
                energy = np.array(fit["energies"])
                x = np.array(fit["volumes"]) / n
                line = ev.plot(x, 1000 * (energy - energy.min()) / n, ".", ms=4, label=str(i + 1))[0]
                if fit.get("status") == "ok":
                    ev.plot(
                        x, 1000 * (np.array(fit["fitted"]) - energy.min()) / n, lw=1, c=line.get_color()
                    )
        ax.set(
            title="Pareto front and target bounds" if valid else "No rankable fits",
            xlabel="Density (g/cm³)",
            ylabel="Sensitivity-penalized B (GPa)",
        )
        ev.set(
            title="Energy relative to each sampled minimum",
            xlabel="Volume (Å³/atom)",
            ylabel="Energy difference (meV/atom)",
        )
        if ev.lines:
            ev.legend(fontsize=8, ncols=max(1, len(rows) // 15), title="Row")
        for chart in (ax, ev):
            chart.grid(alpha=0.17)
        fig.savefig(folder / "response.png", dpi=130)
        pdf.savefig(fig)
        lines = []
        for s in [
            cfg["question"],
            cfg["hypothesis"],
            f"{run['status']} · {len(rows)} records · {sum(r['meets'] for r in rows)} passed both bounds · {cfg['settings']['calculator']}",
            f"Bounds     density ≤ {cfg['density_max']} g/cm³     B − {cfg['uncertainty_penalty']} × sensitivity ≥ {cfg['bulk_min']} GPa",
            f"EOS     {response(cfg)}     |     {cfg['settings']['optimizer']}     |     {cfg['settings']['device']}",
            *LIMITS,
        ]:
            lines += textwrap.wrap(s, 102)
        lines += [
            "",
            f"{'#':>2}  {'Starting prototype':19}  {'Status':12}  {'Density':>8}  {'B':>6}  {'ΔB':>6}  {'Hit':>5}  {'Front':>5}  {'Δ hull':>7}   Level",
            f"{'g/cm³':>47}  {'GPa':>6}  {'GPa':>6}  {'eV/atom':>21}",
        ]
        for i, r in enumerate(rows):
            lines.append(
                f"{i + 1:2}  {r['name'][:19]:19}  {r['status']:12}  {fmt(r.get('density'), 3):>8}  {fmt(r.get('bulk_modulus'), 1):>6}  {fmt(r.get('uncertainty')):>6}  {'Y' if r['meets'] else '-':>5}  {'Y' if r['pareto'] else '-':>5}  {fmt(r.get('phase', {}).get('above_hull'), 4):>7}   {r['validation']}"
            )
        for i, r in enumerate(rows):
            if r.get("reason"):
                lines += textwrap.wrap(f"{i + 1}   " + r["reason"], 102)
        for i, r in enumerate(records):
            for check in r.get("followups", []):
                lines += textwrap.wrap(
                    f"{i + 1}   Follow-up    " + check["method"] + "    " + describe_check(check), 100
                )
        for index in range(0, len(lines), 36):
            fig = Figure(figsize=(11.7, 8.3))
            fig.text(0.052, 0.92, "Element    /    Experiment record    ·    " + run["id"], fontsize=16)
            fig.text(
                0.052,
                0.865,
                "\n".join(lines[index : index + 36]),
                va="top",
                family="monospace",
                fontsize=10,
                linespacing=1.25,
            )
            pdf.savefig(fig)


def describe_check(row):
    if row.get("bulk") is not None:
        return f"B {row['bulk']:.1f} GPa at {row['density']:.3f} g/cm³. Shared MPtrj training data."
    return row["summary"]


def response(cfg):
    s = cfg["settings"]
    if not s["eos"]:
        return "disabled"
    return "internal coordinates relaxed" if s["relax_ions"] and not s["fixed"] else "clamped ions"


def package(rid, directory):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        run = st.run(rid)
        cfg = run["config"]
        rows = run["results"]
        records = [st.result(r["id"]) for r in rows]
        _json(root / "campaign.json", run)
        _json(root / "config.json", cfg)
        _json(root / "calculations.json", records)
        _json(root / "policies.json", [p for p in st.policies() if p["campaign_id"] == rid])
        _json(root / "config-replay.json", {**cfg, "reuse_cache": False})
        keys = [
            "id",
            "name",
            "formula",
            "material_id",
            "relaxed_id",
            "status",
            "reason",
            "density",
            "bulk_modulus",
            "uncertainty",
            "conservative_bulk",
            "energy_per_atom",
            "fmax",
            "novelty",
            "score",
            "pareto",
            "meets",
            "validation",
            "independent_bulk",
            "disagreement",
            "elapsed",
        ]
        with (root / "results.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, keys, extrasaction="ignore")
            writer.writeheader()
            for r in rows:
                writer.writerow(
                    {
                        k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v)
                        for k, v in r.items()
                    }
                )
        import pyarrow as pa
        import pyarrow.parquet as pq

        pq.write_table(
            pa.Table.from_pylist([{k: r.get(k) for k in keys} for r in rows]), root / "results.parquet"
        )
        paths = []
        for i, r in enumerate(rows):
            dest = root / f"{i + 1:02d}-{r['id']}"
            dest.mkdir()
            _json(dest / "result.json", records[i])
            if r["material_id"]:
                xt.write_structure(
                    xt.atoms_from(st.material(r["material_id"])), dest / "initial.element"
                )
            if r["relaxed_id"]:
                a = xt.atoms_from(st.material(r["relaxed_id"]))
                for ext in ("cif", "poscar", "extxyz", "element", "json", "traj"):
                    xt.write_structure(a, dest / ("final." + ext))
            paths.append(dest.name)
        ids = {r[k] for r in rows for k in ("material_id", "relaxed_id") if r[k]}
        ids.update(v["id"] for key in ("library", "references") for v in run[key])
        mats = {i: st.material(i) for i in sorted(ids)}
        for m in list(mats.values()):
            while m["parent_id"] and m["parent_id"] not in mats:
                m = st.material(m["parent_id"])
                mats[m["id"]] = m
        _json(
            root / "project.element",
            {
                "schema": "element.crystals/1",
                "structures": list(mats.values()),
                "run": run,
                "results": records,
            },
        )
        commands = f"element experiment reproduce {rid}\nelement experiment run config-replay.json"
        (root / "REPRODUCE.txt").write_text(
            "Run the first command in the originating laboratory. The second starts a fresh search with the current local registry and requires any explicit material or policy IDs. The project file also stores the library snapshot and exact geometries.\n"
            + commands
            + "\n"
        )
        with LOCK:
            _figures(root, run, records)
        html = """<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Element · Research record</title>
        <style>body{max-width:1140px;margin:38px auto;padding:0 18px;color:#162933;font:15px/1.5 system-ui}h1,h2{letter-spacing:-.03em}small,code{color:#386066}table{border-collapse:collapse;font-size:13px;width:100%;font-variant-numeric:tabular-nums}td,th{padding:7px;text-align:right;border-bottom:1px solid #cfdbda}td:nth-child(2){text-align:left}th{background:#e9f3f2}a{color:#046b60}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f6f6;padding:16px}img{width:100%}</style>"""
        html += f"<small>ELEMENT　/　PRIVATE RESEARCH　 ·　{rid}　 ·　{run['status']}</small><h1>{escape(cfg['name'])}</h1><p>{escape(cfg['question'])}</p><p>Hypothesis — {escape(cfg['hypothesis'])}</p>"
        html += f"<p>{cfg['policy']} · seed {cfg['seed']} · {cfg['settings']['calculator']} · {response(cfg)} · {len(rows)} records · <strong>{sum(r['meets'] for r in rows)} passing both bounds</strong></p>"
        html += f"<p>Density ≤ {cfg['density_max']} g/cm³ and B − {cfg['uncertainty_penalty']} × EOS sensitivity ≥ {cfg['bulk_min']} GPa. A dash means unavailable. All values are computational.</p>"
        html += (
            "<table><tr>"
            + "".join(
                "<th>" + x + "</th>"
                for x in [
                    "#",
                    "Input prototype",
                    "Status",
                    "ρ g/cm³",
                    "B GPa",
                    "Sensitivity GPa",
                    "Front",
                    "Target",
                    "Hull eV/atom",
                    "Level",
                ]
            )
            + "</tr>"
        )
        for i, r in enumerate(rows):
            html += (
                f"<tr><td>{i + 1}</td><td><a href='{paths[i]}/result.json'>{escape(r['name'])}</a></td>"
            )
            html += (
                "".join(
                    f"<td>{escape(str(v))}</td>"
                    for v in [
                        r["status"],
                        fmt(r.get("density"), 3),
                        fmt(r.get("bulk_modulus"), 1),
                        fmt(r.get("uncertainty")),
                        "Yes" if r["pareto"] else "–",
                        "Pass" if r["meets"] else "Miss" if "score" in r else "–",
                        fmt(r.get("phase", {}).get("above_hull"), 4),
                        r["validation"],
                    ]
                )
                + "</tr>"
            )
        html += "</table><h2>Evidence and limitations</h2>" + "".join(
            f"<p>{escape(t)}</p>" for t in LIMITS
        )
        for i, r in enumerate(rows):
            html += (
                f"<p><strong>{i + 1}　{escape(r['name'])}</strong>　"
                + escape(
                    " · ".join(
                        str(v)
                        for v in (
                            r.get("reason"),
                            r.get("novelty"),
                            r.get("phase", {}).get("reason"),
                            r.get("verification_status"),
                        )
                        if v
                    )
                )
                + "</p>"
            )
            for check in records[i].get("followups", []):
                html += (
                    "<p>Follow-up · "
                    + escape(check["method"])
                    + " · "
                    + escape(describe_check(check))
                    + "</p>"
                )
        html += (
            "<img alt='Objective frontier and energy-volume samples' src='data:image/png;base64,"
            + base64.b64encode((root / "response.png").read_bytes()).decode()
            + "'>"
        )
        html += (
            "<h2>Reproduction</h2><pre>"
            + commands
            + "</pre><h2>Methods and sources</h2><pre>"
            + escape(
                json.dumps(
                    {k: run[k] for k in ("config", "library", "calculator", "environment", "events")},
                    indent=2,
                    ensure_ascii=False,
                )
            )
            + "</pre></html>"
        )
        (root / "report.html").write_text(html)
        _json(
            root / "manifest.json",
            {str(p.relative_to(root)): st.checksum(p) for p in root.rglob("*") if p.is_file()},
        )
        return Path(shutil.make_archive(str(directory / f"element-{rid}"), "zip", root))
