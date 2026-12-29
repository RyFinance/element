"""Local-only workstation transport. No remote inference, file paths or arbitrary commands."""

from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import crystals as xt
from . import assessment, lab, phase
from . import storage as st
from .schema import Campaign, Model


@asynccontextmanager
async def lifespan(app):
    st.init()
    with st.db(True) as c:
        lab.recover(c)
        restart = c.execute("SELECT 1 FROM runs WHERE status='queued'").fetchone()
    if restart:
        lab.launch()
    yield


app = FastAPI(title="Element", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).hostname not in ("127.0.0.1", "localhost", "testserver"):
        return JSONResponse({"detail": "Only local requests accepted"}, 403)
    if request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Cross-site request refused"}, 403)
    res = await call_next(request)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    )
    if request.url.path.startswith("/api/"):
        res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(ValueError)
@app.exception_handler(KeyError)
def invalid(request, exc):
    return JSONResponse({"detail": str(exc)}, 404 if isinstance(exc, KeyError) else 422)


@app.get("/api/health")
def health():
    return {"application": "element-lab", "version": "0.1.0"}


@app.get("/api/materials")
def materials(q: str = ""):
    return st.materials(q)


@app.post("/api/materials")
def upload(file: UploadFile):
    with TemporaryDirectory() as tmp:
        dest = Path(tmp) / Path(file.filename or "input").name
        data = file.file.read(16_777_217)
        if len(data) > 16_777_216:
            raise HTTPException(413, "Use CLI import for files over 16 MiB")
        if dest.parent != Path(tmp) or dest.name in (".", ".."):
            raise ValueError("Invalid filename")
        dest.write_bytes(data)
        try:
            return st.ingest(dest)
        except Exception as ex:
            raise ValueError(f"Import error · {ex}") from ex


@app.get("/api/materials/{mid}/export")
def export_material(mid: str, format: str = "cif"):
    m = st.material(mid)
    if format not in ["cif", "poscar", "extxyz", "xyz", "traj", "csv", "json", "element", "parquet"]:
        raise ValueError("Unsupported format")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / (mid + "." + format)
        xt.write_structure(xt.atoms_from(m), path)
        return Response(
            path.read_bytes(),
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{path.name}"'},
        )


@app.get("/api/campaigns")
def campaigns():
    return [assessment.annotate(run) for run in st.runs(compact=True)]


@app.post("/api/campaigns")
def register(cfg: Campaign):
    return lab.create(cfg)


@app.get("/api/campaigns/{rid}")
def campaign(rid: str):
    return assessment.annotate(st.run(rid))


@app.post("/api/campaigns/{rid}/{action}")
def action(rid: str, action: str):
    row = lab.change(rid, action)
    if row["status"] == "queued":
        lab.launch()
    return row


@app.get("/api/campaigns/{rid}/export")
def export(rid: str):
    from .reports import package

    with TemporaryDirectory() as tmp:
        path = package(rid, Path(tmp))
        return Response(
            path.read_bytes(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{path.name}"'},
        )


@app.get("/api/results/{cid}")
def result(cid: str):
    return st.result(cid)


@app.get("/api/phases")
def phases():
    return phase.diagrams()


@app.get("/api/policies")
def policies():
    return [{k: v for k, v in x.items() if k != "training"} for x in st.policies()]


@app.post("/api/policies/{pid}/rollback")
def rollback(pid: str):
    return st.rollback(pid)


@app.get("/api/system")
def system():
    return lab.system()


@app.get("/api/prototypes")
def prototypes():
    return list(xt.prototypes())


class Generate(Model):
    prototype: str
    seed: int = Field(ge=0, le=2**32 - 1)
    strength: float = Field(1, ge=0, le=5)


def generate(g: Generate):
    a = xt.prototypes()[g.prototype]
    parent = next((m for m in st.materials(kind="reference") if m["name"] == g.prototype), None)
    if not parent:
        parent = st.save(a, g.prototype, "generated", a.info)
    child = xt.mutate(a, g.seed, g.strength)
    return st.save(child, f"{g.prototype} · seed {g.seed}", "generated", child.info, parent["id"])


app.post("/api/generate")(generate)


@app.get("/api/benchmarks")
def benchmarks():
    return {
        "reports": [
            {"name": p.name, "url": "/api/benchmarks/" + p.name}
            for p in sorted((st.ROOT / "benchmarks").glob("*"))
            if p.suffix in (".json", ".md", ".html", ".pdf", ".zip")
        ]
    }


@app.get("/api/benchmarks/{name}")
def report(name: str):
    if name not in {r["name"] for r in benchmarks()["reports"]}:
        raise KeyError(name)
    return FileResponse(st.ROOT / "benchmarks" / name)


dist = st.ROOT / "interface" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="workstation")
