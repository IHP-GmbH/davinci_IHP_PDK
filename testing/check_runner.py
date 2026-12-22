# =========================================================================================
# Copyright 2025 IHP PDK Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# =========================================================================================

"""Runner gate: what run_drc.py does around the rules, which the unit regression never exercises.

The unit regression (run_regression.py) always passes --topcell and one
--table, so it never runs the paths a user's plain `run_drc.py --path=X`
takes. This checks those, on one unit layout:

1. NO --topcell, full run (with --antenna when --with_antenna is given), on
   ONE CPU -- so the deck's auto setup plans one table at a time and logs
   so ("[PLAN] tables=1"): the SERIAL run the others are compared with. The
   check process settles the top cell from its own read (there is no probe
   process) and the files carry it -- `<layout>_<top>_full.lyrdb` plus the
   logs `_main`, `_density` (and `_antenna`), and no part report left
   behind.
2. ONE PROCESS GIVES THE SEPARATE ANSWERS: the merged report of that run
   holds, rule for rule, the same number of markers as the decks run on
   their own (--topcell, with --no_density / --density_only, and
   --antenna_only) -- the decks running in the main deck's process, on its
   layout and its layer reads, change nothing.
3. --run_mode=flat is refused exactly when the engine refuses it
   (`davinci.settings.mode`): an engine with no flat mode must not run
   "flat" silently as deep.
4. A layout with several top cells and no --topcell is refused, asking for
   --topcell, and writes no report.
5. Tables at once (every CPU of this process; the --table_jobs=3 given is
   accepted and named as overridden in the [PLAN] line) write the SAME
   report as the serial run of check 1 on both of their paths -- the tables
   in the check process (the layout is under the deck's small-run line,
   SMALL_RUN_PLACED_POINTS placed points) and, with --small_run_points=0, in
   forked workers over one read: the same rules in the same order and the
   same items in the same order; no part report, part list or spill file is
   left; each run's main log names the path it took.
6. A KILLED RUN'S LEFTOVERS ARE NEVER MERGED: with a part list, a part and a
   spill planted as a killed run leaves them, a fresh serial run (one CPU)
   and a fresh run of tables at once into that dir write the report of
   check 1 and leave nothing of the earlier run.
7. A TABLE THAT RAISES (a rule value that is not a number) fails the run
   with exit status 2, serially and with tables at once (both paths), and
   leaves no report, part list or spill file.
8. A --drc_json THAT IS NOT A FILE fails the run with exit status 2 and no
   report -- never a run with the default values.
9. A REPORT PART THAT DOES NOT PARSE fails the merge: the verdict is exit
   status 2 (not a PASS over the parts that did parse) and every part is
   kept.

The deck runs behind these checks are independent processes in their own
directories, so they run side by side (--jobs at a time; default a third of
the CPUs, at most 4); the verdicts are read and printed in the order above.

Usage:  python testing/check_runner.py [--layout=<gds>] [--multi_top_layout=<gds>] [--run_dir=<dir>] [--jobs=<n>]
Exit status 0 when every check holds, 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DECK = Path(__file__).resolve().parents[1]
UNIT = DECK / "testing" / "testcases" / "unit"
# One top cell, small, and it fires main and density rules. NOT antenna.gds:
# the main deck alone on it outgrows 12 GiB (measured 2026-10-20, before and
# after the runner change alike); the regression only ever runs antenna there.
DEFAULT_LAYOUT = UNIT / "metalslits.gds"
# 40 top cells: a run without --topcell must refuse it, by name.
MULTI_TOP_LAYOUT = UNIT / "density" / "fail" / "density_fail.gds"
# THE SERIAL RUNS. The deck's auto setup plans the tables run at once from
# the CPUs the run may use and overrides --table_jobs, so a SERIAL run is a run
# allowed ONE CPU (its affinity): the plan then runs one table at a time.
# The others may use every CPU of this process: more than one table at once.
# The runs of checks 5 and 7: (label, run-dir name, switches, on one CPU). The
# default layout is tiny, so tables at once run in the check process (the
# deck's small-run line); --small_run_points=0 makes it fork the workers. The
# --table_jobs=3 given is accepted, and named in the [PLAN] line as overridden.
JOBS_RUNS = (("serial", "serial", (), True),
             ("--table_jobs=3", "jobs", ("--table_jobs=3",), False),
             ("--table_jobs=3 forked", "jobs_forked", ("--table_jobs=3", "--small_run_points=0"), False))
# What the main log says on each path of tables at once (rule_decks/table_runner.py).
JOBS_LOG_LINE = {"--table_jobs=3": "Tables in this process:",
                 "--table_jobs=3 forked": "Parallel tables:"}
# What the main log says of the plan: a serial run's, and a --table_jobs given.
SERIAL_PLAN_LINE = "[PLAN] tables=1 "
OVERRIDDEN_JOBS = "overridden: --table_jobs=3"


def count_markers(reports):
    """Return a Counter of marker count per rule over the given .lyrdb files.

    Parameters
    ----------
    reports : iterable of Path
        Report databases; iterparse expands the writer's XML entities.
    """
    counts = Counter()
    for report in reports:
        for _event, elem in ET.iterparse(report, events=("end",)):
            if elem.tag == "item":
                counts[(elem.findtext("category") or "").replace("'", "").strip()] += 1
                elem.clear()
    return counts


def report_content(report):
    """Return a report's rules in order and its items in order.

    Parameters
    ----------
    report : Path
        A report database; iterparse expands the writer's XML entities.

    Returns
    -------
    (list of str, list of tuple)
        The category names in report order, and every item as (rule, cell,
        values XML) in report order -- the order a parallel run must keep
        (the same as the serial run's).
    """
    rules, items = [], []
    for _event, elem in ET.iterparse(report, events=("end",)):
        if elem.tag == "category" and elem.find("name") is not None:
            rules.append(elem.findtext("name").replace("'", "").strip())
        elif elem.tag == "item":
            rule = (elem.findtext("category") or "").replace("'", "").strip()
            values = elem.find("values")
            items.append((rule, (elem.findtext("cell") or "").strip(),
                          "" if values is None else ET.tostring(values, encoding="unicode")))
            elem.clear()
    return rules, items


def compare_with_serial(label, serial_report, report, failures):
    """Append a finding unless `report` has the serial run's rules and items, in the same order."""
    serial_rules, serial_items = report_content(serial_report)
    rules, items = report_content(report)
    if rules != serial_rules:
        failures.append(f"{label}: rule order differs ({len(rules)} rules vs "
                        f"{len(serial_rules)} serially)")
    if items != serial_items:
        differing = sorted({i[0] for i in set(items) ^ set(serial_items)})
        failures.append(f"{label}: items differ from the serial run "
                        f"({len(items)} vs {len(serial_items)}; rules {differing[:10]}"
                        f"{'' if differing else ', same items in another order'})")
    print(f"{label}: {len(rules)} rules, {len(items)} items; serially {len(serial_items)}")


# What a killed run of the same report name may leave: a part list and a part
# holding a rule no run of this deck writes.
STALE_PART = """<?xml version="1.0" encoding="utf-8"?>
<report-database><description>left by an earlier run</description><original-file/><generator/>
<top-cell>{top}</top-cell><tags/><categories><category><name>STALE.RULE</name>
<description>left by an earlier run</description><categories/></category></categories>
<cells><cell><name>{top}</name><variant/><references/></cell></cells>
<items><item><tags/><category>STALE.RULE</category><cell>{top}</cell><visited>false</visited>
<multiplicity>1</multiplicity><values><value>box: (0,0;1,1)</value></values></item></items>
</report-database>
"""


def plant_stale_run(run_dir, stem, top, header):
    """Leave in `run_dir` the part list, part and spill a killed run would leave.

    Parameters
    ----------
    header : str
        The list's first line: "" for a list without one, or a "# run <id>"
        line of another run.
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    report = run_dir / f"{stem}_{top}_main.lyrdb"
    part = run_dir / f"{stem}_{top}_main.part000_stale.lyrdb"
    part.write_text(STALE_PART.format(top=top), encoding="utf-8")
    Path(f"{part}.items.0.tmp").write_text("spill", encoding="utf-8")
    Path(f"{report}.parts").write_text(f"{header}{part}\n{part}\n", encoding="utf-8")


def leftovers(run_dir):
    """Names of the files a finished or failed run must not leave: parts, part lists, spills."""
    return sorted(p.name for p in run_dir.iterdir()
                  if ".part" in p.name or p.name.endswith((".parts", ".tmp")))


# Runs the command after it on one CPU of this process's: the affinity is set,
# then the interpreter is replaced by the command (exec keeps the affinity).
_ONE_CPU = ("import os, sys; os.sched_setaffinity(0, {min(os.sched_getaffinity(0))}); "
            "os.execv(sys.executable, [sys.executable, *sys.argv[1:]])")


def run_deck(layout, run_dir, *switches, one_cpu=False):
    """Run run_drc.py on this interpreter; return (exit status, combined output).

    With `one_cpu` the run may use one CPU only, so the deck's auto setup
    plans one table at a time: a serial run (see SERIAL RUNS above). The
    --max_threads and --max_memory_gb given are accepted and overridden.
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    launcher = [sys.executable, "-c", _ONE_CPU] if one_cpu else [sys.executable]
    done = subprocess.run(
        [*launcher, str(DECK / "run_drc.py"), f"--path={layout}",
         f"--run_dir={run_dir}", "--max_threads=2", "--max_memory_gb=4", *switches],
        cwd=DECK, capture_output=True, text=True, check=False,
    )
    return done.returncode, done.stdout + done.stderr


def default_jobs():
    """Deck runs at once by default: a third of the CPUs this process may use, 1 to 4.

    Each run is a `run_drc.py` at --max_threads=2, and the --table_jobs=3 runs
    fork three table workers more, so a third of the CPUs keeps the machine
    (12 CPUs on the CI runner: 4 runs) busy without oversubscribing it.
    """
    try:
        cpus = len(os.sched_getaffinity(0))
    except AttributeError:
        cpus = os.cpu_count() or 1
    return max(1, min(4, cpus // 3))


def engine_refuses(statement, *argv):
    """Whether the installed engine refuses `statement` (raises one of its refusals).

    Parameters
    ----------
    statement : str
        Python run after `import davinci`, with `sys.argv[1:]` = `argv`.
    """
    probe = (
        "import sys, davinci\n"
        "try:\n"
        f"    {statement}\n"
        "except (NotImplementedError, ValueError, RuntimeError):\n"
        "    raise SystemExit(3)\n"
    )
    done = subprocess.run([sys.executable, "-c", probe, *map(str, argv)],
                          capture_output=True, check=False)
    return done.returncode == 3


_PART = """<?xml version="1.0" encoding="utf-8"?>
<report-database>
 <categories><category><name>{rule}</name><description>d</description></category></categories>
 <cells><cell><name>TOP</name></cell></cells>
 <items><item><category>'{rule}'</category><cell>TOP</cell><values><value>box: (0,0;1,1)</value></values></item></items>
</report-database>
"""


def check_unparsable_part(run_dir, failures):
    """Check 9: the merge of two part reports, the second cut short.

    Calls the runner's own verdict function on the two files, so it needs no
    deck run: the merge must fail the run (status 2) and keep both parts.
    """
    sys.path.insert(0, str(DECK))
    import run_drc  # pylint: disable=import-outside-toplevel

    run_dir.mkdir(parents=True, exist_ok=True)
    first, second = run_dir / "part_a.lyrdb", run_dir / "part_b.lyrdb"
    first.write_text(_PART.format(rule="R.a"), encoding="utf-8")
    whole = _PART.format(rule="R.b")
    second.write_text(whole[:len(whole) // 2], encoding="utf-8")
    rc = run_drc.check_drc_results([first, second], run_dir, str(run_dir / "x.gds"), {"topcell": "TOP"})
    kept = [p.name for p in (first, second) if p.is_file()]
    if rc != 2 or len(kept) != 2:
        failures.append(f"an unparsable report part: verdict {rc}, parts kept {kept}; expected 2 and both")
    print(f"an unparsable report part: verdict {rc}, {len(kept)} of 2 parts kept")


def main():
    """Run the checks; print one line per finding; return the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", default=str(DEFAULT_LAYOUT))
    parser.add_argument("--multi_top_layout", default=str(MULTI_TOP_LAYOUT))
    # Off by default: on the default layout the antenna deck fails by itself
    # (`--antenna_only`, the same before the runner change: the engine has no
    # registry entry for a layer it uses there), so it can only be checked on
    # a layout where it runs.
    parser.add_argument("--with_antenna", action="store_true",
                        help="add the antenna deck to the one-process run")
    parser.add_argument("--run_dir", default=None)
    parser.add_argument("--jobs", type=int, default=default_jobs(),
                        help="deck runs at once (default: a third of this process's CPUs, at most 4)")
    args = parser.parse_args()
    layout = Path(args.layout).resolve()
    work = Path(args.run_dir or tempfile.mkdtemp(prefix="check_runner_")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    stem = layout.stem
    multi = Path(args.multi_top_layout).resolve()
    antenna = ("--antenna",) if args.with_antenna else ()
    broken = work / "broken_rules.json"
    broken.write_text('{"drc_rules": {"Act_a": "not a number"}}', encoding="utf-8")
    failures = []

    # THE RUNS ARE INDEPENDENT, so they run side by side, `--jobs` at a time;
    # the checks below read their results in the same order as before and
    # judge them exactly as before. Each run is its own process in its own
    # directory. Two waves: the runs that need the top cell of the full run
    # (checks 2, 5, 6) start once check 1 has named it; the rest start at once.
    pool = ThreadPoolExecutor(max_workers=max(1, args.jobs))
    full_run = pool.submit(run_deck, layout, work / "full", *antenna, one_cpu=True)
    flat_probe = pool.submit(engine_refuses, "davinci.settings.mode = 'flat'")
    flat_run = pool.submit(run_deck, layout, work / "flat", "--run_mode=flat", "--table=metal1")
    multi_probe = pool.submit(engine_refuses, "davinci.Layout(sys.argv[1])", multi)
    multi_run = pool.submit(run_deck, multi, work / "multi_top", "--table=metal1")
    broken_runs = {
        label: (work / f"broken_{name}",
                pool.submit(run_deck, layout, work / f"broken_{name}", f"--drc_json={broken}", *switches,
                            one_cpu=one_cpu))
        for label, name, switches, one_cpu in JOBS_RUNS}
    missing_json_run = pool.submit(run_deck, layout, work / "missing_json",
                                   f"--drc_json={work / 'no_such_rules.json'}", "--table=metal1")

    # 1. full run, no --topcell
    decks = ("main", "antenna", "density") if args.with_antenna else ("main", "density")
    rc, out = full_run.result()
    if rc not in (0, 1):
        failures.append(f"full run without --topcell exited {rc}:\n{out[-3000:]}")
    full = sorted((work / "full").glob(f"{stem}_*_full.lyrdb"))
    top = full[0].name[len(stem) + 1:-len("_full.lyrdb")] if len(full) == 1 else None
    if top is None:
        failures.append(f"expected one {stem}_<top>_full.lyrdb, found {[p.name for p in full]}")
    else:
        for deck in decks:
            if not (work / "full" / f"{stem}_{top}_{deck}.log").is_file():
                failures.append(f"missing log {stem}_{top}_{deck}.log")
        parts = [p.name for p in (work / "full").glob("*.lyrdb") if not p.name.endswith("_full.lyrdb")]
        if parts:
            failures.append(f"part reports left beside the merged one: {parts}")
        if "{topcell}" in out or any("{topcell}" in p.name for p in (work / "full").iterdir()):
            failures.append("an unresolved {topcell} placeholder reached the output")
        main_log = work / "full" / f"{stem}_{top}_main.log"
        if main_log.is_file() and SERIAL_PLAN_LINE not in main_log.read_text(encoding="utf-8", errors="replace"):
            failures.append(f"the run on one CPU did not plan one table at a time ({SERIAL_PLAN_LINE!r})")

    # The second wave: every run that needs the top cell, started together.
    # The stale runs' leftovers are planted before their run starts, as before.
    separate_runs, stale_runs = {}, {}
    if top is not None:
        # The main deck alone: the full run with --no_density. NOT --table=main,
        # which also switches the offgrid and angle tables off.
        for name, switches in (("main", ("--no_density",)),
                               ("antenna", ("--antenna_only",)),
                               ("density", ("--density_only",))):
            if name in decks:
                separate_runs[name] = pool.submit(run_deck, layout, work / name, f"--topcell={top}", *switches)
        jobs_runs = {label: (work / name, pool.submit(run_deck, layout, work / name, *switches, *antenna))
                     for label, name, switches, _one_cpu in JOBS_RUNS[1:]}
        for label, header, switches in (
                ("serial", "", ()),
                ("--table_jobs=3", "# run 0123456789abcdef\n", ("--table_jobs=3", f"--topcell={top}"))):
            run_dir = work / f"stale_{'jobs' if switches else 'serial'}"
            plant_stale_run(run_dir, stem, top, header)
            stale_runs[label] = (run_dir, pool.submit(run_deck, layout, run_dir, *switches, *antenna,
                                                      one_cpu=not switches))

    # 2. the same markers as the three decks run on their own
    if top is not None:
        separate = Counter()
        for name, pending in separate_runs.items():
            rc, out = pending.result()
            if rc not in (0, 1):
                failures.append(f"separate {name} run exited {rc}:\n{out[-3000:]}")
            separate += count_markers(sorted((work / name).glob("*.lyrdb")))
        together = count_markers(full)
        for rule in sorted(set(separate) | set(together)):
            if separate[rule] != together[rule]:
                failures.append(f"{rule}: {together[rule]} markers in one process, "
                                f"{separate[rule]} when run separately")
        print(f"one process: {sum(together.values())} markers over {len(together)} rules; "
              f"separately: {sum(separate.values())} over {len(separate)}")

    # 3. --run_mode=flat is refused exactly when the engine refuses it. Judged
    # by the message and by the report, not by the exit status (a refused
    # check process makes run_drc.py exit 2, like any failed check process).
    refuses = flat_probe.result()
    rc, out = flat_run.result()
    wrote = sorted((work / "flat").glob("*.lyrdb"))
    said = "not supported by this engine" in out
    if refuses and (wrote or not said):
        failures.append(f"--run_mode=flat was not refused on an engine that refuses it (exit {rc}, reports {len(wrote)})")
    if not refuses and (rc not in (0, 1) or not wrote):
        failures.append(f"--run_mode=flat failed on an engine that accepts it (exit {rc}):\n{out[-3000:]}")
    print(f"--run_mode=flat: engine {'refuses' if refuses else 'accepts'} it; run exited {rc}, {len(wrote)} report(s)")

    # 4. a layout with several top cells and no --topcell: refused, asking for
    # --topcell, before any check runs -- when the engine's read refuses to
    # choose a top (an engine that chooses one simply runs).
    refuses = multi_probe.result()
    rc, out = multi_run.result()
    wrote = sorted((work / "multi_top").glob("*.lyrdb"))
    if refuses and (wrote or "specify one using --topcell" not in out):
        failures.append(f"a multi-top layout without --topcell was not refused (exit {rc}, reports {len(wrote)})")
    if not refuses and (rc not in (0, 1) or not wrote):
        failures.append(f"a multi-top layout the engine opens did not run (exit {rc}):\n{out[-3000:]}")
    print(f"multi-top layout without --topcell: engine {'refuses' if refuses else 'opens'} it; "
          f"run exited {rc}, {len(wrote)} report(s)")

    # 5. the tables in this process (the layout is tiny) and in forked
    # workers: the same report as the serial run of 1, each by the path its
    # log names.
    if top is not None:
        for label, (run_dir, pending) in jobs_runs.items():
            rc, out = pending.result()
            if rc not in (0, 1):
                failures.append(f"{label} run exited {rc}:\n{out[-3000:]}")
            jobs = sorted(run_dir.glob(f"{stem}_*_full.lyrdb"))
            if len(jobs) != 1:
                failures.append(f"{label}: expected one merged report, found {[p.name for p in jobs]}")
            else:
                compare_with_serial(label, full[0], jobs[0], failures)
            if leftovers(run_dir):
                failures.append(f"{label} left files behind: {leftovers(run_dir)}")
            logs = "".join(p.read_text(encoding="utf-8", errors="replace")
                           for p in run_dir.glob("*_main.log"))
            if JOBS_LOG_LINE[label] not in logs:
                failures.append(f"{label}: the main log does not say {JOBS_LOG_LINE[label]!r}")
            if OVERRIDDEN_JOBS not in logs:
                failures.append(f"{label}: the [PLAN] line does not name {OVERRIDDEN_JOBS!r}")

    # 6. what a killed run left in the run dir is never merged: a fresh serial
    # run (no --topcell: the check process cleans up) and a fresh parallel run
    # (--topcell: run_drc.py cleans up too) give the serial report, nothing of
    # the earlier run, and leave nothing of it behind.
    if top is not None:
        for label, (run_dir, pending) in stale_runs.items():
            rc, out = pending.result()
            if rc not in (0, 1):
                failures.append(f"after a killed run, {label} run exited {rc}:\n{out[-3000:]}")
            merged = sorted(run_dir.glob(f"{stem}_*_full.lyrdb"))
            if len(merged) != 1:
                failures.append(f"after a killed run, {label}: expected one merged report, "
                                f"found {[p.name for p in merged]}")
                continue
            compare_with_serial(f"after a killed run, {label}", full[0], merged[0], failures)
            if "STALE.RULE" in merged[0].read_text(encoding="utf-8"):
                failures.append(f"after a killed run, {label}: the earlier run's rule was merged")
            if leftovers(run_dir):
                failures.append(f"after a killed run, {label} left: {leftovers(run_dir)}")

    # 7. a table that raises fails the run with status 2 and leaves nothing
    # that looks like an answer: no report (merged, part, density), no part
    # list, no spill -- serially and with the tables in workers.
    for label, (run_dir, pending) in broken_runs.items():
        rc, out = pending.result()
        reports = sorted(p.name for p in run_dir.glob("*.lyrdb"))
        if rc != 2:
            failures.append(f"a raising table, {label}: exit {rc}, expected 2:\n{out[-2000:]}")
        if reports or leftovers(run_dir):
            failures.append(f"a raising table, {label} left: {reports + leftovers(run_dir)}")
        print(f"a raising table, {label}: exit {rc}, {len(reports) + len(leftovers(run_dir))} file(s) left")

    # 8. a --drc_json that is not a file: status 2, no report.
    rc, out = missing_json_run.result()
    reports = sorted(p.name for p in (work / "missing_json").glob("*.lyrdb"))
    if rc != 2 or reports or "no such file" not in out:
        failures.append(f"a missing --drc_json: exit {rc}, reports {reports}, expected 2 and none:\n"
                        f"{out[-2000:]}")
    print(f"a missing --drc_json: exit {rc}, {len(reports)} report(s)")

    # 9. a part report that does not parse: the verdict is 2, every part kept.
    check_unparsable_part(work / "unparsable_part", failures)

    pool.shutdown()
    for line in failures:
        print(f"FAIL: {line}")
    print(f"runner check: {'FAILED' if failures else 'passed'} ({len(failures)} finding(s)); run dir {work}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
