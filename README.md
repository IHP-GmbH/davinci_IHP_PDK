<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/logo-light.svg">
  <img alt="Davinci logo: two metal wires, a via, and a marker ring around a gap that is too narrow" src="docs/images/logo-light.svg" width="96" height="96">
</picture>

# Davinci DRC for IHP SG13G2

<!-- BEGIN generated:headline -->
**Check IHP SG13G2 layouts against the IHP-Open-PDK v.0.4.0 main rule tables and inspect the markers in KLayout.** The inventory contains 633 main, density and antenna rule IDs. Use `--antenna --density_sanity` for the 31 antenna and three density-boundary IDs, and `--maximal` for 231 additional manual-derived IDs. Applicability depends on the layout.
<!-- END generated:headline -->

[![Rule style](https://github.com/IHP-GmbH/davinci_IHP_PDK/actions/workflows/style.yml/badge.svg)](https://github.com/IHP-GmbH/davinci_IHP_PDK/actions/workflows/style.yml)
[![Release](https://img.shields.io/badge/release-v1.4.0-blue.svg)](CHANGELOG.md)
[![Davinci](https://img.shields.io/badge/Davinci-%E2%89%A51.4.0%2C%20%3C2.0.0-blue.svg)](https://github.com/IHP-GmbH/davinci)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

[Install](#install) · [First run](#first-run) · [Rules](#what-it-checks) · [Maximal rules](#maximal-rules-off-by-default) · [Performance](#performance) · [Usage](docs/USAGE.md) · [Testing](testing/README.md) · [Changelog](CHANGELOG.md)

</div>

> [!IMPORTANT]
> **This repository is temporary.** The Davinci deck will soon be part of
> [IHP-Open-PDK](https://github.com/IHP-GmbH/IHP-Open-PDK), organised like the KLayout and Magic decks there.
> Until then it is maintained here.

---

<!-- BEGIN generated:speedpic -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/speed-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/speed-light.svg">
  <img alt="Speed versus KLayout 0.30.9 (its longest deck part), one dot per IHP SG13G2 design, sorted, 12 cores each: Davinci 1.3.1 is faster on 102 of 102 designs, 1.15 to 18.31 times, geometric mean 5.82 times." src="docs/images/speed-light.svg" width="100%">
</picture>
<!-- END generated:speedpic -->

KLayout's time is its longest deck part, so a whole KLayout run takes at least that long; how this was measured,
the slower and heavier cases and the largest designs: [Performance](#performance).

## Install

```bash
# the engine first, then this deck
pip install "davinci @ git+https://github.com/IHP-GmbH/davinci@v1.4.0#subdirectory=python"
pip install "davinci-drc-ihp @ git+https://github.com/IHP-GmbH/davinci_IHP_PDK@v1.4.0"
```

Building the engine from source requires Git, Python 3.10+ with development headers, and a C++20 toolchain with zlib headers and OpenMP. Keep this order: PyPI's `davinci` is another project.
Other routes (the engine's `install.sh`, a checkout): [docs/USAGE.md](docs/USAGE.md#install).

> [!NOTE]
> For private repositories, HTTPS requires a token with read access. To use your SSH key, set `GIT_SSH_COMMAND="ssh -l git"` in the environment and use `git+ssh://github.com/IHP-GmbH/davinci_IHP_PDK.git@v1.4.0` for the deck.

## First run

```bash
# Main and density with their defaults. Use a fresh output directory.
davinci-drc-ihp --path=design.gds --run_dir=drc_out
klayout design.gds -m drc_out/*_full.lyrdb
```

Status 0 means a completed clean run. For status 1, check this invocation’s log for a violations verdict or an input/setup error. A failed check or incompatible option can exit 2. [Exit status](docs/USAGE.md#exit-status)

Every run is planned by the deck's **auto setup** (`--auto`, always on): with Davinci 1.4.0 or newer, Davinci plans the
run from the machine -- as many rule tables at once as the CPUs the run may use, while the measured memory holds them,
the threads and the memory budget they share, and the devices -- and logs the plan in one `[PLAN]` line. A
`--table_jobs`, `--max_threads` or `--max_memory_gb` given is accepted and named there, not used. `--device=auto|gpu|cpu`
(default `auto`) sets the engine's device for the run and every process it starts; the `[PLAN]` line names it.
[The auto setup](docs/USAGE.md#the-auto-setup-tables-in-parallel)

## What it checks

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/groups-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/groups-light.svg">
  <img alt="IHP SG13G2: 633 rules in 19 groups. Front end: wells 13, active 9, poly 9, contacts 13, devices and latch-up 8. Back end: Metal1 to Metal5 40, Via1 to Via4 12, top metals and vias 20, pads, bumps and pillars 18, seal ring 13, MIM 3, slits 7, LBE 6. Whole-chip checks: off-grid 161, angle 210, density 40, antenna 31, forbidden layers 11, pins 9." src="docs/images/groups-light.svg" width="100%">
</picture>

<details>
<summary>Rule groups as a table, with their <code>--table=</code> names</summary>

| domain | group | rules | tables (`--table=`) |
|---|---|---:|---|
| front end | Wells | 13 | `nwell` `pwellblock` `nbulay` |
| | Active | 9 | `activ` `activfiller` `thickgateox` `psd` |
| | Poly | 9 | `gatpoly` `gatpolyfiller` |
| | Contacts | 13 | `cont` `contbar` |
| | Devices, latch-up | 8 | `npnsubstratetie` `schottkydiode` `latchup` |
| back end | Metal1 to Metal5 | 40 | `metal1` `metaln` `metalnfiller` |
| | Via1 to Via4 | 12 | `via1` `vian` |
| | Top metals and vias | 20 | `topvia1` `topmetal1` `topmetal1filler` `topvia2` `topmetal2` `topmetal2filler` `passiv` |
| | Pads, bumps, pillars | 18 | `pad` `solderbump` `copperpillar` |
| | Seal ring | 13 | `sealring` |
| | MIM | 3 | `mim` |
| | Slits | 7 | `metalslits` |
| | LBE | 6 | `lbe` |
| whole chip | Off-grid | 161 | `offgrid` (on by default) |
| | Angle | 210 | `angle` (on by default) |
| | Density | 40 | on by default, three boundary IDs require `--density_sanity` |
| | Antenna | 31 | `--antenna`, `--antenna_only` |
| | Forbidden layers | 11 | `forbidden` |
| | Pins | 9 | `pin` |
| | **all** | **633** | 37 tables + density + antenna |

Source: `testing/rule_inventory.csv` (its rows outside the `maximal_*` tables).

</details>

## Maximal rules (off by default)

The current deck implements **231 optional rules** from the SG13G2 Layout Rules (Rev. 0.4) beyond the main
KLayout rule set. The main ContBar table alone implements `CntB.a` and `CntB.a1`, using the IHP-Open-PDK
v.0.4.0 IDs and behavior.

```bash
# Enable both optional groups and the 231 maximal rule IDs (864 inventory IDs) in the current source tree.
davinci-drc-ihp --path=design.gds --maximal --antenna --density_sanity --run_dir=drc_out
```

`--maximal` is in the deck since release 1.2.0; the install above pins deck 1.4.0.

The maximal suite checks the rules against **776 generated test structures** (one cell each) built from the rule
document's wording, with no KLayout comparison. The structures mark **326 places that must be reported** and **494
that must stay clean** (a structure can mark several; `testing/testcases/maximal/`, run by
`python3 testing/run_maximal.py`). On deck `a55e3ed` with Davinci 1.3.1, all 233 maximal rules in that revision were
`DONE` (their expected violations were reported and their clean cases stayed clean), with 0 failing.

LU.a/c/c1/d/d1 require Euclidean reach, with an approximation error of at most 0.02 µm at 20 µm and the same relative bound (0.006 µm) at 6 µm. This bound is **not implemented**: Davinci (1.3.1 included) has no native polygon Minkowski or many-sided sizing command. The current stepped octagon remains, with maximum over-reach on axis/45° contours of 1.661541958 µm at 20 µm and 0.498462587 µm at 6 µm (details in [testing](testing/README.md#latch-up-reach-approximation)).

These rules are not part of the performance comparison with KLayout under [Performance](#performance), which runs
the v1.3.1 rule set with antenna. The time and memory that `--maximal` adds were not measured for 1.3.1.

| domain | group | maximal rules |
|---|---|---:|
| front end | Wells | 12 |
| | Active, implants, blocks | 38 |
| | Poly | 11 |
| | Contacts | 14 |
| | Devices (npn, Rsil, Rppd, Rhigh, nmosi, Schottky), latch-up | 31 |
| back end | Metal1 to Metal5 | 30 |
| | Via1 to Via4 | 8 |
| | Top-metal fillers | 6 |
| | Pads, pillars | 10 |
| | Seal ring | 17 |
| | MIM | 6 |
| | Slits | 44 |
| | LBE | 4 |
| | **all** | **231** |

Not among them: the TSV_G rules, which Rev. 0.4 of the rule document no longer has, and the grid rule on EdgeSeal,
dfpad and NoMetFiller, which it exempts (section 3.1). Tables and rule ids: [docs/USAGE.md](docs/USAGE.md#maximal-rules-off-by-default).

## Performance

**Davinci 1.3.1 and deck `835c7f2` against KLayout 0.30.9 and upstream `22f2a25`.** On 102 public designs using 12 physical cores per tool, the geometric means were 5.82× faster and 9.12× less memory for Davinci. These measurements cover the v1.3.1 rule set with antenna. The v.0.4.0 port has unit, library-cell and maximal [test results](testing/README.md). Whole-chip timing for the port is pending.

<!-- BEGIN generated:scaling -->

On six designs, each point used one run alone with a 50 GiB budget. With the combined runner settings, 12 to 24 physical cores gave 1.07×–1.60× speed-up, and 12 to 48 CPUs 1.14×–1.88×. `basilisk` and `FMD_QNC_tetrisc_top` peak at 47.9–50.3 GiB from 24 CPUs on, at the 50 GiB budget that sets how many tables are admitted at once, so more CPUs gain less there.
The table-worker cap rose from 12 to 24 as physical cores rose from 12 to 24. The cap stayed at 24 for the 48-CPU runs, where the extra CPUs were second hardware threads; small neighbouring differences may be run-to-run noise.
[Core scaling](https://github.com/IHP-GmbH/davinci/blob/main/docs/RESULTS.md#core-scaling) has every CPU point, peak memory, the same-CPU budget trade and the unequal-CPU KLayout comparison.

<!-- END generated:scaling -->

24-core/48-thread Skylake-class VM, 62 GiB, 12 physical cores per tool. KLayout 0.30.9 columns use longest-part wall time and largest-part peak memory.

<!-- BEGIN generated:summary -->
| designs | faster on | speed-up min · median · **geo. mean** · max | less memory on | less memory min · median · **geo. mean** · max | KLayout 0.30.9, summed | Davinci 1.3.1, summed |
|---:|---:|---|---:|---|---:|---:|
| 102 | 102 of 102 | 1.15× · 5.88× · **5.82×** · 18.3× | 102 of 102 | 1.03× · 9.95× · **9.12×** · 57.9× | **10.7 h** | 102.0 min |
<!-- END generated:summary -->

<!-- BEGIN generated:memorypic -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/memory-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/memory-light.svg">
  <img alt="Peak memory versus KLayout 0.30.9 (its largest part), one dot per IHP SG13G2 design, sorted: Davinci 1.3.1 uses less memory on 102 of 102 designs, 1.03 to 57.86 times less, geometric mean 9.12 times." src="docs/images/memory-light.svg" width="100%">
</picture>
<!-- END generated:memorypic -->

**The slowest designs for KLayout** (time · peak memory per tool). 24-core/48-thread Skylake-class VM, 62 GiB, 12 physical cores per tool. KLayout 0.30.9 columns use longest-part wall time and largest-part peak memory.

<!-- BEGIN generated:slowest -->
| design | KLayout 0.30.9 | Davinci 1.3.1 | faster | less memory | reports vs KLayout |
|---|---:|---:|---:|---:|---|
| `FMD_QNC_OpenTestChip_R123` | **45.6 min** · 14.7 GiB | 2.9 min · 8.2 GiB | 15.9× | 1.79× | agree on all 645 rules compared |
| `FMD_QNC_11_SG13G2Top` | **46.4 min** · 23.1 GiB | 8.8 min · 13.7 GiB | 5.28× | 1.69× | agree on all 629 rules compared |
| `FMD_QNC_greyhound_ihp` | **46.8 min** · 27.8 GiB | 19.4 min · 20.4 GiB | 2.41× | 1.36× | agree on all 629 rules compared |
| `FMD_QNC_02_tt_ihp0p2_d6e9a179` | **111.5 min** · 31.5 GiB | 12.5 min · 17.0 GiB | 8.93× | 1.85× | agree on all 629 rules compared |
| `FMD_QNC_TTIHP25b` | **115.3 min** · 20.7 GiB | 6.8 min · 13.8 GiB | 16.9× | 1.50× | agree on all 629 rules compared |
<!-- END generated:slowest -->

**Incomplete reference runs and smallest measured gains**

<!-- BEGIN generated:losses -->
Two incomplete reference runs have memory-ratio lower bounds below 1. Their final memory ranking is unknown. On the 24-core/48-thread Skylake-class VM with 62 GiB, KLayout used 12 physical cores and Davinci used 48 CPUs. KLayout times and peaks are lower bounds from its longest and largest parts.

| design | cores | KLayout 0.30.9 | Davinci 1.3.1 | faster | less memory | reports vs KLayout |
|---|---:|---:|---:|---:|---:|---|
| `FMD_QNC_06_tt_ihp25a_ae4d2f9e` | 48 | **at least 12.0 h** · at least 43.1 GiB | 15.3 min · 47.5 GiB | at least 46.9× | at least 0.90× | KLayout's main deck only (its antenna deck did not finish): agree on all 629 rules compared (the 1.3.1 report is byte-identical to the Davinci report previously compared against that KLayout part) |
| `FMD_QNC_tetrisc_top` | 48 | **at least 12.0 h** · at least 45.8 GiB | 34.1 min · 47.7 GiB | at least 21.1× | at least 0.96× | KLayout's antenna deck only (its main deck did not finish): agree on all 629 rules compared (the 1.3.1 report is byte-identical to the Davinci report previously compared against that KLayout part); 7 rules that only Davinci's report holds are not compared |

The three lowest speed-ups and three lowest memory ratios in the averages, ordered by reference time. 24-core/48-thread Skylake-class VM, 62 GiB, 12 physical cores per tool. KLayout 0.30.9 columns use longest-part wall time and largest-part peak memory.

| design | KLayout 0.30.9 | Davinci 1.3.1 | faster | less memory | reports vs KLayout |
|---|---:|---:|---:|---:|---|
| `UHEE628_S2024_FILL` | **31 s** · 4.1 GiB | 27 s · 0.4 GiB | 1.15× | 10.8× | agree on all 642 rules compared |
| `FMD_QNC_CryoChip` | **54 s** · 3.5 GiB | 25 s · 0.6 GiB | 2.15× | 5.90× | agree on every rule |
| `FMD_QNC_mmW_detector` | **60 s** · 4.0 GiB | 36 s · 1.0 GiB | 1.66× | 4.12× | agree on every rule |
| `FMD_QNC_18_6502-cpu` | **2.9 min** · 5.3 GiB | 26 s · 4.1 GiB | 6.61× | 1.30× | agree on all 629 rules compared |
| `FMD_QNC_TrngEval` | **3.4 min** · 6.5 GiB | 29 s · 6.3 GiB | 7.10× | 1.03× | agree on all 629 rules compared |
| `FMD_QNC_09_greyhound_ihp_top` | **40.3 min** · 24.9 GiB | 17.6 min · 21.0 GiB | 2.29× | 1.19× | agree on all 629 rules compared |
<!-- END generated:losses -->

The three strongest speed-ups on the same machine and 12 physical cores per tool, ordered by KLayout longest-part time, were CSA (**232.1 s**, 18.306×), FMD_QNC_OpenTestChip_R123 (**2,737.5 s**, 15.858×), and FMD_QNC_TTIHP25b (**6,920.0 s**, 16.946×).

**The four largest designs**, kept out of the averages, on 12 physical cores and on all 48 CPUs of the machine
(24-core/48-thread Skylake-class VM, 62 GiB). KLayout used 12 physical cores. Its time and memory columns show longest-part time and largest-part peak.

<!-- BEGIN generated:big4 -->
| design | KLayout 0.30.9 (12 cores) | Davinci 1.3.1, 12 cores | faster · less memory | Davinci 1.3.1, 48 CPUs | faster · less memory | reports vs KLayout |
|---|---:|---:|---:|---:|---:|---|
| `fortalesa_chip_final` | **85.4 min** · 44.0 GiB | 16.3 min · 22.3 GiB | 5.23× · 1.98× | 8.0 min · 38.8 GiB | 10.7× · 1.13× | agree on all 629 rules compared |
| `FMD_QNC_06_tt_ihp25a_ae4d2f9e` | **at least 12.0 h** · at least 43.1 GiB | 29.8 min · 30.4 GiB | at least 24.1× · at least 1.41× | 15.3 min · 47.5 GiB | at least 46.9× · at least 0.90× | KLayout's main deck only (its antenna deck did not finish): agree on all 629 rules compared (the 1.3.1 report is byte-identical to the Davinci report previously compared against that KLayout part) |
| `FMD_QNC_tetrisc_top` | **at least 12.0 h** · at least 45.8 GiB | 67.7 min · 30.6 GiB | at least 10.6× · at least 1.49× | 34.1 min · 47.7 GiB | at least 21.1× · at least 0.96× | KLayout's antenna deck only (its main deck did not finish): agree on all 629 rules compared (the 1.3.1 report is byte-identical to the Davinci report previously compared against that KLayout part); 7 rules that only Davinci's report holds are not compared |
| `basilisk` | **at least 12.0 h** · at least 51.0 GiB | 83.9 min · 32.8 GiB | at least 8.58× · at least 1.55× | 45.6 min · 49.1 GiB | at least 15.7× · at least 1.03× | not compared: no KLayout deck part finished |
<!-- END generated:big4 -->

**Designs KLayout did not finish.** 24-core/48-thread Skylake-class VM, 62 GiB, 12 physical cores per tool. KLayout 0.30.9 columns use longest-part wall time and largest-part peak memory. Its time, peak and the ratios are lower bounds.

<!-- BEGIN generated:unfinished -->
| design | KLayout 0.30.9: what stopped it | KLayout, at least | Davinci 1.3.1 | faster, at least | less memory, at least |
|---|---|---:|---:|---:|---:|
| `FMD_QNC_OpenTestChip_R1` | antenna hit its time limit (2,498 s) | **41.6 min** · 13.7 GiB | 3.0 min · 8.2 GiB | 14.0× | 1.67× |
<!-- END generated:unfinished -->

**Small designs.** 24-core/48-thread Skylake-class VM, 62 GiB, 12 physical cores per tool. KLayout 0.30.9 columns use longest-part wall time and largest-part peak memory.

<!-- BEGIN generated:small -->
75 of the 102 designs in the averages took KLayout under 120 s: Davinci 1.15× to 9.59× faster (geometric mean 5.41×), 1.92× to 57.9× less memory (geometric mean 14.6×).

<details>
<summary>The 75 designs</summary>

| design | KLayout 0.30.9 | Davinci 1.3.1 | faster | less memory | reports vs KLayout |
|---|---:|---:|---:|---:|---|
| `biasgen` | **14 s** · 3.4 GiB | 3 s · 0.1 GiB | 5.47× | 57.2× | agree on every rule |
| `SRAMBlocksTest_filled_xor` | **14 s** · 3.5 GiB | 3 s · 0.1 GiB | 5.29× | 57.8× | agree on every rule |
| `nmos_current_mirror` | **14 s** · 3.4 GiB | 2 s · 0.1 GiB | 5.72× | 57.5× | agree on every rule |
| `pmos_ss` | **14 s** · 3.4 GiB | 2 s · 0.1 GiB | 5.88× | 57.2× | agree on every rule |
| `rcomp` | **14 s** · 3.4 GiB | 2 s · 0.1 GiB | 5.83× | 57.5× | agree on every rule |
| `test_layout` | **14 s** · 3.5 GiB | 3 s · 0.1 GiB | 4.64× | 49.3× | agree on all 638 rules compared |
| `nmos_diffpar` | **14 s** · 3.4 GiB | 2 s · 0.1 GiB | 5.81× | 57.5× | agree on every rule |
| `shifter` | **14 s** · 3.4 GiB | 2 s · 0.1 GiB | 5.95× | 56.9× | agree on every rule |
| `pmos_current_mirror` | **14 s** · 3.5 GiB | 2 s · 0.1 GiB | 5.82× | 57.6× | agree on every rule |
| `shifter_down` | **14 s** · 3.5 GiB | 2 s · 0.1 GiB | 5.95× | 57.6× | agree on every rule |
| `ldo_binary` | **14 s** · 3.4 GiB | 3 s · 0.1 GiB | 5.24× | 57.3× | agree on every rule |
| `ldo_control` | **14 s** · 3.4 GiB | 3 s · 0.1 GiB | 5.36× | 57.5× | agree on every rule |
| `rdiv` | **14 s** · 3.4 GiB | 2 s · 0.1 GiB | 6.00× | 57.4× | differ only on known items: `GFil.g` (of 637 rules compared) |
| `ldo_1v2` | **14 s** · 3.4 GiB | 3 s · 0.1 GiB | 5.34× | 57.3× | agree on every rule |
| `ccomp` | **14 s** · 3.5 GiB | 3 s · 0.1 GiB | 5.44× | 57.5× | agree on every rule |
| `OTA` | **15 s** · 3.5 GiB | 3 s · 0.1 GiB | 5.03× | 57.5× | agree on every rule |
| `ldo_binary_top` | **15 s** · 3.5 GiB | 3 s · 0.1 GiB | 5.09× | 57.9× | agree on every rule |
| `OPEN_TEST_nofill` | **15 s** · 3.5 GiB | 4 s · 0.1 GiB | 4.24× | 49.8× | agree on every rule |
| `pass_transistor` | **16 s** · 3.5 GiB | 3 s · 0.1 GiB | 5.85× | 26.6× | agree on every rule |
| `IOPadAnalogGuardLayer` | **17 s** · 3.5 GiB | 3 s · 0.1 GiB | 6.27× | 24.8× | agree on every rule |
| `FMD_QNC_HBT_ACT_L_DUAL` | **18 s** · 3.4 GiB | 3 s · 0.1 GiB | 5.54× | 22.9× | agree on every rule |
| `FMD_QNC_HBT_RO90` | **19 s** · 3.4 GiB | 3 s · 0.1 GiB | 5.94× | 22.9× | agree on every rule |
| `FMD_QNC_HBT_ACT_L` | **20 s** · 3.4 GiB | 3 s · 0.1 GiB | 6.17× | 24.6× | agree on every rule |
| `FMD_QNC_OTA_TIA` | **20 s** · 3.4 GiB | 3 s · 0.2 GiB | 5.75× | 16.9× | agree on every rule |
| `FMD_QNC_03a_DC_to_130_GHz_TIA_Design` | **20 s** · 3.5 GiB | 4 s · 0.3 GiB | 4.71× | 12.8× | agree on every rule |
| `FMD_QNC_15_WeakInvBGR` | **21 s** · 3.4 GiB | 5 s · 0.2 GiB | 4.41× | 16.1× | agree on every rule |
| `LDO_without_cc` | **21 s** · 3.5 GiB | 6 s · 0.2 GiB | 3.30× | 13.9× | agree on every rule |
| `LDO` | **21 s** · 3.5 GiB | 6 s · 0.2 GiB | 3.38× | 14.4× | agree on every rule |
| `FMD_QNC_PLL_3BIT_DIV` | **21 s** · 3.4 GiB | 3 s · 0.1 GiB | 6.49× | 22.7× | agree on every rule |
| `FMD_QNC_03b_2nd_Design_3_Stage` | **22 s** · 3.4 GiB | 5 s · 0.3 GiB | 4.77× | 10.7× | agree on every rule |
| `FMD_QNC_HBT_AMP2_v3_filled` | **22 s** · 3.4 GiB | 3 s · 0.1 GiB | 6.71× | 22.9× | agree on every rule |
| `FMD_QNC_HBT_DiV_mmW` | **22 s** · 3.4 GiB | 4 s · 0.2 GiB | 5.62× | 15.5× | agree on every rule |
| `FMD_QNC_MOS_VCO_LC_141_filled` | **22 s** · 3.4 GiB | 4 s · 0.2 GiB | 5.88× | 18.0× | agree on every rule |
| `FMD_QNC_207GHz_LNA` | **22 s** · 3.5 GiB | 4 s · 0.2 GiB | 6.21× | 17.6× | agree on every rule |
| `FMD_QNC_TIA_CASCODE` | **23 s** · 3.4 GiB | 4 s · 0.2 GiB | 6.26× | 15.5× | agree on every rule |
| `FMD_QNC_07b_23dBm_Psat_four_way_power_amp_180GHz` | **24 s** · 3.5 GiB | 4 s · 0.3 GiB | 5.47× | 11.0× | agree on every rule |
| `FMD_QNC_OPEN_TEST` | **24 s** · 3.5 GiB | 4 s · 0.2 GiB | 5.57× | 14.6× | agree on every rule |
| `FMD_QNC_7_D_BAND_PD` | **24 s** · 3.5 GiB | 6 s · 0.3 GiB | 4.18× | 9.87× | agree on every rule |
| `FMD_QNC_HBT_AMP_EH_v1_filled` | **25 s** · 3.4 GiB | 3 s · 0.2 GiB | 7.12× | 21.2× | agree on every rule |
| `FMD_QNC_07a_20dBm_Psat_two_way_power_amp_180GHz` | **25 s** · 3.4 GiB | 5 s · 0.3 GiB | 5.05× | 11.5× | differ only on known items: `M1.e` (of 629 rules compared) |
| `FMD_QNC_60_GHZ_LA` | **26 s** · 3.4 GiB | 4 s · 0.3 GiB | 6.36× | 11.9× | agree on every rule |
| `FMD_QNC_00_40_GHz_Low_Noise_TIA` | **26 s** · 3.4 GiB | 4 s · 0.2 GiB | 7.00× | 16.4× | agree on every rule |
| `FMD_QNC_UWB_Pulse_Generator` | **27 s** · 3.4 GiB | 3 s · 0.2 GiB | 8.21× | 17.7× | agree on every rule |
| `FMD_QNC_ota_decoup` | **28 s** · 3.5 GiB | 4 s · 0.3 GiB | 6.17× | 10.0× | agree on every rule |
| `FMD_QNC_2a_Tricode_DA` | **28 s** · 3.6 GiB | 5 s · 0.4 GiB | 5.18× | 9.60× | agree on every rule |
| `FMD_QNC_foldedcascode` | **29 s** · 3.5 GiB | 4 s · 0.3 GiB | 6.41× | 10.1× | agree on every rule |
| `FMD_QNC_140GHz_Oscillator` | **29 s** · 3.5 GiB | 4 s · 0.2 GiB | 7.70× | 16.4× | agree on every rule |
| `FMD_QNC_01_97_GHZ_LINEAR_TIA` | **29 s** · 3.4 GiB | 4 s · 0.2 GiB | 7.72× | 15.6× | agree on every rule |
| `FMD_QNC_2b_Quadcode_DA` | **30 s** · 3.6 GiB | 7 s · 0.5 GiB | 4.66× | 7.48× | agree on every rule |
| `FMD_QNC_W_Band_BM_IC` | **30 s** · 3.6 GiB | 4 s · 0.3 GiB | 7.00× | 11.5× | agree on every rule |
| `FMD_QNC_Quadcode_Doubler` | **31 s** · 3.4 GiB | 5 s · 0.4 GiB | 5.65× | 9.58× | agree on every rule |
| `UHEE628_S2024_FILL` | **31 s** · 4.1 GiB | 27 s · 0.4 GiB | 1.15× | 10.8× | agree on all 642 rules compared |
| `FMD_QNC_D_Band_PA` | **34 s** · 3.4 GiB | 6 s · 0.4 GiB | 5.47× | 7.80× | agree on every rule |
| `FMD_QNC_Cascode_Doubler` | **35 s** · 3.5 GiB | 5 s · 0.3 GiB | 6.89× | 10.7× | agree on every rule |
| `FMD_QNC_amps_filled` | **40 s** · 3.6 GiB | 6 s · 0.3 GiB | 6.92× | 11.6× | agree on every rule |
| `FMD_QNC_Stacked_180GHz_PA` | **40 s** · 3.5 GiB | 9 s · 0.5 GiB | 4.58× | 7.07× | agree on every rule |
| `FMD_QNC_60_ghz_mpa_filled` | **43 s** · 3.7 GiB | 5 s · 0.4 GiB | 8.44× | 10.3× | agree on every rule |
| `FMD_QNC_10_8way_PA_180G` | **45 s** · 3.5 GiB | 16 s · 0.8 GiB | 2.91× | 4.63× | differ only on known items: `topmetal2_drw_Angle45` (of 629 rules compared) |
| `FMD_QNC_16_Mixer5GHz` | **53 s** · 3.7 GiB | 10 s · 0.6 GiB | 5.12× | 5.94× | agree on every rule |
| `FMD_QNC_CryoChip` | **54 s** · 3.5 GiB | 25 s · 0.6 GiB | 2.15× | 5.90× | agree on every rule |
| `FMD_QNC_19_VCO` | **60 s** · 3.7 GiB | 11 s · 0.5 GiB | 5.31× | 7.51× | agree on every rule |
| `FMD_QNC_UpConverter_5GHz` | **60 s** · 3.5 GiB | 8 s · 0.5 GiB | 7.52× | 7.50× | agree on every rule |
| `FMD_QNC_mmW_detector` | **60 s** · 4.0 GiB | 36 s · 1.0 GiB | 1.66× | 4.12× | agree on every rule |
| `FMD_QNC_10_gps_lns_fill` | **65 s** · 3.6 GiB | 13 s · 0.7 GiB | 5.20× | 5.54× | agree on every rule |
| `FMD_QNC_FLDO-integration` | **70 s** · 4.3 GiB | 10 s · 2.2 GiB | 7.15× | 1.92× | agree on every rule |
| `FMD_QNC_HIGH_SPEED_TIA` | **72 s** · 3.6 GiB | 8 s · 0.4 GiB | 9.59× | 8.09× | agree on every rule |
| `padframe` | **73 s** · 4.4 GiB | 10 s · 1.9 GiB | 7.32× | 2.36× | agree on every rule |
| `FMD_QNC_FLDO` | **73 s** · 4.4 GiB | 11 s · 1.9 GiB | 6.75× | 2.23× | agree on every rule |
| `FMD_QNC_D_Band_Phase_Shifter` | **76 s** · 3.7 GiB | 14 s · 0.5 GiB | 5.49× | 6.84× | agree on every rule |
| `FMD_QNC_14__active_inductor_VCOs_MOS__3` | **76 s** · 4.5 GiB | 11 s · 1.7 GiB | 6.98× | 2.65× | agree on every rule |
| `FMD_QNC_mWATTBAT` | **79 s** · 3.7 GiB | 27 s · 1.4 GiB | 2.91× | 2.65× | agree on every rule |
| `FMD_QNC_ROTest24_1` | **85 s** · 5.2 GiB | 13 s · 1.1 GiB | 6.59× | 4.55× | agree on every rule |
| `UHEE628_S2024` | **90 s** · 4.3 GiB | 30 s · 1.3 GiB | 3.00× | 3.28× | agree on every rule |
| `FMD_QNC_SG13G2Top` | **90 s** · 4.2 GiB | 12 s · 1.0 GiB | 7.37× | 4.34× | agree on every rule |
| `FMD_QNC_05_SG13G2Top` | **109 s** · 4.8 GiB | 14 s · 1.8 GiB | 7.83× | 2.59× | agree on every rule |

</details>
<!-- END generated:small -->

<!-- BEGIN generated:gates -->
**Rule-by-rule comparisons across 115 designs.** On 108 designs all compared rules agreed. Three differed only on classified items (one each for `M1.e`, `topmetal2_drw_Angle45` and `GFil.g`). Three had a partial reference. The available comparisons covered 629 main-deck rules for `FMD_QNC_06_tt_ihp25a_ae4d2f9e`, 644 rules for `FMD_QNC_OpenTestChip_R1` (15 Davinci-only IDs omitted), and 629 rules for `FMD_QNC_tetrisc_top` (seven omitted). No KLayout part finished for `basilisk`.
<!-- END generated:gates -->

The rule-by-rule comparison has two steps, with KLayout 0.30.9's report tools: on every rule, each marker of one
tool must touch a marker of the other, both ways; then, on the rules whose answer is an exact shape (sizes, areas,
booleans, selections, density, antenna, edges), each report must cover no area the other lacks, beyond 1 dbu. Marker
counts are not compared. The known, classified differences and their causes are listed in the engine's
[results](https://github.com/IHP-GmbH/davinci/blob/v1.3.1/docs/RESULTS.md).

<!-- BEGIN generated:method -->
<sub>**Method.** Davinci 1.3.1, measured on the engine commit `b9e163bc` (the release's later engine commits change docs, tests, the version and text only, plus a fix: a property-constrained check against the nets of a layer the design does not draw answers instead of stopping the run; no run measured here stopped there), this deck at `835c7f2` (v1.3.1 rule set); deep (hierarchical) mode, the whole deck with antenna: `--run_mode=deep --max_threads=12 --table_jobs=12 --max_memory_gb=30 --antenna`, one run per design, every run pinned to **12 physical cores**; 114 of the 115 designs ran in the packed setup: two lanes at the same time on the machine's two 12-core halves (each with its own cores, sharing the memory and the disk), each lane running its designs one after another, the other one alone; the four largest also ran alone on all 48 CPUs (`--thr=48 --table_jobs=24 --max_memory_gb=50`). **KLayout 0.30.9** ran IHP's own KLayout deck (IHP-Open-PDK `22f2a25`) as two parts, the main deck with `--mp=12` and antenna, deep mode, one tool at a time on 12 physical cores: its time is its **longest part**, its peak its largest part's (a whole KLayout run is at least as long). **Machine:** an x86-64 virtual machine, 24 cores / 48 threads (3 × 8-core Intel Xeon, Skylake class), 62 GiB. Peak memory: the whole process tree. The averages hold the 102 designs of this PDK that ran on 12 cores and whose KLayout run finished with its longest part recorded; kept out of them, of the designs run on 12 cores, 4: the four largest designs (their own table) (`FMD_QNC_06_tt_ihp25a_ae4d2f9e`, `FMD_QNC_tetrisc_top`, `basilisk`, `fortalesa_chip_final`); 1: KLayout did not finish (an "at least" table) (`FMD_QNC_OpenTestChip_R1`); 8: KLayout's main deck ran only in its thread mode, another setup; every design: [the engine's results CSV](https://github.com/IHP-GmbH/davinci/blob/v1.3.1/docs/results/davinci-1.3.1-vs-klayout-0.30.9.csv).</sub>
<!-- END generated:method -->

The per-rule time of each tool was not measured for 1.3.1.

The timings above are for 1.3.1; 1.4.0 has no published timings yet.

## More

| page | what it holds |
|---|---|
| [docs/USAGE.md](docs/USAGE.md) | every option, exit status, rule tables, rule values, the auto setup (tables in parallel), memory |
| [testing/README.md](testing/README.md) | the checks and the regression, and what passing proves |
| [docs/DEVELOPING.md](docs/DEVELOPING.md) | repository layout, adding a rule, this release's check results; how to contribute |
| [CHANGELOG.md](CHANGELOG.md) | what each release changed |

**Support:** questions, bugs and unexpected main or maximal rule results go to
[the issues](https://github.com/IHP-GmbH/davinci_IHP_PDK/issues/new/choose); a security problem goes there too,
with the Security report form ([SECURITY.md](SECURITY.md)). Contributors follow the [code of conduct](CODE_OF_CONDUCT.md). To cite the deck:
[CITATION.cff](CITATION.cff).

**Apache-2.0** ([LICENSE](LICENSE)). The rules are the IHP PDK authors'; this deck ports them to the Davinci engine.
