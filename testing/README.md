# Testing the IHP SG13G2 deck

Six checks guard this deck. Each answers one question:

| check | answers | needs |
|---|---|---|
| `check_rule_style.py` | Is every rule written in the deck's form, and how many are live? | Python only, seconds |
| `check_rule_inventory.py` | Does every listed inventory ID have an implementation? | Python only, seconds |
| `run_regression.py` | Do the emitted and golden markers touch in both directions for each rule? Do the density cases give the expected verdicts? | Davinci, KLayout |
| `check_runner.py` | Does `run_drc.py` behave as documented when a user runs it? | Davinci |
| `check_table_runner.py` | Does the parallel table runner keep its promises? | Linux; no Davinci, no layout |
| `run_maximal.py` | Do the maximal rules (`--maximal`, off by default) flag what their wording forbids, and nothing else? | Davinci; no KLayout |

Run the three that matter most from the repository root:

```bash
python3 testing/check_rule_style.py       # every rule well-formed; counts the live ones
python3 testing/check_rule_inventory.py   # every rule the deck must implement, is
python3 testing/run_regression.py --mp=8  # mutual marker contact and density verdicts
```

The style and inventory commands need Python alone. For the regression install Davinci, the packages in `requirements-test.txt` and the KLayout CLI (minimum 0.29.11). The reference is KLayout 0.30.9, for both the executable and the Python package. CI runs only the style and inventory checks; run the regression by hand before a release. Record both versions when reproducing a run. The v.0.4.0 port at `a55e3ed` produced the following results with Davinci 1.3.1 on 2026-11-23.

```text
23-Nov-2026 09:38:52 | INFO    | ## THREE-COLUMN SUMMARY (one row per live rule, worst status wins)
23-Nov-2026 09:38:52 | INFO    | ##   passing ........... 262
23-Nov-2026 09:38:52 | INFO    | ##   failing ........... 0
23-Nov-2026 09:38:52 | INFO    | ##   NOT EXERCISED ..... 0
23-Nov-2026 09:38:52 | INFO    | ##   (not live: fenced or not implemented) ... 0
23-Nov-2026 09:38:52 | INFO    | ##   (of the failing, 0 are environmental: the testcase did not complete)
23-Nov-2026 09:38:52 | INFO    | # Failing test cases:
Empty DataFrame
Columns: [table_name, rule_name, viol_not_golden, golden_not_viol, expected_markers, value_differences, in_tests, in_rule_deck, run_status, rule_status]
Index: []
23-Nov-2026 09:38:52 | INFO    | # All testcases passed.
23-Nov-2026 09:38:52 | INFO    | Test completed successfully.
```

That is the unit testcases against their goldens, as described below; it says nothing about a real design.

## What passing means

The regression runs the deck over 43 test layouts (`testcases/`): 41 **golden** layouts, each
holding a table's test geometry plus its committed marker snapshot (layer 222,
one datatype per rule, mapped in `golden_slots.json`), and two density layouts. For each rule it
draws this run's markers beside the golden's and asks KLayout, both ways, which markers do not
touch a marker of the other side for the same rule:

- `viol_not_golden`: our markers that touch no golden marker (false positives);
- `golden_not_viol`: golden markers that touch none of ours (false negatives).

A rule is **Passed** when both are 0 and the golden expects at least one marker for it. That proves
the two sides flag the same places; it does not prove equal marker shapes, areas or counts. A rule
whose golden expects no marker is **Rule Not Exercised**, never Passed: nothing was compared. The
shipped unit goldens use the slot map without labels on layer 11/texttype 222. A labelled slot gets both comparisons, including when the run emits a marker for it. The
density rules are graded from the deck's own report on their `pass/` and `fail/` layouts.

None of the 43 layouts places one cell inside another, so this regression tests the rules on flat
geometry; the hierarchy is exercised by real designs (the results in the [README](../README.md)).

<details>
<summary><b>Running the regression</b>: options</summary>

```text
run_regression.py [--run_dir=<dir>] [--table_name=<table>] [--mp=<n>]
                  [--max_threads=<n>] [--max_memory_gb=<GiB>] [--antenna_reference_dir=<dir>]
```

| option | does |
|---|---|
| `--run_dir DIR` | where the results go. Use a fresh directory for each invocation. Default: a `unit_tests_<date>_<time>` folder here |
| `--table_name NAME` | one table only; a layer name works (`metal3` runs `metaln`, `via2` runs `vian`), and `antenna` / `density` select those testcases |
| `--mp N` (`--m`) | testcases run at once. Default: the machine budget (44 on 48 CPUs, 22 on 24), at most the number of testcases selected |
| `--max_threads N` | total thread ceiling, divided by the testcases running at once (at least 1 each) |
| `--max_memory_gb GIB` | total memory ceiling in GiB, divided the same way (at least 1.5 each). Default: 52 on 48 CPUs, 20 on 24 |
| `--antenna_reference_dir DIR` | a tree of reference antenna reports; the antenna testcase's reported values are compared with it and counted in `value_differences` (shown, never part of the verdict) |

```bash
python3 testing/run_regression.py --table_name=activ --run_dir=activ_regression
```

The unit and library-cell harnesses divide their budgets among active runs. The floors can give eight runs eight threads and 12 GiB in total even when the requested totals are lower. The maximal harness applies these options per run and controls concurrency with `--jobs`.

Each testcase is one serial deck run (`--run_mode=deep`, one `--table`, `--topcell`), with
`OMP_WAIT_POLICY=passive` so that idle OpenMP threads do not spin while testcases share the machine
(read by the OpenMP runtime, not by the deck; it changes no result).

</details>

<details>
<summary><b>What a run writes</b></summary>

```text
<run_dir>/
  unit_tests_<date>_<time>.log         the regression's log (this name also under --run_dir)
  all_test_cases_results.csv           one row per table and rule, every column below
  rule_status_summary.csv              one row per rule: its worst status and its bucket
  rule_deck_rules.csv                  the rule ids found in rule_decks/
  maximal_rule_coverage.csv            IDs checked by the maximal suite
  disabled_rule_ids.csv                the rule ids fenced off with # DISABLED(...)
  <table>/<top cell>/
    <pattern>_drc.log                  run_drc.py's output for this testcase
    drc_run_<date>_<time>.log          run_drc.py's own log
    <pattern>_<table>.lyrdb  .log      the deck's report and its log
    <report>_markers.gds               the report's markers, as GDS
    <report>_analysis.drc              the KLayout comparison script
    <report>_markers_merged.gds        the golden layout plus this run's markers
    <report>_markers_merged_final.lyrdb  every disagreement with the golden
    <report>_markers_merged_analysis.log the comparison's log
```

`<pattern>` is the golden's name and top cell (`metal1_golden_metal1`), `<report>` the deck
report's name without `.lyrdb`. If the table/top directory already exists, the child and its comparison write to a fresh `attempt-*` directory inside it. To see the disagreements over the layout:

```bash
klayout <report>_markers_merged.gds -m <report>_markers_merged_final.lyrdb
```

</details>

<details>
<summary><b>Result columns</b></summary>

| column | means |
|---|---|
| `table_name` | the rule table (`activ`, `metal1`, ...) |
| `rule_name` | the rule id |
| `viol_not_golden` | our markers that touch no golden marker of the rule (false positives) |
| `golden_not_viol` | golden markers that touch none of ours (false negatives) |
| `expected_markers` | how many markers the golden holds for the rule; 0 means the rule was not exercised |
| `value_differences` | antenna only, with `--antenna_reference_dir`: items whose values differ from the reference report; never part of the verdict |
| `in_tests` | 1 when a testcase covers the rule |
| `in_rule_deck` | 1 when the rule is live in `rule_decks/` |
| `run_status` | `completed`, `no output` (the deck wrote no report) or `exception` |
| `rule_status` | `Passed`; `Rule Not Exercised`; `Rule Failed`; `Rule Not Tested`; `Test Case Run Failed`; `Rule Not Implemented` / `Rule Disabled (expected)` (not live); `Unknown` |

Only `Passed`, `Rule Not Exercised` and the two not-live statuses keep the run green. A green run
therefore does not mean every rule was exercised: read the `NOT EXERCISED` count, and run
`check_rule_inventory.py` for completeness.

</details>

<details>
<summary><b>The goldens</b> (developers only)</summary>

The regression reads committed marker snapshots. The v.0.4.0 port adopted ten upstream goldens. ContBar keeps local datatype ordering and NWell retains a local re-bake. Preserve each fixture’s provenance when updating a snapshot. The separately recorded per-rule comparisons against KLayout provide independent evidence.

`gen_golden.py` draws markers from this deck’s own output. Without `--run_dir` it writes into `testcases/unit_golden/`. For a diagnostic run, use `python3 testing/gen_golden.py --run_dir="$(mktemp -d)"`. The generator cleans the directory, including unrelated files in nested directories. Keep independent golden inputs separate.

```text
gen_golden.py [--table_name=<table>] [--run_dir=<dir>] [--mp=<n>] [--keep]
```

When the golden contains markers, the harness checks its occupied datatype numbers against 1 through the map length. A reordered list can still pass. Verify the entry against the reference’s rule order before editing or removing it. Datatype N holds the N-th rule.

</details>

<details>
<summary><b>Is every rule implemented? <code>check_rule_inventory.py</code></b></summary>

`check_rule_style.py` counts the rules switched off and the regression the rules that fail; neither
sees a rule that was never written. `check_rule_inventory.py` does:

```bash
python3 testing/check_rule_inventory.py                       # seconds, no Davinci
python3 testing/check_rule_inventory.py --regression unit_results --maximal maximal_results
```

Use the output directories of `run_regression.py` and `run_maximal.py` respectively. The checker prints unlisted deck IDs for review.

It fails on any rule that is **disabled** (a `# DISABLED(<id>)` fence), **failing** (read from a
regression run's `rule_status_summary.csv` with `--regression`), or **missing** from `rule_decks/`.
There is no waiver list.

`rule_inventory.csv` lists 633 non-maximal IDs in 39 tables/decks, including 371 per-layer grid and angle checks. Their source locations refer to the main rule files in IHP-Open-PDK v.0.4.0 (`266cbed6`). The 231 additional `maximal_<table>` rows cite the SG13G2 Layout Rules Rev. 0.4 by page. The checker also compares the maximal fixture list with the inventory.
The contact-bar unit regression covers `CntB.a` and `CntB.a1`. Both run only in the main ContBar table outside precheck mode, with their IHP-Open-PDK v.0.4.0 IDs and behavior.
A deck id implements an inventory id
when they are equal (ignoring case), when it adds a per-layer suffix (`Pad.fR_{}` implements
`Pad.fR`), or when it is a template the id fits (`M{}.j` fits `M4.j`).

</details>

<details>
<summary><b>The runner and the table runner</b></summary>

The regression always passes `--topcell` and one `--table`, so two more checks cover what a user's
plain run does:

```bash
python3 testing/check_runner.py          # Davinci; runs the deck on unit layouts
python3 testing/check_table_runner.py    # Linux; no Davinci, no layout
```

`check_runner.py` runs `testcases/unit/metalslits.gds` as a user would: no `--topcell`, the main and
density decks in one process with the same per-rule marker counts as separate runs, `--run_mode=flat`
refused, a layout with several top cells refused, `--table_jobs=3` writing the same report as a
serial run, leftovers of a killed run never merged, and a table that raises failing the run with
status 2 and no report. Its module docstring lists every check; `--with_antenna` adds the antenna
deck and `--jobs` sets how many deck runs go side by side.

`check_table_runner.py` checks `rule_decks/table_runner.py` on synthetic tables that only write files
and allocate memory: a failing table leaves nothing, the memory bound holds, a table out of its room
runs again, copy-on-write pages count against a worker, thread shares and rooms follow the run, and
the rule groups keep the report's order.

`test_check_rule_style.py` tests `check_rule_style.py` itself
(`python3 testing/test_check_rule_style.py`, stdlib only).

Style runs `python3 testing/test_deprecated_options.py` for the ignored size option, both minimum spellings, the deprecated precheck alias and incompatible scope combinations. It checks case-insensitive device label patterns with `python3 testing/test_label_case.py` and the SG13CMOS5L selection with `python3 testing/test_process.py`.

</details>

<details>
<summary><b>The maximal rules</b>: test structures from the rule wording</summary>

The maximal rules have no reference report to compare with. They are checked on test structures drawn
from the wording of the SG13G2 layout rules (Rev. 0.4) alone, in `testcases/maximal/`: one GDS per
section group, each structure in its own cell, far enough from the others that no rule reaches across.
Most rules have a FAIL structure one grid step (0.005 µm) past the value, or in the forbidden shape,
and a PASS structure exactly at the value, plus the cases the wording names: "unrelated", inside or
outside ThickGateOx or DigiBnd, "space or notch", "at one position", the notes. The expected results
were written down before any rule code was read, and they change only when the wording shows they
misread it.

```bash
python3 testing/run_maximal.py --jobs=4                  # every group, with and without --maximal
python3 testing/run_maximal.py --gds=6_9_pad             # one group
python3 testing/run_maximal.py --run_dir=DIR --grade_only   # grade reports already in DIR
```

A selected `--gds` grades that group. The summary still includes every maximal ID, so uncovered IDs remain `NOT_TESTED` and can cause exit 1. Use all groups for a suite verdict. `--grade_only` reuses existing reports. `--no_off` skips the check for maximal markers in ordinary runs.

Reusing an output directory keeps earlier attempts. A normal invocation grades each child’s own report. `--grade_only` uses the saved report path for each mode and accepts older output directories. A failed attempt has no report to grade.

By default each GDS runs twice: with `--maximal` (`<run_dir>/<gds>/on`) and without it (`<run_dir>/<gds>/off`).
The checker reads where the markers are, never how many there are:

| result | means |
|---|---|
| `caught` / `MISSED` | a FAIL row: a marker of its rule does / does not touch the row's box |
| `clean` / `FALSE_POSITIVE` | a PASS row: no marker / a marker of its rule on the structure |
| `UNEXPECTED` | a maximal-rule marker on a structure that expects neither a FAIL nor a tolerated marker of that rule |
| `OUTSIDE` | a maximal-rule marker on no structure at all |
| `OFF_LEAK` | a maximal rule id in the report of the run without `--maximal` |

A rule is `DONE` when all its rows hold and it has none of the last three. The run writes
`maximal_results.csv` (one row per expectation and per stray marker) and `maximal_rule_status.csv`
(one row per rule), and exits 1 if anything is not `DONE`.

The expectation file beside each GDS (`maximal_<group>.csv`, coordinates in µm in the top cell):

| `expect` | row |
|---|---|
| `EXTENT` | the structure's bounding box; `rule` is `-` |
| `FAIL` | a marker of `rule` must touch the box `x0 y0 x1 y1` |
| `PASS` | no marker of `rule` may touch the structure |
| `MAY` | a marker of `rule` on this structure is tolerated: a side effect the wording explains (`note`) |

`testcases/maximal/maximal_rules.csv` lists the 231 maximal rule ids. A few rules cannot have a FAIL
structure: `Slt.e.<metal>` ("no slits required on pads") only exempts pad metal from `Slt.c`, so it is
tested as a PASS (a 40 µm plate on a pad, no `Slt.c` marker).

Five fixture groups import 208 frozen structures. They cover [rule coverage](testcases/maximal/maximal_round3_coverage.gds) (37), [contact-bar dimensions](testcases/maximal/maximal_round3_dimensions.gds) (18), [Schottky recognition](testcases/maximal/maximal_round3_schottky.gds) (5), [latch-up](testcases/maximal/maximal_round3_latchup.gds) (85), and [endcaps](testcases/maximal/maximal_round3_endcaps.gds) (63). Only their top-cell names changed. Their CSVs retain 185 selected checks from
the frozen oracle, including 48 FAIL, 117 PASS, and the 20 diagonal FAIL checks described below recorded as
MAY. The original Euclidean FAIL expectation remains in each affected note. Another 375 MAY rows
record unrelated violations on these deliberately incomplete devices; they never replace a selected
check. Together with the existing cases the suite has **18 GDS, 776 structures, 326 FAIL, 494 PASS,
465 MAY, and 231 rules**. Result on the v.0.4.0 port at `a55e3ed` with Davinci 1.3.1, 2026-11-23:
`rules: 233; DONE 233`.

### Latch-up reach approximation

The selected metric for LU.a/c/c1/d/d1 is Euclidean distance: every target point must lie within
the rule distance of a source. The required approximation bound is 0.02 µm at 20 µm and the same
relative error, 0.006 µm, at 6 µm, in every direction. **That bound is not implemented.**
Davinci's `sized` has five fixed corner modes (1.3.1 included), and Davinci has no polygon Minkowski
command. A native polygon Minkowski or many-sided round sizing command
with a certified database-grid error bound is needed. Repeated diamond sizing was explored on
tiny sources, but rounding placed its reach on both sides of the disk; those samples do not
establish a one-sided bound for arbitrary sources. No engine or geometry workaround was added.

Until that native operation is available, the original 0.5 µm stepped octagon sizing remains in
`checks.beyond_reach`. The twenty diagonal MAY rows still record an unmet Euclidean FAIL
expectation; they must become FAIL when the replacement actually catches them.
The four contour families per rule just outside the 3–4–5 diagonal boundary are still accepted:
their farthest distances are 20.003000400 µm and 6.003001333 µm. Axis-outside and farther diagonal
square-only cases retain FAIL expectations. All other selected latch-up expectations are unchanged.

Without grid rounding an octagon circumscribed about a radius-D circle has its farthest vertices
at 22.5° + k·45° relative to axis-aligned source edges, with radial excess
`D * (sec(22.5°) - 1)`: 1.647844006 µm at D=20 and 0.494353202 µm at D=6.
The deck uses N=40 or N=12 steps on a **0.001 µm database grid**, not the 0.005 µm drawing grid.
For a rectangular source's convex corner at the origin, the first step's octagon vertex is
`(0.5, round(0.5*(sqrt(2)-1), 0.001)) = (0.5, 0.207)` µm. Each subsequent step moves the
45° edge by `round(0.5/sqrt(2), 0.001) = 0.354` µm on each axis. Intersecting that edge
with the axis edge adds `(0.5, 2*0.354-0.5) = (0.5, 0.208)` µm to the vertex. Thus
`b_N = 0.207 + (N-1)*0.208`, and the **exact rectangular-corner maximum** is
`sqrt(D*D + b_N*b_N) - D`, attained at `(D,b_N)` and the seven reflected/swapped directions:

| D (µm) | N | b_N (µm) | direction from an axis | maximum excess (µm) |
|---|---|---|---|---|
| 20 | 40 | 8.319 | 22.584868329° (and symmetries) | 1.661157887 |
| 6 | 12 | 2.495 | 22.579169521° (and symmetries) | 0.498078562 |

For general **axis/45° contours**, the enclosing per-step octagon has vertices `(0.5,0.208)`
and symmetries: its axis support is 0.5 and diagonal support is `2*0.354 = 0.708` µm.
A 90° convex corner whose incident edges are both 45° already reaches `(0.5,0.208)` on the
first step, so this bound is attained, not just conservative. After N steps its exact maximum
is `D * (sqrt(1 + 0.416*0.416) - 1)`: **1.661541958 µm at 20**, **0.498462587 µm at 6**,
at **22.587310531°** and its reflected/swapped directions. Native tiny rectangle and diamond
structures confirm both complete grown polygons by empty differences in both directions; targets
at the rectangular maximum pass, while targets 0.005 µm farther out fail. These rounded bounds
apply to axis/45° source contours, including the rectangular sources in the imported cases;
arbitrary source slopes use their own corner directions and grid rounding, so these are not
claimed as a universal bound for arbitrary angles. No latch-up geometry code changed.

</details>

<details>
<summary><b>The library-cell regression</b></summary>

Place this deck at `ihp-sg13g2/libs.tech/klayout/tech/drc` with the matching `ihp-sg13g2/libs.ref` available. From the deck root, run one library with:

```bash
python3 testing/run_regression_cells.py --lib=sg13g2_stdcell
```

Omit `--lib` for all libraries. On the v.0.4.0 port at `a55e3ed` the full suite accounted for 182 cells: 177 clean, four waived and one excluded. CI omits this suite because it requires the separate library checkout.

</details>
