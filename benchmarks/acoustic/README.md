# Does ordered AlN–SiC carry sound faster than AlN?

**Al₂SiCN₂ is worth a paired computational test. Its novelty, equilibrium structure and acoustic advantage remain unresolved.** Element found one six-bilayer arrangement with a relatively large predicted velocity gain and three Al₅SiCN₅ arrangements with more room under the lattice-mismatch limit. No candidate is ready for a discovery claim.

[Compare the five shortlisted cells](comparison.html) · [All trials and controls](screens.json) · [Structures, tensors, modes, audits and quantum checks](evidence.json) · [Repeat over MCP](../../docs/research.md#acoustic-spacers)

## The engineering question

A passive spacer in an AlN thickness-mode acoustic resonator could provide a given transit time in a thicker layer if it carried longitudinal sound faster, with little reflection at its interface. Thickness and speed enter the ideal one-way time as d/v. AlN resonators are an established application ([review](https://www.mdpi.com/2072-666X/11/7/630)). The proposed layer is a hypothesis. We chose a speed gain of at least 2% over the same model's AlN and a maximum absolute principal basal mismatch of 0.5% or less as exploratory targets. These have no status as industry specifications.

Two campaigns tested 60 starting arrangements plus the same three controls per run. The first used two and four bilayers, including boron substitutions. Two boron trials failed to converge. The second focused on six-layer AlN-rich orderings. Five of 58 converged trials survived the clamped-ion screen. Four of those five survived both relaxed-ion screens. We also tested two lower-scoring alternatives. Neither passed both. The remaining 51 converged trials lack paired relaxed-ion results.

| Primary structure | Formula | Speed gain (%) | Max mismatch (%) | Excess (meV/atom) |
|---|---|---:|---:|---:|
| [ABABAC-AAAASS](ABABAC-AAAASS.cif) | Al₂SiCN₂ | 5.62 / 4.52 | 0.491 / 0.411 | 46.85 / 50.10 |
| [ABABAC-AAAASA](ABABAC-AAAASA.cif) | Al₅SiCN₅ | 4.29 / 4.18 | 0.374 / 0.281 | 46.70 / 41.00 |
| [ABABAC-AASAAA](ABABAC-AASAAA.cif) | Al₅SiCN₅ | 4.34 / 3.87 | 0.366 / 0.371 | 47.14 / 43.00 |
| [ABABAC-AAASAA](ABABAC-AAASAA.cif) | Al₅SiCN₅ | 3.49 / 3.37 | 0.302 / 0.322 | 45.55 / 39.85 |
| [ABAC-AAAS](ABAC-AAAS.cif) | Al₃SiCN₃ | −0.33 / 4.07 | 0.430 / 0.431 | 67.44 / 54.51 |

Each pair gives CHGNet then MACE-MP-0 small. Positive excess means lower predicted energy for separate AlN and 4H-SiC at the same net composition. All five face this competition even before other phases are considered. The reference mixture is weighted by atom fraction in a single model. No full hull or free-energy calculation was made. The two potentials share training data and the starting structures. Their spread cannot serve as a calibrated uncertainty interval.

## A test that could change the ranking

The first part of a name encodes lateral stacking, the second the AlN (A), SiC (S) or BN (B) bilayers. The lead is a 12-site P3m1 model with four AlN and two SiC bilayers. Both models place its scalar normal-incidence power reflection from AlN below 0.06%, assuming ideal lossless media. The predicted interface response excludes mode conversion, electrodes, roughness and interdiffusion. AlN itself has zero mismatch to AlN. The potential benefit rests on speed at comparable interface quality.

- Of 21 Al₂SiCN₂ orderings, CHGNet places the lead just 0.51 meV/atom below [ABABAC-SAAAAS](ABABAC-SAAAAS.cif). MACE places it 2.89 meV/atom above the same competitor. Predicted gains for the competitor are 0.26% and 5.23%. Order selection is unresolved.
- [ABABAC-AAAAAS](ABABAC-AAAAAS.cif) has the lowest primary energy among nine Al₅SiCN₅ models. Its gains are 0.72% and 2.80%. The better-matched AAAASA trial is a useful second target if the Al₂SiCN₂ strain margin proves too narrow.
- Neither local index contains the two leading formulas. The pinned [JARVIS-DFT archive](https://jarvis-tools.readthedocs.io/en/master/_modules/jarvis/db/figshare.html) contained 75,993 structures, 817 in the seven-element subset. It recovered AlN (JVASP-39), SiC (JVASP-107) and an AlSiCN trial (JVASP-104761) missed by the WBM formula check. Crossref title results are leads for reading. [Alloy crystals have already been grown](https://www.cambridge.org/core/journals/materials-research-society-internet-journal-of-nitride-semiconductor-research/article/aluminum-nitridesilicon-carbide-alloy-crystals-grown-on-sic-substrates-by-sublimation/56B52B2FF5856F0F38827080C9016C6B), and [Burton et al.](https://doi.org/10.1063/1.3602149) examined layered SiC–AlN orderings. An exact stacking and patent search remains open.
- The five shortlisted cells have no strong simulated powder line isolated by more than 0.5° from both end members and each cell's lowest-energy other ordering. Even at 0.15° the lead has none under this test. Consider order-sensitive diffraction and atomic-resolution cross-sectional imaging before assigning a phase.

## Why the result remains provisional

**Calibration.** Tabulated c-axis speeds are [10.97 km/s in AlN](https://www.ioffe.ru/SVA/NSM/Semicond/AlN/mechanic.html) and [13.1 km/s in hexagonal SiC](https://www.ioffe.ru/SVA/NSM/Semicond/SiC/mechanic.html). The two relaxed-ion estimates are 9.97 / 10.62 for AlN and 9.47 / 11.27 for SiC. The SiC errors exceed the proposed gains and CHGNet reverses the ranking. The CHGNet SiC phonon symmetry check also requires review. The hBN stiffness was rejected. Boron-containing reaction estimates deserve particular caution.

**Quantum checks.** Quantum ESPRESSO 7.6 used pinned PSLibrary PAWs, fixed primary geometries, PBE and 46 → 57.5 Ry. For the lead, the last energy differences were 1.19 and 1.02 meV/atom, within the 2 meV/atom threshold. The final maximum force was 0.931 eV/Å against a 0.02 eV/Å target. The sampled gap was 2.15 eV and the smallest vertical gap was 2.99 eV. AlN gave 4.09 eV and 0.127 eV/Å. The 4H-SiC 6×6×2 → 8×8×3 change was 2.51 meV/atom and failed. A separate 10×10×4 check changed the energy by 0.265 meV/atom and retained 0.180 eV/Å residual force. The three final energies suggest about +33 meV/atom for the lead against the binaries at these fixed geometries. This diagnostic stays outside the accepted comparisons. All three runs flagged floating-point exceptions. No electronic check establishes stability, transparency or a device band gap.

**Electronic dielectric response.** [DFPT](https://www.quantum-espresso.org/Doc/INPUT_PH.html) gave principal optical-index estimates of 2.12–2.16 for AlN and 2.27–2.29 for the four-layer Al₃SiCN₃ trial. The latter had a sampled PBE gap of 3.04 eV, timed out during the first optical attempt and finished from its saved state. Both results require review. These are square roots of electronic dielectric eigenvalues, with no frequency-dependent spectrum. The six-layer Al₂SiCN₂ lead has no optical response calculation.

**Method.** We solve the Christoffel equation normal to the relaxed basal plane and require longitudinal projection ≥0.9. The two principal stretches come from the full basal metric so a change in angle cannot masquerade as a match. We relax internal coordinates at ±0.5% and ±0.25% strain in six independent directions. The phonon check uses ±0.01 Å central displacements in 2×2×2 repeats, checks force-constant symmetry and projects out the three translations at Γ. Eight commensurate wavevectors undersample long wavelengths, and polar nonanalytic terms are absent. The lead's lowest retained frequencies were 1.04 / 1.65 THz. The coarse harmonic heat capacities at 300 K were 832 / 779 J kg⁻¹ K⁻¹. Heat transport, full phonon dispersion, acoustic attenuation, device Q and growth are untested.

**Decision.** Resolve the solver warnings and fully relax the lead, its nearest rival and both binary controls at matched, converged DFT settings. Recompute elastic response and phonons under the same coherent AlN constraint and compare ordered cells to disordered material. Stop pursuing this application if the layers reconstruct, the gain disappears or experimentally credible disorder erases the advantage. The saved CIFs are primary CHGNet starting points for this check.
