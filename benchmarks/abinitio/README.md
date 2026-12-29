# Is an ordered AlN–SiC spacer worth pursuing?

**Hold Al₅SiCN₅ (ABABAC-AAAASA) for independent validation.** All 78 original stages finished. Two extra DFPT wavevectors per crystal for AlN and Al₅SiCN₅ lowered the predicted longitudinal speed gain from 7.39% to 5.15%. Soft transverse modes depend on how the force constants are corrected. Of the three ordered cells tested with DFT, this is the only one that clears the original targets for sound speed and basal lattice match to AlN. A mixture of known crystals is lower in energy, the margin on lattice match is small, and the film has no experimental validation.

[Stability decision](decision.md) · [Phonon comparison](phonons.html) · [Original calculation results](findings.md) · [Model comparison](comparison.html) · [Dense relaxed structure](alternate-fine.cif) · [Methods and prior work](METHODS.md) · [Full numerical records](report.json) · [Solver logs](solver-logs.zip)

## Decision for a device researcher

The proposed use is a **passive spacer** in an AlN bulk acoustic resonator. In the idealized stack, replacing a given thickness of AlN with a faster layer shortens the acoustic transit time. The relevant question is whether a thin ordered region can do this while retaining coherence, low attenuation and adequate coupling. A speed gain in that layer alone would have a smaller effect on the whole resonator. For example, if the replaced AlN accounts for 10% of transit time, a 7.01% speed gain reduces total travel time by only about 0.65% at fixed thickness. This example assumes unchanged propagation elsewhere and ignores reflections.

| Relaxed crystal | Axial stiffness (GPa) | Speed (km/s) | Gain over AlN | Basal mismatch | Dense excess (meV/atom) |
|---|---:|---:|---:|---:|---:|
| 2H-AlN | 353.90 | 10.533 | reference | 0 | reference |
| 4H-SiC | 532.42 | 12.960 | +23.04% | 1.203% | reference |
| Al₅SiCN₅ · AAAASA | 411.03 | 11.369 | +7.94% | 0.477% | +25.78 |
| Al₂SiCN₂ · AAAASS | 427.07 | 11.594 | +10.07% | 0.636% | +30.39 |
| Al₂SiCN₂ · SAAAAS | 426.40 | 11.585 | +9.98% | 0.625% | +28.72 |

All three ordered cells use ABABAC stacking. The original screen requires ≥2% higher axial speed and ≤0.5% mismatch. The first four numerical columns use the initial relaxed cells and ±0.8% axial strains. The last column uses denser electronic grids for a separate static energy test. For Al₅SiCN₅ the comparison is one 12-atom cell against five formula units of AlN and one of SiC. Segregation is energetically favored in this calculation. Neither a kinetic barrier nor a growth window has been established.

## Attempts to disprove the result

- **Tighter electronic settings and smaller strain.** The ±0.5% test on the initial relaxed cells gives 11.373 versus 10.537 km/s, a 7.93% gain. Stress and energy curvature give 411.31 and 407.39 GPa for the candidate. Separately relaxing both cells on dense grids changes mismatch from 0.4768% to 0.4897%. This shift exceeds the remaining 0.0103 percentage point margin. The cutoff is a screening choice, and the classification is sensitive to small changes.
- **Force the basal lattice to match AlN.** Allowing the normal length and ions to relax gives 2.29 GPa in-plane tension and an estimated 11.271 km/s, still 7.01% above the matched AlN control. The simulation contains no explicit interface and cannot predict critical thickness or dislocation formation.
- **Compare with separate layers.** At the same composition an ideal long-wavelength series model gives 10.842 km/s. The ordered cell exceeds it by 4.86%. A real comparison needs interface, disorder and thickness effects. Pure SiC is faster still, with a larger mismatch.
- **Test whether the original ordering mattered.** CHGNet estimated gains of 5.62% and 0.26% for the two Al₂SiCN₂ orderings. DFT separates them by only 0.09 percentage point. Their dense energy difference is 1.67 meV/atom. The initial prediction of a large ordering advantage does not survive this test.
- **Check absolute accuracy.** The [Ioffe archive](https://www.ioffe.ru/SVA/NSM/Semicond/AlN/mechanic.html) reports AlN C₃₃ of 389 ± 10 GPa. Our control is about 9% lower. Electrical boundary conditions, temperature and the exchange-correlation approximation can affect comparisons. The internal agreement between numerical tests does not quantify the real error in the candidate's speed gain.

## Stability checks

The relaxed 5:1 candidate has a positive-definite stiffness tensor. Its lowest eigenvalue is 108.80 GPa and its symmetry fit has a 0.009% relative residual. The c-axis solution from this fit recovers 11.369 km/s. This uses the same strain calculations as the axial estimate. All five tested crystals passed this homogeneous-strain check.

The completed Γ matrix has raw frequencies of −31.38, −31.38 and −22.39 cm⁻¹ for the three lowest modes. Their displacement projections onto uniform translation exceed 99.8%. Enforcing the acoustic sum rule brings all three to zero within 0.001 cm⁻¹. The lowest internal mode is 115.76 cm⁻¹. The AlN control also had negative raw translations. These corrections warrant independent convergence checks. Γ cannot exclude a distortion with a longer period. [Numerical supplement](supplement.json) · [Mode calculation](gamma/alternate/dynmat.in)

**Does coherent strain reverse the energy preference?** An extra 4H-SiC calculation fixes its in-plane cell to the same relaxed AlN reference. The constraint costs 5.467 meV/atom in SiC and 0.694 meV/atom in Al₅SiCN₅. Only one sixth of the competing mixture is SiC. At the common relaxation settings the excess changes from +25.810 to +25.594 meV/atom. That is about 0.579 J/m² per 1.517 nm repeat. This is a volume energy expressed per area for a single period, not an interfacial energy. The driving force for separation persists even under this constraint.

**Does disorder lower energy?** The two 24-atom disordered models are 88.30 and 73.03 meV/atom above ordered AAAASS at matched settings. These are specific pair assignments at the 2:1 composition. They do not test the 5:1 candidate, establish ordering at finite temperature or measure a kinetic barrier.

## Does the acoustic gain survive a finer calculation?

The original 2×2×2 density-functional perturbation theory (DFPT) run sampled four symmetry-independent wavevectors per crystal. We doubled sampling along the normal to 2×2×4 for Al₅SiCN₅ and AlN. The additional axial and off-axis points came from new electronic response calculations. The acoustic speeds below are long-wave fits in the relaxed free crystals. The constrained-film strain calculation is separate.

| Force constants | AlN axial speed | Al₅SiCN₅ axial speed | Gain | Al₅SiCN₅ transverse speed |
|---|---:|---:|---:|---:|
| 2×2×2, translations | 10.914 | 11.721 | 7.39% | 4.805 |
| 2×2×2, full sum rules | 10.909 | 11.720 | 7.43% | 5.809 |
| 2×2×4, translations | 10.791 | 11.346 | 5.15% | Withheld |
| 2×2×4, full sum rules | 10.790 | 11.346 | 5.15% | 5.803 |

Speeds are in km/s. The longitudinal advantage remains above the screening threshold across these choices. Its value shifts with the mesh and should not be treated as converged. The central strain derivatives and phonon slopes share geometry, functional and PAWs. They are separate numerical estimates, with no experimental error bars.

**Why the initial grid was misleading.** None of the three ordered cells showed a negative mode on the original 363 interpolated points. SiC had one at −8.05 cm⁻¹. Sampling closer to Γ across 205 directions revealed negative frequencies for every specimen with the translation-only correction. In the refined Al₅SiCN₅ calculation the lowest value was −11.23 cm⁻¹. The transverse axial modes were negative at the fitted wavelengths, so no real speed is reported for them.

**Which interpretation is defensible?** Enforcing translations, rotations and the zero-stress conditions with long-range forces removed the negatives in all 820 near-Γ samples per crystal, including AlN and SiC. Under this correction the refined transverse speed agrees with the independent elastic estimate of 5.858 km/s to within 1%. The strong sensitivity and the control behavior suggest a numerical contribution. A real distortion is still possible. The finer calculation changed only the axial mesh, and the worst near-Γ mode lies in the basal plane. Resolve that direction with a denser in-plane calculation and an independent force model before assigning stability.

[Original phonon checks](phonon-check/acoustic.json) · [Refined phonon checks](phonon-check/refined/acoustic.json) · [Reproduction and controls](METHODS.md#phonon-cross-checks)

## How to tell the structures apart

A strong symmetric X-ray peak alone could give a false identification. The [simulated Cu Kα₁ patterns](diffraction.json) put the constrained Al₅SiCN₅ 0006 reflection at 35.469° in 2θ, only 0.049° from 4H-SiC 0004. Both competing ordered films are within 0.008° of it. Instead, look for a consistent set of superlattice reflections. For example, the candidate's 0003 reflection near 17.52° has about 0.48% of its own 0006 intensity in the ideal powder model. The corresponding ratios for the two Al₂SiCN₂ films are below 0.01%. The 0003 signal is weak and could be obscured by background or disorder.

These are the 00l lines from kinematic powder patterns for the DFT geometries. Texture, finite thickness, peak widths and substrate interference are absent. Specular peaks alone cannot establish the lateral stacking sequence. Check off-axis reflections and direct structural imaging before assigning this registry. Regenerate the model comparison and diffraction data with `.venv/bin/python scripts/quantum_figure.py`.

## What could change the decision?

1. Test low-frequency distortions directly, including symmetry-breaking displacements. Confirm whether the speed gain and basal match survive with tighter forces and independent computational settings.
2. The two mixed supercells check the Al₂SiCN₂ composition. Resolving whether Al₅SiCN₅ prefers this exact ordering requires other stackings and disorder at its own 5:1 ratio. Include competing phases, coherent interfaces and larger cells. Confirm the result with independent potentials or a second code.
3. Examine the floating-point flags in the electronic logs. All five primary cells have such flags despite converged residuals and normal termination. The mesh change exceeded 2 meV/atom for 4H-SiC, 3C-SiC and Al₄C₃. A further mesh change reduced the two SiC shifts to 0.26 and 0.52 meV/atom. The carbide needs further convergence work. The competing set is incomplete.
4. Check the exact registry against published structures and patent examples. Ordering in the AlN–SiC family and use of these materials in acoustic resonators both have precedent. See the [bounded prior-art search](METHODS.md#prior-art).
5. Before claiming a usable material, verify composition and periodic ordering in an actual film, then compare strain, sound velocity, attenuation, quality factor and coupling against matched AlN and AlN/SiC controls.

## Evidence scope

The local Quantum ESPRESSO campaign ran on 27–28 December 2026. [Findings](findings.md) covers the original 78 stages only. [Decision](decision.md) incorporates the additional control, finer grid and near-Γ checks. [Methods](METHODS.md) explains reproduction, restart behavior, software versions, convergence limits and the distinction between a calculation and a discovery.
