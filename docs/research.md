# Research with Element over MCP

[Completed study](../benchmarks/ordered/README.md) · [Server](../element/mcp_server.py) · [Client](../scripts/assess_series.py)

Run `uv sync --frozen` at the checkout root. Register the absolute path to `.venv/bin/element-mcp` as a local stdio command. An alternative is the checkout's Python with arguments `-m element.mcp_server`. No HTTP service or token is needed. The server initializes the same SQLite registry as the workstation. Use an absolute `ELEMENT_HOME` in the client environment to isolate a study. No tool accepts a file path, URL or command. Tool results include private research data visible to the calling client.

## A first investigation

Ask the agent to prepare the olivine series, screen it alongside all three controls, compare beam and axial mass, and audit the lowest reaction gap. Or use these tools in order.

1. `inventory` searches the registry by name, formula or material ID, and returns recent runs. Reuse completed runs when possible.
2. `prepare_series` saves starting cells and returns material IDs. Choose `spinel` for two Mg₃Al₂SiO₈ orderings, `spinel_2x` for fifteen Mg₅Al₆SiO₁₆ orderings or `olivine` for six Mg₇Al₂Si₃O₁₆ orderings. Repeated calls reuse identical records. The prototype benchmark pool stays frozen.
3. `screen` takes a name and a list of distinct material IDs, including the three control values. It also accepts other local ordered cells. Each call creates a campaign and starts a worker scoped to it. Limit 20 cells of up to 32 sites each. CHGNet runs on CPU, sometimes for several minutes. Use `tight=true` to rerun all controls and selected inputs with stricter settings. Existing CLI and workstation controls can pause or cancel runs.
4. `inspect_run` takes a run ID. Check for completion and failures. Save the input material IDs, result IDs and relaxed material IDs separately.
5. `compare_applications` takes the run ID and `control_material_ids` from step 2. Supply every relevant benchmark. The best benchmark for each use is chosen from those supplied. Missing or rejected control tensors withhold mass comparisons. The energy calculation independently uses the compatible converged subset and reports each product weight. Never interpret a withheld comparison as zero.
6. `audit_result` takes a result ID. Review the original registry snapshot, current prototype matches, optional pinned WBM formula coverage, calculation warnings and follow-ups. The prototype bank includes hypothetical packings. Check publications, databases, alternative cells, site disorder and prior uses separately.
7. `diffraction_contrast` takes the candidate result ID and one to six control **result** IDs, such as the products in step 5. It returns simulated lines from primary relaxed structures. Vary `separation_deg` between 0.05 and 2 to check sensitivity to peak overlap. Lattice errors, texture, thermal effects and broadening can invalidate the comparison.

## Re-read the local study

The following commands request completed results over MCP. Use the IDs returned by your own run on a fresh registry.

```sh
.venv/bin/python scripts/assess_series.py 13579fa80cd64ffa \
  c0430e356779df4f00f7 7fe51c9c7d8d2561f04a 9b0662544bd79d4081cc \
  --mace --out .element/first-review.json
```

The doubled-cell and tight run IDs are `28cc432d1f7844d3` and `0e8dad7f91f84d08`. Use the same control IDs and omit `--mace`. For new MACE checks, prepare the [separate environment](verification.md), then run `verification/.venv/bin/python -m element.mace_check --elastic --out .element/elastic-check.json` followed by the relaxed material IDs, including all controls. The check registers locally. Select `model="mace"` in the comparison to read the latest matching pinned elastic calculation per result. A changed geometry, failed check or missing record cannot fall back to primary data.

## Assumptions

The substitution Mg²⁺ + Si⁴⁺ ↔ 2Al³⁺ preserves formal charge. The generator identifies equivalent edits under parent space group operations at 0.01 Å. Spinel trials include both octahedral Si and a transfer to a tetrahedral Mg site with compensating Mg on octahedral sites. The forsterite start uses the theoretical structure by W. H. Baur, American Mineralogist 57, 709–731 (1972), [COD 9000267 revision 291269](https://www.crystallography.net/cod/9000267.html), transformed from Pbnm to Pnma. Only one chosen doubled lattice and a small subset of possible substitutions are explored.

At fixed length and axial stiffness, area scales as 1/E. For geometrically similar cross sections in bending, second moment scales with area squared, so required area scales as 1/√E. Mass scales with area times density. Element therefore maximizes E/ρ or √E/ρ and reports 100 × (1 − best control index / trial index) as percent mass saved. E is a clamped-ion Voigt–Reuss–Hill Young's modulus in GPa and ρ is in g/cm³. These idealized comparisons ignore fracture, fatigue, buckling, processing, porosity, anisotropy in the part and temperature.

For reaction energies, minimize the control mixture's per-atom energy subject to nonnegative weights and conservation of each species' atom fraction. Subtract that minimum from the trial's energy per atom. Only compatible unconstrained variable-cell relaxations participate. This comparison answers a narrower question than the elemental convex hull. Negative gaps cannot rule out lower-energy phases outside the supplied set.

## Acoustic spacers

The [study](../benchmarks/acoustic/README.md) searches for passive layers in a thickness-mode AlN resonator. Reconnect existing stdio clients to refresh the tool list. These runs share the workstation registry. The acoustic decisions live in the MCP report, independently of the legacy bulk and density filter in the workstation.

### Optional local data and solvers

Install from the repository root. Only the first-time installers below require public downloads. The JARVIS installer also requests Crossref titles for five fixed public topics. The searches never include private coordinates. WBM is an optional formula cross-check described under [benchmarks](verification.md). Install the isolated MACE environment and QE only for their respective checks.

```sh
.venv/bin/python -m element.prior --fetch
uv sync --frozen --project verification --python 3.11
verification/.venv/bin/python -c 'from element.mace_check import weights; weights(fetch=True)'
bash scripts/setup-qe.sh
.venv/bin/python -m element.electronic --fetch
```

1. Call `acoustic_search` for 30 short-period trials, then again with `six_layers=true` for 30 AlN-rich trials. Each run adds 2H-AlN, 4H-SiC and hBN. Use `inspect_run` until completed and read `acoustic_report`. Review missing tensors, failures and reference errors alongside model gains.
2. Supply a trial result ID to `ordering_challenge` to find its lowest-energy alternative at fixed composition. Examine `audit_result` for local, WBM, JARVIS and literature coverage. A formula hit and a structural match convey different information. No result certifies novelty.
3. Call `verify_material` on the AlN reference, SiC, trial and rival separately with `kind="chgnet"` and `kind="mace"`. Each call starts a local job. Poll `verification_status` with its ticket. Read `physical_evidence`, then rerun the report and challenge. Missing controls withhold comparisons. `completed` describes the worker. Check the returned scientific assessment too.
4. To investigate electronic properties use `kind="dft"` or `"dft_optical"`. These local calculations can take tens of minutes. The electronic workflow checks fixed, neutral, spin-paired occupations with six empty bands. Use it only for plausible insulators. Cells are limited to 12 sites, 16 Å edges and 350 Å³. A failed final mesh check can be investigated with `.venv/bin/python scripts/refine_mesh.py TICKET` on a DFT ticket. This adds one denser mesh and retains the failure. It cannot certify the geometry.
5. Use `diffraction_contrast` with both end members and the competing ordering. Compare at several angular separations. Review weak or overlapping peaks before proposing powder diffraction as the deciding measurement.

For a bounded automated queue, the client below talks to the local MCP server over stdio. It selects the largest clamped gains among screen hits, verifies AlN and those trials and skips recorded evaluations. Request SiC and negative controls separately. Replace the IDs with those from the new registry when reproducing.

```sh
.venv/bin/python scripts/shortlist.py d47229d8eea94c81 chgnet --limit 4
.venv/bin/python scripts/shortlist.py d47229d8eea94c81 mace --limit 4
.venv/bin/python scripts/acoustic_study.py 3b33ba80f2c34636 d47229d8eea94c81 --out .element/review
```

The export contains JSON and round-trip checked primary-geometry CIFs. Keep the original registry and ticket directories for raw inputs and solver logs. The first run supplies control energies only if the corresponding geometries have identical checksums. Model energy comparisons additionally require matching settings and calculator identity.
