# Lightweight solids study

**The most consistent passing cell was derived from the known MgAl₂O₄ spinel prototype.** Its model density was 3.464 g/cm³. The predicted fixed-shape bulk modulus was 173.3 GPa with CHGNet, 172.7 GPa under tighter relaxation and a different volume grid, and 174.1 GPa after a separate MACE-MP optimization. There is no evidence here of a new compound or experimental verification.

[Portable evidence archive](element-208cf4905e404349.zip) · [HTML report](study/report.html) · [PDF report](study/report.pdf) · [Raw table](study/results.csv) · [Reproduction comparison](replay.json)

## Design and accounting

The [preregistered local plan](../examples/comparison.json) used seeds 17, 73 and 42, a cap of ten relaxation attempts per arm, 16 atoms per cell, and the [same numerical settings](../examples/lightweight.json). Each arm started with the same set of 26 prototypes and a frozen reference registry. There was no transfer of model labels, answers or fitted search state across the four arms. Post-hoc follow-ups were performed separately. Wall times were measured on the M4 desktop with other work running. This is an equal-attempt comparison. Time, optimizer steps and calls to the potential varied.

A hit requires a nonduplicate converged structure with an accepted EOS, ρ ≤ 3.7 g/cm³ and B − 0.5s ≥ 85 GPa, where s is the maximum displacement of the estimated modulus across two alternative fits. Each arm counts distinct hits within that run. Repeats across seeds are not unique discoveries. The table uses [the stored comparison](comparison.json).

| Policy | Hits per 10, by seed | Mean hits | Mean run time, s | Mean hypervolume | Mean accepted fits |
| --- | --- | ---: | ---: | ---: | ---: |
| Random | 3, 1, 1 | 1.67 | 8.24 | 356.0 | 9.00 |
| Enumeration | 1, 1, 1 | 1.00 | 8.82 | 408.5 | 9.00 |
| Fixed evolution | 3, 0, 3 | 2.00 | 17.08 | 382.3 | 7.00 |
| Adaptive | 4, 3, 3 | 3.33 | 19.04 | 435.0 | 8.67 |

All 120 proposals reached relaxation. Six reached the step cap, four became duplicates after relaxation and 110 retained distinct converged results in their runs. Nine of the 110 lacked an accepted EOS, leaving 101 rankable results. All 24 passing evaluations were retained. The evolution run with seed 73 had zero hits. Total time across arms was 159.55 s wall and 155.52 s CPU. Peak benchmark process RSS was 834 MB. Cache reuse was disabled. No GPU utilization percentage was available. Detailed per-run times, first-hit latency, storage deltas, diversity and failure fractions are in the JSON. A negative database delta can result from a SQLite WAL checkpoint.

Adaptive search gained 1, 2 and 2 hits over random. A 10,000-resample paired bootstrap of these three differences gave percentiles of 1 to 2 extra hits. This estimate is extremely unstable with only three pairs. The adaptive arm also took about 2.31× as long. In aggregate the random arm had slightly more hits per second. The small pool rewards the chosen oxygen prior. **No policy was automatically promoted.** The fixed evolutionary arm selects a neighbor of a Pareto elite from the remaining pool. It is a restricted baseline with no crossover.

## Seed 42, adaptive arm

Nine of ten relaxations converged. Quartz failed the EOS quality test. The idealized MgSiO₃ perovskite reached the step limit. Eight structures had accepted fits, six were nondominated, and three met both requested bounds.

| Starting prototype and relaxed CIF | Density, g/cm³ | CHGNet B, GPa | Fit sensitivity, GPa | Tighter B, GPa | MACE B, GPa | Front |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [MgAl₂O₄ spinel](study/06-9213ea705106457e/final.cif) | 3.464 | 173.3 | 0.60 | 172.7 | 174.1 | Yes |
| [MgO wurtzite](study/02-91289516bc014b10/final.cif) | 2.719 | 91.0 | 0.45 | 101.2 | 97.4 | Yes |
| [MgO CsCl starting cell](study/10-959c79756ebf4afa/final.cif) | 3.469 | 129.5 | 4.43 | 125.6 | 148.9 | No |

The [tightening check](sensitivity.json) used a 0.008 eV/Å force criterion, 0.05 GPa stress criterion, 11 volumes over ±4% and 120 maximum steps. Corresponding symmetries were Fd-3m, P6₃mc and Fm-3m at 0.01 Å. The third structure returned to the rocksalt family. The wurtzite-derived model changed by about 10 GPa despite small same-curve fit sensitivity. That is direct evidence that s is inadequate as a physical error bar. All three passed the experimental clamped-ion finite-strain tensor checks. No inference about phonon stability follows.

[MACE calculations](mace.json) used a separately trained potential with overlapping MPtrj training data. These post-hoc checks do not change the recorded in-campaign corroboration count of zero. [COD 9002844](https://www.crystallography.net/cod/9002844.html) documents a related spinel with Mg/Al site mixing. The importer correctly rejected it as disordered. An [explicitly ordered proxy](spinel.json) based on its cell and oxygen coordinate matched. The registry assessment at campaign start remains preserved separately. No oxide hull is reported because there was no consistent oxygen endpoint. The incomplete elemental comparisons for the Si-hcp, Al-bcc and Mg-fcc inputs were about 0.249, 0.021 and 0.001 eV/atom above their restricted CHGNet hulls.

![Stored frontier and energy–volume traces](study/response.png)

## Reference checks and failures

The [reference experiment](reference.json) applied a seeded perturbation to each tabulated starting geometry. Densities in the reference column were calculated from the tabulated lattice and natural masses. The relaxed a values are volume-equivalent conventional cubic parameters. The [experimental modulus compilation, Tables II and III](https://www.osti.gov/servlets/purl/1535827) has different temperature and zero-point assumptions from the model.

| Reference | a input → relaxed, Å | ρ input → relaxed, g/cm³ | Reference B, GPa | Predicted B, GPa | Relative error |
| --- | --- | --- | ---: | ---: | ---: |
| Diamond Si | 5.431 → 5.462 | 2.329 → 2.290 | 99.2 | 79.3 | −20.0% |
| fcc Al | 4.050 → 4.039 | 2.699 → 2.720 | 79.4 | 52.9 | −33.4% |
| Rocksalt MgO | 4.211 → 4.258 | 3.584 → 3.468 | 165.0 | 129.4 | −21.6% |

The within-20% modulus hypothesis failed for all three at full precision. [Tersoff Si](control-Si-diamond.json) gave 97.7 GPa and [EMT Al](control-Al-fcc.json) gave 39.4 GPa. Agreement of shape or density does not validate the second derivative of energy. A preliminary clamped quartz run gave 167.2 GPa. Allowing internal coordinates to relax invalidated its fit, so no replacement modulus is reported.

The [uncached replay](replay.json) reproduced 294 main trajectory frames on this host. All stored comparisons of positions, lattice, force, stress, energy and accepted moduli had zero observed difference. This check does not cover other hardware. The [warm hardware probe](hardware.json) timed three two-atom Si single points at 92.6/s CPU and 16.6/s Metal. This small workload supports the CPU default.

## External benchmark and DFT

The [Matbench Discovery re-score](wbm.json) used the archived CHGNet submission and WBM summary, covering 256,963 materials. F1 was 0.6104, MAE 0.0611 eV/atom and stable-candidate enrichment 3.104. There were 31,926 true positives, 29,985 false positives, 184,290 true negatives and 10,762 false negatives. Two outliers were counted as missing. On the 215,488 unique-prototype entries F1 was 0.6113 with zero missing. This is local scoring of published predictions. It says nothing directly about the accuracy of this study's relaxed-ion moduli.

[Quantum ESPRESSO](qe-si.json) completed a separate two-atom Si SCF resolution sweep. Raising the wavefunction cutoff from 48 to 60 Ry changed energy by 0.228 meV/atom, followed by a change of 1.585 meV/atom from an 8³ to a 10³ mesh. The 2 meV/atom resolution checks passed. All three outputs also reported floating-point exception flags. Their status is **review required**. These energies were excluded from all hulls and property claims.
