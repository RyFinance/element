# Quantum checks for ordered AlN–SiC spacers

[Machine-learning screen](../acoustic/README.md) · [Starting geometries](starts.json) · [Database queries](prior.json)

## Question and decision

Can an ordered spacer carry longitudinal sound along its normal at least 2% faster than 2H-AlN and keep both basal principal mismatches within 0.5%? These exploratory targets come from the earlier screen. A layer above a mixture in energy would need a separate explanation for its persistence. Even a positive acoustic screen leaves fabrication, disorder, losses, piezoelectric coupling, device Q and novelty open.

| Study key | Source | Purpose |
|---|---|---|
| lead | ABABAC-AAAASS, Al₂SiCN₂ | Original highest predicted speed gain |
| peer | ABABAC-SAAAAS, Al₂SiCN₂ | Lowest-energy other CHGNet ordering |
| alternate | ABABAC-AAAASA, Al₅SiCN₅ | Alternative with better predicted basal match |
| aln, sic | 2H-AlN, 4H-SiC | Relaxed speed and energy controls |
| cubic | JARVIS JVASP-8158 | 3C-SiC competitor |
| carbide, nitride | JVASP-2145, JVASP-9180 | Al₄C₃ and β-Si₃N₄ competitors |
| mixed_1, mixed_2 | 2 × 1 × 1 cells, seeds 3280 and 3281 | Two finite realizations of pair disorder at the lead composition |

## Reproduce locally

Use the [solver and archive installation](../../docs/research.md#optional-local-data-and-solvers). The first five inputs are stored here with the starting basal symmetry restored. The competing phases use the pinned JARVIS index. Other registries can use a separate absolute ELEMENT_HOME with the same local executables, index and PAWs. No candidate coordinates are submitted to a remote calculator. The full batch is computationally expensive. Check live work before initiating a run. Starting a second coordinator on the same study is blocked.

```sh
.venv/bin/python -m element.quantum_study status
.venv/bin/python -m element.quantum_study run --workers 4
.venv/bin/python -m element.quantum_study export --out .element/dftevidence
```

The queue keeps inputs, outputs and restart files under `.element/abinitio/<specimen>/<stage>`. Its live results are in `.element/abinitio/results/report.json` and its job counts and errors are in `.element/abinitio/queue.json`. Inspect the latter for blocked checks. The coordinator detects surviving solver processes, retains interrupted logs, and starts a fresh electronic solution using the last complete proposed variable cell where possible. The new minimization has its own BFGS history. Repeated jobs are never treated as replicates. The report includes final output hashes and the actual final geometry. No result is accepted from a partial output.

Read `quantum_study_status` over MCP for a compact live summary. Use `quantum_study_evidence` with a specimen and stage for individual records. For example, request `alternate` and `relax`, then `zz_plus` and `zz_minus`. Existing stdio clients may need to reconnect. Missing calculations stay absent. The evidence is separate from the earlier fixed-geometry and ML records.

## Numerical scope

- Quantum ESPRESSO 7.6 [pw.x](https://www.quantum-espresso.org/Doc/INPUT_PW.html), PBE, scalar-relativistic PSLibrary PAWs pinned by digest, fixed occupations and no spin polarization. The calculation assumes insulating cells. The SCF threshold is 10⁻⁸ Ry. The wavefunction and density cutoffs are 46 and 368 Ry for relaxations. Energy sensitivity checks use 57.5 and 460 Ry followed by denser k grids. The screening threshold is 2 meV/atom per change. Small energy differences between orderings should be compared to these changes. Energy convergence alone does not guarantee converged stress or elastic constants.
- Relax atoms and cell at zero pressure with BFGS, maintaining the starting crystal symmetry. The final SCF recalculates the basis for the new cell. Require final maximum force ≤0.02 eV/Å and largest stress component ≤0.2 GPa for the downstream free-cell screen. Do not infer unconstrained global stability from a symmetric periodic minimum. The 12-site grids start at 6×6×2, AlN at 6×6×6, and 4H-SiC at 6×6×3. See every record for the actual grids.
- Compute relaxed-ion stress slopes under ±0.8% engineering strains. At fixed strained cell, relax ions to a QE component threshold of 0.00005 Ry/bohr. Withhold a pair if a final force norm exceeds 0.002 eV/Å. For the selected high-symmetry c axes, v = √(C₃₃/ρ) in km/s using GPa and g/cm³. This omits open-circuit piezoelectric stiffening. The full elastic tensor uses xx, zz and yz central differences projected onto the crystal's symmetry-allowed elastic space. Check rank, fit residual and positive definiteness before interpreting the tensor. The axial estimate can be read while transverse strains are pending. For AlN and Al₅SiCN₅, a sensitivity check uses ±0.5% strain, 57.5 Ry, tighter ionic forces and the dense k mesh at the original equilibrium cell. A separate dense variable-cell optimization retests basal matching. Energy curvature C₃₃ uses [E(+h) + E(−h) − 2E(0)] / (Vh²). Agreement of the two stress and energy methods checks numerical consistency. Their shared DFT and symmetry assumptions still apply.
- For comparison, a one-dimensional series model weights the compliances 1/C₃₃ and densities of relaxed AlN and 4H-SiC by their volume fractions at the same composition. The resulting long-wavelength speed excludes interfacial effects, transverse coupling, piezoelectric stiffening and finite-period dispersion. It is a useful baseline for separating ordering from composition. It does not establish an advantage over a real multilayer device.
- The coherent-film test fixes the in-plane cell to relaxed AlN, then relaxes the out-of-plane lattice length and internal positions. It estimates an incremental axial response under constraint. No interfaces or dislocations are simulated. The two disordered models randomize which of twelve paired sites are SiC at fixed overall stoichiometry. They retain pair correlations and sample only a small fraction of configurations.
- Compare neutral formula mixtures by linear programming on atomic fractions at the same nominal cutoff and mesh tier. Positive excess energy means a lower-energy combination is known in this restricted set. These are static zero-temperature diagnostic comparisons. Neither a full convex hull nor formation from the elements is calculated. Any controls with incomplete sensitivity checks are explicitly listed.
- [DFPT](https://www.quantum-espresso.org/Doc/INPUT_PH.html) uses a 2×2×2 q grid and an electric-field response at Γ for the insulating reference. [q2r.x](https://www.quantum-espresso.org/Doc/INPUT_Q2R.html) and [matdyn.x](https://www.quantum-espresso.org/Doc/INPUT_MATDYN.html) interpolate the force constants along Γ–M–K–Γ–A–L–H–A, L–M and K–H and on a 6×6×6 mesh. Interpolation adds no independent q-point measurements. The workflow flags frequencies below −10 cm⁻¹ for investigation. Dense-grid convergence, polar-mode direction dependence and any small negative modes require review.
- A normal exit with IEEE floating-point flags remains under review. The raw diagnostics are included for every electronic step. A force check, stationary cell, positive acoustic slope, and dynamical stability are separate observations.

## Prior art

The bounded [OPTIMADE queries](prior.json) use all four elements and require exactly four species. They check a known AlN control for each service. Materials Project returned mp-1227998 and mp-1228997, with formulas AlCNSi and Al₉C₇NSi respectively. COD and OQMD returned zero family entries. All three services recovered the positive control. Alexandria returned server errors and contributes no evidence. These statements concern the recorded responses, including provider filters, on the query date.

- [Experimental SiC–AlN phase relationships](https://doi.org/10.1111/j.1151-2916.1988.tb07541.x) and [grown AlN–SiC alloy crystals](https://www.cambridge.org/core/journals/materials-research-society-internet-journal-of-nitride-semiconductor-research/article/aluminum-nitridesilicon-carbide-alloy-crystals-grown-on-sic-substrates-by-sublimation/56B52B2FF5856F0F38827080C9016C6B) document this family.
- [Burton et al.](https://doi.org/10.1063/1.3602149) studied ordered SiC–AlN layers. [Earlier multilayer experiments](https://pubs.aip.org/aip/apl/article-abstract/62/25/3333/526711/Aluminum-nitride-silicon-carbide-multilayer) also matter for any broad layering claim.
- [Impedance-matched HBAR research](https://arxiv.org/abs/2212.05768) and [work on AlN films on SiC](https://www.ntt-review.jp/archive/ntttechnical.php?contents=ntr202606fa5_s.html) establish closely related acoustic applications. [CN113904645A](https://patents.google.com/patent/CN113904645A/en) describes an AlN/SiC composite acoustic resonator. [US5326992A](https://patents.google.com/patent/US5326992A) discusses SiCAlN in another device context.
- Searches included reduced and reordered formulas, SiCAlN, six-layer polytypes, AlN/SiC superlattices and high-velocity acoustic spacers. The exact atomic registries remain unresolved. Literature and patent searches were targeted and incomplete. No patent claim chart, exhaustive structure comparison, patentability opinion or experimental discovery is implied.

## Auditing a snapshot

The export command writes a portable `solver-logs.zip` for completed records. The files retain the solver output including warnings. The original absolute PAW directory is replaced with `../../archives` in inputs and outputs. The archive's `sha256.json` records both original and portable digests. Original hashes correspond to the records in `report.json`. The portable files can be checked independently. Place the matching PAWs under `archives` at the extraction root and run inside each stage directory. Phonon inputs share the cutoff directory and require a fresh cutoff SCF first. Scratch data, binaries and PAWs are excluded. The files ending in `-fine.cif` use separate dense variable-cell relaxations. Unsuffixed structures use the initial relaxations.

For a running study, `.venv/bin/python -m element.quantum_study export --after-run --out .element/abinitio/final` waits on the coordinator's file lock before producing a fresh package. A stopped queue can still leave missing checks. Read the resulting `findings.md` alongside `queue.json` and inspect any errors before drawing conclusions.

## Additional stability controls

Run `.venv/bin/python -m element.stability --sic-control --out .element/abinitio/assessment` after the free-cell and coherent calculations. This adds a 4H-SiC constrained control outside the 78 planned stages. Omit `--sic-control` to analyze existing outputs without launching a relaxation. It reads complete Γ matrices and runs [dynmat.x](https://www.quantum-espresso.org/Doc/INPUT_DYNMAT.html) in temporary directories. No partial dispersion counts as a completed phonon stage.

The candidate and reference calculations use the same in-plane AlN cell, 46 Ry wavefunction cutoff and the original reciprocal sampling tier. The energy comparison uses atomic fractions of each binary. Multiplying the excess per atom by the number of atoms in one repeat and dividing by the basal area gives the equivalent energy per area of that repeat. No explicit interface, defect or vibrational entropy is included. The [additional input](sic/coherent/pw.in) and [output](sic/coherent/pw.out) are portable text copies with normalized trailing whitespace and a relative PAW directory. Hashes in the supplement refer to original files.

For complex displacement vectors uᵢ, the translation fraction is N |mean(uᵢ)|² / Σᵢ |uᵢ|². This uses the Euclidean norm of the printed displacements. It is a geometric diagnostic, not a scattering intensity. For the corrected modes require three fractions above 0.9999 with absolute frequencies below 0.01 cm⁻¹. Keep every other mode regardless of sign. The Γ check omits a directional nonanalytic correction. The independent grid calculation and interpolation remain necessary.

## Phonon cross-checks

The original 78 stages include 73 electronic calculations and five complete DFPT workflows. A supplemental coherent SiC relaxation, zone-center vibration checks and two additional wavevectors each for AlN and Al₅SiCN₅ are outside that count.

Reproduce the follow-up after completing the primary study. The refinement reuses the four common dynamical matrices, checks the wavevector identities, and computes both missing ones with the original SCF wavefunctions. It requires the local cutoff scratch files. Use a fresh output folder if the inputs change.

```sh
.venv/bin/python -m element.phonon_check --out .element/review/phonon-check
.venv/bin/python -m element.refinement --out .element/review/phonon-check/refined
.venv/bin/python -m element.stability --out .element/review
```

- For each crystal, evaluate a 12×12×12 interpolated grid and fit the acoustic slopes at ±0.0005, ±0.001, ±0.0015 and ±0.002 cycles/Å along c. The physical wavelengths agree across crystals. The program checks wavevector units, opposite directions and at least 99% longitudinal displacement weight in the acoustic triplet. The least-squares line goes through the origin. For k in cycles/Å and spectroscopic frequency ν in cm⁻¹, v in km/s equals ν times the speed of light in m/s times 10⁻¹¹ divided by k. No real speed is reported for a branch with a nonpositive sample.
- Sample 205 unit directions on a hemisphere at four radii (0.001, 0.003, 0.01 and 0.02 cycles/Å). Report the most negative signed frequency across the 820 evaluations. A negative value denotes an imaginary mode. A sample count is not a probability. Interpolation adds no independent DFPT measurements.
- The [Quantum ESPRESSO matdyn documentation](https://www.quantum-espresso.org/Doc/INPUT_MATDYN.html) defines the three acoustic sum rules used here. The simple rule corrects on-site terms. The crystal rule projects out rigid translations. The all rule also imposes rotations and Huang conditions for vanishing stress. For the latter we write and read the long-range force constants as required for polar solids, using [q2r](https://www.quantum-espresso.org/Doc/INPUT_Q2R.html) and matdyn. See [Lin, Poncé and Marzari](https://doi.org/10.1038/s41524-022-00920-6). These corrections constrain the same underlying results. They cannot prove that a soft mode is a numerical artifact.
- Files under `phonon-check` include archived force constants, input lists, signed frequencies and normalized axial displacements. Unsuffixed ZIPs contain translation-projected grid and axial results. The suffix `-constrained` denotes all sum rules in a free crystal, separate from the film calculation. The suffixes `-angular`, `-simple` and `-all` identify near-Γ tests. The `-lr` archives hold dynamical matrices and long-range force constants. The refined `-matrices` archives include the extra ph.x logs. Only 2×2×2 and 2×2×4 refer to direct DFPT meshes.
- Review the original solver warnings, including the small q2r Fourier residuals and reported floating-point flags. The −10 cm⁻¹ threshold is a flag for review. Smaller negative values remain visible, including near-zero translation residuals on the order of 0.0003 cm⁻¹.
