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

"""Table-runner gate: the parallel runner's guarantees, on synthetic tables (no engine, no layout).

rule_decks/table_runner.py runs a deck's tables in forked workers. Its
guarantees are about processes, files and memory, so they are checked here
with tables that only write files and allocate memory, which makes every
case deterministic and fast (Linux only, like the runner):

1. A TABLE THAT RAISES fails the run (TablesFailed) and the run leaves
   nothing behind: no part report, no own report of another table, no spill
   file -- also from tables that were still running (killed) or had already
   finished.
2. THE MEMORY BOUND HOLDS when every estimate is ~1000x too small: four
   tables that each grow to ~300 MiB, with estimates of well under 1 MiB,
   under a 1 GiB ceiling. The run's total as the runner read it never
   reaches the ceiling, every table finishes with its own output, and the
   watchdog had to pause workers. 2b: the oldest table grows to 600 MiB
   beside three of 200 MiB -- the paused ones must be STOPPED and run again,
   and every part is still written. The test process's own peak (its
   cgroup's memory.peak, where it has a box of its own) is printed for the
   record.
3. A TABLE THAT RUNS OUT OF ITS SHARE (MemoryError) beside another runs
   again with more room and the run succeeds. 3b: one that is out of memory
   also when it runs alone (with a serial run's ceiling) fails the run, as a
   serial run would fail, after at most three attempts, leaving nothing.
4. A STALE RUN IS DISCARDED: `discard_stale_run` removes a report, its part
   list, its part reports and their spill files, and nothing else.
5. COPY-ON-WRITE COUNTS: a worker that rewrites 200 MiB of the memory it
   inherited (its resident size unchanged) sees its engine ceiling lowered
   by about that much.
6. AN ALONE TABLE REFUSED UNDER ITS PRIVATE BUDGET DOES NOT FAIL THE RUN when
   a serial run would pass: the parent holds a 300 MiB setup, the ceiling is
   the setup + 400 MiB, and the table rewrites the setup (300 MiB copied)
   and then allocates 200 MiB under a fake engine guard (refuse once the
   resident size reaches the ceiling the runner set). Serially it holds the
   setup + 200 MiB; alone in a worker its private bytes pass 400 MiB and it
   is refused, so it must run once more alone with its private bytes not
   counted, pass, and leave a warning in the log. 6b: a table out of memory
   at any ceiling still fails the run, after at most three attempts,
   leaving nothing.
7. THREADS FOLLOW THE RUN: a long table that starts with 1 of 6 threads
   beside two short ones ends with all 6 once they are done -- also when its
   body sets the engine's thread count back itself at its start, as the
   antenna and density decks do -- and the shares of the running workers
   never add up past the ceiling. 7b: a table queued again after the shares
   were raised (out of its share) that cannot start beside the long one (it
   needs twice its room) takes nothing from it: the long one still ends
   with every thread. 7c: the share policy on its own (no fork): with
   nothing pending a worker gets every free thread; with a queued table
   that fits it gives its extra threads back; with a queued table that must
   run alone it keeps them. 7d: a table that waited for a job slot while the
   running workers' shares were raised starts with its parallelism when a
   slot opens (the raised workers give their extra back first). 7e: no share
   is raised while the memory watchdog holds a worker paused.
8. ROOMS FOLLOW THE RUN. 8a: every table the IHP deck can start (its tables,
   its fused groups, the antenna and density decks) has an entry in the
   deck's cost table, and the longest one -- the antenna deck, measured on
   OpenTestChip at 4,698 CPU-s where no other table needs 150 -- is the
   first the runner starts; a table that must run alone because its estimate
   fits beside nothing does not start first while a table that fits is
   queued. 8b: a long table that started with a small room beside a big
   short one grows past that room once the big one has ended: it must get
   the freed memory and finish in its first worker (never out of its share).
   8c: the room raise on its own (no fork): the freed memory goes first to
   the smallest rooms, the raise is a permission and not a reservation (the
   committed total admission reads is the same after it), no room shrinks or
   passes what the ceiling leaves above the setup, and nothing is raised
   while a worker is paused or while a queued table can start. 8d: a table
   queued after a raise is admitted against the committed total, which the
   raise did not change.
9. RULE GROUPS. 9a: a table of five rules inside a deck group, split into
   three consecutive rule groups (`split_rule_groups`): the steps are the
   groups in the table's place while the rest of its deck group stays
   fused; the three run in three workers at the same time, each after the
   table's own group setup; and their part reports, read in deck order,
   hold exactly the serial run's rules in its order. 9b: the IHP deck's
   RULE_GROUPS, read from its source against each split table's rule
   module: the groups joined are the rules the module guards, in order;
   every rule it outputs is guarded; rules listed together because they
   read one derivation are in one group; each split table's body takes and
   passes ``rules=`` (and 8a checks every group has a cost entry).
10. SMALL RUNS. 10a: a run whose shared setup is under
   the small-run line forks nothing: its tables run in this process in deck
   order, each with the small-run thread count and no ceiling of its own,
   the releases after them, and the part reports are those a forked run of
   the same steps writes. 10b: a table that raises there fails the run, the
   later tables do not run, nothing is left. 10d: the runner imports
   nothing before the fork (it takes no ``preload``), and the deck's code
   names no torch and reads neither ``settings.compute`` nor
   ``settings.execution``, so it runs on an engine with or without them.

Usage:  python testing/check_table_runner.py
Exit status 0 when every check holds, 1 otherwise.
"""

from __future__ import annotations

import ast
import gc
import inspect
import logging
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rule_decks import table_runner  # noqa: E402

MIB = 1 << 20
LOGGER = logging.getLogger("check_table_runner")

# The part report the current worker writes (set by `start_worker`).
_CURRENT = {"report": None}


class _PartWriter:
    """Stands for a part report: a spill file while the table runs, the report on save()."""

    def __init__(self, path):
        """Open the spill file beside `path`, as the engine's report writer does."""
        self.path = path
        self.spill = f"{path}.items.0.tmp"
        Path(self.spill).write_text("items", encoding="utf-8")

    def save(self):
        """Write the report and drop the spill file."""
        Path(self.path).write_text(f"report of {Path(self.path).name}", encoding="utf-8")
        os.unlink(self.spill)


def _start_worker(threads, report_path, max_memory_bytes):
    """The runner's start hook: declare the part report (a _PartWriter)."""
    _CURRENT["report"] = report_path
    return None if report_path is None else _PartWriter(report_path)


def _grow(total_mib, step_mib=10, pause=0.1):
    """A table body that touches `total_mib` MiB in steps of `step_mib`, `pause` s apart."""
    def body():
        held = []
        for _ in range(total_mib // step_mib):
            held.append(bytearray(b"\x01") * (step_mib * MIB))
            time.sleep(pause)
    return body


def _runner(work, jobs=4, max_memory_gb=None, cost=None):
    """A ParallelTables writing its parts into `work`."""
    return table_runner.ParallelTables(
        jobs=jobs, max_threads=2 * jobs, max_memory_gb=max_memory_gb,
        part_report=lambda index, name: str(work / f"r.part{index:03d}_{name}.lyrdb"),
        start_worker=_start_worker, cost=cost or {}, logger=LOGGER)


def _left(work):
    """Files in `work` (names)."""
    return sorted(p.name for p in work.iterdir())


def check_failure_leaves_nothing(work, failures):
    """1. one table raises; the others (finished, running, own report) leave nothing."""
    own = work / "r_density.lyrdb"

    def density():
        Path(f"{own}.items.3.tmp").write_text("spill", encoding="utf-8")
        own.write_text("density report", encoding="utf-8")

    def broken():
        time.sleep(0.5)
        raise ValueError("a rule value that is not a number")

    steps = [table_runner.TableStep("quick", True, lambda: None),
             table_runner.TableStep("slow", True, lambda: time.sleep(30)),
             table_runner.TableStep("broken", True, broken),
             table_runner.TableStep("density", True, density, own_report=True,
                                    outputs=(str(own),))]
    started = time.perf_counter()
    try:
        _runner(work).run(steps)
        failures.append("1. a raising table did not fail the run")
    except table_runner.TablesFailed as failure:
        print(f"1. run failed as it must: {failure} ({time.perf_counter() - started:.1f} s)")
    if time.perf_counter() - started > 20:
        failures.append("1. the run waited for the other tables instead of stopping them")
    if _left(work):
        failures.append(f"1. a failed run left files: {_left(work)}")


def _cgroup_peak():
    """This process's cgroup memory.peak in bytes, or None."""
    try:
        with open("/proc/self/cgroup", encoding="ascii") as cgroup:
            box = "/sys/fs/cgroup" + cgroup.read().rsplit(":", 1)[-1].strip()
        with open(f"{box}/memory.peak", encoding="ascii") as peak:
            return int(peak.read())
    except (OSError, ValueError):
        return None


def check_bound(work, failures):
    """2. four ~300 MiB tables estimated at well under 1 MiB each, under 1 GiB (pauses)."""
    _bound_case(work, failures, "2", [300, 300, 300, 300], "paused")


def check_bound_stopping(work, failures):
    """2b. the oldest table grows to 600 MiB: paused ones must be stopped and run again."""
    _bound_case(work, failures, "2b", [600, 200, 200, 200], "stopped")


def _bound_case(work, failures, label, sizes_mib, action):
    """Run tables of `sizes_mib` (estimates ~1000x too small) under 1 GiB; check the bound and `action`."""
    names = [f"t{i}" for i in range(len(sizes_mib))]
    steps = [table_runner.TableStep(n, True, _grow(size)) for n, size in zip(names, sizes_mib)]
    runner = _runner(work, jobs=4, max_memory_gb=1.0,
                     cost={n: (10.0 - i, 1.0, 0.01) for i, n in enumerate(names)})
    try:
        parts = runner.run(steps)
    except table_runner.TablesFailed as failure:
        failures.append(f"{label}. the run failed: {failure}")
        return
    ceiling = runner.ceiling
    print(f"{label}. run total at most {runner.peak_total / MIB:.0f} MiB as read, ceiling "
          f"{ceiling / MIB:.0f} MiB; paused {runner.events['paused']}, stopped "
          f"{runner.events['stopped']}; cgroup peak of this test process so far "
          f"{(_cgroup_peak() or 0) / MIB:.0f} MiB")
    if runner.peak_total >= ceiling:
        failures.append(f"{label}. the run reached {runner.peak_total} B, ceiling {ceiling} B")
    if runner.events[action] == 0:
        failures.append(f"{label}. no worker was {action}: the case does not test it")
    expected = [str(work / f"r.part{i:03d}_{n}.lyrdb") for i, n in enumerate(names)]
    if parts != expected:
        failures.append(f"{label}. parts {parts} != {expected}")
    for part in expected:
        if not Path(part).is_file() or Path(part).read_text() != f"report of {Path(part).name}":
            failures.append(f"{label}. {part} missing or wrong")
    spills = [p for p in _left(work) if p.endswith(".tmp")]
    if spills:
        failures.append(f"{label}. spill files left: {spills}")


def check_retry_alone(work, failures):
    """3. MemoryError beside another table: run again and succeed; MemoryError alone: the run fails."""
    attempts = work / "attempts"

    def needs_room(times):
        def body():
            with open(attempts, "a", encoding="utf-8") as log:
                log.write("x")
            if attempts.stat().st_size <= times:
                raise MemoryError("the engine refused at its smallest slab")
        return body

    for label, times in (("3", 1), ("3b", 99)):
        attempts.write_text("", encoding="utf-8")
        steps = [table_runner.TableStep("other", True, lambda: time.sleep(3.0)),
                 table_runner.TableStep("needs_room", True, needs_room(times))]
        runner = _runner(work, jobs=2)
        try:
            parts = runner.run(steps)
        except table_runner.TablesFailed as failure:
            parts = None
            print(f"{label}. the run failed: {failure}; attempts {attempts.stat().st_size}")
        if label == "3":
            print(f"3. out of its share {runner.events['out_of_share']} time(s); parts "
                  f"{None if parts is None else len(parts)}")
            if parts is None or len(parts) != 2 or runner.events["out_of_share"] != 1:
                failures.append("3. a table out of its share once did not run again and succeed")
        elif parts is not None or attempts.stat().st_size > 3 or _left(work) != ["attempts"]:
            failures.append(f"3b. a table out of memory when alone: parts {parts}, attempts "
                            f"{attempts.stat().st_size}, left {_left(work)}")


def check_copy_on_write_counted(work, failures):
    """5. a worker that rewrites 200 MiB of the setup it inherited: its engine ceiling drops by that.

    Writing a page of the parent's memory gives the worker its own copy (copy-
    on-write) without changing its resident size, so a ceiling on the
    resident size alone would never see it; the runner's ceiling keeper
    counts the worker's private bytes and must lower the engine ceiling by
    what was copied.
    """
    setup = bytearray(b"\x01") * (200 * MIB)   # resident in the parent before the fork
    ceilings = work / "ceilings"

    def record(max_memory_bytes):
        with open(ceilings, "a", encoding="utf-8") as log:
            log.write(f"{max_memory_bytes}\n")

    def rewrite():
        time.sleep(1.2)                         # readings before: nothing copied yet
        for offset in range(0, len(setup), 4096):
            setup[offset] = 2                   # one byte per page: every page copied
        time.sleep(1.5)                         # readings after

    runner = table_runner.ParallelTables(
        jobs=2, max_threads=2, max_memory_gb=2.0,
        part_report=lambda index, name: str(work / f"r.part{index:03d}_{name}.lyrdb"),
        start_worker=_start_worker, cost={}, logger=LOGGER, engine_ceiling=record)
    try:
        runner.run([table_runner.TableStep("rewrite", True, rewrite)])
    except table_runner.TablesFailed as failure:
        failures.append(f"5. the run failed: {failure}")
        return
    values = [int(v) for v in ceilings.read_text(encoding="utf-8").split()]
    drop = max(values[:2]) - min(values[-2:]) if len(values) >= 4 else 0
    print(f"5. {len(values)} engine ceilings set; dropped by {drop / MIB:.0f} MiB after the "
          f"worker rewrote 200 MiB of its inherited setup")
    if drop < 150 * MIB:
        failures.append(f"5. the engine ceiling dropped by {drop / MIB:.0f} MiB, not ~200 MiB: "
                        f"copy-on-write is not counted")


class _Warnings(logging.Handler):
    """Collects the messages of the WARNING records the runner logs in this process."""

    def __init__(self):
        """Start with no message."""
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        """Keep the record's message."""
        self.messages.append(record.getMessage())


def _resident_bytes():
    """This process's resident size (``/proc/self/statm``), in bytes."""
    with open("/proc/self/statm", encoding="ascii") as statm:
        return int(statm.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")


def check_alone_refusal_falls_back(work, failures):
    """6. an alone table refused under its private budget runs again uncounted; 6b. always out of memory: fails.

    The fake engine guard refuses (MemoryError) when the resident size
    reaches the ceiling it was last given, which is the engine's rule; the
    runner sets that ceiling at the worker's start and, while it counts
    private bytes, keeps lowering it by what the worker copied.
    """
    setup = bytearray(b"\x01") * (300 * MIB)   # the shared setup, resident in the parent
    engine = {"ceiling": None}
    attempts = work / "attempts"

    def start_worker(threads, report_path, max_memory_bytes):
        engine["ceiling"] = max_memory_bytes
        return None if report_path is None else _PartWriter(report_path)

    def set_ceiling(max_memory_bytes):
        engine["ceiling"] = max_memory_bytes

    def guard():
        if engine["ceiling"] is not None and _resident_bytes() >= engine["ceiling"]:
            raise MemoryError("the fake engine refused: resident size at its ceiling")

    def rewrite_then_allocate():
        with open(attempts, "a", encoding="utf-8") as log:
            log.write("x")
        chunk = 30 * MIB
        for start in range(0, len(setup), chunk):
            for offset in range(start, min(start + chunk, len(setup)), 4096):
                setup[offset] = 2               # copy-on-write: private, not resident growth
            guard()
            time.sleep(0.1)
        held = []
        for _ in range(20):
            held.append(bytearray(b"\x01") * (10 * MIB))
            guard()
            time.sleep(0.1)
        for _ in range(6):                      # the private reading catches up
            guard()
            time.sleep(0.1)

    def always_out_of_memory():
        with open(attempts, "a", encoding="utf-8") as log:
            log.write("x")
        raise MemoryError("the fake engine refused at its smallest slab")

    gc.collect()
    setup_bytes = table_runner._process_memory(os.getpid())[0]
    ceiling_gb = (setup_bytes + 400 * MIB) / 2**30
    warnings = _Warnings()
    LOGGER.addHandler(warnings)
    try:
        for label, body in (("6", rewrite_then_allocate), ("6b", always_out_of_memory)):
            attempts.write_text("", encoding="utf-8")
            warnings.messages.clear()
            runner = table_runner.ParallelTables(
                jobs=2, max_threads=2, max_memory_gb=ceiling_gb,
                part_report=lambda index, name: str(work / f"r.part{index:03d}_{name}.lyrdb"),
                start_worker=start_worker, cost={}, logger=LOGGER, engine_ceiling=set_ceiling)
            try:
                parts = runner.run([table_runner.TableStep("t", True, body)])
            except table_runner.TablesFailed as failure:
                parts = None
                print(f"{label}. the run failed: {failure}")
            tries = attempts.stat().st_size
            fell_back = [m for m in warnings.messages if "private bytes" in m and "once more" in m]
            print(f"{label}. attempts {tries}; re-run alone with private bytes not counted "
                  f"{runner.events['alone_uncounted']}; fallback warnings {len(fell_back)}; "
                  f"setup {setup_bytes / MIB:.0f} MiB, ceiling {runner.ceiling / MIB:.0f} MiB")
            if label == "6":
                if parts is None or len(parts) != 1 or not Path(parts[0]).is_file():
                    failures.append("6. an alone table a serial run would pass failed the run")
                if runner.events["alone_uncounted"] != 1 or len(fell_back) != 1:
                    failures.append("6. the table did not take the uncounted fallback with a "
                                    "warning: the case does not test it")
                for part in _left(work):
                    if part.endswith(".tmp"):
                        failures.append(f"6. spill file left: {part}")
            elif parts is not None or tries > 3 or _left(work) != ["attempts"]:
                failures.append(f"6b. a table out of memory at any ceiling: parts {parts}, "
                                f"attempts {tries}, left {_left(work)}")
    finally:
        LOGGER.removeHandler(warnings)


class _CheckedShares(table_runner.ParallelTables):
    """A runner that records every moment its workers' thread shares add up past the ceiling."""

    def __init__(self, **kwargs):
        """As ParallelTables; `overbooked` lists the sums seen above `max_threads`."""
        super().__init__(**kwargs)
        self.overbooked = []

    def _share_threads(self, pending, workers):
        """Share the threads as the runner does, then check the sum of the shares."""
        super()._share_threads(pending, workers)
        held = sum(w.threads for w in workers.values())
        if held > self.max_threads:
            self.overbooked.append(held)


def check_threads_follow_the_run(work, failures):
    """7. a running table gets the threads the finished ones leave; 7b. given back for a re-queued one.

    The fake engine keeps its thread count in a dict of the worker: the start
    hook and the runner's `set_threads` write it; the long table sets it back
    to 1 at its start (as a deck reading its own switches does) and then
    records it every 0.1 s.
    """
    engine = {"threads": None}
    seen = work / "seen"
    attempts = work / "attempts"

    def start_worker(threads, report_path, max_memory_bytes):
        engine["threads"] = threads
        return None if report_path is None else _PartWriter(report_path)

    def set_threads(threads):
        engine["threads"] = threads

    def long_table(seconds):
        def body():
            engine["threads"] = 1
            counts = []
            for _ in range(int(seconds / 0.1)):
                counts.append(engine["threads"])
                time.sleep(0.1)
            seen.write_text(" ".join(map(str, counts)), encoding="utf-8")
        return body

    def needs_room_once():
        with open(attempts, "a", encoding="utf-8") as log:
            log.write("x")
        time.sleep(0.8)
        if attempts.stat().st_size <= 1:
            raise MemoryError("the engine refused at its smallest slab")

    cases = (
        ("7", 3, 6, [table_runner.TableStep("long", True, long_table(4.5)),
                     table_runner.TableStep("short_a", True, lambda: time.sleep(1.0)),
                     table_runner.TableStep("short_b", True, lambda: time.sleep(1.0))]),
        ("7b", 2, 4, [table_runner.TableStep("long", True, long_table(5.0)),
                      table_runner.TableStep("needs_room", True, needs_room_once)]),
    )
    for label, jobs, threads, steps in cases:
        attempts.write_text("", encoding="utf-8")
        cost = {"long": (10.0, 1.0, 0.0), "short_a": (5.0, 2.0, 0.0),
                "short_b": (5.0, 2.0, 0.0), "needs_room": (5.0, 2.0, 0.0)}
        runner = _CheckedShares(
            jobs=jobs, max_threads=threads, max_memory_gb=None,
            part_report=lambda index, name: str(work / f"r.part{index:03d}_{name}.lyrdb"),
            start_worker=start_worker, cost=cost, logger=LOGGER, set_threads=set_threads)
        try:
            parts = runner.run(steps)
        except table_runner.TablesFailed as failure:
            failures.append(f"{label}. the run failed: {failure}")
            continue
        counts = [int(c) for c in seen.read_text(encoding="utf-8").split()]
        print(f"{label}. the long table saw thread counts {sorted(set(counts))}, last "
              f"{counts[-1]} of {threads}; shares raised {runner.events['threads_raised']}, "
              f"given back {runner.events['threads_taken_back']}; parts {len(parts)}")
        if counts[-1] != threads:
            failures.append(f"{label}. the long table ended with {counts[-1]} threads, not all "
                            f"{threads}, after the others were done")
        if runner.overbooked:
            failures.append(f"{label}. the shares added up to {max(runner.overbooked)} threads, "
                            f"past the ceiling of {threads}")
        if len(parts) != len(steps):
            failures.append(f"{label}. {len(parts)} parts for {len(steps)} tables")
        if label == "7b" and (runner.events["threads_taken_back"] != 0
                              or runner.events["out_of_share"] != 1):
            failures.append(f"7b. out of its share {runner.events['out_of_share']} time(s) (1 "
                            f"expected); shares given back {runner.events['threads_taken_back']} "
                            f"(0 expected: the re-queued table cannot start beside the long one)")
    _check_give_back(failures)


def _check_give_back(failures):
    """7c. the share policy on its own: raise with nothing pending, give back for a table that fits.

    A runner with no memory pressure (ceiling 1 TiB) and one running worker
    that started with 2 of 6 threads; no process is forked -- only the
    parent's decision and the page it writes are checked.
    """
    runner = table_runner.ParallelTables(
        jobs=3, max_threads=6, max_memory_gb=None, part_report=None, start_worker=None,
        cost={}, logger=LOGGER, set_threads=lambda threads: None)
    runner.ceiling, runner.reserve = 1 << 40, table_runner.ParallelTables.MIN_RESERVE
    grant = table_runner._WorkerGrant(2)
    worker = table_runner._Worker(0, table_runner.TableStep("running", True, None), -1, 2, 0,
                                  None, False, False, (), grant)
    workers = {worker.pid: worker}
    queued = [(1, table_runner.TableStep("queued", True, None))]
    steps = []
    runner._share_threads([], workers)
    steps.append(("nothing pending", worker.threads, grant.read(), 6))
    runner._share_threads(queued, workers)
    steps.append(("a table that fits is queued", worker.threads, grant.read(), 2))
    runner.alone.add(1)
    runner._share_threads(queued, workers)
    steps.append(("the queued table must run alone", worker.threads, grant.read(), 6))
    grant.close()
    print("7c. " + "; ".join(f"{what}: share {share} (page {page})"
                             for what, share, page, _ in steps))
    for what, share, page, expected in steps:
        if share != expected or page != expected:
            failures.append(f"7c. {what}: share {share}, page {page}, expected {expected}")
    _check_start_after_raise(failures)
    _check_no_raise_while_paused(failures)


def _policy_runner(jobs, threads, cost):
    """A ParallelTables with a share hook and no memory pressure, for the policy-only cases (no fork)."""
    runner = table_runner.ParallelTables(
        jobs=jobs, max_threads=threads, max_memory_gb=None, part_report=None,
        start_worker=None, cost=cost, logger=LOGGER, set_threads=lambda count: None)
    runner.ceiling, runner.reserve = 1 << 40, table_runner.ParallelTables.MIN_RESERVE
    runner.base_bytes = 0
    return runner


def _policy_worker(pid, name, threads):
    """A running worker (no process behind it) holding `threads`, with its share page."""
    worker = table_runner._Worker(pid, table_runner.TableStep(name, True, None), pid, threads,
                                  0, None, False, False, (), table_runner._WorkerGrant(threads))
    worker.started = pid
    return worker


def _check_start_after_raise(failures):
    """7d. a table that waited for a job slot while the shares were raised starts with its parallelism.

    jobs=3, 12 threads: L, S1 and S2 run with their parallelism 2 each and Q
    (parallelism 6) waits for a job slot, so the free threads are water-filled
    onto the three (4 each). S1 ends: Q must start with 6, as it would without
    the raise -- the raised workers give their extra threads back first.
    The fork is replaced by a recorder; only the parent's decision is checked.
    """
    cost = {"L": (100.0, 2.0, 0.0), "S1": (50.0, 2.0, 0.0), "S2": (40.0, 2.0, 0.0),
            "Q": (30.0, 6.0, 0.0)}
    runner = _policy_runner(3, 12, cost)
    workers = {pid: _policy_worker(pid, name, 2)
               for pid, name in enumerate(("L", "S1", "S2"), start=1)}
    pending = [(9, table_runner.TableStep("Q", True, None))]
    started = {}

    def record_fork(index, step, threads, estimate, room, alone, count_private=True):
        started[step.name] = threads
        return _policy_worker(99, step.name, threads)

    runner._fork = record_fork
    nothing = runner._try_start(pending, workers)
    runner._share_threads(pending, workers)
    raised = {w.step.name: w.threads for w in workers.values()}
    workers.pop(2).grant.close()
    runner._try_start(pending, workers)
    kept = {w.step.name: (w.threads, w.grant.read()) for w in workers.values()}
    held = sum(w.threads for w in workers.values()) + started.get("Q", 0)
    for worker in workers.values():
        worker.grant.close()
    print(f"7d. shares while Q waited for a slot {raised}; after S1 ended Q started with "
          f"{started.get('Q')} threads (its parallelism 6), the others (share, page) {kept}")
    if nothing is not None or raised != {"L": 4, "S1": 4, "S2": 4}:
        failures.append(f"7d. setup: started {nothing}, shares {raised} (4 each expected)")
    if started.get("Q") != 6:
        failures.append(f"7d. Q started with {started.get('Q')} threads, not its parallelism 6")
    if kept != {"L": (2, 2), "S2": (2, 2)} or held > 12:
        failures.append(f"7d. the running workers kept {kept} (2 each expected), "
                        f"{held} threads held in all (at most 12)")


def _check_no_raise_while_paused(failures):
    """7e. no share is raised while the memory watchdog holds a worker paused.

    Two workers with 2 of 8 threads each, nothing pending: with one paused
    the other keeps 2 (more threads would add per-thread scratch when the run
    is nearest its memory ceiling); once it resumes, both are raised to 4.
    """
    runner = _policy_runner(3, 8, {})
    workers = {pid: _policy_worker(pid, name, 2)
               for pid, name in enumerate(("running", "paused"), start=1)}
    workers[2].paused = True
    runner._share_threads([], workers)
    while_paused = {w.step.name: w.threads for w in workers.values()}
    workers[2].paused = False
    runner._share_threads([], workers)
    resumed = {w.step.name: w.threads for w in workers.values()}
    for worker in workers.values():
        worker.grant.close()
    print(f"7e. shares while one worker is paused {while_paused}; after it resumed {resumed}")
    if while_paused != {"running": 2, "paused": 2}:
        failures.append(f"7e. raised while a worker was paused: {while_paused}")
    if resumed != {"running": 4, "paused": 4}:
        failures.append(f"7e. after the resume the shares are {resumed}, not 4 each")


def _deck_tables_and_costs():
    """The tables the IHP deck can start in a worker, and its cost table, read from its source.

    The deck runs its setup when it is imported, so its source is read
    instead: TABLE_COST is a literal, every table is registered by an
    ``@_table("<name>", ..., group=...)`` line, consecutive tables of one
    group run as ONE fused table named after them joined by "_", and the
    antenna and density decks run as tables of their own.

    Returns
    -------
    (list of str, dict)
        The names the runner can be given (every table enabled), and
        TABLE_COST.
    """
    source = _deck_source()
    cost = _deck_literal(source, "TABLE_COST")
    rule_groups = _deck_literal(source, "RULE_GROUPS")
    names, group_of_last = [], None
    for name, group in re.findall(r'^@_table\("(\w+)"[^\n]*?(?:group="(\w+)")?\)\s*$',
                                  source, re.M):
        if name in rule_groups:
            # Split: one step per rule group, each in a worker of its own;
            # the rest of its deck group fuses without it.
            names.extend(table_runner.rule_group_name(name, rules)
                         for rules in rule_groups[name])
            group_of_last = None
        elif group and group == group_of_last:
            names[-1] += f"_{name}"
        else:
            names.append(name)
            group_of_last = group or None
    return names + ["antenna", "density"], cost


def _deck_source():
    """The IHP deck's entry script, as text."""
    return (Path(__file__).resolve().parents[1] / "ihp_sg13g2.py").read_text(encoding="utf-8")


def _deck_literal(source, name):
    """The literal assigned to `name` in the deck's source.

    For ``NAME = {} if PRECHECK_DRC else {...}`` it is the full run's value
    (the ``else`` branch); a name the deck does not assign gives {}.
    """
    value = next((node.value for node in ast.parse(source).body
                  if isinstance(node, ast.Assign)
                  and any(getattr(target, "id", None) == name for target in node.targets)),
                 None)
    if value is None:
        return {}
    if isinstance(value, ast.IfExp):
        value = value.orelse
    return ast.literal_eval(value)


def check_rooms_follow_the_run(work, failures):
    """8. the deck's costs (8a), a room raised for a long table (8b), the raise policy (8c, 8d)."""
    names, cost = _deck_tables_and_costs()
    runner = _policy_runner(12, 12, cost)
    defaulted = [n for n in names if n not in cost
                 and not all(part in cost for part in n.split("_"))]
    order = sorted(names, key=lambda n: -runner._cost(n)[0])
    print(f"8a. {len(names)} tables the deck can start, {len(defaulted)} without a cost entry "
          f"{defaulted}; the runner starts {order[:3]} first")
    if defaulted:
        failures.append(f"8a. tables with no cost entry (given the median): {defaulted}")
    if order[0] != "antenna":
        failures.append(f"8a. the runner starts {order[0]} first, not the antenna deck (the "
                        f"longest table: 4,698 CPU-s on OpenTestChip)")
    _check_alone_not_first(failures)
    _check_long_table_gets_freed_room(work, failures)
    _check_room_policy(failures)
    _check_measured_admission(failures)


def _check_measured_admission(failures):
    """8e. admission reads measured bytes; the safety factor is the median ratio.

    Ceiling 8 GiB over a 1 GiB setup (tables start below 7 GiB). Three
    workers past their ramp, each estimated at 3 GiB and holding 1 GiB (one
    peaked at 2.5 GiB earlier): the run holds 4 GiB and keeps room for ONE
    more 2 GiB of growth, so it is committed at 6 GiB, not at the 10 GiB the
    sum of their estimates would make -- a 0.5 GiB table starts beside them,
    a 1.5 GiB one does not. A worker inside its ramp counts its whole
    estimate. Then the safety factor: ratios 0.9, 1.0, 1.1 and one table at
    2.6x its weight give a factor of 1.1 (the upper median), not 2.6; when
    most tables run at 2x their weight the factor follows to 2.
    """
    gib = 1 << 30
    runner = _room_runner(8 * gib, gib, {"half": (2.0, 2.0, 0.5), "more": (3.0, 2.0, 1.5)})
    workers = {pid: _room_worker(pid, f"w{pid}", 3 * gib, 3 * gib, gib) for pid in (1, 2, 3)}
    workers[1].peak_private = int(2.5 * gib)
    committed = runner._committed(workers)
    half = runner._next_table([(5, table_runner.TableStep("half", True, None))], workers)
    more = runner._next_table([(6, table_runner.TableStep("more", True, None))], workers)
    young = _room_worker(4, "young", 3 * gib, 3 * gib, gib // 4)
    young.started = time.perf_counter()
    with_young = runner._committed({**workers, 4: young})
    print(f"8e. three old tables (estimates 3 GiB, holding 1 GiB) committed at "
          f"{committed / gib:.2f} GiB; a 0.5 GiB table {'admitted' if half else 'held'}, a "
          f"1.5 GiB table {'admitted' if more else 'held'}; with a young table holding "
          f"0.25 GiB of its 3 GiB: {with_young / gib:.2f} GiB")
    if committed != 6 * gib:
        failures.append(f"8e. committed {committed} B, 6 GiB expected (held + one transient)")
    if half is None or more is not None:
        failures.append(f"8e. admission beside measured bytes: half {half}, more {more}")
    if with_young != committed + 3 * gib:
        failures.append(f"8e. a table in its ramp counted {with_young - committed} B, not its "
                        f"held bytes + the rest of its estimate (3 GiB)")
    runner = _room_runner(8 * gib, gib, {f"t{i}": (1.0, 2.0, 1.0) for i in range(6)})
    for index, ratio in enumerate((0.9, 1.0, 1.1, 2.6)):
        worker = _room_worker(10 + index, f"t{index}", gib, gib, 0)
        worker.index, worker.peak_private = index, int(ratio * gib)
        runner._learn(worker)
    one_off = runner.safety
    for index in range(4):
        worker = _room_worker(20 + index, f"t{index}", gib, gib, 0)
        worker.index, worker.peak_private = index, 2 * gib
        runner._learn(worker)
    print(f"8e. safety factor with ratios 0.9 / 1.0 / 1.1 / 2.6: {one_off:.2f}; with most at "
          f"2.0: {runner.safety:.2f}")
    if abs(one_off - 1.1) > 1e-9:
        failures.append(f"8e. one table at 2.6x its weight moved the safety factor to {one_off}")
    if abs(runner.safety - 2.0) > 1e-9:
        failures.append(f"8e. the safety factor did not follow most tables: {runner.safety}")


def _room_runner(ceiling, setup, cost=None):
    """A runner with a memory ceiling, a setup of `setup` bytes and an engine ceiling hook (no fork)."""
    runner = table_runner.ParallelTables(
        jobs=4, max_threads=8, max_memory_gb=ceiling / 2**30, part_report=None,
        start_worker=None, cost=cost or {}, logger=LOGGER,
        engine_ceiling=lambda max_memory_bytes: None)
    runner.ceiling = ceiling
    runner.reserve = max(int(ceiling * runner.RESERVE_FRACTION), runner.MIN_RESERVE)
    runner.base_bytes = runner.own_pss = setup
    # No process stands behind these workers: their readings are the test's.
    runner._read_exact = lambda workers: None
    return runner


def _room_worker(pid, name, estimate, room, held):
    """A running worker (no process behind it) with its estimate, room and private bytes held."""
    worker = _policy_worker(pid, name, 2)
    worker.estimate, worker.room, worker.counts_private = estimate, room, True
    worker.pss = worker.private = worker.peak_private = held
    return worker


def _check_alone_not_first(failures):
    """8a. a table that fits beside nothing does not start first while a table that fits is queued.

    Ceiling 8 GiB over a 1 GiB setup (tables start below 7 GiB): "huge" is
    estimated at 7 GiB, so it can only run alone, and nothing would start
    beside it for its whole run. With "small" queued too, small starts
    first; huge runs alone once nothing else is left.
    """
    gib = 1 << 30
    runner = _room_runner(8 * gib, gib, {"huge": (100.0, 2.0, 7.0), "small": (10.0, 2.0, 0.5)})
    both = [(0, table_runner.TableStep("huge", True, None)),
            (1, table_runner.TableStep("small", True, None))]
    chosen = runner._next_table(both, {})
    first = None if chosen is None else (both[chosen[0]][1].name, chosen[2])
    chosen = runner._next_table(both[:1], {})
    last = None if chosen is None else (both[chosen[0]][1].name, chosen[2])
    print(f"8a. with huge (fits beside nothing) and small queued, the first started is "
          f"{first} (name, alone); with huge alone left: {last}")
    if first != ("small", False):
        failures.append(f"8a. {first} started first: a table that must run alone held back one "
                        f"that fits")
    if last != ("huge", True):
        failures.append(f"8a. with only the huge table left, {last} started, not huge alone")


def _check_long_table_gets_freed_room(work, failures):
    """8b. a long table started with a small room beside a big short one finishes in its first worker.

    Ceiling: the setup + 1.5 GiB (tables start below setup + 1 GiB). "big"
    (estimated 600 MiB, holds 500 MiB for ~1 s) starts first and gets the
    whole room; "long" (estimated 50 MiB) starts beside it with what is
    left, ~424 MiB. Long holds 100 MiB until 3 s, then grows to 700 MiB,
    under a fake engine guard (refuse once the resident size reaches the
    ceiling the runner last set). Without a room raise it is refused at
    ~424 MiB and runs again; with the raise it gets big's memory when big
    ends and finishes in its first worker.
    """
    engine = {"ceiling": None}
    attempts = work / "attempts"
    attempts.write_text("", encoding="utf-8")

    def start_worker(threads, report_path, max_memory_bytes):
        engine["ceiling"] = max_memory_bytes
        return None if report_path is None else _PartWriter(report_path)

    def set_ceiling(max_memory_bytes):
        engine["ceiling"] = max_memory_bytes

    def guard():
        if engine["ceiling"] is not None and _resident_bytes() >= engine["ceiling"]:
            raise MemoryError("the fake engine refused: resident size at its ceiling")

    def big():
        held = []
        for _ in range(10):
            held.append(bytearray(b"\x01") * (50 * MIB))
            time.sleep(0.05)
        time.sleep(0.7)

    def long():
        with open(attempts, "a", encoding="utf-8") as log:
            log.write("x")
        started = time.perf_counter()
        held = [bytearray(b"\x01") * (100 * MIB)]
        while time.perf_counter() - started < 3.0:
            guard()
            time.sleep(0.1)
        for _ in range(20):
            held.append(bytearray(b"\x01") * (30 * MIB))
            guard()
            time.sleep(0.1)
        for _ in range(6):                      # the private reading catches up
            guard()
            time.sleep(0.1)

    gc.collect()
    setup = table_runner._process_memory(os.getpid())[0]
    runner = table_runner.ParallelTables(
        jobs=2, max_threads=2, max_memory_gb=(setup + 1536 * MIB) / 2**30,
        part_report=lambda index, name: str(work / f"r.part{index:03d}_{name}.lyrdb"),
        start_worker=start_worker, logger=LOGGER, engine_ceiling=set_ceiling,
        cost={"big": (10.0, 1.0, 600 * MIB / setup), "long": (5.0, 1.0, 50 * MIB / setup)})
    try:
        parts = runner.run([table_runner.TableStep("big", True, big),
                            table_runner.TableStep("long", True, long)])
    except table_runner.TablesFailed as failure:
        failures.append(f"8b. the run failed: {failure}")
        return
    tries = attempts.stat().st_size
    print(f"8b. long ran {tries} time(s); out of its share {runner.events['out_of_share']}; "
          f"rooms raised {runner.events.get('rooms_raised')}; run total at most "
          f"{runner.peak_total / MIB:.0f} MiB as read, ceiling {runner.ceiling / MIB:.0f} MiB; "
          f"parts {len(parts)}")
    if tries != 1 or runner.events["out_of_share"] != 0:
        failures.append(f"8b. the long table ran {tries} times (out of its share "
                        f"{runner.events['out_of_share']}): the memory big freed did not "
                        f"reach it")
    if runner.peak_total >= runner.ceiling - runner.reserve:
        failures.append(f"8b. the run reached the stop line: {runner.peak_total} B")
    if len(parts) != 2:
        failures.append(f"8b. {len(parts)} parts for 2 tables")


def _check_room_policy(failures):
    """8c / 8d. the room raise on its own (no fork): who gets it, how much, when not.

    Ceiling 8 GiB over a 1 GiB setup: tables start below 7 GiB, workers are
    stopped at 7.5 GiB. A (estimate 1 GiB, room 1 GiB, holds 512 MiB) and B
    (estimate 2 GiB, room 4 GiB, holds 1 GiB) run, both past their ramp,
    nothing is queued: the run holds 2.5 GiB and keeps room for B's 1 GiB of
    growth (the largest one older table may still make), so it is committed
    at 3.5 GiB and A -- the smallest room -- is raised to 4 GiB. The raise
    reserves nothing: the committed total stays 3.5 GiB, so a table estimated
    at 1 GiB queued next still starts (3.5 + 1 <= 7), as does one estimated
    at nothing.
    """
    gib = 1 << 30
    share_room = None

    def scenario(paused=False, pending=()):
        nonlocal share_room
        runner = _room_runner(8 * gib, gib, {"q": (5.0, 2.0, 1.0), "q0": (4.0, 2.0, 0.0)})
        workers = {1: _room_worker(1, "A", gib, gib, gib // 2),
                   2: _room_worker(2, "B", 2 * gib, 4 * gib, gib)}
        workers[2].paused = paused
        share_room = getattr(runner, "_share_room", None)
        before = runner._committed(workers)
        if share_room is not None:
            share_room(list(pending), workers)
        return runner, workers, before

    runner, workers, before = scenario()
    if share_room is None:
        failures.append("8c. the runner has no room raise")
    else:
        rooms = {w.step.name: w.room for w in workers.values()}
        page = workers[1].grant.read_room()
        after = runner._committed(workers)
        pause_at = runner.ceiling - 2 * runner.reserve
        print(f"8c. committed {before / gib:.2f} -> {after / gib:.2f} GiB (tables start below "
              f"{pause_at / gib:.2f}, stopped at {(runner.ceiling - runner.reserve) / gib:.2f}); "
              f"rooms {', '.join(f'{n} {r / gib:.2f}' for n, r in rooms.items())} GiB; "
              f"A's page {page / gib}")
        if rooms != {"A": 4 * gib, "B": 4 * gib} or page != 4 * gib:
            failures.append(f"8c. rooms {rooms}, A's page {page} (A raised to 4 GiB expected)")
        if before != int(3.5 * gib) or after != before:
            failures.append(f"8c. committed {before} -> {after} B: 3.5 GiB before and after "
                            f"expected (a raise reserves nothing)")
        if any(w.estimate != e for w, e in zip(workers.values(), (gib, 2 * gib))):
            failures.append("8c. the raise changed a worker's estimate")
        if any(w.room > runner.ceiling - runner.base_bytes for w in workers.values()):
            failures.append("8c. a room passed what the ceiling leaves above the setup")
    queued = [(7, table_runner.TableStep("q", True, None))]
    admitted = runner._next_table(queued, workers)
    zero = runner._next_table([(8, table_runner.TableStep("q0", True, None))], workers)
    print(f"8d. after the raise a queued 1 GiB table is {'admitted' if admitted else 'held'}; "
          f"one estimated at nothing is {'admitted' if zero else 'held'}")
    if admitted is None:
        failures.append("8d. a table queued after a raise was held: the raise reserved memory")
    if zero is None:
        failures.append("8d. a table estimated at nothing was held after the raise")
    if share_room is None:
        return
    for label, kwargs in (("a worker is paused", {"paused": True}),
                          ("a queued table can start", {"pending": queued})):
        runner, workers, _ = scenario(**kwargs)
        rooms = {w.step.name: w.room for w in workers.values()}
        print(f"8c. while {label}: rooms {', '.join(f'{n} {r / gib:.2f}' for n, r in rooms.items())} GiB")
        if rooms != {"A": gib, "B": 4 * gib}:
            failures.append(f"8c. a room was raised while {label}: {rooms}")


def check_rule_groups(work, failures):
    """9. a table split into rule groups, through the runner (9a), and the deck's own groups (9b)."""
    if hasattr(table_runner, "split_rule_groups"):
        _check_split_run(work, failures)
    else:
        failures.append("9a. the runner cannot split a table into rule groups")
    _check_deck_rule_groups(failures)


# The rules of the synthetic split table (9a), in its rule order.
_SPLIT_RULES = ("r1", "r2", "r3", "r4", "r5")


def _split_table_body(rules=None):
    """A table of five rules: each rule it runs appends "<rule> <pid> <time>" to `<current report>.rules`."""
    for rule in _SPLIT_RULES:
        if rules is None or rule in rules:
            with open(f"{_CURRENT['report']}.rules", "a", encoding="utf-8") as out:
                out.write(f"{rule} {os.getpid()} {time.time():.3f}\n")
            time.sleep(0.3)


def _check_split_run(work, failures):
    """9a. a split table runs one worker per group, side by side; parts in deck order give its rule order.

    The deck has a table "t" of five rules inside a deck group "g" (with
    "u" after it), between two plain tables. Split into three consecutive
    groups, with a setup of its own for each group: the step names must be
    the groups' in place of "t" while "u" stays fused in its group; the run
    must give three part reports whose rules, read in deck order, are the
    serial run's (r1..r5, each once); each group runs in a worker of its own,
    the three at the same time, each after "t"'s setup, and "u"'s worker runs
    the deck group's setup once.
    """
    setups = work / "setups"

    def setup_of(label):
        def setup():
            with open(setups, "a", encoding="utf-8") as out:
                out.write(f"{label}\n")
        return setup

    def deck():
        return [table_runner.TableStep("first", True, lambda: None),
                table_runner.TableStep("t", True, _split_table_body, group="g"),
                table_runner.ReleaseStep(lambda: None, group="g"),
                table_runner.TableStep("u", True, lambda: None, group="g"),
                table_runner.TableStep("last", True, lambda: None)]

    _CURRENT["report"] = str(work / "serial")
    table_runner.run_serial(deck(), {"g": setup_of("g")})
    serial = [line.split()[0] for line in
              (work / "serial.rules").read_text(encoding="utf-8").splitlines()]
    _CURRENT["report"] = None
    setups.write_text("", encoding="utf-8")

    groups = {"t": (("r1", "r2"), ("r3",), ("r4", "r5"))}
    steps = table_runner.fuse_groups(
        table_runner.split_rule_groups(deck(), groups, {"t": setup_of("t")}),
        {"g": setup_of("g")})
    names = [s.name for s in steps if isinstance(s, table_runner.TableStep)]
    expected = ["first", "t~r1-r2", "t~r3", "t~r4-r5", "u", "last"]
    if names != expected:
        failures.append(f"9a. steps after the split {names}, not {expected}")
    parts = _runner(work, jobs=6).run(steps)
    lines = [line.split() for part in parts if Path(f"{part}.rules").is_file()
             for line in Path(f"{part}.rules").read_text(encoding="utf-8").splitlines()]
    merged = [rule for rule, _, _ in lines]
    workers = {}
    for rule, pid, stamp in lines:
        workers.setdefault(pid, []).append(float(stamp))
    # Every group's span (its first rule's start to its last rule's end).
    spans = [(min(stamps), max(stamps) + 0.3) for stamps in workers.values()]
    together = len(spans) == 3 and max(s for s, _ in spans) < min(e for _, e in spans)
    ran = sorted(setups.read_text(encoding="utf-8").split())
    print(f"9a. serial {serial}; split into {names[1:4]}: {len(parts)} parts, rules in deck "
          f"order {merged}, {len(workers)} workers, side by side {together}; setups run {ran}")
    if serial != list(_SPLIT_RULES):
        failures.append(f"9a. the serial run ran {serial}, not every rule in order")
    if merged != serial:
        failures.append(f"9a. the parts in deck order hold {merged}, the serial run {serial}")
    if len(workers) != 3 or not together:
        failures.append(f"9a. the groups did not run in three workers at once: {spans}")
    if ran != ["g", "t", "t", "t"]:
        failures.append(f"9a. setups run {ran}, not t's once per group and g's once")


def _check_deck_rule_groups(failures):
    """9b. the deck's RULE_GROUPS cut each split table's rules exactly, in order.

    For each split table: its body takes ``rules=None``; the rules its module
    guards with ``rule_selected(rules, "<rule>")`` are, in order, the groups
    joined (so a split run runs every rule once, and the merged parts keep
    the table's rule order); every rule the module outputs is guarded; the
    rules a module lists together in a ``_..._RULES`` tuple (they read one
    derivation) sit in one group. The groups' cost entries are checked by
    8a.
    """
    source = _deck_source()
    rule_groups = _deck_literal(source, "RULE_GROUPS")
    if not rule_groups:
        failures.append("9b. the deck splits no table into rule groups")
    deck_dir = Path(__file__).resolve().parents[1]
    for table, groups in rule_groups.items():
        found = re.search(
            rf'^@_table\("{table}"[^\n]*\)\s*\ndef \w+\(rules=None\):\s*\n'
            r'\s*from rule_decks\.(\w+) import (\w+)\n(?P<call>(?:.*\n)*?)\n\n', source, re.M)
        if found is None or "rules=rules" not in found.group("call"):
            failures.append(f"9b. table {table}: its body does not take and pass rules=")
            continue
        module = (deck_dir / "rule_decks" / found.group(1) / f"{found.group(2)}.py").read_text(
            encoding="utf-8")
        guarded = re.findall(r'rule_selected\(rules, "([^"]+)"\)', module)
        outputs = re.findall(r'\.output\(\s*"([^"]+)"', module)
        joined = [rule for group in groups for rule in group]
        shared = [ast.literal_eval(value) for value in
                  re.findall(r'^_\w+_RULES = (\([^)]*\))', module, re.M)]
        split_shared = [rules for rules in shared
                        if len({i for i, group in enumerate(groups) for r in rules
                                if r in group}) > 1]
        print(f"9b. {table}: {len(groups)} groups, {len(joined)} rules; guarded in order "
              f"{guarded == joined}; outputs guarded {sorted(outputs) == sorted(guarded)}; "
              f"shared-derivation rules kept together {not split_shared}")
        if guarded != joined:
            failures.append(f"9b. {table}: groups {joined}, its module guards {guarded}")
        if sorted(outputs) != sorted(guarded):
            failures.append(f"9b. {table}: outputs {outputs}, guarded {guarded}")
        if split_shared:
            failures.append(f"9b. {table}: rules of one derivation split across groups "
                            f"{split_shared}")


def check_stale_discard(work, failures):
    """4. discard_stale_run removes a run's report, list, parts and spills, nothing else."""
    report = work / "lay_top_main.lyrdb"
    doomed = [report, Path(f"{report}.parts"), Path(f"{report}.items.0.tmp"),
              work / "lay_top_main.part004_activ.lyrdb",
              work / "lay_top_main.part004_activ.lyrdb.items.2.tmp",
              work / "lay_top_main.part031_density_x.lyrdb",
              # the spill of a part whose report was never written
              work / "lay_top_main.part010_contbar.lyrdb.items.0.tmp"]
    kept = [work / "lay_top_density.lyrdb", work / "lay_top_main.log",
            work / "lay_top_mainx.part001_a.lyrdb", work / "other.parts"]
    for path in doomed + kept:
        path.write_text("x", encoding="utf-8")
    table_runner.discard_stale_run([str(report)])
    if [p.name for p in doomed if p.exists()]:
        failures.append(f"4. left: {[p.name for p in doomed if p.exists()]}")
    if [p.name for p in kept if not p.exists()]:
        failures.append(f"4. removed: {[p.name for p in kept if not p.exists()]}")
    print("4. stale run discarded")


def _small_deck(work, log):
    """Four steps for check 10: three tables (one with its own report) and a release between them.

    Each table appends "<name> <pid>" to `log` and writes "<name> rows" into
    its part report's `.rules` file (the stand-in for its outputs); the
    release appends "release <pid>".
    """
    def table(name):
        def body():
            with open(log, "a", encoding="utf-8") as out:
                out.write(f"{name} {os.getpid()}\n")
            if _CURRENT["report"] is not None:
                Path(f"{_CURRENT['report']}.rules").write_text(f"{name} rows\n", encoding="utf-8")
        return body

    def release():
        with open(log, "a", encoding="utf-8") as out:
            out.write(f"release {os.getpid()}\n")

    own = work / "own_report.lyrdb"

    def own_report():
        table("own")()
        own.write_text("own", encoding="utf-8")

    return [table_runner.TableStep("a", True, table("a")),
            table_runner.ReleaseStep(release),
            table_runner.TableStep("b", True, table("b")),
            table_runner.TableStep("skipped", False, table("skipped")),
            table_runner.TableStep("own", True, own_report, own_report=True, outputs=(str(own),))]


def check_small_runs(work, failures):
    """10. `in_process` runs the tables in this process (10a-10b); the deck needs no torch (10d).

    10a. With `in_process`, no worker is forked: every table runs in this
    process, in DECK order (not biggest first), each started with
    IN_PROCESS_THREADS threads and no memory ceiling of its own; the release
    runs once, after the last table; the part reports are the files a forked
    run of the same steps writes, with the same contents. 10b. A table that
    raises there fails the run (TablesFailed), the tables after it do not
    run, and nothing is left (the earlier table's part included). 10d. The
    runner takes no `preload` (it imports nothing before the fork), and no
    Python file of the deck outside testing/ names torch, a preload or the
    engine's `settings.compute` / `settings.execution`: an engine without
    them runs the deck as one with them does. 10e. The IHP deck decides
    `in_process` from the design's placed points (`_small_run`), not from
    the setup's memory: the runner holds no line of its own.
    """
    log = work / "log"
    starts = []

    def start_worker(threads, report_path, max_memory_bytes):
        starts.append((threads, max_memory_bytes))
        return _start_worker(threads, report_path, max_memory_bytes)

    def runner(part_dir, in_process):
        part_dir.mkdir()
        return table_runner.ParallelTables(
            jobs=4, max_threads=8, max_memory_gb=None,
            part_report=lambda index, name: str(part_dir / f"r.part{index:03d}_{name}.lyrdb"),
            start_worker=start_worker, cost={"own": (100.0, 1.0, 0.0)}, logger=LOGGER,
            in_process=in_process)

    # 10a: in this process.
    parts = runner(work / "small", True).run(_small_deck(work, log))
    lines = [line.split() for line in log.read_text(encoding="utf-8").splitlines()]
    order = [name for name, _ in lines]
    if order != ["a", "b", "own", "release"]:
        failures.append(f"10a. steps ran as {order}, not a, b, own (deck order), then the release")
    if {int(pid) for _, pid in lines} != {os.getpid()}:
        failures.append("10a. a small run forked a worker")
    if starts != [(table_runner.ParallelTables.IN_PROCESS_THREADS, None)] * 3:
        failures.append(f"10a. tables started with {starts}, not "
                        f"{table_runner.ParallelTables.IN_PROCESS_THREADS} thread(s) and no ceiling")
    small = {Path(p).name: Path(f"{p}.rules").read_text(encoding="utf-8") for p in parts}
    log.write_text("", encoding="utf-8")
    (work / "own_report.lyrdb").unlink()
    forked_parts = runner(work / "forked", False).run(_small_deck(work, log))
    forked = {Path(p).name: Path(f"{p}.rules").read_text(encoding="utf-8") for p in forked_parts}
    if small != forked or [Path(p).name for p in parts] != [Path(p).name for p in forked_parts]:
        failures.append(f"10a. in-process parts {small} differ from the forked run's {forked}")
    if os.getpid() in {int(line.split()[1]) for line in log.read_text(encoding="utf-8").splitlines()
                       if not line.startswith("release")}:
        failures.append("10a. without in_process a table ran in this process")
    print("10a. a small run: this process, deck order, "
          f"{table_runner.ParallelTables.IN_PROCESS_THREADS} thread(s), the forked run's parts")

    # 10b: a failure in this process leaves nothing.
    log.write_text("", encoding="utf-8")
    (work / "own_report.lyrdb").unlink(missing_ok=True)
    steps = _small_deck(work, log)

    def broken():
        raise ValueError("broken table")

    steps[2] = table_runner.TableStep("b", True, broken)
    try:
        runner(work / "failing", True).run(steps)
        failures.append("10b. a failing table did not fail the small run")
    except table_runner.TablesFailed:
        pass
    # (the ".rules" files are this check's own record, not the run's output)
    left = sorted(p.name for p in (work / "failing").iterdir() if p.suffix != ".rules")
    if left:
        failures.append(f"10b. a failed small run left {left}")
    if "own" in log.read_text(encoding="utf-8"):
        failures.append("10b. a table after the failing one ran")
    print("10b. a failed small run leaves nothing")

    # 10d: no torch: the runner imports nothing before the fork, and the deck
    # reads none of the engine's torch-era settings.
    if "preload" in inspect.signature(table_runner.ParallelTables).parameters:
        failures.append("10d. the runner still takes a preload argument")
    root = Path(__file__).resolve().parents[1]
    pattern = re.compile(r"\btorch\b|\bpreload\b|settings\.(?:compute|execution)\b")
    hits = [f"{path.relative_to(root)}:{number}"
            for path in sorted([*root.glob("*.py"), *(root / "rule_decks").rglob("*.py")])
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if pattern.search(line)]
    if hits:
        failures.append("10d. the deck names torch, a preload or settings.compute / "
                        f"settings.execution: {', '.join(hits)}")
    print("10d. the deck needs no torch: no preload, no torch-era engine setting")

    # 10e: the deck decides the small run from the design, the runner holds no line.
    source = _deck_source()
    if not re.search(r"in_process=_small_run\(layout\)", source) or \
            not re.search(r"^SMALL_RUN_PLACED_POINTS = [0-9_]+$", source, re.MULTILINE):
        failures.append("10e. the IHP deck does not decide in_process from _small_run(layout) "
                        "and SMALL_RUN_PLACED_POINTS")
    if hasattr(table_runner.ParallelTables, "IN_PROCESS_SETUP_BYTES"):
        failures.append("10e. the runner still holds a setup-size line of its own")
    print("10e. the IHP deck decides the small run from the design's placed points")


def main():
    """Run the checks; print one line per finding; return the exit status."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
    failures = []
    for check in (check_failure_leaves_nothing, check_bound, check_bound_stopping,
                  check_retry_alone, check_stale_discard, check_copy_on_write_counted,
                  check_alone_refusal_falls_back, check_threads_follow_the_run,
                  check_rooms_follow_the_run, check_rule_groups, check_small_runs):
        with tempfile.TemporaryDirectory(prefix="check_table_runner_") as work:
            check(Path(work), failures)
    for line in failures:
        print(f"FAIL: {line}")
    print(f"table runner check: {'FAILED' if failures else 'passed'} ({len(failures)} finding(s))")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
