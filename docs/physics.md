# Atomic simulations and structural response

Element's simulation path is `element.physics.evaluate(atoms, settings, progress)`. It accepts an ASE `Atoms` object and copies it before doing work. `singlepoint` evaluates the input once. `identity` identifies the model and available quantities without loading PyTorch weights. The same interface drives the CLI, worker and local workstation. Each progress event contains actual Cartesian positions, row lattice vectors, energy, forces, stress and any available magnetic moments.

## Local calculators

| Calculator | Scope in Element | Evidence and limitations |
| --- | --- | --- |
| CHGNet 0.3.0 | Ordered small Mg/Al/Si/O crystals and B/Al/Si/C/N ceramics admitted by the shared validity checks | Prediction from Materials Project trajectory training, using GGA/GGA+U and MP2020 corrections. Common benchmarks can overlap training. Unusual chemistry, coordination and strain are extrapolation risks. |
| ASE EMT | Elemental Al | Empirical effective medium theory. Use near metallic Al. |
| ASE Tersoff | Elemental Si | The PRB 37 silicon parameterization in ASE's example. Use near diamond Si. |

The [CHGNet documentation](https://chgnet.lbl.gov/) specifies model inputs, training data and units. See [Deng et al.](https://doi.org/10.1038/s42256-023-00716-3) and [the repository licence](https://github.com/CederGroupHub/chgnet/blob/main/LICENSE). Installation retrieves the CHGNet wheel with its packaged checkpoint. Element records the file SHA-256, checkpoint identifier and software versions. The repository does not redistribute the archive or weights. The UC/LBNL licence contains attribution, endorsement, liability and enhancement terms. MPtrj data access is separately governed by Materials Project terms.

[EMT](https://docs.ase-lib.org/ase/calculators/emt.html) uses ASE's standard metal parameters with `asap_cutoff=False`. [Tersoff](https://docs.ase-lib.org/ase/calculators/tersoff.html) uses the Si parameter set from [Tersoff, 1988](https://doi.org/10.1103/PhysRevB.37.6991) as tabulated in the [LAMMPS potential file](https://github.com/lammps/lammps/blob/develop/potentials/Si.tersoff). The 14 parameters are captured in calculator metadata. Isolated sites beyond the 3.2 Å cutoff are rejected. The alternate models are independent empirical checks of structural response. Their energies have different reference zeros and must never enter a CHGNet phase diagram. Agreement gives no guarantee of accuracy or physical existence.

The CPU path limits PyTorch to one intra-op thread per worker. The cached model and independent ASE calculator instances avoid reloading weights on each structure. MPS requests check availability and the loaded device. Device availability alone does not test operator support. Use the doctor benchmark to test actual end-to-end inference, including graph construction and copying the results back to the host. Small cells may be slower on MPS. The benchmark uses three warm single points on two-site diamond Si at three lattice parameters, synchronizes the GPU and reports process CPU time separately from wall time. MPS allocation is a snapshot. Neither this snapshot nor elapsed time measures GPU utilization.

## Units and convergence

The [ASE calculator protocol](https://docs.ase-lib.org/ase/atoms.html) uses total cell energy in eV, Cartesian forces in eV/Å and tension-positive stress in eV/Å³. CHGNet's native energy is intensive. Its ASE wrapper multiplies by atom count once. The frame stores both quantities. The wrapper converts CHGNet GPa into ASE stress units, and Element divides by [`ase.units.GPa`](https://docs.ase-lib.org/ase/units.html) when exporting. One eV/Å³ is about 160.218 GPa. Magnetic moments are site predictions in μB. They do not establish spin order, band gaps or a charge density.

The [BFGS and FIRE optimizers](https://docs.ase-lib.org/ase/optimize.html) are advanced one step at a time. Frame zero is the input and the step cap excludes frame zero. The maximum ASE step parameter is 0.10. In variable-cell mode the [Fréchet cell filter](https://docs.ase-lib.org/_modules/ase/filters.html) optimizes positions and the logarithmic deformation gradient at zero applied pressure. The physical convergence tests are separate from the optimizer's generalized coordinates.

- Maximum Euclidean force norm on free atoms must meet the requested eV/Å tolerance.
- Maximum absolute stress tensor component must additionally meet the GPa tolerance for a variable cell. The residual is still saved for a fixed cell.
- [Fixed sites](https://docs.ase-lib.org/ase/constraints.html) use distinct zero-based indices. They follow affine cell strain but cannot move independently. Frame forces include constraint reactions.
- The shared crystallography checks run on each step. Volumes must also be between 3 and 150 Å³ per atom. Non-finite outputs, force norms above 100 eV/Å or excursions above the initial energy by more than 2 eV/atom stop the experiment. These are engineering bounds for this narrow domain.

Unconverged trajectories retain their frames and skip property scans. Even exact force and stress stationarity can represent a saddle point. Temperature, phonons and equilibrium against competitors require separate evidence.

## Equation of state

For relative volume changes δ on an evenly spaced grid, multiply all cell vectors by (1 + δ)^(1/3) with fractional positions fixed. Defaults are nine points spanning ±5% in **volume**. By default each sample starts independently from the scaled structure and uses a fixed-cell BFGS relaxation of the internal coordinates. Its maximum free force tolerance is the smaller of the requested tolerance and 0.005 eV/Å. Maximum step size is 0.08 Å. Each point is capped at the smaller of 80 steps and the main relaxation budget. Any unconverged point invalidates the scan and preserves the partial evidence. The sample frames, including their stresses and forces, are stored under `eos.samples`. Selecting `relax_ions=false` or fixing sites instead clamps the fractional coordinates at every volume.

These scans measure response to uniform dilation. They retain the initial relaxed cell's shape. Anisotropic crystals can also change axial ratios under hydrostatic pressure, as discussed in the [volume relaxation guide](https://vasp.at/wiki/Volume_relaxation). This can lower the hydrostatic modulus relative to the constrained estimate. Do not pool clamped and internally relaxed values. As a concrete check, clamping the quartz basis yields a much larger energy range than reoptimizing it. In the original local reference run, the clamped fit was about 167 GPa. The relaxed-ion scan failed the residual criterion and produced no reportable value.

[ASE EquationOfState](https://docs.ase-lib.org/_modules/ase/eos.html) fits third-order Birch–Murnaghan to cell energies and volumes. B equals V₀ times the second derivative of E with respect to V at the fitted minimum. The returned RMS energy residual is in eV/cell. A second fit uses Vinet, and a third repeats Birch–Murnaghan without the two outermost points. Sensitivity in GPa is the largest absolute difference of these two moduli from the main estimate. This measures numerical sensitivity only. No confidence interval or scientific error calibration is implied.

Screening requires at least seven distinct positive volumes, a minimum with at least two samples on both sides and an energy range of at least 10⁻⁶ eV/cell. All fits must put the minimum inside the sampled window and the modulus between 0.5 and 600 GPa. Reject fits with covariance warnings, RMS error above 2.5% of the full energy range or modulus sensitivity above 20%. The gates are conservative local policy choices. Rejected fits carry a reason and sampled data, with the reportable modulus left null.

## Experimental elastic tensor

Near zero residual stress (≤0.25 GPa per component) without fixed atoms, Element evaluates symmetrized Cartesian deformations for each Voigt engineering strain component at ±0.005 and ±0.0025. Off-diagonal strain entries are half the engineering shear. In order xx, yy, zz, yz, xz, xy, each column of the stiffness is the central stress difference divided by twice the strain amplitude. Stress is in GPa. The reported matrix averages the small-step estimate and its transpose. Relative asymmetry and sensitivity between step sizes use Frobenius norms divided by the norm of this matrix.

Asymmetry or step sensitivity above 10%, negative or zero stiffness eigenvalues, or a smallest eigenvalue below 1 GPa prevent reporting derived moduli. [pymatgen elasticity](https://pymatgen.org/pymatgen.core.elasticity.html) computes Voigt, Reuss and Hill bulk and shear estimates and the dimensionless universal anisotropy index. Young's modulus uses 9KG/(3K + G) from Hill averages. Positive definiteness only screens homogeneous clamped-ion distortions in this model. It cannot establish full mechanical, dynamical or thermodynamic stability. No engineering strength, toughness or hardness prediction follows.

## Verification

Run `uv run pytest tests/test_physics.py`. The tests use an independently written analytic strain-energy polynomial for the EOS, finite differences of energy for stress, cell replication for energy normalization, explicit failed and constrained relaxations, and cross-check the EMT stiffness estimate against the separate volume scan. Broad regression checks compare against published scales for Al, MgO and Si. [Tables II and III of Phys. Rev. B 95, 035118](https://www.osti.gov/servlets/purl/1535827) tabulate equilibrium lattice constants and experimental reference moduli. The 0 K comparison includes assumptions about zero-point corrections. Model errors and training overlap limit interpretation.


### Negative control

The reference Al EMT result fails an accuracy check. At the relaxed fcc geometry its predicted modulus is about 39.5 GPa, near half the compiled experimental 79.4 GPa. This persisted in a separate ASE `calculate_eos` stabilized-jellium fit with 13 points over ±5% volume on both primitive and conventional cells. Switching the EMT cutoff mode did not reconcile them. The automated test retains this disagreement and checks the independent fit, the stress derivative and the finite-strain stiffness separately. Numerical agreement within one model cannot substitute for agreement with a reference measurement.
