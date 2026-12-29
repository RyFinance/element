# Verification and reproduction

All commands assume the repository root. The repository includes benchmark structures, solver logs and numerical results for reproduction. Keep your own generated structures, logs and exports private unless you have permission to share them.

## Local benchmarks

```sh
source .venv/bin/activate
element benchmark run --suite reference
element benchmark run --suite comparison
element benchmark run --suite hardware
element benchmark run --suite wbm --fetch
```

The last command requests the two digest-pinned public tables only if absent. Run the reference suite before the comparison on a fresh registry. Each benchmark command updates the corresponding JSON summary. Campaign records remain in SQLite. For an exact local replay of the stored seed-42 selection run `element experiment reproduce 208cf4905e404349`. The [replay script](../scripts/replay.py) additionally compares every paired frame. This requires the original registry. A fresh installation can repeat the study from the JSON configuration, with new IDs and the local library available at that time. The portable package contains the full input and result records.

## Alternative physics

The automatic alternative is elemental Tersoff for Si or EMT for Al when CHGNet is primary. The opposite comparison uses CHGNet. Automatic checks are restricted to provisional frontier members that hit the bounds or have a documented library match. Corroboration in campaign metrics requires both optimizations and fits, structure matching, relative bulk difference at most 15% and density difference at most 5%. These are research triage thresholds. MACE follow-ups remain separate.

The optional Apple Silicon CPU MACE environment is isolated because its dependency and model loading requirements differ. The approved [small MACE-MP-0 checkpoint](https://github.com/ACEsuit/mace-foundations/releases/tag/mace_mp_0) is pinned by SHA-256. Use the local relaxed **material** IDs, which differ from result IDs. For the original registry run the following.

```sh
uv sync --frozen --project verification --python 3.11
verification/.venv/bin/python -m element.mace_check --fetch --out .element/mace-repeat.json 062b5aa096b97bd9e880 22997d02b1f4ec9f8855 78526cb27c0f91b033d0
.venv/bin/python scripts/sensitivity.py
```

MACE starts from each saved CHGNet geometry, reruns BFGS and the same internal-site EOS with CPU float64, then records geometric agreement and modulus displacement. The separate sensitivity script changes the volume grid and optimization tolerances together, so it cannot isolate a single cause of the differences. See [results](../benchmarks/RESULTS.md).

## Experimental local DFT

The [Quantum ESPRESSO worker](../element/qe.py) accepts only small ordered cells, explicit occupation treatment and digest-pinned scalar-relativistic PBE UPF v2 files with usable cutoff recommendations. The [QE input reference](https://www.quantum-espresso.org/Doc/INPUT_PW.html) and [ASE interface](https://docs.ase-lib.org/ase/calculators/espresso.html) define the units and namelists. It writes a fresh job directory with provenance, inputs and manifest. A separate process runs the sequential resolution sweep when explicitly requested. The checkout contains no UPF or executable in Git. Setup needs mamba on arm64 macOS and internet on first use.

```sh
bash scripts/setup-qe.sh
.venv/bin/python -m element.qe examples/qe-si.json .element/new-si --execute --binary "$PWD/.element/qe-env/bin/pw.x"
```

Omit `--execute` to generate inputs only. Use a distinct output directory per attempt. The silicon test is closed shell PBE PAW with a two-site primitive cell, one MPI rank, no spin polarization and 10⁻⁸ Ry electronic convergence. Only a fixed-cell ionic BFGS step sequence is supported after cutoff and mesh differences pass. A normal termination with floating-point flags is held for review. The historical raw outputs are in .element/qe-si and the re-parsed diagnostics in [qe-si.json](../benchmarks/qe-si.json). ASE writes empty optional namelists that QE ignores. This implementation cannot certify DFT reliability or provide production band structures, gaps or DOS. DFT energies never enter the ML hulls.

## Experimental MatterGen bridge

The local executable adapter checks [four upstream checkpoint and config digests](../verification/mattergen.json) against [Microsoft's pinned release](https://github.com/microsoft/mattergen/tree/2a562b60d1f9d09ca23bad17fc91d8cc062fecec). A separately installed matching `mattergen-generate` and the local `checkpoints/<name>` directory with Git LFS contents are required. This machine did not execute diffusion sampling. Apple support is experimental upstream and peak memory is unknown. Sampling is optional and absent from the benchmark.

The accepted condition sets are empty for mattergen_base, chemical_system alone, ml_bulk_modulus alone, or chemical_system and energy_above_hull jointly on the corresponding joint checkpoint. Chemical system is a list of species with hyphens, without stoichiometric counts. No arbitrary properties or exact composition guidance are inferred. One batch of one or two is allowed. The adapter requests offline weights and captures the log, manifest and seed. Only domain-validated unique returned structures are registered as generated candidates. A null yield is allowed.

```sh
element crystal mattergen /path/to/checkpoints/chemical_system --properties '{"chemical_system":"Mg-O"}' --seed 42 --batch 1
```
