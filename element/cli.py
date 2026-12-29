"""JSON command line for the Element lab. Use --help for subcommands."""

import json
import sys
from pathlib import Path

import typer

from . import storage as st

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
groups = {}
for name in "data material crystal simulate properties phase discover verify experiment benchmark report policy".split():
    groups[name] = typer.Typer(no_args_is_help=True)
    app.add_typer(groups[name], name=name)


def emit(data):
    print(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False))


def read(path):
    return json.loads(Path(path).read_text())


def show(run):
    return {k: v for k, v in run.items() if k not in ("references", "pool")}


@app.callback()
def configure():
    """Private, local inorganic crystal research. No public listeners."""
    st.init()


@app.command()
def doctor(benchmark: bool = False):
    from .physics import doctor

    emit(doctor(benchmark))


@app.command()
def serve(port: int = 8765):
    """Start the workstation on this computer only."""
    import uvicorn

    uvicorn.run("element.api:app", host="127.0.0.1", port=port)


@app.command()
def worker(watch: bool = False):
    """Drain queued experiments or keep listening until interrupted."""
    from .lab import worker

    worker(watch=watch)


@groups["data"].command("sources")
def sources(query: str = ""):
    from .sources import catalog

    emit(catalog(query))


@groups["data"].command("download")
def download(source: str, identifier: str, sha256: str | None = None, index: bool = False):
    from .sources import download

    record = download(source, identifier, st.home() / "archives", sha256)
    if index and source != "wbm":
        record["structure_ids"] = [m["id"] for m in st.ingest(record["path"], record)]
    emit(record)


@groups["data"].command("import")
def import_file(path: Path):
    emit(st.ingest(path))


@groups["material"].command("search")
def search(
    query: str = "",
    kind: str | None = None,
    element: list[str] | None = None,
    density_max: float | None = None,
    bulk_min: float | None = None,
    hull_max: float | None = None,
    source: str | None = None,
):
    lookup = {}
    if bulk_min is not None or hull_max is not None:
        lookup = {
            v["relaxed_id"]: v for r in st.runs() for v in r["results"] if v["status"] == "converged"
        }
    rows = []
    for m in st.materials(query, kind):
        r = lookup.get(m["id"], {})
        if element and not set(element) <= set(m["symbols"]):
            continue
        if source and source.lower() not in m["source"].lower():
            continue
        if density_max is not None and m["density"] > density_max:
            continue
        if bulk_min is not None and r.get("bulk_modulus", -1) < bulk_min:
            continue
        if hull_max is not None and r.get("phase", {}).get("above_hull", float("inf")) > hull_max:
            continue
        rows.append(
            {k: m[k] for k in ("id", "formula", "name", "density", "space_group", "kind", "source")}
        )
    emit(rows)


@groups["material"].command("inspect")
def inspect(material_id: str):
    m = st.material(material_id)
    m["experiments"] = [
        v
        for run in st.runs()
        for v in run["results"]
        if material_id in (v.get("material_id"), v.get("relaxed_id"))
    ]
    emit(m)


@groups["material"].command("export")
def export_material(material_id: str, path: Path):
    from . import crystals as xt

    xt.write_structure(xt.atoms_from(st.material(material_id)), path)
    emit({"path": str(path), "sha256": st.checksum(path)})


@groups["crystal"].command("generate")
def generate(prototype: str, seed: int = 42, strength: float = 1.0):
    from .api import Generate, generate

    emit(generate(Generate(prototype=prototype, seed=seed, strength=strength)))


@groups["crystal"].command("mattergen")
def mattergen(
    model_path: Path,
    properties: str = "{}",
    seed: int = 42,
    batch: int = 1,
    executable: str = "mattergen-generate",
):
    """Experimental. Requires a separate local MatterGen installation and pinned weights."""
    from .mattergen import sample

    emit(sample(model_path, json.loads(properties), seed, batch, executable))


@groups["crystal"].command("substitute")
def substitute(material_id: str, site: int, symbol: str):
    """Replace one complete site orbit, given a zero-based site index."""
    from . import crystals as xt

    original = st.material(material_id)
    child = xt.substitute(xt.atoms_from(original), site, symbol)
    emit(
        st.save(
            child,
            f"{original['formula']} · orbit {site} to {symbol}",
            "generated",
            child.info,
            material_id,
        )
    )


@groups["crystal"].command("prototypes")
def prototypes():
    from .crystals import prototypes

    emit(list(prototypes()))


@groups["crystal"].command("compare")
def compare(left: str, right: str):
    from . import crystals as xt

    a, b = map(st.material, (left, right))
    emit(
        dict(
            match=xt.matches(xt.atoms_from(a), xt.atoms_from(b)),
            tolerances=xt.MATCH,
            density_delta=b["density"] - a["density"],
            volume_per_atom_delta=b["volume"] / b["n_atoms"] - a["volume"] / a["n_atoms"],
        )
    )


@groups["simulate"].command("single")
def single(material_id: str, calculator: str = "chgnet", device: str = "cpu"):
    from . import crystals as xt
    from . import physics
    from .schema import Settings

    options = Settings(calculator=calculator, device=device).model_dump()
    mat = st.material(material_id)
    output = {
        "material_id": material_id,
        "settings": options,
        "calculator": physics.identity(options),
        "environment": st.environment(),
        "started": st.now(),
        "checksum": mat["checksum"],
    }
    path = st.home() / ("point-" + st.uid() + ".json")
    try:
        output["frame"] = physics.singlepoint(xt.atoms_from(mat), options)
    except Exception as error:
        output["error"] = str(error)
        raise
    finally:
        output["finished"] = st.now()
        path.write_text(st.dumps(output))
    emit({**output, "record": str(path)})


def calculate_one(material_id, settings, **kw):
    from .lab import execute

    cfg = dict(
        material_ids=[material_id],
        name=st.material(material_id)["name"] + " · calculation",
        max_atoms=64,
        settings={**(read(settings) if settings else {}), **kw},
        budget=1,
        policy="enumerate",
        verify=False,
    )
    return execute(cfg)


@groups["simulate"].command("relax")
def relax(material_id: str, settings: Path | None = None):
    emit(show(calculate_one(material_id, settings)))


@groups["simulate"].command("trajectory")
def trajectory(result_id: str):
    emit(st.result(result_id))


@groups["properties"].command("calculate")
def properties(material_id: str, settings: Path | None = None, elastic: bool = False):
    run = calculate_one(material_id, settings, elastic=elastic)
    emit(st.result(run["results"][0]["id"]) if run["results"] else show(run))


@groups["properties"].command("eos")
def eos(material_id: str, settings: Path | None = None):
    run = calculate_one(material_id, settings, eos=True)
    emit(st.result(run["results"][0]["id"]) if run["results"] else show(run))


@groups["phase"].command("analyze")
def analyze(path: Path | None = None):
    """Pass JSON with entries and elements or leave empty for all local predictions."""
    from .phase import diagrams, hull

    emit(hull(**read(path)) if path else diagrams())


@groups["discover"].command("create")
def register(config: Path):
    from .lab import create

    emit(show(create(read(config))))


@groups["discover"].command("status")
def status(run_id: str | None = None):
    emit(
        show(st.run(run_id))
        if run_id
        else [
            dict(id=r["id"], name=r["config"]["name"], status=r["status"], summary=r["summary"])
            for r in st.runs()
        ]
    )


def perform(run_id, action, background):
    from . import lab

    r = lab.change(run_id, action)
    if r["status"] == "queued":
        if background:
            lab.launch()
        else:
            lab.worker(only=run_id)
    emit(show(st.run(r["id"])))


@groups["discover"].command("run")
def start(run_id: str, background: bool = False):
    perform(run_id, "run", background)


@groups["discover"].command("resume")
def resume(run_id: str, background: bool = False):
    perform(run_id, "resume", background)


@groups["discover"].command("pause")
def pause(run_id: str):
    perform(run_id, "pause", False)


@groups["discover"].command("cancel")
def cancel(run_id: str):
    perform(run_id, "cancel", False)


@groups["experiment"].command("run")
def experiment(config: Path):
    from .lab import execute

    emit(show(execute(read(config))))


@groups["experiment"].command("reproduce")
def reproduce(run_id: str):
    from .lab import change

    perform(change(run_id, "reproduce")["id"], "run", False)


@groups["verify"].command("candidate")
def verify(result_id: str):
    from . import crystals as xt
    from . import lab

    r = st.result(result_id)
    if r["status"] != "converged":
        raise ValueError("Only converged candidates can be verified")
    run = st.run(r["run"])
    check = lab.alternative(
        xt.atoms_from(st.material(r["relaxed_id"])), lab.Campaign.model_validate(run["config"])
    )
    with st.db(True) as c:
        c.execute(
            "UPDATE results SET payload=json_set(payload,'$.manual_verification',json(?)) WHERE id=?",
            (st.dumps(check), result_id),
        )
        st.event(c, r["run"], f"Independent check of {result_id} · {check['status']}")
    emit(check)


@groups["policy"].command("history")
def history():
    emit(st.policies())


@groups["policy"].command("rollback")
def rollback(policy_id: str):
    emit(st.rollback(policy_id))


@groups["benchmark"].command("run")
def benchmark(suite: str = "reference", fetch: bool = False):
    """reference, comparison, hardware or wbm. Only wbm --fetch requests remote data."""
    from . import benchmark as b

    if suite == "reference":
        emit(b.run_reference())
    elif suite == "comparison":
        emit(b.comparison())
    elif suite == "hardware":
        from .physics import doctor

        emit(b.write("hardware", doctor(True)))
    elif suite == "wbm":
        from .wbm import run

        emit(b.write("wbm", run(st.home() / "archives", fetch=fetch)))
    else:
        raise ValueError("Choose reference, comparison, hardware or wbm")


@groups["report"].command("export")
def report(run_id: str, directory: Path = Path("exports")):
    from .reports import package

    path = package(run_id, directory)
    emit({"archive": str(path), "sha256": st.checksum(path)})


def main():
    try:
        app()
    except Exception as ex:
        print(json.dumps({"error": type(ex).__name__, "detail": str(ex)}), file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
