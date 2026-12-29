# Would an ordered Mg–Al silicate save weight?

**Keep forsterite for the beam comparison and alumina for the axial comparison.** None of the 23 arrangements reduced predicted mass at equal stiffness. All 23 passed the original screen for density and bulk modulus. This makes the series useful as a test of what the screen misses.

[Interactive comparison](comparison.html) · [First eight trials and MACE](first.json) · [Doubled spinel cells](doubled.json) · [Tighter repeats](tight.json) · [MCP workflow](../../docs/research.md)

## What to investigate

The most interesting question here is whether the positions of two Al atoms affect energy enough to distinguish orderings. In **Mg₇Al₂Si₃O₁₆**, olivine pair 2 has the smallest energy excess in the full CHGNet screen. It also has the lowest excess of the eight cells checked with MACE. The [predicted geometry](olivine-2.cif) is a model output. Its exact prior publication status is unresolved.

| Calculation | Excess vs spinel + 3 forsterite (meV/atom) | Extra beam mass vs forsterite | Extra axial mass vs alumina |
| --- | ---: | ---: | ---: |
| CHGNet | 29.93 | 1.26% | 14.76% |
| Tighter CHGNet | 29.94 | 2.20% | 15.29% |
| MACE-MP-0 small | 34.89 | 0.86% | 20.63% |

For comparison, olivine pair 1 has a 53.35 meV/atom excess under CHGNet and 65.48 under MACE. The two models reverse the beam ranking of pairs 1 and 2. CHGNet predicts a 0.89% mass penalty for pair 1, rising to 1.93% when tightened. Small differences in this range cannot establish a real weight advantage. The two potentials share training data.

The simplest follow-up is a matched, converged electronic-structure calculation of pairs 1 and 2, spinel and forsterite. Test whether the energy ordering survives. Then check for unstable phonons and relax internal positions under strain before using elasticity for design. The simulated Cu Kα₁ stick pattern for pair 2 yielded **zero** strong isolated lines by the recorded rule. No candidate peak in 10–80° at ≥5% of its own maximum was more than 0.5° from all control peaks ≥1% of each control's maximum. A single powder line would be a weak discriminator by this test.

## Evidence and limits

* Each run used the same three controls. CHGNet 0.3.0 evaluated two 14-site spinel variants, six 28-site forsterite variants and fifteen variants of a doubled spinel primitive cell. All converged and passed both the EOS and tensor quality checks. These are 23 arrangements across three formulas. Controls and follow-ups are excluded from that count.
* The old rule required density ≤3.7 g/cm³ and bulk modulus minus half the fit sensitivity ≥85 GPa. It excluded the best axial control, corundum, on density. With the application-specific comparison, predicted penalties across all trials were 0.89–7.40% for bending and 9.51–18.18% for axial stiffness.
* Each positive energy excess (29.93–129.23 meV/atom) is a calculated preference for a composition-balanced mixture of spinel and forsterite at zero pressure. No oxygen endpoint is needed for this particular reaction. A complete phase diagram, synthesis feasibility, disorder and finite-temperature free energies remain unresolved.
* Model checks were exploratory. MACE reoptimized all eight first-batch trials and all three controls from CHGNet geometries. Tighter CHGNet reran olivine pairs 1, 2 and 6 with the controls from the original inputs. Those checks changed force and stress tolerances, step budget and volume sampling together. No MACE result was substituted for a CHGNet value.
* None of the three formulas matched the pinned WBM summary. Known spinel and forsterite also had zero formula matches. Both matched built-in geometries despite missing the original local reference search. Neither a formula miss nor a structure miss demonstrates novelty.

The substitution mechanisms have precedents in [Si-bearing spinel](https://www.mdpi.com/2075-163x/8/5/210) and [Al incorporation in olivine](https://www.sciencedirect.com/science/article/abs/pii/S0016703710000244). [High-resolution NMR work](https://doi.org/10.2138/am-2017-5976) describes more complex Al site populations. The highly ordered, concentrated cells here are hypotheses. No literature or patent search established a new compound or a new use.
