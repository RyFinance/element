# ![Element — Computational materials science. An aluminum nitride crystal lattice.](docs/banner.png)

**Element** runs materials simulations locally on Apple Silicon. Build, screen and compare ordered Mg–Al–Si–O solids and B–Al–Si–C–N ceramics.

[Study results](benchmarks/RESULTS.md) · [Scientific methods](docs/physics.md) · [Architecture](docs/architecture.md) · [Data and licenses](docs/data.md) · [Implementation ledger](docs/ledger.md)

![The running workstation with the 14-site spinel-derived candidate, stored relaxation and a separate MACE comparison](docs/screenshots/structure.png)

## Start on this Mac

Open **Element** in your Applications folder, double-click **Element.app** in the checkout, or run `./Element.command`. The Mac app uses AppKit for the window, toolbar, menus and file dialogs. Apple WebKit renders the local workstation and 3D view. Chrome is optional. The app starts the service on [127.0.0.1:8765](http://127.0.0.1:8765/) if needed. Quitting the app leaves the service and background calculations running. Keep the machine awake.

Use **⌘1–4** to switch workspaces, **⌘F** to find a material, **⌘O** to import, **⌘E** to export, and **⌘N** for a campaign. **⌘R** reconnects and reloads the workspace. Layout presets are stored separately from any previously saved in Chrome.

For a fresh installation, use macOS 14 or later on Apple Silicon, Command Line Tools with Swift 6, [uv](https://docs.astral.sh/uv/), npm and a recent Node.js release. This build was exercised on an M4, 16 GiB RAM, macOS 26.3.1, uv 0.13.5, Python 3.11.15 and Node 26.6.0. Allow several GB of free space for wheels, environments and research files. No discrete GPU, account or inference subscription is needed. Initial setup downloads Python and JS dependencies including the packaged CHGNet checkpoint. Normal calculations then work offline.

```sh
# If your Mac uses Homebrew and lacks the prerequisites
brew install uv node
# From the repository
bash scripts/setup.sh
# Also install a copy in ~/Applications
bash scripts/build-desktop.sh --install
open "$HOME/Applications/Element.app"
```

The installer uses `uv.lock` and `interface/package-lock.json` and builds the Mac app in the checkout. The installed copy uses the checkout for Python, the workstation and data. Keep the checkout in place. After updating the interface, run `npm --prefix interface run build`. After moving the checkout or changing native code, quit the app and rerun `bash scripts/build-desktop.sh --install`. To run in a foreground terminal instead, use `.venv/bin/element serve` and interrupt with Ctrl-C to stop that server. The UI and CLI both read `.element/lab.sqlite`. Point `ELEMENT_HOME` at a new directory to start an independent registry. Back up the database with SQLite's online backup mechanism and copy your exports. Secrets, calculation cache, private browser profile, model files and environments are ignored by Git.

## Research with an agent

Open **Element → MCP Connection…** (⌘,) to test the local stdio server, read the registry count and see which tools can save records or start jobs. **Copy Configuration** copies JSON for clients that accept an `mcpServers` entry. Each agent starts its own server and can use the same registry while the Mac app is closed. The test checks the local server, independent of any particular client. Reconfigure clients if you move the checkout.

[Connect the local MCP server](docs/research.md) to generate ordered substitutions, run bounded calculations, audit candidate identities and compare them with known ceramics. The [23-arrangement study](benchmarks/ordered/README.md) shows why a passing bulk modulus can still lead to a heavier part. Explore the [interactive results](benchmarks/ordered/comparison.html).

The [acoustic spacer investigation](benchmarks/acoustic/README.md) tests 60 ordered arrangements against AlN and SiC. The [interactive comparison](benchmarks/acoustic/comparison.html) shows the five shortlisted structures. The MCP can challenge a proposed ordering, request two-model lattice dynamics and queue fixed-geometry quantum calculations. [Reproduce the workflow](docs/research.md#acoustic-spacers).

## First experiment

The example [campaign](examples/lightweight.json) searches up to ten cells drawn from a finite set. It minimizes mass density and maximizes the bulk modulus after a fit-sensitivity penalty. A negative result remains in the registry. Compare the [complete package](benchmarks/element-208cf4905e404349.zip) with the [human-readable report](benchmarks/study/report.html).

```sh
source .venv/bin/activate
element doctor --benchmark
element data sources
element data import examples/9005513.cif
element material search --query MgO
element crystal prototypes
element crystal generate MgO-wurtzite --seed 42 --strength 0.4
element experiment run examples/reference.json
element experiment run examples/lightweight.json
element discover status
element phase analyze
```

To work in the background register a campaign with `element discover create examples/lightweight.json` then use its returned ID. The following commands use shell variables for the relevant campaign, result and material identifiers.

```sh
element discover run "$RUN" --background
element discover pause "$RUN"
element discover resume "$RUN" --background
element discover status --run-id "$RUN"
element material inspect "$MATERIAL"
element simulate single "$MATERIAL"
element simulate relax "$MATERIAL"
element simulate trajectory "$RESULT"
element properties eos "$MATERIAL"
element properties calculate "$MATERIAL" --elastic
element verify candidate "$RESULT"
element report export "$RUN" --directory exports
element experiment reproduce "$RUN"
```

CLI output is JSON. `element worker --watch` listens for queued jobs. A user cancellation is terminal. The JSON config fields and validation rules live in [schema.py](element/schema.py). Simulation commands accept `--settings` with a JSON object containing only the inner settings fields. Use `material_ids` to process imported structures in a campaign and `prototypes` to limit generated inputs. The fixed atom list uses zero-based indices in JSON. The GUI uses one-based site labels.

## Workstation

- **Structures** includes search, filtering, import, generation, structure export, site coordinates, provenance and calculator settings. Drag to rotate, shift-drag to pan and scroll to zoom. Click two visible images for distance or three for angle. Contact rods are geometric guides. The inspector describes the saved cell while the timeline and trajectory chart reflect the frame.
- **Discovery** lets you inspect the config, queue, pause, resume, cancel, reproduce and export. Click a candidate or frontier point for its stored result. Use the timeline, overlay and comparison tools to examine actual motion.
- **Stability** displays restricted binary and ternary phase diagrams. Select a point or row to see decomposition weights. An absent phase comparison is meaningful when oxygen or other references are missing.
- **Laboratory** shows worker health, history, policy snapshots, rollback and benchmark files. Only compatible exploratory snapshots can seed a new training run.
- Shortcuts include 1–4 for workspaces, / for search, N for a campaign, F for focus, R for camera reset, Space and arrows for replay and ? for controls. Resize docks by dragging borders. Store layout presets using the layout icon.

[Frontier](docs/screenshots/discovery.png) · [Phase diagram](docs/screenshots/stability.png) · [Synchronized comparison](docs/screenshots/comparison.png)

## Verification

```sh
.venv/bin/pytest -q
npm --prefix interface test
npm --prefix interface run build
# Mac app, live registry, native panels and MCP inventory
bash scripts/check-desktop.sh
# Optional browser regression checks
bash scripts/check-gui.sh
# With the populated local study available at port 8765
node interface/tests/workstation.mjs
```

The desktop check runs in a temporary app bundle, reads the local workstation and cancels the import and save panels. The optional browser checks use Chrome. The campaign check uses an isolated temporary registry on port 8767 and the screenshot check uses the existing demo registry. For optional methods, see [independent checks](docs/verification.md). A converged calculation or a favorable filter outcome does not certify a material, its novelty, its physical stability or its suitability for use.

### Continuous acoustic follow-up on macOS

In an initialized checkout, run `.venv/bin/python scripts/install-continuous.py` to register the per-user launch agent. Every ten minutes it checks for a resumable acoustic batch or starts up to eight new AlN-rich SiC stacking trials with the three reference controls. These are exploratory CHGNet screens. The independent phonon validation decision remains separate.

Each campaign appears in the lab. Reports and logs are in `.element/continuous/`. Create `.element/continuous/pause` to prevent the next batch and remove that file to allow scheduling again. Use the lab to pause or resume a running campaign. A paused, failed or cancelled batch blocks a successor. The timer yields to other jobs and checks AC power, available memory, free disk and the 1 GiB lab database budget before starting work.
