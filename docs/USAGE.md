# Running the IHP SG13G2 deck

[Install](#install) · [Every option](#every-option) · [Exit status](#exit-status) · [Rule tables](#rule-tables) ·
[SG13CMOS5L](#sg13cmos5l) · [Rule values](#rule-values) · [Deep runs](#deep-runs-the-hierarchy-is-kept) ·
[The auto setup](#the-auto-setup-tables-in-parallel) · [Resource ceilings](#resource-ceilings) ·
[Versions](#versions)

`python3 run_drc.py` in a checkout and the installed command `davinci-drc-ihp` are the same runner: the command
runs the installed copy of `run_drc.py`, with the same options, relative paths, report and exit status.

## Install

Davinci goes first, then the deck. The deck declares `davinci>=1.4.0,<2.0.0` as its dependency.
Install a Davinci release in that range before installing the deck.

| route | commands | what you need |
|---|---|---|
| **pip, from the git tags** (https) | `pip install "davinci @ git+https://github.com/IHP-GmbH/davinci@v1.4.0#subdirectory=python"`<br>`pip install "davinci-drc-ihp @ git+https://github.com/IHP-GmbH/davinci_IHP_PDK@v1.4.0"` | Git, Python 3.10+ with development headers, and a C++20 toolchain with zlib headers and OpenMP |
| **pip, from the git tags** (ssh) | run `export GIT_SSH_COMMAND="ssh -l git"` and use the same pip commands with `git+ssh://github.com/IHP-GmbH/davinci.git@v1.4.0#subdirectory=python` and `git+ssh://github.com/IHP-GmbH/davinci_IHP_PDK.git@v1.4.0` | an ssh key registered with GitHub |
| **the engine's installers** | `git clone --branch v1.4.0 https://github.com/IHP-GmbH/davinci.git`<br>`git clone --branch v1.4.0 https://github.com/IHP-GmbH/davinci_IHP_PDK.git`<br>`cd davinci`<br>`./install.sh`<br>`./install_pdk.sh ../davinci_IHP_PDK`<br>`source ~/davinci/activate` | a checkout of both repositories; `install.sh` installs Davinci with Python into `~/davinci` (`~/davinci-env` when the clone is `~/davinci`; source that folder's `activate`), `install_pdk.sh` adds this deck |
| **a checkout, into your environment** | `cd davinci_IHP_PDK && pip install .` | Davinci already installed in that environment |

For another installation prefix, pass the same `--prefix` to both installers and source that prefix’s `activate` file. More install options are in the engine's
[docs/INSTALLING.md](https://github.com/IHP-GmbH/davinci/blob/main/docs/INSTALLING.md).

```bash
davinci-drc-ihp --version
```

```text
IHP SG13G2 DRC deck 1.4.0 -- Davinci 1.4.0 (supported: >=1.4.0, <2.0.0)
```

## Every option

`run_drc.py --help` and `davinci-drc-ihp --help` print the same text.

| option | does |
|---|---|
| `--version` | print the deck version, the Davinci version found and the range this deck supports, then exit |
| `--path PATH` | the layout: `.gds`, `.gds.gz`, `.gds2`, `.gds2.gz` or `.oas` |
| `--process {sg13g2,sg13cmos5l}` | the process to check, default `sg13g2`; see [SG13CMOS5L](#sg13cmos5l) |
| `--table NAME` | run this rule table; repeat it for several. Omit for full-run defaults. `main` selects the main front-end, back-end, forbidden and pin tables |
| `--topcell NAME` | the top cell to check; needed only when the layout has more than one |
| `--run_dir DIR` | where the report and logs go. Omitted, empty, or the literal `pwd` selects a UTC-timestamped `drc_run_<date>_<time>` folder here |
| `--run_mode {deep,flat}` | default `deep`; `flat` is refused (exit 2): Davinci runs deep only |
| `--drc_json PATH` | a JSON file of rule values (its `drc_rules` object); each value in it replaces the default, a value it lacks keeps the default |
| `--minimum_drc` · `--min_drc` | the SG13 minimum layout rule set required for foundry prechecks: drops maximal, grid, angle, antenna and density sanity checks; density stays on unless disabled |
| `--precheck_drc` | **deprecated alias** of `--minimum_drc`; the runner warns once per process. Use `--minimum_drc` or `--min_drc`; it will be removed in the next major release |
| `--auto` | the deck's [auto setup](#the-auto-setup-tables-in-parallel), always on (the switch only names it): Davinci plans the run from the machine -- tables at once, threads, memory budget, devices -- and sets the engine's device setting from `--device` |
| `--device {auto,gpu,cpu}` | the engine's device setting for the run and every process it starts (`DAVINCI_DEVICE`): `auto` (default) takes the GPU where the machine's measurements say it pays and the CPU elsewhere, `gpu` asks for the GPU, `cpu` keeps the host; the `[PLAN]` line names it (`device=...`). The answers are the same on every device |
| `--max_threads N` | accepted, not used: the auto setup plans the threads and the `[PLAN]` log line names the value given (`--thr`, `--density_thr` are the same) |
| `--max_memory_gb GIB` | accepted, not used: the auto setup plans the memory and the `[PLAN]` line names the value given |
| `--table_jobs N` | accepted, not used: the auto setup plans the tables run at once and the `[PLAN]` line names the value given |
| `--small_run_points N` | with tables run at once, a design of at most this many placed points (the reader's probe count at open: each cell's points times its copies) runs in one process instead. Default 100,000 (`SMALL_RUN_PLACED_POINTS` in `ihp_sg13g2.py`, measured; [small designs](#the-auto-setup-tables-in-parallel)); 0 always forks |
| `--small_run_mib MIB` | **deprecated and ignored** (1.2.0's small-run test); the runner warns and runs as without it. Use `--small_run_points`; it will be removed in the next major release |
| `--no_feol` · `--no_beol` | drop the front-end or the back-end tables |
| `--no_density` · `--density_only` · `--density_sanity` | density: on in a full run; `--density_only` runs it alone; `--density_sanity` adds the optional boundary markers |
| `--no_offgrid` · `--no_angle` | drop the grid or the angle rules (on in a full run) |
| `--no_recommended` | drop the recommended (`*R`) rules |
| `--antenna` · `--antenna_only` | antenna: off unless asked. `--antenna` adds it to a full run; `--antenna_only` runs it alone |
| `--maximal` | also run the [maximal rules](#maximal-rules-off-by-default): 231 rules beyond the main rule set. Off unless asked; never in a `--minimum_drc` run |

Density, grid and angle are **on** by default, and you switch them off. Antenna is **off**, and you switch it on.
Explicit table selection suppresses density and antenna follow-ups. Add `--table=offgrid` or `--table=angle` to include those groups alongside `--table=main`.
`--antenna_only` and `--density_only` run that deck alone (antenna first if both are given); table names are still
checked.

With `--minimum_drc` (or `--min_drc`), `--antenna_only` is refused with status 2.
`--antenna`, `--density_sanity` and `--maximal` warn and are ignored; `--no_density` warns
that the minimum run is incomplete. The `offgrid` and `angle` tables warn and run no checks.

```bash
davinci-drc-ihp --path=design.gds --run_dir=drc_out                               # main and density with their defaults
davinci-drc-ihp --path=design.gds --table=metaln --table=vian --run_dir=drc_out  # two tables
davinci-drc-ihp --path=design.gds --antenna --run_dir=drc_out                     # + antenna
```

A merged report is `<layout-stem>_<top>_full.lyrdb`. A run of one deck keeps its filename, for example `<layout-stem>_<top>_metal1.lyrdb` or `<layout-stem>_<top>_density.lyrdb`, also when its tables ran at once and their parts were merged. Open the current run’s report in KLayout with `klayout design.gds -m <report>`.

## Exit status

| status | means |
|---|---|
| **0** | the run checked what was asked and the report holds no violation |
| **1** | check this invocation’s log for the violations verdict (`Violated rules are : {...}`) or an input/setup error |
| **2** | **not a verdict**: something asked was not checked, or the run failed. A report it left must not be read as a pass |
| 128 + N | stopped by signal N (143 for SIGTERM, 130 for Ctrl-C); its check process and workers stop too |

Status 2 covers:
- a refused command line (an unknown option, or a non-positive `--table_jobs`, `--max_threads` or
  `--max_memory_gb`);
- a failed check process (a table that raised, `--run_mode=flat`, several top cells and no `--topcell`, a process
  killed for memory);
- a `--drc_json` that is not a file;
- an unreadable report or parts that cannot be merged (the parts are kept);
- a Davinci release outside the supported range.

Some errors found before anything is checked still exit with **1**: a `--path` that does not exist or has another
extension, an unknown `--table` (or `density` / `antenna` without its switch), Davinci not importable, and a run that
wrote no report. Use a fresh output directory so an earlier report cannot be mistaken for this invocation’s output.

## Rule tables

The non-maximal inventory contains 633 rule IDs across the main, density and antenna decks. Use `--antenna --density_sanity` to enable both optional groups and add `--maximal` for 231 additional manual-derived IDs. Applicability depends on the layout.

Each named rule table is one module under `rule_decks/<domain>/`:

```text
front end   nwell  pwellblock  nbulay  activ  activfiller  thickgateox  gatpoly  gatpolyfiller
            psd  cont  contbar  npnsubstratetie  schottkydiode  latchup
back end    metal1  metaln  metalnfiller  via1  vian  topvia1  topmetal1  topmetal1filler
            topvia2  topmetal2  topmetal2filler  passiv  copperpillar  pad  solderbump
            sealring  mim  metalslits  lbe
other       forbidden  offgrid  angle  pin
```

`metaln` covers Metal2 to Metal5 and `vian` Via2 to Via4. A layer name (`--table=metal4`, `--table=via3`,
`--table=metal3filler`) runs its family's table. A name that is no table stops the run before the layout is read.
Density and antenna are decks, not tables: `--density_only` and `--antenna_only` run them.

## SG13CMOS5L

`--process=sg13cmos5l` checks the CMOS-only process with the metal stack Metal1 to Metal4 and TopMetal1. It follows the
`ihp-sg13cmos5l` KLayout deck and takes its rule values from `rule_decks/sg13cmos5l_tech_default.json`, or from
`sg13cmos5l_tech_mod.json` of an enclosing IHP-Open-PDK tree.

```bash
davinci-drc-ihp --process=sg13cmos5l --path=design.gds --antenna --run_dir=drc_out
```

| | against SG13G2 |
|---|---|
| tables that do not exist | `nbulay` `npnsubstratetie` `schottkydiode` `topvia2` `topmetal2` `topmetal2filler` `copperpillar` `solderbump` `mim` |
| rules added | `CMOS5L.FORB.*` in the `forbidden` table: Metal5, Via4, TopVia2, TopMetal2 and their fillers, TRANS, nBuLay, MIM, Vmim |
| rules left out | `AFil.e`, and `CntB.a` and `CntB.a1` (maximal rules of the KLayout deck) |
| top metal | TopMetal1 in the pad, passivation and seal ring rules; Metal4 below TopVia1 |
| `Mn.b` | drawn metal only, without the filler |
| overlaps | filler drawn over its layer (`AFil.c1`, `GFil.d`, `MnFil.c`, `TM1Fil.c`) and vias outside the metal (`TV1.c`, `TV1.d`) are reported too |
| antenna | the diode counts at a layer only when the layers up to it connect it; SG13G2 looks at the finished net |
| `--maximal` | refused (exit 2): those rules are written for SG13G2 |

## Maximal rules (off by default)

`--maximal` adds 231 rules of the SG13G2 Layout Rules (Rev. 0.4) that this deck implements **beyond the main rule
set** (the set compared with KLayout). They are written from the rule document's wording and checked with test
structures built from that wording; there is no KLayout comparison for them. Without `--maximal` none of them is
loaded and the report is the main deck's. `--maximal` is in the deck since release 1.2.0.

```text
                 in the main table of their group             tables of their own (need --maximal)
front end        nwell  pwellblock  nbulay  activ             nbulayblock  nsdblock  extblock  salblock
                 activfiller  thickgateox  gatpoly            rsil  rppd  rhigh  nmosi
                 gatpolyfiller  psd  cont  contbar
                 npnsubstratetie  schottkydiode  latchup
back end         metal1  metaln  metalnfiller  via1  vian
                 topmetal1filler  topmetal2filler  pad
                 copperpillar  sealring  mim  metalslits  lbe
```

```bash
davinci-drc-ihp --path=design.gds --maximal --run_dir=drc_out                    # main and density with defaults, plus maximal
davinci-drc-ihp --path=design.gds --maximal --table=psd --table=rsil --run_dir=drc_out
```

A table of the left column runs its maximal rules after its own when `--maximal` is given. The tables of the right
column hold only maximal rules, and naming one without `--maximal` stops the run before the layout is read. Their
rules are listed in `testing/rule_inventory.csv` (tables `maximal_<table>`, with the rule document's page). Rule ids
are the document's; a rule that covers several layers is split per layer (`Seal.a_Metal1`, `Slt.a.M2`,
`LBE.e.Passiv`). The two ContBar dimension checks run only in main and follow IHP-Open-PDK v.0.4.0.
`CntB.a` excludes recognized Schottky bars from the width check. `CntB.a1` tests area against the product of the
configured width and length. `Slt.e` (no slits required on pads) is an exemption of `Slt.c` and reports nothing of its own.

## Rule values

Without `--drc_json`, the values come from `sg13g2_tech_mod.json` when the deck sits inside an IHP-Open-PDK tree that
has one (`../../python/sg13g2_pycell_lib/` from the deck's folder); otherwise from
`rule_decks/sg13g2_tech_default.json`. With `--drc_json`, each value in the file replaces the default; every rule it
lacks keeps the default, with a warning in the log. A `--drc_json` that is not a file stops the run with status 2.

## Deep runs: the hierarchy is kept

The layout retains its hierarchy. Davinci selects an execution route for each command. Stored geometry can retain its owning cell in the report. Generated markers such as distance-check edge pairs can be projected into the top cell. `--run_mode=deep` is the default and the only mode Davinci accepts:
`--run_mode=flat` stops the run with status 2 before the layout is read.

## The auto setup: tables in parallel

Every run is planned by the deck's **auto setup** (`--auto`; always on, and no switch turns it off). The check
process asks Davinci for the run's plan (`davinci.machine.plan_run`, Davinci 1.4.0 and newer) and logs it in one
`[PLAN]` line:

- **N, the tables run at once**: as many as the CPUs this process may use (its CPU affinity, within a cgroup's CPU
  quota), never more than the measured memory holds;
- **the threads** they share: those same CPUs;
- **C, the memory budget** their admission keeps the measured peaks under: the memory this process may still use
  (available memory, within a cgroup's limit) less Davinci's reserve;
- **the devices**: the GPU the run may use (one table worker holds it at a time) and any NPU (reported only); the
  engine's device setting is `--device` in every child -- `auto` unless given, so each command takes the GPU where
  the machine's measurements say it pays; `gpu` asks for the GPU, `cpu` keeps the host. The `[PLAN]` line names it.

A `--table_jobs`, `--max_threads` or `--max_memory_gb` given is accepted, so scripts keep working, but the plan is what
runs: the `[PLAN]` line ends with `overridden:` and each value given. To run one table at a time, give the run one CPU
(for example `taskset -c 0 davinci-drc-ihp ...`). With a Davinci before 1.4.0 (no planner) the given values are used,
as before (`--table_jobs` 1 when not given).

With N above 1, the check process reads the layout once and derives the layers the tables share
once. Then it runs the tables in worker processes forked at that point. The workers share the read and the shared
layers (copy-on-write: one copy in memory), and each adds only what its own table allocates. In a full run, the
antenna and density decks run as workers too. The report is the same as a serial run's: each worker writes a part,
and the parts are merged in deck order.

Before the fork the check process merges the drawn metal layers once (`Shared setup: metal1_drw merged once for every
table worker: ...` in the log), so the workers that read them -- the metal tables, the fillers, pad, offgrid, angle,
pin, antenna, density -- share one merged copy instead of each merging the layer again.

The order the tables start in, the threads each wants and the memory its admission counts come from a static cost
table measured on one test chip -- until the design has run once. A parallel run writes what it measured per table
(wall, CPU seconds, threads, peak memory) to a small file under `$XDG_CACHE_HOME/davinci/decks/ihp_sg13g2/` (else
`~/.cache/davinci/decks/ihp_sg13g2/`), named after the layout file, its size and modification time and the run's rule
set; the next run of the same design reads it (`Measured table costs: N tables from ...` in the log) and gives each
table the threads it used and a memory estimate from its measured peak. The start order stays the static table's (a
table without a static entry goes by its measured wall). When at least 90 % of the tables were measured, the runner
also spaces their starts under an admission budget: the smallest at which a simulated run of the measured costs ends
within 2 % of the run with no budget (`Admission budget from the measured costs: ...` in the log).
`DAVINCI_TABLE_COSTS=<directory>` keeps the files elsewhere; `DAVINCI_TABLE_COSTS=off` reads and writes none. The
answers do not depend on it.

- **Small designs fork nothing.** When the design holds at most `--small_run_points` placed points (default
  100,000), the tables run in the check process, one after another. The placed points are each cell's points, as
  the reader counts them when it opens the layout, times the copies of that cell under the top cell: nothing is read
  or built to decide. The log says what was decided (`Small-run decision: in this process` or `forked workers`, with
  the count). An engine that cannot give these counts always forks. The default was measured on 20 IHP designs using Davinci 1.3.0 development code and both modes back to back: up to 65,691 placed points the
  two modes took the same wall time within the machine's noise and one process used less CPU time and memory; from
  204,298 up the forked run was faster on every one of them, by 1.2× to 3.5× (the table is in `ihp_sg13g2.py`,
  above `SMALL_RUN_PLACED_POINTS`).
- **Threads.** At most N tables run at once, the biggest first. The plan's threads are split between the
  running workers. When no queued table can start, the threads of finished tables go to the ones still running.
- **Shared work stays together.** The tables that check nets (NWell, PWell:block, nBuLay) run in one worker. So do
  the tables that read the contact split (Cont, ContBar, Schottky diode, npn substrate tie). The longest tables
  (Cont, Metal1, GatPoly) run as **rule groups** (`RULE_GROUPS` in `ihp_sg13g2.py`), each group in a worker of its
  own. The log names a group `<table>~<first rule>[-<last rule>]`.
- **A failure fails the run.** A table that raises stops the other workers; the run leaves no report and exits 2. A
  run never merges what an earlier run left in its folder.
- Forked workers need Linux; elsewhere the tables run one after another.

**Memory.** C is the plan's memory budget (with a Davinci before 1.4.0: `--max_memory_gb`, or without it, the shared
setup plus half the memory free when the tables start). R is a reserve: R = max(C / 16, 256 MiB).

- A table starts only while three amounts together stay under C − 2R: what the run holds now, the growth still
  expected from young tables and from one older table, and the table's own estimate.
- Each worker's engine is held to a memory room of its own; rooms grow as other tables end.
- The check process reads every worker's memory four times a second. At C − 2R it pauses the youngest worker. At
  C − R it stops the youngest and runs its table again later (a table stopped twice runs alone). The oldest worker is
  never paused or stopped, so the run always progresses.
- A table that fits beside nothing runs alone, with every thread.

So the run's memory M stays under C, with two exceptions, `M <= max(C, S + P_max) + G` (S is the shared setup):
- one table whose private memory P alone exceeds C − S (a single engine command can pass its room);
- running tables that together grow by more than R between two readings (G).

Pausing and stopping cost time, never results.

## Resource ceilings

The [auto setup](#the-auto-setup-tables-in-parallel) sets the engine's thread count and memory ceiling from the run's
plan; `--max_threads` and `--max_memory_gb` are accepted and named in the `[PLAN]` line, not used (with a Davinci
before 1.4.0 they are the ceilings, and when neither is given Davinci sizes itself). To bound a run, bound what the
process may use: its CPU affinity (`taskset`) and a cgroup's CPU quota and memory limit (`systemd-run --scope -p
MemoryMax=...`), which the plan reads. The engine's own settings, and the environment variables it reads, are in its
[settings guide](https://github.com/IHP-GmbH/davinci/blob/main/docs/guide/settings.rst).

The unit and cell harnesses still hand each active run a share of their thread and memory budgets; each run's auto
setup names them as overridden and plans from what its process may use. The maximal harness passes `--max_threads`
and `--max_memory_gb` per run the same way. Set `--jobs` to control its concurrency.

**Layer counts in the log.** The `[PERF]` log lines can report how many shapes each layer holds. That count is off
by default (the field shows `-`), because counting a layer can build a merge that no rule needs. Set
`DAVINCI_DECK_PERF_SIZES=1` (or `true`, `yes`, `on`) for a diagnostic run; the reports are the same either way.

## Versions

`deck_version.py` holds the deck version and the Davinci releases it supports (1.4.0 or newer, below 2.0.0).
`--version` prints both, and every run log starts with the same line. When the engine version is readable, the runner compares its numeric release components with the supported bounds. An out-of-range release exits 2. An importable engine with an undetermined version can pass this runtime check. Pip applies the package dependency separately. What each release changed: [CHANGELOG.md](../CHANGELOG.md).
