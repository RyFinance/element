"""Local stdio research tools. No client paths, downloads or shell commands."""

from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from . import acoustic, assessment, followup, lab, series
from . import storage as st

app = FastMCP(
    "Element",
    instructions=(
        "Private Mg/Al/Si/O solids and B/Al/Si/C/N ceramics. Start with inventory. Prepare a series, then screen "
        "material IDs alongside controls. Inspect the run before assessing applications. "
        "Predictions and local mismatches do not establish discovery, stability or fitness."
    ),
)
READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
ADD = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


@app.tool(annotations=READ)
def inventory(query: str = "", limit: Annotated[int, Field(ge=1, le=50)] = 10) -> dict[str, object]:
    """Search local material names, formulas and IDs. Also list recent runs (unfiltered)."""
    materials = st.materials(query)
    with st.db() as db:
        runs = db.execute(
            """SELECT id,status,json_extract(body,'$.config.name') AS name
            FROM runs ORDER BY rowid DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return {
        "total_matches": len(materials),
        "materials": [
            {k: m[k] for k in ("id", "name", "formula", "kind", "space_group", "n_atoms")}
            for m in materials[:limit]
        ],
        "recent_runs": [dict(row) for row in runs],
    }


@app.tool(annotations=ADD)
def prepare_series(family: Literal["spinel", "spinel_2x", "olivine"]) -> dict[str, object]:
    """Store distinct ordered Mg+Si ↔ 2Al trials and three controls. No model runs."""
    return series.prepare(family)


@app.tool(annotations=ADD)
def screen(
    material_ids: Annotated[list[str], Field(min_length=1, max_length=20)],
    name: Annotated[str, Field(min_length=1, max_length=100)],
    tight: bool = False,
) -> dict[str, object]:
    """Queue CHGNet relaxation, EOS and clamped elasticity for up to 20 local cells (≤32 sites).
    Include controls from prepare_series. Tight changes tolerances and volume grid. Returns run ID.
    """
    if len(set(material_ids)) != len(material_ids):
        raise ValueError("Repeated material ID")
    if any(st.material(mid)["n_atoms"] > 32 for mid in material_ids):
        raise ValueError("Use cells with at most 32 sites")
    settings = {"elastic": True}
    if tight:
        settings.update(fmax=0.008, stress_tol=0.05, steps=120, volume_span=0.04, volume_points=11)
    run = lab.create(
        {
            "name": name,
            "material_ids": material_ids,
            "elements": sorted({s for mid in material_ids for s in st.material(mid)["symbols"]}),
            "budget": len(material_ids),
            "max_atoms": 32,
            "question": "Which cells improve mass efficiency at equal stiffness against controls?",
            "hypothesis": "Ordered variants improve stiffness per mass without an energy penalty.",
            "policy": "enumerate",
            "verify": False,
            "settings": settings,
        }
    )
    rid = run["id"]
    lab.change(rid, "run")
    lab.launch(only=rid)
    return {"run_id": rid, "inputs": len(material_ids), "settings": run["config"]["settings"]}


@app.tool(annotations=READ)
def inspect_run(run_id: str) -> dict[str, object]:
    """Get progress, failures and result IDs. Legacy density and bulk hits are not application tests."""
    run = assessment.annotate(st.run(run_id, compact=True))
    keys = (
        "id",
        "name",
        "material_id",
        "relaxed_id",
        "formula",
        "status",
        "reason",
        "density",
        "bulk_modulus",
        "uncertainty",
        "novelty",
        "application",
        "step",
        "cache_hit",
    )
    return {
        "run_id": run_id,
        "status": run["status"],
        "settings": run["config"]["settings"],
        "inputs": run["config"]["material_ids"],
        "summary": run["summary"],
        "scope": "Hits use density and bulk only. Novelty refers only to the frozen registry. Check audit_result for built-in prototype matches and compare_applications for stiffness.",
        "results": [{k: r[k] for k in keys if k in r} for r in run["results"]],
    }


@app.tool(annotations=READ)
def compare_applications(
    run_id: str,
    control_material_ids: Annotated[list[str], Field(min_length=1, max_length=20)],
    model: Literal["primary", "mace"] = "primary",
) -> dict[str, object]:
    """Compare completed trials with same-run controls for beams and axial parts and balanced reactions.
    Supply input control material IDs. Negative savings mean heavier parts. Select mace to read
    separately registered elastic follow-ups only. Missing checks remain missing.
    """
    return assessment.compare(run_id, control_material_ids, model)


@app.tool(annotations=READ)
def audit_result(result_id: str) -> dict[str, object]:
    """Review provenance, local and prototype matches, WBM formula coverage, JARVIS geometry, related literature, phase gaps and follow-ups."""
    return assessment.audit(result_id)


@app.tool(annotations=READ)
def diffraction_contrast(
    result_id: str,
    control_result_ids: Annotated[list[str], Field(min_length=1, max_length=6)],
    separation_deg: Annotated[float, Field(ge=0.05, le=2)] = 0.5,
) -> dict[str, object]:
    """Simulate ideal powder XRD lines away from control peaks. Use result IDs for both sides."""
    return assessment.diffraction(result_id, control_result_ids, separation_deg)


@app.tool(annotations=ADD)
def acoustic_search(six_layers: bool = False) -> dict[str, object]:
    """Launch 30 ordered acoustic spacer trials plus three controls. Select six_layers for the AlN-rich extension."""
    return acoustic.launch(six_layers)


@app.tool(annotations=READ)
def acoustic_report(run_id: str) -> dict[str, object]:
    """Compare basal mismatch and quasi-longitudinal velocity with AlN, including available relaxed checks."""
    return acoustic.report(run_id)


@app.tool(annotations=READ)
def ordering_challenge(result_id: str) -> dict[str, object]:
    """Compare a converged acoustic trial to the lowest-energy other ordering at its formula. Follow up both IDs."""
    return acoustic.challenge(result_id)


@app.tool(annotations=ADD)
def verify_material(
    result_id: str, kind: Literal["chgnet", "mace", "dft", "dft_optical"]
) -> dict[str, object]:
    """Launch one local ≤12-site follow-up. CHGNet/MACE run phonons, heat capacity and relaxed elasticity.
    DFT checks fixed-geometry PBE energies, forces and gaps. Optical adds DFPT dielectric response.
    Requires installed weights or QE and pinned UPFs. Jobs can take tens of minutes. Read the returned ticket.
    """
    return followup.start(result_id, kind)


@app.tool(annotations=READ)
def verification_status(ticket: str) -> dict[str, object]:
    """Inspect background verification. Completion can still require scientific review."""
    return followup.status(ticket)


@app.tool(annotations=READ)
def physical_evidence(result_id: str) -> dict[str, object]:
    """Read recorded phonon, heat capacity, relaxed stiffness and PBE optical checks without launching work."""
    rows = []
    for f in st.result(result_id)["followups"]:
        if f["method"] in ("QE-PBE", "QE-PBE mesh diagnostic"):
            rows.append(f)
        elif "phonons" in f:
            rows.append(
                {k: v for k, v in f.items() if k not in ("calculator", "elastic", "geometry")}
                | {"elastic": {k: v for k, v in f["elastic"].items() if k != "samples"}}
            )
    return {
        "checks": rows,
        "scope": "Sampled harmonic modes, coarse heat capacities and fixed-geometry PBE. Check status before interpretation.",
    }


@app.tool(annotations=READ)
def quantum_study_status() -> dict[str, object]:
    """Live DFT campaign on the five acoustic study cells and rivals. Check residuals, calibration, convergence and missing stages."""
    from .quantum_study import status

    return status()


@app.tool(annotations=READ)
def quantum_study_evidence(
    specimen: Literal[
        "lead", "peer", "alternate", "aln", "sic", "cubic", "carbide", "nitride", "mixed_1", "mixed_2"
    ],
    stage: Literal[
        "relax",
        "dense",
        "extra",
        "cutoff",
        "xx_plus",
        "xx_minus",
        "yz_plus",
        "yz_minus",
        "zz_plus",
        "zz_minus",
        "coherent",
        "fine_cell",
        "fine_plus",
        "fine_minus",
        "film_plus",
        "film_minus",
        "phonons",
    ],
) -> dict[str, object]:
    """Read one completed PBE or DFPT calculation, including its geometry or dispersion, for local review."""
    from . import quantum_study as study

    if (specimen, stage) not in study.jobs():
        raise ValueError("Stage not planned for this specimen")
    data = study.check(specimen, stage)
    return {
        "specimen": specimen,
        "stage": stage,
        "state": "review" if data else "incomplete",
        "data": data,
    }


def main():
    st.init()
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
