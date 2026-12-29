# Source registry, formats and licensing

The [source catalog](../element/sources.py) records access and provenance separately. `element data sources --query cod` searches it. Downloads are explicit. No API key is needed for normal simulation. Cache paths are under `.element/archives`, with an override through ELEMENT_HOME. No automatic bulk mirror, upload or remote inference is configured.

| Collection | Access and use in Element |
| --- | --- |
| [Crystallography Open Database](https://www.crystallography.net/cod/tips.php) | CC0 records via a public COD mirror. Cite the structure authors and retain CIF provenance. Seven-digit IDs. |
| [Materials Project](https://materialsproject.org/about/terms) | Optional single [summary API](https://docs.materialsproject.org/downloading-data/using-the-api) record by mp-ID using MP_API_KEY. Review attribution and redistribution terms for any later use. No credential or MP archive bundled. |
| [Matbench Discovery and WBM](https://doi.org/10.6084/m9.figshare.22715158) | CC BY 4.0 data release, Riebesell et al. [Upstream scoring](https://github.com/janosh/matbench-discovery/blob/90a993954fb5ddc1417ac6b8f9aebeae200d5d8b/matbench_discovery/metrics/discovery.py) and [CHGNet submission](https://github.com/janosh/matbench-discovery/blob/90a993954fb5ddc1417ac6b8f9aebeae200d5d8b/matbench_discovery/models/chgnet/chgnet-0.3.0.yml). Element locally recomputes metrics, without redistributing the tables. |
| [MPtrj](https://doi.org/10.6084/m9.figshare.23713842) | Catalog and training provenance only. MIT indicated in release metadata. Also consult Materials Project terms. |
| [Alexandria](https://alexandria.icams.rub.de/about.html) | Catalog only. CC BY 4.0, cite source and identify modifications. |
| [Matbench](https://github.com/materialsproject/matbench) | Catalog only. MIT repository license. Dataset-specific rights still apply. |

Selective retrieval examples use public scientific data and leave every candidate local.

```sh
element data download cod 9005513 --index
element data download mp mp-149 --index
element data download wbm summary
element data download wbm chgnet
element benchmark run --suite wbm
```

The MP command reads MP_API_KEY from the environment at request time. It disallows redirects for authenticated requests. The API path is implemented and untested with live credentials. No user key was requested or inspected. WBM pinning uses SHA-256 for the compressed 2026-11-19 tables. Score labels are paired by material ID and rounded onto the published 1 µeV grid. Predicted hull distance equals reference distance plus the predicted-minus-reference formation energy. The classification boundary is zero. A missing prediction counts as unstable. Errors exceeding 5 eV/atom are masked, and missing values are excluded from continuous metrics. WBM labels are isolated from discovery.

The transfer limit is 32 MiB per object. A pinned partial or a server validator allows Range resumption. Unknown archives receive a first-seen digest, which detects subsequent changes without verifying original authenticity. A user-supplied `--sha256` provides an external pin. Data are structurally validated before promotion to the cache. Imports record checksum, source, original identifier, version and geometry. Re-import of identical normalized input with identical provenance is idempotent. Distinct sources can describe the same crystal. The early local calibration preserved the original filenames for its first three CIF imports. Later records also identify the COD release explicitly.

## Structures and scientific references

- [Boiocchi et al., synthetic periclase, COD 9005513](https://www.crystallography.net/cod/9005513.html), [Finger and Hazen, corundum, COD 9009678](https://www.crystallography.net/cod/9009678.html), [Kihara, quartz, COD 9005017](https://www.crystallography.net/cod/9005017.html). Original files are in examples. Independent prototype reconstructions are compared to the CIFs in tests.
- [Levy, Pavese and Hanfland, synthetic spinel, COD 9002844](https://www.crystallography.net/cod/9002844.html). Mixed-site record deliberately rejected by the ordered importer. The post-hoc approximation is explicitly documented in [spinel.json](../benchmarks/spinel.json).
- WebElements lattice data for [Si](https://www.webelements.com/silicon/crystal_structure.html), [Al](https://www.webelements.com/aluminium/crystal_structure.html) and [Mg](https://www.webelements.com/magnesium/crystal_structure.html). Lattice parameters are input data. Densities are derived from natural masses and cell volumes. Measured, reconstructed, imported and predicted quantities retain separate fields.

CIF, POSCAR, lattice-bearing extended XYZ including the .xyz suffix, JSON, CSV, Parquet, native .element and ASE ULM trajectory import and export have round-trip tests. See the [ASE formats](https://docs.ase-lib.org/ase/io/io.html) and [pymatgen structure API](https://pymatgen.org/pymatgen.core.html). Ordinary XYZ without a lattice is rejected for periodic science. CIF and POSCAR may change axis representation, labels or metadata. The exported CIF explicitly lists all sites in P1 so the reader can recover the coordinates. Redetect symmetry after import. A material trajectory export contains one geometry. Full optimization frames and scan subtrajectories are stored in the project and result JSON. CSV and Parquet structure schemas are those of Element. The separate results tables are analytical summaries. Only validated geometries are admitted as simulation inputs.

## Software and checkpoints

[CHGNet](https://github.com/CederGroupHub/chgnet/blob/main/LICENSE) is installed from the wheel with its bundled checkpoint. See its UC/LBNL license and [model notes](physics.md). The optional [MACE-MP-0 small checkpoint](https://mace-docs.readthedocs.io/en/latest/guide/foundation_models.html) is MIT licensed. [MatterGen](https://github.com/microsoft/mattergen) is optional. Review its release license and checkpoint terms before use. [Quantum ESPRESSO](https://www.quantum-espresso.org/) is separately installed, with separately sourced [PSLibrary pseudopotentials](https://pseudopotentials.quantum-espresso.org/legacy_tables/ps-library/si). No weights or UPFs are committed. This private checkout has no distribution grant for the project as a whole.
