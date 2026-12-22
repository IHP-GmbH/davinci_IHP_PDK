# Changelog

Every release of the IHP SG13G2 Davinci DRC deck has a dated section below, newest
first. The version is written once, in `deck_version.py`, with the range of Davinci
releases the deck supports; `python3 run_drc.py --version` prints both. Versions follow
PEP 440 with semantic meaning: MAJOR when the runner's options, its exit status or a
rule's meaning change incompatibly (or the supported Davinci range moves to a new
major), MINOR when rules, tables or options are added, PATCH for fixes only. Changes
made since the latest release are listed under **Unreleased** until the next release
takes them.

## Unreleased

- `--process=sg13cmos5l` checks IHP SG13CMOS5L (Metal1 to Metal4 and TopMetal1), following the `ihp-sg13cmos5l`
  KLayout deck of IHP-Open-PDK. The default is `sg13g2`, whose reports are unchanged. What differs is listed in
  [docs/USAGE.md](docs/USAGE.md#sg13cmos5l).

## 1.4.0 (2026-12-16)

- **KLayout 0.30.9 is the reference** (Davinci 1.4.0): every rule of this deck was compared with the IHP-Open-PDK
  KLayout deck under KLayout 0.30.9, marker by marker, on full chips and on the deck's test layouts; CI pins KLayout
  0.30.9 (the wheel and the binary). What still differs is listed in Davinci's `docs/KNOWN_DIFFERENCES.md`.
- **Density: the chip is the layout's extent**, the reference's top-cell box over every layer (prBoundary, then
  EdgeSeal, then the extent, as the reference deck reads it), whatever the run has read; the read-box helper is gone.
  A layout with shapes but none on a density layer now fails the minimum densities, as the reference does.
- Removed the maximal rules `CntB.a.DRM` and `CntB.a1.DRM`. The deck now implements `CntB.a` and
  `CntB.a1` once each, in the main ContBar table, following IHP-Open-PDK v.0.4.0.
- **The auto setup plans every run** (`--auto`, always on; Davinci 1.4.0 or newer). Davinci
  plans the run from the machine (`davinci.machine.plan_run`): as many rule tables at once as
  the CPUs the run may use, while the measured memory holds them (before: one table at a time
  unless `--table_jobs` was given), the threads and the memory budget they share, and the
  devices; the engine's device setting comes from `--device` (below). `--table_jobs`, `--max_threads` and
  `--max_memory_gb` are still accepted but no longer change the run: the log's one `[PLAN]` line
  names each value given. The antenna and density decks run alone (`--antenna_only`,
  `--density_only`) plan the same way. Reports are unchanged in content (the same rules and
  markers in the same order); a run of several tables at once merges its parts, so a merged
  report's whitespace can differ from a serial run's. With an older Davinci the given values
  are used as before.
- A run of the main deck alone (`--table`, or `--no_density` without `--antenna`) whose tables
  ran at once keeps the main report's own name (`<layout>_<top>_<tables>.lyrdb`) for the merged
  parts, as a serial run writes it, instead of `_full.lyrdb`.
- `--device=auto|gpu|cpu` (default `auto`) sets the engine's device for the run and, through `DAVINCI_DEVICE`,
  every process it starts; the `[PLAN]` line names it. The answers are the same on every device.
- Parallel tables: the check process merges the drawn metal layers once before the fork, and the table workers share
  that copy. A parallel run records each table's measured costs (wall, CPU seconds, threads, peak memory) under
  `$XDG_CACHE_HOME/davinci/decks/ihp_sg13g2/` (`DAVINCI_TABLE_COSTS=<directory>` or `off`); the next run of the
  design takes each table's threads and memory estimate from them, keeps the static start order, and, with at least
  90 % of the tables measured, spaces the starts under an admission budget ([docs/USAGE.md](docs/USAGE.md)).
- Density: the chip extent is the box of the layers the density deck reads, so a run after the main deck and a
  `--density_only` run give the same answer (before, `AFil.g2` and `M1Fil.h`-`M5Fil.h` could differ). A run reads
  every layer for the chip extent only when it uses it (PWell, npnsubstratetie, pad, sealring or density).
- Parallel tables: the check process also merges the metal fill reads (`metal1_filler`-`metal5_filler`) once
  before the fork, beside the drawn metals, so the `Mn.b` rules' `metalN_drw.join(metalN_filler)` reads the union of
  the two held regions as its merged view (Davinci 1.4.0) instead of merging every row of both in the worker. On
  basilisk the metal1~M1.a-M1.b worker fell from 92 to 31 s and its peak private memory from 15.7 to 8.0 GiB; the
  answers are the same.
- CI: the regression workflow (`.github/workflows/drc.yml`) sets `DAVINCI_GPU=off`, so it tests the CPU
  path on runners that share a machine with a GPU (Davinci's gpu switch defaults to `auto`).

## 1.3.1.post2 - 2026-11-23

### Runner and reports

- The wheel now includes the maximal rule modules used by `davinci-drc-ihp --maximal`.
- The runner exits 2 and logs the path and error when it cannot read a single report.
  The help explains how to distinguish input errors from a violations verdict at status 1.
- The version banner, compatibility message and version help use the Davinci product name.
- The filename check requires the leading dot in `.gds2` and `.gds2.gz`.
- The `CntB.a1` report gives its area threshold in µm² and the width and length used to compute it.

### Regression and CI

- Unit and maximal runs isolate each child’s output and check completion before grading.
  Maximal regrading reads the saved report for the latest attempt and supports older run directories.
- The unit harness keeps consistent marker datatypes and compares emitted and golden markers
  in both directions, including rules labelled on layer 11/texttype 222.
- Style checks the package manifest, runner behavior and ContBar report text. The DRC workflow
  tests failed and repeated runs and compares disjoint markers in a labelled fixture. It passes
  the verified KLayout executable to the harness through `DECK_KLAYOUT_BIN`.

## 1.3.1.post1 - 2026-11-23

The main rule tables and minimum-run switches now follow IHP-Open-PDK v.0.4.0
(`266cbed6`), previously `22f2a25`. The additional maximal checks still use the
SG13G2 Layout Rules Rev. 0.4 and fixtures derived from the manual. This deck
post-release supports Davinci >=1.3.1 and <2.0.0.

### Runner

- **`--minimum_drc` (or `--min_drc`)** runs the SG13 minimum layout rule set for foundry
  prechecks, as IHP's runner does: no maximal, grid, angle, antenna or density-sanity checks;
  density stays on unless `--no_density` is given. With it, `--antenna_only` is refused
  (exit status 2), and `--antenna`, `--maximal`, `--density_sanity`, `--no_density` and
  `--table=offgrid` / `--table=angle` are warned about. Before, `--precheck_drc` with
  `--antenna` or `--antenna_only` ran the antenna rules. The logs say "Minimum DRC".
- **`--precheck_drc` is deprecated**: an alias of `--minimum_drc` that warns once per run;
  it will be removed in the next major release.

### Rules

- **The space rules read the filler too.** `Act.b`, `Gat.b`, `M1.b`, `M2.b` to `M5.b`,
  `TM1.b` and `TM2.b` check the drawing joined with the layer's filler datatype, and their
  messages say "(drawing + filler)".
- **`CntB.a` and `CntB.a1` are main rules again**, in the ContBar table outside a precheck
  run, as in the release: `CntB.a` exempts the Schottky bars recognised by the deck's
  `schottky_nbl1` / `schottky_nw1` derivations (no longer every bar inside the four
  Schottky layers), and `CntB.a1` flags a bar of area below 0.16 µm × 0.34 µm.
- **Their rule-document form stays a maximal rule, under its own ids**: `CntB.a.DRM`
  exempts every contact bar inside the four Schottky layers (section 6.7) and `CntB.a1.DRM`
  measures the bar length, as `CntB.a` / `CntB.a1` did under `--maximal` before. Off unless
  `--maximal` is given, judged by their test structures, never compared with KLayout.
- `LU.b` reports the part of an N+Activ that no sized tie covers, not only the N+Activ
  shapes no sized tie touches.
- `Vn.c` (`V2.c` to `V4.c`) leaves the vias inside EdgeSeal out, like `Vn.a` and `Vn.b`.
- The Schottky diode rules `Sdiod.b` to `Sdiod.e` take the contact bars inside the
  nBuLay recognition (`schottky_nbl_rec`).
- **Device labels match in any letter case**, as in IHP's deck: `npn13G2`, `npn13G2L`,
  `npn13G2V`, `schottky_nw1` and the antenna's `isolbox` (`SVaricap` already did), and the
  maximal npn rules' labels too. `testing/test_label_case.py` (run by the style workflow)
  checks the helper and that every label pattern of the deck goes through it.
- The grid table no longer checks the `*_pin` and `*_nofill` layers or `Activ:noqrc`
  (32 rules fewer). The grid and angle tables do not run in a minimum run.
- Renamed: `padc.f` is `Padc.f` and `padb.f` is `Padb.f`. Messages: `M1.e`, `M1.f`,
  `M2.e` to `M5.f` and `TM2.bR` print the full line width of the rule (not half of it),
  `Pas.a` and `Seal.n` are spelled as in the release.
- The layer list has `recog_momf` (99/40).
- The inventory holds 633 non-maximal IDs (663 before), including 31 enabled by
  `--antenna` and three enabled by `--density_sanity`. Maximal mode adds 233 IDs.

### Documentation

- `AUTHORS.md` lists the IHP Open PDK authors from release v.0.4.0's `AUTHORS` file, and
  names the companies Mabrains LLC and IHP GmbH as the authors of the Davinci port, as the
  engine's `AUTHORS.md` does.
- The README, `docs/USAGE.md`, `docs/DEVELOPING.md` and `testing/README.md` give this version's
  inventory counts and dated port check results. The rule-group chart uses the updated inventory.
- The README adds CPU scaling on six designs measured with Davinci 1.3.1 and distinguishes
  the historical `835c7f2` timing results from the v.0.4.0 port. Tables identify worker settings,
  corrected lower bounds and partial reference comparisons.
- The guides explain installation, table selection, reports and exit statuses, fixture sources,
  worker budgets and grading. The inventory cites the v.0.4.0 output calls. Contributor
  forms accept manual-derived expectations for maximal rules.

### Tests

- The goldens of `activ`, `gatpoly`, `metal1` to `metal5`, `topmetal1`, `topmetal2` and
  `latchup` are the release's: each `.b` golden has the drawing-to-filler marker more, and
  the `LU.b` golden the partly covered N+Activ.
- The ContBar unit regression no longer runs with `--maximal`. The maximal structures
  written for `CntB.a` and `CntB.a1` grade `CntB.a.DRM` and `CntB.a1.DRM`.
- The library-cell harness uses the current runner options and recognizes completed clean runs.

### CI

- The unit regression uses the provisioned KLayout 0.30.14
  executable. CI verifies the CLI and Python package versions and uses no privileged installation.

## 1.3.1 (2026-11-19)

The release that goes with Davinci 1.3.1, which fixes the GPU runs of 1.3.0. The rule
modules and the reports are those of 1.3.0.

### Runner

- **The check process preloads nothing before the fork.** In 1.3.0 a GPU run imported an
  optional engine module in the check process so that the workers shared it; Davinci 1.3.1
  runs a GPU run on its C++ route, and the deck no longer imports anything for it.
- **The deck's own code computes nothing with NumPy.** The circle and octagon selection
  (`get_circle`, `get_octagon`) takes its rows from the engine's `Layer.rows_with_vertices`,
  and the small-run decision counts placed points with `Layout.placed_points`, an exact
  integer (1.3.0 summed them in floating point, exact below 2^53 points). Both are
  Davinci 1.3.1 calls.

### Packaging

- The package depends on `davinci>=1.3.1,<2.0.0` only; the runner refuses an older engine.

### Documentation

- The install instructions have no step besides the engine and the deck, and name the
  `v1.3.1` tags.
- The README's results are Davinci 1.3.1 against KLayout 0.30.9, from the 1.3.1 whole-chip
  run (every report byte-identical to 1.3.0's); the KLayout 0.30.11 table is removed.
  `docs/DEVELOPING.md` and `testing/README.md` give this release's check results.

## 1.3.0 (2026-11-16)

The release that goes with Davinci 1.3.0. The rule modules are those of 1.2.0; the runner
decides small runs differently, which changes how a run is executed, not its report.

### Runner

- **Small runs are decided from the design.** With `--table_jobs` above 1, a design of at
  most 100,000 placed points (`SMALL_RUN_PLACED_POINTS` in `ihp_sg13g2.py`) runs its tables
  in the check process, one after another; a larger one forks a worker per table. The
  placed points are each cell's points, as the reader counts them when it opens the
  layout, times the copies of the cell under the top cell, so nothing is read or built to
  decide. The log names the decision and the count. An engine that cannot give these
  counts always forks. The line was measured on 20 IHP designs, both modes back to back
  with byte-identical reports: up to 65,691 placed points the wall times tied within the
  machine's noise; from 204,298 up the forked run was faster on every design, by 1.2× to
  3.5× (the table is beside `SMALL_RUN_PLACED_POINTS`).
- **`--small_run_points N` is new** (0 always forks). It replaces the 1.2.0 test, the shared
  setup's memory (at most 64 MiB), which no longer tracks the tables' work once the engine
  builds its setup lazily.
- **torch is imported before the fork only when the engine will use it**: its torch or hier
  route, a non-eager execution or a device other than the CPU. On the default C++ route
  on the CPU it is not imported before the fork; on ten traced designs no table process
  imported it. An engine without these settings keeps the import.

### Deprecated

- **`--small_run_mib`** is accepted and ignored: the run is that of the same command without
  it, and so is its exit status. The runner warns once (a `DeprecationWarning` naming
  `--small_run_points`). It will be removed in the next major release.
  `testing/test_deprecated_options.py` checks this, in the style workflow.

### Documentation

- The results are Davinci 1.3.0 against KLayout 0.30.9 (and 0.30.11 where measured) on the
  whole-chip runs of this release, with the method beside them; the four largest chips
  are shown in a table of their own, at 12 cores and on all 48 CPUs, outside the averages.
- The per-rule chart and the `--maximal` laptop timings are removed: neither was measured
  for 1.3.0.
- `docs/USAGE.md` describes the small-run decision and the torch import; corrected counts:
  six checks in `testing/README.md`, 18 maximal test layouts, and this release's check
  results in `docs/DEVELOPING.md`.

### Compatibility

The supported engine range remains `davinci>=1.0.0,<2.0.0`: the small-run decision reads
the engine's open-time counts when the engine has them and forks otherwise, so no change
needs Davinci 1.3.0.

### Known issue

- The LU.a/c/c1/d/d1 reach approximation of 1.2.0 is unchanged (see 1.2.0, Known issue).

## 1.2.0 (2026-11-09)

### Maximal rules (new, off by default)

- `run_drc.py --maximal` and `davinci-drc-ihp --maximal` enable the additional
  SG13G2 Layout Rules Rev. 0.4 checks. They run in their existing rule groups
  and eight additional tables: `nbulayblock`, `nsdblock`, `extblock`,
  `salblock`, `rsil`, `rppd`, `rhigh` and `nmosi`. The extra tables require
  `--maximal`. These checks are tested against structures built from the
  rule wording, without a KLayout comparison.
- `CntB.a` and `CntB.a1` are selected only with `--maximal`. `CntB.a` respects
  the Schottky contact-bar exemption; `CntB.a1` measures bar length instead
  of area. The inventory contains 663 default rule ids and 233 additional
  maximal rule ids (896 with `--maximal`).
- Endcap enclosure, dense-array and cover checks use native enclosure,
  count and Boolean operations. Latch-up checks keep their native sizing
  path and avoid repeated geometry work. Release-wide speed and memory
  claims await measurements of the final release trees.
- Maximal checks have their own wording-based test suite and inventory
  check in CI. They are not graded against the default deck's reference
  snapshots. Default-mode runs must not emit maximal-only results.

### Rule values

- Five tech-default values now match the manual: `AFil_b` 0.42, `GFil_j`
  0.18, `MFil_a1` 1.00, `MFil_b` 0.42 and `Seal_f` 1.00. They were 1.0,
  20.0, 2.0, 0.6 and 3.0 respectively. Default rules do not read these keys.
- Maximal enclosure checks report zero enclosure where the rule requires
  a positive value. `Rhi.b` checks nSD:drawing outside Rhigh; dense-array
  counts and the Schottky-diode identification follow the rule wording.

### Documentation and testing

- Every rule has a consistent header and end marker, checked by the rule
  style checker; those comment changes do not alter its answer.
- The README is a short installation and results page. Options, tables,
  parallel runs and development instructions have their own guides.
  Comparison tables distinguish estimated reference times from measured
  whole runs and retain the version of the measured code.
- Project policy, citation, contribution and issue-template files are added.
  A drifted regression slot map now names the file to correct.

### Compatibility

The supported engine range remains `davinci>=1.0.0,<2.0.0`.

### Known issue

- LU.a/c/c1/d/d1 need near-exact Euclidean reach. The existing stepped
  approximation grows ties in 0.5 µm octagon steps and does not meet the
  requested error bound: at most 0.02 µm at 20 µm reach and 0.006 µm
  at 6 µm. On axis and 45-degree contours its reach can exceed the rule
  distance by up to 1.66 µm at 20 µm and 0.50 µm at 6 µm, near 22.6
  degrees. Near-exact Euclidean reach and its adoption by this deck
  remain for a later release.

## 1.1.0 (2026-11-07)

The deck can be installed as a package. It supports Davinci 1.0.0 or newer, below 2.0.0
(unchanged); its rules and reports are those of 1.0.0.

### Runner

- `pip install .` from the deck's checkout (or its wheel) installs the deck and the
  command `davinci-drc-ihp`, which takes exactly the options of `run_drc.py` and returns
  the same exit status. The package depends on `davinci>=1.0.0,<2.0.0` and `torch>=2.1`.
  `python3 run_drc.py` from the checkout works as before.

### Documentation

- The engine's name is spelled Davinci throughout the documentation, comments, the
  command-line help and log text.

## 1.0.0 (2026-11-05)

The first numbered release of the deck. It supports Davinci 1.0.0 or newer, below
2.0.0 (Davinci's development builds made before its 1.0.0 release reported 2.0.0.devN;
that numbering is retired, and the deck refuses such a build).

### Runner

- `--version` prints the deck version, the Davinci version found and the supported
  range; every run writes the same line to its log, and a Davinci release outside the
  range is refused with exit status 2 before the layout is read.
- Exit status: 0 the run checked what was asked and found no violation, 1 violations
  found, **2 the run is not a verdict** (something asked was not checked, or the run
  failed), 128 + N stopped by signal N. `--help` prints the same table. Some errors
  found before anything is checked still exit 1 and write no report (the README lists
  them).
- `--table_jobs` runs the rule tables in parallel workers forked after one shared
  setup, under a bounded memory ceiling (`--max_threads`, `--max_memory_gb`). The
  long tables run as rule groups, one worker per group.
- Memory admission: a table is admitted beside the memory the running tables hold,
  not beside the sum of their peak estimates; memory and threads that finished tables
  free go to the tables still running.
- One check process per run: no separate top-cell probe, a fast exit, and
  `--run_mode` passed to the engine as given.
- A very small design runs its tables in one process.

### Rules

- The Pin rules subtract only the drawing polygons that touch a pin.
- `M1.e` / `M1.f` and `Mn.f`: the wide-metal opening reuses the `.e` rule's wide metal
  where that is exact, and its guard tests edges.
- `Cnt.e`, `Cnt.g1` and `Cnt.g2` cut SVaricap only when the layout draws one.
- `pSD.c1`, `ptap` and `nact_fet` take their Activ regions by subtracting the wells.
- A conductor with no resistor or inductor cut is its drawn layer.
- `GFil.d` joins its six layers smallest first.

### Memory and speed (answers unchanged)

- Derived layers are released after their last rule, and a finished rule's freed
  memory is returned before the next rule starts.
- Layer counts in log lines are opt-in (`DAVINCI_DECK_PERF_SIZES`), off by default.

### Testing

- The regression installs the engine build the engine's CI published and records its
  verdict on that build; the runner check runs beside it.
- A rule module that does not import fails the run; the rule inventory check runs in
  full; the style checks run on pull requests.
