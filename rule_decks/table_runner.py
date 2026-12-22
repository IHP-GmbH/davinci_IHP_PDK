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

"""Run the deck's tables one after another, or concurrently over ONE shared setup.

The main deck reads the layout and derives the layers its tables share once,
then runs its tables. Serially (the default) they run in deck order in this
process, as they always did. When the run's plan (the deck's auto setup,
`run_support.auto_setup`) runs N > 1 tables at once -- a ``--table_jobs``
given is used only with an engine that has no planner -- and the deck hands
its tables to `ParallelTables`, every table runs in a worker FORKED from this
process after the shared setup:

* the layout, the read layers and the shared derivations are the parent's
  pages, shared copy-on-write -- read once, held once; a worker's own memory
  is only what its table allocates;
* each worker writes its own part report; the parent lists the parts, in deck
  order, next to the main report (``<report>.parts``, tagged with the run's
  id) and run_drc.py merges them with the antenna and density reports exactly
  as it merges those today, so rule order and item order do not depend on
  which worker finished first;
* at most N workers run at once, the biggest tables first; each worker gets
  the threads its table can use (its measured parallelism) out of what the
  running workers leave of the thread ceiling, so the shares of all running
  workers never add up past it; while no queued table can start, the threads
  no worker holds go to the workers still running, so the last table of a run
  ends with every thread, and they are given back before a queued table
  would start short of its own (see `ParallelTables`, THREADS);
* the run's memory is BOUNDED (see `ParallelTables`): a table starts only
  when its estimate fits beside what the running tables HOLD, as measured
  (not beside the sum of their peak estimates: on a whole chip those peaks
  never coincide), each worker's engine refuses to grow past its room
  (raised, while no queued table can start, by the memory that tables which
  ended left), and the parent watches what the run holds -- it pauses the
  youngest workers before the ceiling and stops and re-runs them if the run
  still reaches it;
* steps of one GROUP run in one worker, after the group's own setup: what only
  those tables need is then built in that worker, not in the shared setup;
* a long table whose rules are independent can be split into RULE GROUPS,
  each run in a worker of its own beside the others (`split_rule_groups`):
  the run is then bound by its longest group, not by the sum of that
  table's rules;
* a run that fails leaves no report behind, and nothing an earlier run left
  in the directory is ever merged into a later one (`discard_stale_run`).

Why fork rather than threads: the engine keeps per-process state that a
second table would share (the declared report every ``output`` writes into,
the engine settings, the deck's lazy layer table), and its compute layer runs
Python between kernels; tables on threads would serialise on that, forked
workers do not. The workers need Linux: ``fork``, the parent-death signal and
``/proc`` (memory) are what the runner is built on.

The GF180MCU deck runs the same runner; the measurements its memory admission
quotes (`ParallelTables._committed`, the median safety factor, rooms raised
without being reserved) were taken on GF180MCU caravels, the others with this
deck.
"""

from __future__ import annotations

import ctypes
import gc
import glob
import hashlib
import json
import math
import mmap
import os
import queue
import resource
import signal
import sys
import threading
import time
import traceback
from pathlib import Path

# A worker whose table ran out of the memory it was given exits with this
# status; the parent runs that table again with more room (the second time,
# alone).
RETRY_ALONE_EXIT = 75

# The first line of a part list: "# run <id>". run_drc.py reads a list only
# when the id is its own run's.
PART_LIST_HEADER = "# run "


class TablesFailed(RuntimeError):
    """One or more tables failed; the run's reports were removed."""


class MeasuredCosts:
    """A design's table costs as the last parallel run of this deck measured them, kept in one small JSON file.

    The static cost table (`ParallelTables.cost`) was measured on one test
    chip; on another design its weights are off both ways (on basilisk the
    metal1 group was estimated at 2 GB and took 18; the pin table weighs 14
    CPU-s there and ran 220-340 s), so the order of the tables, their thread
    shares and the memory admission follow the wrong numbers. A parallel run
    writes what it measured per table -- wall, CPU seconds, the largest
    thread share, the peak private bytes, the shared setup's bytes -- and
    the next run of the same design reads it: a measured table wants
    ``cpu / wall`` threads (at least what the static table says: a table
    short of threads shows its share, not its demand) and is estimated at
    its measured peak over the setup; the ORDER stays the static table's
    (`ParallelTables._cost`: the measured-wall order started every heavy
    table at once and raised the run's peak). A table never measured on
    the design keeps the static entry.

    The file lives under ``$DAVINCI_TABLE_COSTS`` (a directory; ``off``
    keeps nothing and reads nothing), else ``$XDG_CACHE_HOME/davinci/decks/
    <deck>``, else ``~/.cache/davinci/decks/<deck>``, named by a digest of
    the design file's path, size and modification time and the run's rule
    set (:meth:`for_design`). A run that is given --table reads the file and
    updates only the tables it ran. A file that cannot be read or written
    is logged and ignored: the costs are a hint, never a requirement.
    """

    FORMAT = 1

    def __init__(self, path, logger=None):
        """Keep the file's path; nothing is read until :meth:`read`."""
        self.path = None if path is None else Path(path)
        self.logger = logger
        self.tables = {}
        self.read_count = 0

    @classmethod
    def for_design(cls, deck, layout_path, variant="", logger=None):
        """The costs file of `layout_path` under `deck`'s cache directory, or None when switched off.

        `variant` names the rule set (``"maximal"``, ``"precheck"``, ...):
        the same table runs other rules under it, at other costs.
        """
        where = os.environ.get("DAVINCI_TABLE_COSTS", "")
        if where.strip().lower() == "off":
            return cls(None, logger)
        if not where:
            base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
            where = os.path.join(base, "davinci", "decks", deck)
        try:
            real = os.path.realpath(str(layout_path))
            stat = os.stat(real)
            identity = f"{real}\n{stat.st_size}\n{stat.st_mtime_ns}\n{variant}"
        except OSError:
            return cls(None, logger)
        digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:16]
        stem = Path(real).stem[:40]
        return cls(os.path.join(where, f"{stem}-{digest}.json"), logger)

    def _log(self, text):
        if self.logger is not None:
            self.logger.info(text)

    def read(self):
        """Load the file; the number of tables read (0 when there is none, or it is unreadable)."""
        self.tables = {}
        self.read_count = 0
        if self.path is None:
            return 0
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
            tables = data.get("tables", {}) if data.get("format") == self.FORMAT else {}
            self.tables = {name: record for name, record in tables.items()
                           if isinstance(record, dict) and record.get("wall", 0) > 0
                           and record.get("base_bytes", 0) > 0}
        except FileNotFoundError:
            self._log(f"Measured table costs: none yet for this design ({self.path}); the static table orders the run")
            return 0
        except (OSError, ValueError) as error:
            self._log(f"Measured table costs: {self.path} not read ({error}); the static table orders the run")
            return 0
        self.read_count = len(self.tables)
        self._log(f"Measured table costs: {self.read_count} tables from {self.path} "
                  f"(written {data.get('written', '?')}, engine {data.get('engine', '?')})")
        return self.read_count

    def cost(self, name, static=None):
        """(wall seconds, CPUs to want, memory weight) of a measured table, or None.

        The CPUs are ``cpu / wall``, at least 1 and at least the static
        entry's parallelism when `static` is given; the memory weight is the
        peak private bytes over the shared setup's bytes.
        """
        record = self.tables.get(name)
        if record is None:
            return None
        wall = float(record["wall"])
        cpus = max(1.0, float(record.get("cpu", 0.0)) / wall)
        if static is not None:
            cpus = max(cpus, float(static[1]))
        memory = float(record.get("peak_private", 0)) / float(record["base_bytes"])
        return (wall, cpus, memory)

    def write(self, summary, base_bytes, engine=""):
        """Record the tables that ended well (exit 0) in `summary` -- `ParallelTables.run`'s rows -- beside the ones kept.

        A table run more than once (stopped, then run again) keeps its last
        attempt's row, which the parent reaped last.
        """
        if self.path is None:
            return
        for name, wall, cpu, threads, peak, code, most in summary:
            if code == 0 and wall > 0:
                self.tables[name] = {"wall": round(wall, 2), "cpu": round(cpu, 2), "threads": int(threads),
                                     "threads_max": int(most), "peak_private": int(peak),
                                     "base_bytes": int(base_bytes)}
        data = {"format": self.FORMAT, "written": time.strftime("%Y-%m-%d %H:%M:%S"), "engine": engine,
                "tables": self.tables}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + f".{os.getpid()}.tmp")
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=1, sort_keys=True)
            os.replace(tmp, self.path)
        except OSError as error:
            self._log(f"Measured table costs: {self.path} not written ({error})")
            return
        self._log(f"Measured table costs: {len(self.tables)} tables written to {self.path}")


class TableStep:
    """One table of the deck: its name, whether this run runs it, and its body.

    Parameters
    ----------
    name : str
        The table's name (the part report and the log use it).
    enabled : bool
        Whether this run runs the table.
    body : callable
        Runs the table's rules; returns nothing. Outputs go to the report
        declared when it runs.
    own_report : bool
        True for a deck that declares and saves its own report (antenna,
        density); the runner then writes no part for it.
    group : str or None
        Steps of one group run in one worker (see `fuse_groups`).
    outputs : sequence of str
        For a step with its own report: the files it writes, removed when the
        run fails or the step is run again.
    """

    __slots__ = ("name", "enabled", "body", "own_report", "group", "outputs")

    def __init__(self, name, enabled, body, own_report=False, group=None, outputs=()):
        """Keep the step's fields (see the class docstring)."""
        self.name = name
        self.enabled = bool(enabled)
        self.body = body
        self.own_report = own_report
        self.group = group
        self.outputs = tuple(outputs)


class ReleaseStep:
    """A point in deck order where layers no later table uses are released.

    Parameters
    ----------
    body : callable
        Releases the layers; returns nothing.
    group : str or None
        The group it belongs to (see `fuse_groups`).
    """

    __slots__ = ("body", "group")

    def __init__(self, body, group=None):
        """Keep the release body and its group."""
        self.body = body
        self.group = group


def run_serial(steps, group_setup=None):
    """Run every enabled table and every release in deck order, in this process.

    Parameters
    ----------
    steps : list of TableStep or ReleaseStep
        The deck's steps in deck order.
    group_setup : dict, optional
        ``group -> callable``: each group's setup runs once, right before the
        first step of that group (whether or not its tables are enabled: a
        setup decides for itself what this run needs).
    """
    started = set()
    for step in steps:
        if step.group is not None and step.group not in started:
            started.add(step.group)
            setup = (group_setup or {}).get(step.group)
            if setup is not None:
                setup()
        if isinstance(step, ReleaseStep):
            step.body()
        elif step.enabled:
            step.body()


def fuse_groups(steps, group_setup):
    """Replace each run of consecutive steps of one group by ONE table step.

    Parameters
    ----------
    steps : list of TableStep or ReleaseStep
        The deck's steps in deck order.
    group_setup : dict
        ``group -> callable`` run first in the fused step (what only that
        group's tables need).

    Returns
    -------
    list of TableStep or ReleaseStep
        The steps with every group fused, in deck order. A fused step runs
        the group's setup, then its steps in deck order (enabled tables and
        every release), so its part report holds the group's rules in deck
        order. It is enabled when any of its tables is, and named after them.
    """
    fused = []
    index = 0
    while index < len(steps):
        group = steps[index].group
        if group is None:
            fused.append(steps[index])
            index += 1
            continue
        end = index
        while end < len(steps) and steps[end].group == group:
            end += 1
        members = steps[index:end]
        tables = [s for s in members if isinstance(s, TableStep)]
        setup = group_setup.get(group)

        def body(members=members, setup=setup):
            """Run the group's setup, then its steps in deck order."""
            if setup is not None:
                setup()
            run_serial(members)

        names = [s.name for s in tables if s.enabled] or [group]
        fused.append(TableStep("_".join(names), any(s.enabled for s in tables), body))
        index = end
    return fused


# A rule group's step is named "<table>~<its first rule>", or
# "<table>~<first>-<last>" when it holds several rules (`rule_group_name`).
RULE_GROUP_MARK = "~"


def rule_group_name(table, rules):
    """The step name of one rule group of `table` (the part report and the log use it).

    Parameters
    ----------
    table : str
        The table's name.
    rules : sequence of str
        The group's rules, in the table's rule order.

    Returns
    -------
    str
        ``<table>~<rule>`` for one rule, ``<table>~<first>-<last>`` for
        several.
    """
    label = rules[0] if len(rules) == 1 else f"{rules[0]}-{rules[-1]}"
    return f"{table}{RULE_GROUP_MARK}{label}"


def split_rule_groups(steps, rule_groups, group_setup=None):
    """Replace each enabled table that has rule groups by ONE table step per group.

    A long table is often a sequence of independent rules; split into groups,
    each group runs in a worker of its own, side by side with the others, so
    the table no longer bounds the run by the sum of its rules. Only for
    ``--table_jobs`` above 1 (`ParallelTables`); a serial run runs every
    table whole.

    Parameters
    ----------
    steps : list of TableStep or ReleaseStep
        The deck's steps in deck order (before `fuse_groups`).
    rule_groups : dict
        ``table name -> sequence of rule-name sequences``: the table's rules,
        in its own rule order, cut into CONSECUTIVE groups. The table's body
        must take ``rules=`` (a collection of rule names: run only those).
    group_setup : dict, optional
        ``table name -> callable`` run first in each of that table's group
        steps: what the table's rules read that the shared setup does not
        hold (each group derives it for itself).

    Returns
    -------
    list of TableStep or ReleaseStep
        The steps with every split table replaced by its group steps, in
        group order at the table's place in deck order -- so the part
        reports, merged in deck order, keep the table's rule order. A group
        step calls the table's body with ``rules=<its group>``; it belongs
        to no group, so `fuse_groups` leaves it in a worker of its own while
        the rest of a deck group the table was in is still fused. A disabled
        table, a table with fewer than two groups and a step with its own
        report stay as they are. Cost: O(steps + groups).
    """
    split = []
    for step in steps:
        groups = (rule_groups.get(step.name)
                  if isinstance(step, TableStep) and step.enabled and not step.own_report
                  else None)
        if not groups or len(groups) < 2:
            split.append(step)
            continue
        setup = (group_setup or {}).get(step.name)
        for rules in groups:
            rules = tuple(rules)

            def body(table_body=step.body, rules=rules, setup=setup):
                """Run the table's group setup, then its body on this group's rules only."""
                if setup is not None:
                    setup()
                table_body(rules=rules)

            split.append(TableStep(rule_group_name(step.name, rules), True, body))
    return split


# ------------------------------------------------------------------ run files
def part_report_path(report, index, name):
    """The part report of the table at deck position `index` of `report`'s run.

    Parameters
    ----------
    report : str
        The main report's path.
    index : int
        The table's position in the deck's steps.
    name : str
        The table's name.

    Returns
    -------
    str
        ``<report stem>.part<index:03d>_<name><report suffix>``, beside it.
    """
    stem = Path(report)
    return str(stem.with_name(f"{stem.stem}.part{index:03d}_{name}{stem.suffix}"))


def discard_outputs(paths):
    """Remove reports and the spill files their writers left beside them.

    Parameters
    ----------
    paths : iterable of str or Path
        Reports (or part lists). For each, the file and every
        ``<file>.items.<n>.tmp`` beside it -- the items a report writer
        spills while it runs, which a killed writer leaves -- are removed;
        a missing one is skipped.
    """
    for path in paths:
        path = Path(path)
        spills = path.parent.glob(f"{glob.escape(path.name)}.items.*.tmp")
        for victim in (path, *spills):
            try:
                victim.unlink()
            except FileNotFoundError:
                pass


def discard_stale_run(reports):
    """Before a run: remove what an earlier run of these reports left in the directory.

    Parameters
    ----------
    reports : iterable of str
        The reports this run writes. For each: the report itself (this run
        writes it again), its part list, every part report named after it,
        and their spill files.

    Notes
    -----
    An earlier run that was killed -- or whose check process outlived its
    runner -- can leave a part list and parts. Read by a later run of the same
    report name, they would replace its own report with the earlier run's
    results; so a run removes them before it writes anything, and run_drc.py
    reads a part list only when it carries its own run's id.
    """
    for report in reports:
        report = Path(report)
        pattern = (f"{glob.escape(report.stem)}.part[0-9][0-9][0-9]_*"
                   f"{glob.escape(report.suffix)}")
        # A part's spill is looked for on its own too: a worker killed mid-table
        # leaves the spill of a part report that was never written.
        discard_outputs([report, f"{report}.parts", *report.parent.glob(pattern),
                         *report.parent.glob(f"{pattern}.items.*.tmp")])


def write_part_list(report, run_id, parts):
    """Write `<report>.parts`: the run's id, then the part reports in deck order.

    Parameters
    ----------
    report : str
        The main report's path.
    run_id : str
        The run's id; run_drc.py merges the list only into the run it names.
    parts : list of str
        The part reports, in deck order.
    """
    listing = Path(f"{report}.parts")
    temporary = listing.with_name(listing.name + ".writing")
    temporary.write_text(
        PART_LIST_HEADER + run_id + "\n" + "".join(f"{part}\n" for part in parts),
        encoding="utf-8")
    os.replace(temporary, listing)


# --------------------------------------------------------------------- memory
_PAGE_BYTES = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096


def _engine_version():
    """The installed engine's version, for the measured costs' record ("" when unknown)."""
    try:
        import davinci

        return str(getattr(davinci, "__version__", ""))
    except Exception:  # noqa: BLE001 -- a record detail, never a reason to fail the run
        return ""


def _process_memory(pid):
    """Proportional and private resident bytes of one process.

    Parameters
    ----------
    pid : int
        The process.

    Returns
    -------
    (int, int) or None
        (Pss, Private_Clean + Private_Dirty) in bytes; None when the process
        is gone or the file cannot be read. Pss splits every shared page
        between its sharers, so the Pss of all processes of the run adds up to
        the memory the run holds; the private bytes are what a worker added on
        top of the shared setup. The read walks the process's page tables, so
        it is the exact but costly reading (`_anonymous_bytes` is the cheap
        one).
    """
    pss = private = 0
    try:
        with open(f"/proc/{pid}/smaps_rollup", encoding="ascii") as rollup:
            for line in rollup:
                if line.startswith("Pss:"):
                    pss = int(line.split()[1]) << 10
                elif line.startswith(("Private_Clean:", "Private_Dirty:")):
                    private += int(line.split()[1]) << 10
    except (OSError, ValueError):
        return None
    return pss, private


def _statm(pid):
    """(resident, anonymous resident) bytes of one process, from its page counters.

    Returns
    -------
    (int, int) or None
        None when the process is gone. O(1): the kernel keeps the counters,
        no page table is walked.
    """
    try:
        with open(f"/proc/{pid}/statm", encoding="ascii") as statm:
            fields = statm.read().split()
    except OSError:
        return None
    resident, file_and_shmem = int(fields[1]), int(fields[2])
    return resident * _PAGE_BYTES, (resident - file_and_shmem) * _PAGE_BYTES


def _anonymous_bytes(pid):
    """Anonymous resident bytes of one process (cheap; see `_statm`), or None."""
    counters = _statm(pid)
    return None if counters is None else counters[1]


def _free_bytes():
    """Memory this process may still take: the host's available memory, within its cgroup's allowance.

    Returns
    -------
    int
        ``MemAvailable`` from /proc/meminfo, lowered to the cgroup v2
        allowance (``memory.max - memory.current``) when the process runs
        in a box that has one.
    """
    free = 0
    try:
        with open("/proc/meminfo", encoding="ascii") as meminfo:
            for line in meminfo:
                if line.startswith("MemAvailable:"):
                    free = int(line.split()[1]) << 10
                    break
    except OSError:
        pass
    try:
        with open("/proc/self/cgroup", encoding="ascii") as cgroup:
            box = "/sys/fs/cgroup" + cgroup.read().rsplit(":", 1)[-1].strip()
        with open(f"{box}/memory.max", encoding="ascii") as limit:
            limit = limit.read().strip()
        if limit != "max":
            with open(f"{box}/memory.current", encoding="ascii") as current:
                free = min(free, max(0, int(limit) - int(current.read())))
    except (OSError, ValueError):
        pass
    return free


def _die_with_parent(parent_pid):
    """In a forked worker: be killed when the thread that forked it ends.

    Parameters
    ----------
    parent_pid : int
        The forking process; if it is already gone, the worker leaves now.

    Notes
    -----
    Linux's parent-death signal (prctl PR_SET_PDEATHSIG) is sent when the
    FORKING THREAD ends -- here the forker thread, which lives until the last
    worker has been reaped, or the whole process, however it ends (a kill by
    signal or a memory cap included).
    """
    try:
        ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        return
    if os.getppid() != parent_pid:
        os._exit(1)


class _Forker:
    """A thread that only forks: the workers are started from it, never from the caller.

    Notes
    -----
    THE OPENMP RUNTIME KEEPS ITS WORKER TEAM PER CALLING THREAD. A child
    forked from a thread that has run parallel regions -- the main thread,
    after the shared setup -- inherits that team's record but none of its
    threads, and its first parallel region waits for them forever (measured:
    every worker hung, on a futex). This thread never runs a parallel region,
    so a child forked from it -- where it is the only thread -- starts a new
    team. It lives for the whole parallel phase, which is also what the
    workers' parent-death signal is tied to (`_die_with_parent`).

    THE CHILD STARTS WITH THIS THREAD'S thread-local and context-variable
    state, not the main thread's: every ``threading.local`` and ContextVar
    the engine keeps (the running command's scope, the graph program being
    recorded, the "accelerated" switch, ...) is at its default in the worker.
    That is correct because the main thread is outside every command whenever
    it asks for a fork (it is blocked in `fork`, between tables), so its own
    values are the defaults too; the layers a table uses carry their own
    state, not a thread's.
    """

    def __init__(self):
        """Start the thread; it waits for fork requests."""
        self._requests = queue.SimpleQueue()
        self._replies = queue.SimpleQueue()
        self._parent = os.getpid()
        self._thread = threading.Thread(target=self._loop, name="table-forker", daemon=True)
        self._thread.start()

    def _loop(self):
        """Fork once per request; in the child, run the request (it never returns)."""
        while True:
            child_main = self._requests.get()
            if child_main is None:
                return
            pid = os.fork()
            if pid == 0:
                _die_with_parent(self._parent)
                child_main()
                os._exit(1)
            self._replies.put(pid)

    def fork(self, child_main):
        """Fork a worker that runs `child_main` (which must end the process); return its pid."""
        self._requests.put(child_main)
        return self._replies.get()

    def close(self):
        """End the thread (after the last worker is reaped)."""
        self._requests.put(None)
        self._thread.join()


class _WorkerGrant:
    """A worker's thread share and memory room, in a page shared with it: the parent writes, the worker reads.

    Notes
    -----
    Made in the parent BEFORE the worker is forked, as an anonymous shared
    mapping, so the worker inherits the same page: a value the parent writes
    is what the worker reads next, with no pipe or file between them. One
    page per worker, released when the parent has reaped it.

    Layout: bytes 0-3 the thread share; bytes 8-15 the room (bytes the
    worker may add to the run) and bytes 16-23 a second copy of it. The room
    is written copy by copy and read back only when both copies agree, so a
    reading taken while the parent writes is never a mix of two values: it
    returns the previous room (the caller keeps it) instead.
    """

    __slots__ = ("_page",)

    def __init__(self, threads, room=0):
        """Map the page; write the starting share `threads` (a positive int) and `room` (bytes)."""
        self._page = mmap.mmap(-1, mmap.PAGESIZE)
        self.write(threads)
        self.write_room(room)

    def write(self, threads):
        """Set the thread share (parent side)."""
        self._page[:4] = int(threads).to_bytes(4, "little")

    def read(self):
        """The thread share now (worker side)."""
        return int.from_bytes(self._page[:4], "little")

    def write_room(self, room):
        """Set the room in bytes (parent side): the first copy, then the second."""
        value = int(room).to_bytes(8, "little")
        self._page[8:16] = value
        self._page[16:24] = value

    def read_room(self):
        """The room in bytes now (worker side), or None while the parent is writing it."""
        first, second = self._page[8:16], self._page[16:24]
        return int.from_bytes(first, "little") if first == second else None

    def close(self):
        """Unmap the page (parent side, once the worker is reaped)."""
        self._page.close()


class _Worker:
    """A running table: its step, process, thread share, memory readings and state."""

    __slots__ = ("index", "step", "pid", "threads", "start_threads", "peak_threads", "grant",
                 "started", "estimate", "room", "start_room", "alone", "counts_private",
                 "outputs", "pss", "private", "peak_private", "anon_mark", "growth", "paused",
                 "stopped")

    def __init__(self, index, step, pid, threads, estimate, room, alone, counts_private,
                 outputs, grant=None):
        """Record a worker that was just forked.

        `counts_private` says whether its engine ceiling follows its private
        bytes (`ParallelTables._keep_engine_ceiling`) or stays at its resident
        size at the fork + `room`. `grant` is the page its thread share and
        room are written to (`_WorkerGrant`), or None when both are fixed.
        """
        self.index = index
        self.step = step
        self.pid = pid
        # The share now (raised as other workers end), the one it started
        # with, and the largest it had.
        self.threads = threads
        self.start_threads = threads
        self.peak_threads = threads
        self.grant = grant
        self.started = time.perf_counter()
        # The estimate and the room grow when the worker is given memory
        # others freed (`ParallelTables._share_room`); the room it started
        # with is kept for the log.
        self.estimate = estimate
        self.room = room
        self.start_room = room
        self.alone = alone
        self.counts_private = counts_private
        self.outputs = outputs
        # At the last exact reading: Pss and private bytes, and the cheap
        # anonymous counter then (None until the worker's first reading).
        self.pss = 0
        self.private = 0
        self.peak_private = 0
        self.anon_mark = None
        # What the cheap counter grew since the exact reading.
        self.growth = 0
        self.paused = False
        # Stopped by the parent to keep the run under its ceiling (re-run).
        self.stopped = False

    def holds(self):
        """Bytes of the run this worker accounts for now (Pss + growth since the exact reading)."""
        return self.pss + self.growth

    def holds_private(self):
        """Private bytes it holds now, as far as the readings tell."""
        return self.private + self.growth


class ParallelTables:
    """Forks a worker per table after the shared setup and collects their part reports.

    Parameters
    ----------
    jobs : int
        At most this many tables run at once (> 1).
    max_threads : int
        The run's thread ceiling, shared between the running workers.
    max_memory_gb : float or None
        The run's memory ceiling. None: the default ceiling, the shared
        setup plus half the memory free when the tables start (see Notes).
    part_report : callable
        ``part_report(index, name) -> path`` of a table's part report.
    start_worker : callable
        ``start_worker(threads, report_path, max_memory_bytes) -> report or
        None`` runs first in a new worker: it applies the worker's thread
        share and memory ceiling (bytes of the worker's own resident size,
        for the engine's guard) and declares the part report (none for a deck
        with its own report); the runner saves what it returns once the table
        is done.
    cost : dict
        ``name -> (work, parallelism, memory)`` per table: its CPU time
        (relative; it orders the tables, biggest first), the CPUs it keeps
        busy when given many (its thread demand), and its working set as a
        fraction of the shared setup's memory (its estimate before any table
        has finished). A name that is missing gets the median work and
        memory given and a parallelism of 2.
    logger : logging.Logger
        The deck's logger.
    engine_ceiling : callable, optional
        ``engine_ceiling(max_memory_bytes)`` sets the engine's memory ceiling
        in a worker; the worker calls it as it runs to keep its private
        growth inside its room (`_keep_engine_ceiling`). None: the ceiling
        `start_worker` set stays as it is.
    set_threads : callable, optional
        ``set_threads(threads)`` sets the engine's thread count in a worker,
        from a thread of the worker that is not running the table; the
        engine must read it at its next command. Given, a running worker's
        share can be raised (THREADS below). None: every worker keeps the
        share it started with.
    in_process : bool, optional
        Run the tables in this process instead of forking workers (see SMALL
        RUNS below). The deck decides it from what its design holds; the
        runner does not guess. Default False.

    Notes
    -----
    SMALL RUNS. Forking pays only when there is work to spread. With
    `in_process` the run runs its steps in THIS process, one after another
    in deck order, each with IN_PROCESS_THREADS threads and its own part
    report exactly as a worker would write it, so the merged report is the
    same file (`_run_in_process`). ONE thread, because one process at the
    run's 12 threads spent 43-82 CPU-s on tiny designs (the engine's
    threads waiting for work a tiny design does not have) and its wall
    time was 2-5x the forked run's; at 1 and 2 threads the CPU time and
    wall time were the same.

    WHO DECIDES. The deck, from its design (ihp_sg13g2.py, SMALL RUNS
    there: the probe's placed points). The runner used to decide from the
    shared setup's Pss (64 MiB), which stood in for the tables' work and
    stopped standing for it once the engine's setup became lazy: 1.2.0's
    setup of FMD_QNC_LNA_2_45 is 47 MiB where 1.1.0's was 262 MiB, so it
    ran its 40 tables serially in 313 s where 1.1.0 forked and finished in
    106 s; 66 of the bench's IHP chips ran 1.2.0 serially and 65 of them
    were slower than 1.1.0 (median 1.52x, up to 3.8x).

    THREADS. A worker starts with the threads its table can use (its
    parallelism, from `cost`) out of what the running workers leave of
    `max_threads`, or every thread when it runs alone. While no queued table
    can start -- none is queued, every job slot is taken, the next one waits
    for memory or must run alone -- the threads no worker holds go to the
    workers still running, one thread at a time to the one with the fewest
    (the oldest first among equals), so the shares of the running workers
    stay within `max_threads` and the last table ends with all of them: a
    long table that started beside others with a small share is no longer
    held to it after they end (measured on OpenTestChip, the antenna deck: 2
    threads for 33 minutes after every other table had ended). Nothing is
    raised while the memory watchdog holds a worker paused (more threads,
    more per-thread scratch, when memory is tightest). When a queued table
    can start but fewer threads are free than it wants (its parallelism, or
    every thread alone) -- a job slot opened after the running workers were
    raised, or a table was queued again -- the raised workers give their
    extra back to their starting shares first, so it starts as it would have
    without the raise. The parent writes the new
    share into a page it shares with the worker (`_WorkerGrant`); a thread in
    the worker reads it every KEEP_SECONDS and hands it to `set_threads`, and
    the engine applies it at its next command -- so a command running when
    the share changes keeps its own count to its end, and a share given
    back is in effect only from the worker's next command: for that moment
    the threads in use can exceed `max_threads` (the shares never do).
    Results do not depend on the thread count. Cost: one page per worker,
    one read per worker per KEEP_SECONDS, O(workers x freed threads) per
    table end.


    THE MEMORY BOUND. The run holds the shared setup S once (the parent's
    pages, which the workers map copy-on-write) plus, per worker, the pages
    it allocated or wrote (its private bytes). With a ceiling C and a reserve
    R = max(C / 16, 256 MiB), three mechanisms keep the run's total -- the Pss
    of the parent and of every worker -- under C:

    1. ADMISSION, ON MEASURED BYTES. A table starts only when the committed
       total plus its own estimate stays under C - 2R. The committed total
       (`_committed`) is the total the run holds now, as read, plus the rest
       of the estimate of every table younger than RAMP_SECONDS (it is still
       building what it holds for its run), plus the LARGEST growth one older
       table may still make (its estimate or its own peak so far, whichever
       is larger, less what it holds) -- one table's transient at a time, not
       the sum of every table's peak: measured on GF180MCU caravels (whole
       deck with antenna and density, caravel_18000abd, 11 GiB ceiling) the
       running tables' peaks summed to 11.1 GiB while they held at most
       6.9 GiB together, and admission by that sum ran the second half of the
       run one table at a time. If two transients do meet, the watchdog (3)
       pauses the younger table. Estimates are a table's measured weight
       times S, scaled by the safety factor -- the MEDIAN over the tables
       measured so far of their peak / weight ratio, never below 1, at most
       MAX_SAFETY -- and for a table that ran before, at least what it held
       then. The median, not the largest ratio: one mis-weighted table (the
       GF180MCU antenna deck at 2.6x its weight on that chip) would otherwise
       inflate every later estimate 2.6-fold, and each large table then fit
       only beside nothing.
    2. A PRIVATE BUDGET PER WORKER. Each worker may add the room the run had
       when it started (C - 2R less the committed total of the others, and
       at least its estimate and R, at most C - S). Since the committed total
       counts what the others hold rather than their peaks, rooms together
       may promise more than C: a room bounds one table that runs away, the
       watchdog (3) bounds the run. Its engine ceiling is kept at its resident
       size + room - its private bytes (`_keep_engine_ceiling`), so the
       engine's guard measures what the worker ADDS to the run -- pages of
       the setup it wrote (copy-on-write) or freed and reused included --
       against its share, and sizes its slabs to it. The room is RAISED as
       the run goes: when a table ends and no queued table can start, the
       memory the committed total leaves under C - 2R goes to the running
       workers' rooms, smallest first (`_share_room`): a room is never
       lowered and never passes C - S, and nothing is raised while a worker
       is paused. A raised room is a permission, not a reservation: the
       worker's estimate stays what it was, so the raise does not hold back
       a table queued later (the watchdog bounds the run). The worker reads its
       room from the page the parent writes it to (`_WorkerGrant`), as it
       reads its thread share (measured on greyhound_09, 54 GB: the antenna
       deck started 15th with a room of 6,062 MiB, kept it after every other
       table had ended, ran out of it 57 minutes in and ran again from the
       start). A table that
       cannot fit its share (the engine refuses, MemoryError) exits with
       RETRY_ALONE_EXIT and runs again from scratch, expected to need twice
       the room it had; the second time it runs alone. A table that runs
       ALONE -- one that fits beside nothing, or one sent there -- gets every
       thread and room C - S (none when no ceiling was given), and nothing
       starts beside it; one that fits beside nothing starts only once no
       queued table that fits is left (`_next_table`). That is less than a serial run's engine has: the
       setup pages the table writes or frees and reuses count against it,
       and the parent keeps layers a serial run has released. So when the
       engine refuses an alone table under that budget, the table runs ONCE
       MORE alone with its private bytes not counted -- its engine ceiling
       fixed at its resident size at the fork + (C - S), as a serial run's
       guard sees it -- and a warning says the run may pass C by what the
       table copied from the setup (exception (a) below). Refused again, the
       table fails the run, as it would fail a serial run.
    3. A WATCHDOG. Every POLL_SECONDS the parent reads every worker's
       anonymous-page counter (O(1) per process) and, every SAMPLE_SECONDS,
       the exact Pss and private bytes. At C - 2R it PAUSES the youngest
       running worker (SIGSTOP: it stops growing), one per poll; below C - 3R
       it resumes the oldest paused one. At C - R, after an exact reading, it
       STOPS the youngest workers (SIGKILL) until the total is back under
       C - 1.5R, and queues their tables again from scratch (a part report is
       rewritten whole); a table stopped (or out of its share) twice runs
       alone. The OLDEST running
       worker is never paused or stopped, so the run always progresses.

    So the total M <= max(C, S + P_max) + G: it stays under C, except (a)
    when ONE table alone needs more than C less the setup -- its engine is
    held to that, but checks it only between slabs, so one command can pass
    it, and a table refused under its private budget runs once more with
    only its resident growth held to it (see 2), so the setup pages it
    copies pass it too; then the run holds the setup and that table (a serial run holds a little less there:
    it has released layers this parent keeps until every earlier table has
    finished) -- and (b) when the running tables together grow by more than
    R between two polls (0.25 s; then by at most that growth G, until the
    next poll acts). Without a ceiling, C defaults to S +
    half of the memory free (host available, within the cgroup's allowance)
    when the tables start. The parent's loop keeps one record per table:
    O(tables) memory; one O(1) /proc read per worker per poll and one page
    table walk per worker per sample.
    """

    POLL_SECONDS = 0.25
    # A worker re-reads its private bytes and resets its engine ceiling this
    # often (`_keep_engine_ceiling`).
    KEEP_SECONDS = 0.5
    # Exact readings (a page-table walk per worker): once a second while the
    # run is near its ceiling or a table waits, else every IDLE_SAMPLE_SECONDS.
    SAMPLE_SECONDS = 1.0
    IDLE_SAMPLE_SECONDS = 5.0
    # The safety factor learns only from tables expected to hold at least
    # this fraction of the setup (a small table's ratio is noise), and stops
    # at MAX_SAFETY (the watchdog, not the estimates, is what bounds the run).
    LEARN_FROM = 1 / 16
    MAX_SAFETY = 3.0
    # For its first RAMP_SECONDS a table is committed at its whole estimate
    # (`_committed`): it is building the layers it holds for the rest of its
    # run, so what it holds says little yet. Measured on the GF180MCU caravel
    # caravel_18000abd: the via tables reach most of their working set 20-30 s
    # after they start; replayed over that chip's measured memory curves,
    # 15 s and 30 s admitted the same tables, 60 s held the big ones back
    # longer.
    RAMP_SECONDS = 30.0
    DEFAULT_PARALLELISM = 2.0
    RESERVE_FRACTION = 1 / 16
    MIN_RESERVE = 256 << 20
    # A table stopped or out of its share this many times runs alone.
    STOPS_BEFORE_ALONE = 2
    # A room raise smaller than this is not made (`_share_room`): it would
    # not change what a table can do, only add a log line.
    MIN_ROOM_RAISE = 64 << 20
    # A run asked to stay in this process (`in_process`) runs each table
    # with IN_PROCESS_THREADS threads (see SMALL RUNS in the class docstring).
    IN_PROCESS_THREADS = 1
    # The admission budget from the measured costs (`_measured_admission_budget`):
    # the smallest at which the simulated run is within ADMISSION_SLACK of the
    # unconstrained one, tried when at least ADMISSION_COVERAGE of the tables
    # were measured on this design.
    ADMISSION_SLACK = 0.02
    ADMISSION_COVERAGE = 0.9

    def __init__(self, *, jobs, max_threads, max_memory_gb, part_report,
                 start_worker, cost, logger, engine_ceiling=None, set_threads=None,
                 in_process=False, measured=None, before_fork=None):
        """Keep the run's limits and hooks (see the class docstring).

        `measured` is a `MeasuredCosts` (or None): the design's costs as the
        last run measured them, read when the run starts and written when it
        ends; a measured table's cost wins over the static `cost` entry.
        `before_fork` (a callable or None) runs once in the parent, just
        before the first worker is forked -- never for an in-process run --
        so what it builds (merged layers every table reads) is part of the
        shared setup every worker inherits.
        """
        self.engine_ceiling = engine_ceiling
        self.measured = measured
        self.before_fork = before_fork
        # Bytes above the setup the measured costs allow for a table to start
        # (`_measured_admission_budget`); None: the ceiling's own line.
        self.admission_budget = None
        self.set_threads = set_threads
        self.in_process = bool(in_process)
        self.jobs = int(jobs)
        self.max_threads = max(1, int(max_threads))
        self.given_ceiling = (None if max_memory_gb is None
                              else int(float(max_memory_gb) * (1 << 30)))
        self.ceiling = self.given_ceiling
        self.reserve = 0
        self.part_report = part_report
        self.start_worker = start_worker
        self.cost = cost
        self.logger = logger
        self.base_bytes = 0
        self.safety = 1.0
        # Per deck index: the largest peak / weight ratio its table showed
        # (`_learn`); the safety factor is their median.
        self.ratios = {}
        self.own_pss = 0
        self.sampled_at = 0.0
        self.peak_total = 0
        self.forker = None
        # Per deck index: times stopped, the least it held, whether it runs
        # alone, whether its private bytes are no longer counted (an alone
        # attempt was refused under that budget; see the class Notes, 2).
        self.stops = {}
        self.known_peak = {}
        self.alone = set()
        self.private_uncounted = set()
        self.events = {"paused": 0, "stopped": 0, "out_of_share": 0, "retried_alone": 0,
                       "alone_uncounted": 0, "threads_raised": 0, "threads_taken_back": 0,
                       "rooms_raised": 0}

    # ------------------------------------------------------------- estimates
    def _cost(self, name):
        """(work, parallelism, memory weight) of a table, see the class docstring.

        A fused group is named after its tables joined by "_"; its cost is
        the sum of their work and memory and the largest parallelism. A rule
        group (`split_rule_groups`) without an entry of its own is costed as
        its whole table.
        """
        if self.measured is not None:
            found = self.measured.cost(name, self.cost.get(name))
            if found is not None:
                # THE ORDER STAYS THE STATIC TABLE'S. Ordered by measured wall (the
                # longest first) every heavy table of a large chip starts at once:
                # on basilisk the parallel phase fell from 532 to 394 s and the peak
                # rose from 84 to 96-105 GiB -- the memory curve is what matters
                # first. The measured thread demand (pin: 2 threads, 371 -> 222 s)
                # and memory estimates stay; a table without a static entry is
                # ordered by its measured wall.
                static = self.cost.get(name)
                return (static[0] if static is not None else found[0], found[1], found[2])
        if name in self.cost:
            return self.cost[name]
        table = name.split(RULE_GROUP_MARK, 1)[0]
        if table != name and table in self.cost:
            return self.cost[table]
        parts = [self.cost[p] for p in name.split("_") if p in self.cost]
        if parts and len(parts) == len(name.split("_")):
            return (sum(p[0] for p in parts), max(p[1] for p in parts),
                    sum(p[2] for p in parts))
        if not self.cost:
            return (1.0, self.DEFAULT_PARALLELISM, 0.0)
        works = sorted(c[0] for c in self.cost.values())
        memories = sorted(c[2] for c in self.cost.values())
        return (works[len(works) // 2], self.DEFAULT_PARALLELISM,
                memories[len(memories) // 2])

    def _estimate(self, index, name):
        """Bytes a table is expected to add on top of the shared setup.

        Its weight times the setup, scaled by the safety factor; for a table
        that was stopped before, at least what it held then.
        """
        guess = int(self._cost(name)[2] * self.base_bytes * self.safety)
        return max(guess, self.known_peak.get(index, 0))

    def _learn(self, worker):
        """Record a table's measured / weighted ratio (running or done) and set the safety factor to their median.

        Only tables weighted at LEARN_FROM of the setup or more count. A
        table's ratio is the largest it showed (attempts of one table share
        it). The factor is the upper median of the ratios, kept within
        [1, MAX_SAFETY]: it follows a change that makes most tables larger
        than weighted (a new engine, a heavier chip), while one table far
        off its weight changes only its own estimate (`known_peak` after a
        stop) and what the run measures it holding. O(tables log tables)
        when a ratio grows, O(1) otherwise.
        """
        weight_bytes = self._cost(worker.step.name)[2] * self.base_bytes
        if weight_bytes <= 0 or weight_bytes < self.base_bytes * self.LEARN_FROM:
            return
        ratio = worker.peak_private / weight_bytes
        if ratio <= self.ratios.get(worker.index, 0.0):
            return
        self.ratios[worker.index] = ratio
        ordered = sorted(self.ratios.values())
        self.safety = min(self.MAX_SAFETY, max(1.0, ordered[len(ordered) // 2]))

    # ---------------------------------------------------------------- memory
    def _total(self, workers):
        """Bytes the run holds now, as far as the readings tell.

        A worker already stopped (killed, not yet reaped) is not counted: its
        pages are being freed, and counting them would stop another.
        """
        return self.own_pss + sum(w.holds() for w in workers.values() if not w.stopped)

    def _committed(self, workers):
        """Bytes admission counts as taken: what the run holds now, plus the growth it still keeps room for.

        Parameters
        ----------
        workers : dict
            The running workers, by pid.

        Returns
        -------
        int
            `_total` (every process's Pss as last read), plus, for each
            worker younger than RAMP_SECONDS, the rest of its estimate
            (estimate - private bytes held, at least 0), plus the LARGEST
            over the older workers of max(estimate, its peak so far) - held:
            the room for one transient at a time. A stopped worker counts
            nothing. See the class Notes, 1. O(workers).
        """
        now = time.perf_counter()
        building = largest = 0
        for worker in workers.values():
            if worker.stopped:
                continue
            held = worker.holds_private()
            if now - worker.started < self.RAMP_SECONDS:
                building += max(0, worker.estimate - held)
            else:
                largest = max(largest, max(worker.estimate, worker.peak_private) - held)
        return self._total(workers) + building + largest

    def _read_exact(self, workers):
        """Take the exact reading of this process and every worker (page-table walks)."""
        self.sampled_at = time.perf_counter()
        own = _process_memory(os.getpid())
        if own is not None:
            self.own_pss = own[0]
        for worker in workers.values():
            exact = _process_memory(worker.pid)
            anonymous = _anonymous_bytes(worker.pid)
            if exact is None or anonymous is None:
                continue
            worker.pss, worker.private = exact
            worker.anon_mark = anonymous
            worker.growth = 0
            worker.peak_private = max(worker.peak_private, worker.private)
            self._learn(worker)

    def _read_fast(self, workers):
        """Update every worker's growth since its exact reading from its anonymous-page counter."""
        for worker in workers.values():
            anonymous = _anonymous_bytes(worker.pid)
            if anonymous is None:
                continue
            if worker.anon_mark is None:
                worker.anon_mark = anonymous
            worker.growth = max(0, anonymous - worker.anon_mark)
            worker.peak_private = max(worker.peak_private, worker.holds_private())

    def _watch(self, workers, waiting):
        """Read the run's memory and, near the ceiling, pause, resume or stop workers.

        Parameters
        ----------
        workers : dict
            The running workers, by pid.
        waiting : bool
            Whether tables are still queued (exact readings then come every
            SAMPLE_SECONDS, for the admission).
        """
        pause_at = self.ceiling - 2 * self.reserve
        near = self._total(workers) >= self.ceiling // 2
        period = self.SAMPLE_SECONDS if (waiting or near) else self.IDLE_SAMPLE_SECONDS
        if time.perf_counter() - self.sampled_at >= period:
            self._read_exact(workers)
        else:
            self._read_fast(workers)
        total = self._total(workers)
        if total >= self.ceiling - self.reserve:
            # Stopping loses work: decide on an exact reading.
            self._read_exact(workers)
            total = self._total(workers)
        self.peak_total = max(self.peak_total, total)
        by_age = sorted(workers.values(), key=lambda w: w.started)
        if not by_age:
            return
        oldest, younger = by_age[0], by_age[1:]
        if oldest.paused:
            self._resume(oldest, total)
        if total >= self.ceiling - self.reserve:
            # Youngest first (the least work lost), down to the middle of the
            # band between pausing and stopping: the paused ones no longer grow.
            for worker in reversed(younger):
                if total < self.ceiling - self.reserve - self.reserve // 2:
                    break
                total -= worker.holds_private()
                self._stop(worker, total)
        elif total >= pause_at:
            running = [w for w in reversed(younger) if not w.paused and not w.stopped]
            if running:
                self._pause(running[0], total)
        elif total < self.ceiling - 3 * self.reserve:
            paused = [w for w in younger if w.paused]
            if paused:
                self._resume(paused[0], total)

    def _signal(self, worker, signum):
        """Send a signal to a worker; False when it is already gone."""
        try:
            os.kill(worker.pid, signum)
        except OSError:
            return False
        return True

    def _pause(self, worker, total):
        """Stop a worker's execution (it keeps its memory but no longer grows)."""
        if self._signal(worker, signal.SIGSTOP):
            worker.paused = True
            self.events["paused"] += 1
            self.logger.info(
                f"Table {worker.step.name}: paused at a run total of "
                f"{total / 2**20:.0f} MiB (ceiling {self.ceiling / 2**20:.0f} MiB)")

    def _resume(self, worker, total):
        """Let a paused worker run again."""
        if self._signal(worker, signal.SIGCONT):
            worker.paused = False
            self.logger.info(
                f"Table {worker.step.name}: resumed at a run total of {total / 2**20:.0f} MiB")

    def _stop(self, worker, total):
        """Kill a worker to bring the run under its ceiling; its table runs again later."""
        if worker.stopped:
            return
        self._signal(worker, signal.SIGKILL)
        worker.stopped = True
        self.events["stopped"] += 1
        self.logger.info(
            f"Table {worker.step.name}: stopped (it held {worker.holds_private() / 2**20:.0f} "
            f"MiB) to keep the run under {self.ceiling / 2**20:.0f} MiB; it runs again "
            f"from the start (run total then about {total / 2**20:.0f} MiB)")

    # ------------------------------------------------------------------ fork
    def _fork(self, index, step, threads, estimate, room, alone, count_private=True):
        """Fork the worker for one table; in the worker, run it and leave.

        `count_private` False: the worker's engine ceiling stays at its
        resident size at the fork + `room` (no `_keep_engine_ceiling`).

        Returns
        -------
        _Worker
            The parent's record of it (its part report or own reports in
            `outputs`).
        """
        report_path = None if step.own_report else self.part_report(index, step.name)
        outputs = step.outputs if step.own_report else (report_path,)
        counts_private = (count_private and room is not None
                          and self.engine_ceiling is not None)
        # Mapped before the fork, so the worker shares the page: its thread
        # share when shares can be raised, its room when its private bytes
        # are counted (only then does a worker read its room as it runs).
        grant = (_WorkerGrant(threads, room or 0)
                 if self.set_threads is not None or counts_private else None)
        sys.stdout.flush()
        sys.stderr.flush()
        pid = self.forker.fork(
            lambda: self._worker_main(step, threads, report_path, room, counts_private,
                                      fallback=not count_private, grant=grant))
        return _Worker(index, step, pid, threads, estimate, room, alone, counts_private,
                       outputs, grant)

    def _worker_main(self, step, threads, report_path, room, counts_private, fallback=False,
                     grant=None):
        """The forked worker: run the table, save its part report, leave (never returns).

        The worker's engine ceiling is its resident size now -- the shared
        setup it maps -- plus `room`, so the engine's guard measures what the
        worker ADDS against its share of the run; with `counts_private` it
        is then kept at resident + room - private (`_keep_engine_ceiling`).
        `fallback` marks the attempt after an alone refusal (logged as such).
        `grant`, when given, is the page the parent writes this worker's
        thread share (`_keep_thread_share`) and room (`_keep_engine_ceiling`)
        to.
        A table that runs out of it (a MemoryError, the engine's refusal
        included) exits with RETRY_ALONE_EXIT; the parent decides whether it
        runs again (`_finish`).
        """
        status = 1
        try:
            counters = None if room is None else _statm(os.getpid())
            ceiling = None if counters is None else counters[0] + room
            writer = self.start_worker(threads, report_path, ceiling)
            if counts_private and ceiling is not None:
                self._keep_engine_ceiling(room, grant)
            if grant is not None and self.set_threads is not None:
                self._keep_thread_share(grant, threads)
            self.logger.info(
                f"Table {step.name}: worker {os.getpid()} started ({threads} threads, room "
                f"{'not limited' if room is None else f'{room / 2**20:.0f} MiB'}"
                f"{', private bytes not counted' if fallback else ''})")
            step.body()
            if writer is not None:
                writer.save()
            status = 0
        except MemoryError:
            self.logger.warning(
                f"Table {step.name} ran out of its memory share in worker "
                f"{os.getpid()}:\n" + traceback.format_exc())
            status = RETRY_ALONE_EXIT
        except BaseException:  # noqa: BLE001 -- reported, then the worker ends
            self.logger.error(
                f"Table {step.name} failed in worker {os.getpid()}:\n"
                + traceback.format_exc())
        finally:
            for stream in (sys.stdout, sys.stderr):
                try:
                    stream.flush()
                except (OSError, ValueError):
                    pass
            for handler in self.logger.handlers:
                handler.flush()
            os._exit(status)

    def _keep_engine_ceiling(self, room, grant=None):
        """In a worker: keep the engine's ceiling at its resident size + its room - its private bytes.

        Parameters
        ----------
        room : int
            Bytes this worker may ADD to the run, when it starts.
        grant : _WorkerGrant, optional
            The page the parent writes the worker's room to when it raises
            it (`_share_room`): read at every reading, so a raised room is in
            force within KEEP_SECONDS. A reading taken while the parent
            writes keeps the room before it; the room is never taken lower
            than the largest one read.

        Notes
        -----
        WHY. The engine's guard compares the process's resident size with
        its ceiling. A forked worker's resident size counts the shared setup
        it maps, but not what it costs the run: a page of the setup the
        worker WRITES (copy-on-write) becomes its own copy without changing
        its resident size, and setup data it frees and reuses is still held
        by the parent. Measured on SRAMBlocksTest_filled (6.0 GB setup): the
        cont worker's resident size never passed 6.1 GB while its private
        bytes reached 4.0 GB -- the run held 10 GB under a 7.5 GiB ceiling
        and the guard saw nothing.

        WHAT. A daemon thread re-reads, every KEEP_SECONDS, the worker's
        private bytes (``smaps_rollup``: what the run would get back if the
        worker ended -- written setup pages and freed-then-reused ones
        included) and its resident size, and sets the engine's ceiling to
        resident + room - private: the guard's headroom (ceiling - resident)
        is then exactly room - private, so the worker's engine refuses to
        grow (a MemoryError: the table is re-run, see `_finish`) once what
        it adds reaches its room. The engine reads its ceiling at every
        check, so a new value is seen at its next slab. Between two readings
        new allocations still count at once (they raise the resident size);
        only copy-on-write lags, by at most KEEP_SECONDS.

        COST. One page-table walk of the worker per KEEP_SECONDS (a few ms
        for a 6 GB setup), one read of the shared page, and one Python thread;
        O(1) memory.
        """
        def keep():
            """Every KEEP_SECONDS: set the engine ceiling to resident + room - private (never returns)."""
            pid = os.getpid()
            granted = room
            while True:
                time.sleep(self.KEEP_SECONDS)
                if grant is not None:
                    granted = max(granted, grant.read_room() or 0)
                counters = _statm(pid)
                exact = _process_memory(pid)
                if counters is None or exact is None:
                    continue
                self.engine_ceiling(max(counters[0] - exact[1] + granted, _PAGE_BYTES))

        threading.Thread(target=keep, name="engine-ceiling", daemon=True).start()

    def _keep_thread_share(self, grant, start_threads):
        """In a worker: apply the thread share the parent writes to `grant`, every KEEP_SECONDS.

        Parameters
        ----------
        grant : _WorkerGrant
            The page the parent writes this worker's share to.
        start_threads : int
            The share `start_worker` applied.

        Notes
        -----
        While the share is the one the worker started with, nothing is set.
        Once it differs, `set_threads` is called at EVERY reading, not only
        when it changes: a table body may set the engine's thread count itself
        when it starts (the antenna and density decks set it from their
        switches, which carry the starting share), and the next reading then
        restores the parent's share. Given back to the starting share, it is
        set once more and then left alone. The engine reads its thread count
        at each command, so the new share takes effect at the worker's next
        command. Cost: one read of a shared page per KEEP_SECONDS, one Python
        thread; O(1) memory.
        """
        def keep():
            """Every KEEP_SECONDS: apply the share the parent wrote (never returns)."""
            applied = start_threads
            while True:
                time.sleep(self.KEEP_SECONDS)
                share = grant.read()
                if share >= 1 and (share != start_threads or applied != share):
                    self.set_threads(share)
                    applied = share

        threading.Thread(target=keep, name="thread-share", daemon=True).start()

    def _set_share(self, worker, threads, verb):
        """Write a worker's new thread share to its page and log it (parent side)."""
        self.logger.info(
            f"Table {worker.step.name}: threads {verb} from {worker.threads} to {threads}")
        worker.threads = threads
        worker.peak_threads = max(worker.peak_threads, threads)
        worker.grant.write(threads)

    def _give_back(self, workers):
        """Return every raised worker to its starting share (parent side).

        The parent counts the returned threads as free at once; a worker's
        command already running keeps its raised count to its end (plus up to
        KEEP_SECONDS), so the threads in real use can briefly exceed
        `max_threads` after a give-back. O(workers).
        """
        for worker in workers.values():
            if worker.threads > worker.start_threads and not worker.stopped:
                self.events["threads_taken_back"] += 1
                self._set_share(worker, worker.start_threads, "given back")

    def _share_threads(self, pending, workers):
        """Hand the threads no worker holds to the running ones, while no queued table can start.

        Parameters
        ----------
        pending : list
            The tables not yet started (or queued again).
        workers : dict
            The running workers, by pid.

        Notes
        -----
        When a pending table could start now but for threads (a job slot is
        open and its memory fits: `_next_table`), the threads are its own: a
        worker whose share was raised gives the extra back (to its starting
        share), and nothing is raised. While the memory watchdog holds a
        worker paused nothing is raised either: the run is then within two
        reserves of its ceiling, and more threads mean more per-thread scratch
        in the engine. Otherwise -- no table pending, or none that may start
        before a running one ends (every job slot is taken, it waits for
        memory, or it must run alone, and then it takes every thread) -- the
        free threads (`max_threads` less the shares of every worker not yet
        reaped) are given one at a time to the running worker with the fewest
        threads, the oldest first among equals -- water-filling, so the
        running workers' shares even out and never add up past `max_threads`.
        When a job slot then opens, `_try_start` takes the extra back before
        the next table starts short of its parallelism. See the class Notes,
        THREADS. O(workers x free threads + pending).
        """
        if self.set_threads is None:
            return
        if self._next_table(pending, workers) is not None:
            self._give_back(workers)
            return
        free = self.max_threads - sum(w.threads for w in workers.values())
        if free < 1 or any(w.paused for w in workers.values()):
            return
        receivers = [w for w in workers.values() if not w.stopped]
        if not receivers:
            return
        shares = {w.pid: w.threads for w in receivers}
        for _ in range(free):
            fewest = min(receivers, key=lambda w: (shares[w.pid], w.started))
            shares[fewest.pid] += 1
        for worker in receivers:
            if shares[worker.pid] != worker.threads:
                self.events["threads_raised"] += 1
                self._set_share(worker, shares[worker.pid], "raised")

    def _share_room(self, pending, workers):
        """Hand the memory the committed total leaves free to the running workers' rooms, while no queued table can start.

        Parameters
        ----------
        pending : list
            The tables not yet started (or queued again).
        workers : dict
            The running workers, by pid.

        Notes
        -----
        Called after a table has ended, once nothing more can start. The
        free memory is what admission sees as not taken: F = (C - 2R) -
        `_committed`. It goes to the workers whose engine follows their
        private bytes (not an alone worker -- its room is already all the
        ceiling leaves above the setup -- nor a stopped one), by
        water-filling their ROOMS: the smallest rooms are raised together to
        one level L, the largest L for which the growth the raise permits
        beyond each worker's floor (the larger of its estimate and what it
        holds) adds up to at most F; a room already at or above L is left
        alone. So:

        * the raise is a PERMISSION, not a reservation: the worker's
          estimate stays as it was, so the committed total -- and with it
          the admission of a table queued later -- does not change. Measured
          on the GF180MCU caravel caravel_18000abd (whole deck, 11 GiB): a
          raise reserved this way made the via1 table's estimate 8.5 GiB
          while it held 1.0 GiB, and no queued table could start until via1
          ended. Where the permissions meet, the watchdog pauses and if need
          be stops the youngest worker;
        * L is at most C - S, what an alone table gets; a room is never
          lowered (the worker never loses memory it may already hold);
        * nothing is raised while the watchdog holds a worker paused (the run
          is then within two reserves of its ceiling), nor while a queued
          table could start (`_next_table`): freed memory goes to a table
          that is waiting before it goes to the running ones.

        The parent writes the new room into the worker's page
        (`_WorkerGrant`); the worker's ceiling keeper reads it within
        KEEP_SECONDS. O(workers x 64) per table end (a bisection on L).
        """
        if self.engine_ceiling is None:
            return
        if any(w.paused for w in workers.values()):
            return
        if self._next_table(pending, workers) is not None:
            return
        receivers = [w for w in workers.values()
                     if w.counts_private and not w.alone and not w.stopped
                     and w.room is not None and w.grant is not None]
        if not receivers:
            return
        # The pages the ended worker shared are now counted to the others
        # (Pss): take the exact reading before handing anything out.
        self._read_exact(workers)
        committed = self._committed(workers)
        free = self.ceiling - 2 * self.reserve - committed
        if free < self.MIN_ROOM_RAISE:
            return
        cap = max(0, self.ceiling - self.base_bytes)
        floor = {w.pid: max(w.estimate, w.holds_private()) for w in receivers}

        def added(level):
            """The growth beyond the receivers' floors that raising every room below `level` to it permits."""
            return sum(max(0, level - floor[w.pid]) for w in receivers if w.room < level)

        low, high = min(w.room for w in receivers), cap
        if high <= low:
            return
        while high - low > 1:
            middle = (low + high) // 2
            if added(middle) <= free:
                low = middle
            else:
                high = middle
        if added(high) <= free:
            low = high
        if low - min(w.room for w in receivers) < self.MIN_ROOM_RAISE:
            return
        for worker in receivers:
            if worker.room < low:
                self.events["rooms_raised"] += 1
                self.logger.info(
                    f"Table {worker.step.name}: room raised from "
                    f"{worker.room / 2**20:.0f} to {low / 2**20:.0f} MiB (it holds "
                    f"{worker.holds_private() / 2**20:.0f} MiB; run committed at "
                    f"{committed / 2**20:.0f} MiB, tables start below "
                    f"{(self.ceiling - 2 * self.reserve) / 2**20:.0f} MiB)")
                worker.room = low
                worker.grant.write_room(low)

    # ------------------------------------------------------------------- run
    def _admission_line(self):
        """Bytes the run may hold for a table to start: the ceiling less two reserves, or the measured costs' lower line."""
        line = self.ceiling - 2 * self.reserve
        if self.admission_budget is not None:
            line = min(line, self.base_bytes + self.admission_budget)
        return line

    def _measured_admission_budget(self, pending):
        """Bytes above the setup the run may hold for a table to start, from the design's measured costs; or None.

        Parameters
        ----------
        pending : list of (int, TableStep)
            The tables in the order they start.

        Returns
        -------
        int or None
            The smallest budget at which a simulated run of the measured
            tables -- each holding its measured peak for its measured wall,
            wanting its measured threads, started in `pending`'s order when
            a thread, a job slot and the budget allow it -- is within
            ADMISSION_SLACK of the run with no budget; None when fewer than
            ADMISSION_COVERAGE of the tables were measured on this design
            (the static weights are too rough to space the starts by), or the
            budget would be no lower than the ceiling's own admission line.

        Notes
        -----
        WHY. Ordered by measured wall (the longest first) the heavy tables
        of a large chip all start at once and the run's peak is their sum:
        on basilisk the measured order took the run from 654 to 494 s and
        its peak from 84 to 96 GiB. The tables not on the critical path have
        slack; spacing their starts under this budget spends it instead of
        memory. The model holds every table at its peak for its whole life,
        so the real run stays under the budget it picks. O(budgets x tables^2).
        """
        if self.measured is None or not pending:
            return None
        rows = []
        for _index, step in pending:
            found = self.measured.cost(step.name)
            if found is None:
                continue
            wall, cpus, weight = found
            rows.append((max(wall, 1e-3), max(1, math.ceil(cpus)), max(0, int(weight * self.base_bytes))))
        if len(rows) < self.ADMISSION_COVERAGE * len(pending) or not rows:
            return None
        peaks = [r[2] for r in rows]
        total, largest = sum(peaks), max(peaks)
        if total <= 0:
            return None

        def makespan(budget):
            waiting = list(rows)
            running = []  # (end, threads, peak)
            now, free, held = 0.0, self.max_threads, 0
            while waiting or running:
                started = False
                for row in list(waiting):
                    if len(running) >= self.jobs or free < 1:
                        break
                    wall, wanted, peak = row
                    if running and held + peak > budget:
                        continue
                    got = min(free, wanted)
                    running.append((now + wall, got, peak))
                    free -= got
                    held += peak
                    waiting.remove(row)
                    started = True
                if started:
                    continue
                running.sort()
                end, got, peak = running.pop(0)
                now, free, held = end, free + got, held - peak
            return now

        free_run = makespan(total)
        allowed = free_run * (1 + self.ADMISSION_SLACK)
        chosen = total
        steps = 32
        for k in range(steps, -1, -1):  # from the sum down to the largest single peak
            candidate = largest + (total - largest) * k // steps
            if makespan(candidate) <= allowed:
                chosen = candidate
            else:
                break
        if chosen >= self.ceiling - 2 * self.reserve - self.base_bytes:
            return None
        self.logger.info(
            f"Admission budget from the measured costs: {chosen / 2**20:.0f} MiB above the setup "
            f"(the measured peaks sum to {total / 2**20:.0f} MiB, the largest is {largest / 2**20:.0f} MiB; "
            f"the simulated run takes {makespan(chosen):.0f} s against {free_run:.0f} s with no budget)")
        return chosen

    def _next_table(self, pending, workers):
        """The table that would start now if a thread were free: job slot and memory decide.

        Returns
        -------
        (int, int, bool, int) or None
            (its position in `pending`, its estimate, whether it runs alone,
            the committed bytes of the running tables, `_committed`); None
            when no table may start now, whatever the threads.
        """
        if not pending or len(workers) >= self.jobs:
            return None
        if any(w.alone or w.paused for w in workers.values()):
            return None
        pause_at = self._admission_line()
        others = self._committed(workers)
        if any(index in self.alone for index, _ in pending):
            # A table that must run alone waits for the running ones to end,
            # and nothing starts beside it.
            if workers:
                return None
            position = next(p for p, (i, _) in enumerate(pending) if i in self.alone)
            index, step = pending[position]
            return position, self._estimate(index, step.name), True, others
        # The first table, in order, whose estimate fits: a big table that
        # must wait for memory does not hold back the small ones behind it
        # (they are short, so the big one is not starved for long).
        for position, (index, step) in enumerate(pending):
            estimate = self._estimate(index, step.name)
            if others + estimate <= pause_at:
                return position, estimate, False, others
        if not workers:
            # Nothing queued fits even beside nothing: the first runs alone --
            # with every thread, as the serial run would give it, and nothing
            # starts beside it. Only then: started first while tables that
            # fit are queued, it would hold every one of them back for its
            # whole run, and alone at the start of a run it has less room
            # than at its end (measured on OpenTestChip, --max_memory_gb=7.5:
            # the antenna deck started first alone was refused at 7.1 GB of
            # private bytes and failed the run; run after the other tables it
            # passed).
            index, step = pending[0]
            return 0, self._estimate(index, step.name), True, others
        return None

    def _try_start(self, pending, workers):
        """Start the next table if threads, a job slot and memory allow it.

        Returns
        -------
        _Worker or None
            The started worker; None when nothing may start now.

        Notes
        -----
        A table starts with what it wants -- every thread when it runs alone,
        else its parallelism -- capped by the free threads. When fewer are
        free because running workers were raised while it waited (for a job
        slot, say), those workers give their extra back first, so the table
        gets what it would have got without the raise.
        """
        chosen = self._next_table(pending, workers)
        if chosen is None:
            return None
        position, estimate, alone, others = chosen
        index, step = pending[position]
        wanted = self.max_threads if alone else max(1, math.ceil(self._cost(step.name)[1]))
        free = self.max_threads - sum(w.threads for w in workers.values())
        if free < wanted:
            self._give_back(workers)
            free = self.max_threads - sum(w.threads for w in workers.values())
        if free < 1:
            return None
        pause_at = self._admission_line()
        if alone:
            threads = self.max_threads
            # What the ceiling leaves above the setup, or no limit when the
            # run was given none.
            room = (None if self.given_ceiling is None
                    else max(0, self.ceiling - self.base_bytes))
        else:
            # At least the reserve: a table estimated at nothing still gets a
            # share its engine can work in (the watchdog's band is R wide);
            # at most what the ceiling leaves above the setup. The room is
            # the ceiling's, not the admission budget's: the budget spaces
            # the starts, it never makes a worker's engine refuse.
            room = min(max(estimate, self.ceiling - 2 * self.reserve - others, self.reserve),
                       max(0, self.ceiling - self.base_bytes))
            threads = min(free, wanted)
        self.logger.info(
            f"Table {step.name}: admitted at a committed total of {others / 2**20:.0f} MiB "
            f"(held {self._total(workers) / 2**20:.0f} MiB) + its estimate "
            f"{estimate / 2**20:.0f} MiB (safety {self.safety:.2f}); tables start below "
            f"{pause_at / 2**20:.0f} MiB")
        worker = self._fork(index, step, threads, estimate, room, alone,
                            count_private=index not in self.private_uncounted)
        pending.pop(position)
        return worker

    def _run_in_process(self, tables, releases, setup_bytes):
        """Run every enabled table in THIS process, in deck order; return the part reports in deck order.

        The small-run path (SMALL RUNS in the class docstring). Each table
        runs as its worker would -- `start_worker` with IN_PROCESS_THREADS
        threads and no memory ceiling of its own, then its body, then its
        part report saved -- so the parts, and the report merged from them,
        are the ones the forked run writes. The releases run at the end, as
        the forking parent runs them.

        Parameters
        ----------
        tables : list of (int, TableStep)
            The enabled tables with their deck index.
        releases : list of (int, ReleaseStep)
            The release steps.
        setup_bytes : int
            The shared setup's Pss (for the log).

        Returns
        -------
        list of str
            The part reports written, in deck order.

        Raises
        ------
        TablesFailed
            When a table raised; every part report and own report written
            so far is removed. The tables after it do not run.
        """
        self.logger.info(
            f"Tables in this process: {len(tables)} tables, one after another, "
            f"{self.IN_PROCESS_THREADS} thread(s) each (the deck's small-run decision); "
            f"shared setup {setup_bytes / 2**20:.0f} MiB")
        parts, written = [], []
        run_started = time.perf_counter()
        for index, step in sorted(tables, key=lambda it: it[0]):
            report_path = None if step.own_report else self.part_report(index, step.name)
            written.extend(step.outputs if step.own_report else (report_path,))
            started = time.perf_counter()
            try:
                writer = self.start_worker(self.IN_PROCESS_THREADS, report_path, None)
                step.body()
                if writer is not None:
                    writer.save()
            except BaseException as failure:
                self.logger.error(f"Table {step.name} failed:\n" + traceback.format_exc())
                discard_outputs(written)
                if not isinstance(failure, Exception):
                    raise
                raise TablesFailed(f"tables failed: {step.name}") from failure
            if report_path is not None:
                parts.append(report_path)
            self.logger.info(f"[PAR] table={step.name} wall={time.perf_counter() - started:.2f} "
                             f"threads={self.IN_PROCESS_THREADS} in_process=1")
        for _, release in releases:
            release.body()
        self.logger.info(f"Tables in this process done in {time.perf_counter() - run_started:.1f} s")
        return parts

    def run(self, steps):
        """Run every enabled table in a forked worker; return the part reports in deck order.

        With `in_process` the tables run in this process instead
        (`_run_in_process`).

        Parameters
        ----------
        steps : list of TableStep or ReleaseStep
            The deck's steps in deck order (groups already fused).

        Returns
        -------
        list of str
            The part reports written, in deck order.

        Raises
        ------
        TablesFailed
            When any table failed (each failure is logged by its worker). The
            running workers are killed at the first failure, and every part
            report and own report the run wrote is removed with its spills.
        """
        tables = [(i, s) for i, s in enumerate(steps)
                  if isinstance(s, TableStep) and s.enabled]
        releases = [(i, s) for i, s in enumerate(steps) if isinstance(s, ReleaseStep)]
        gc.collect()
        setup = _process_memory(os.getpid())
        if setup is None:
            raise TablesFailed("the run's memory cannot be read (/proc/self/smaps_rollup)")
        if self.in_process:
            return self._run_in_process(tables, releases, setup[0])
        if self.before_fork is not None:
            self.before_fork()
        if self.measured is not None:
            self.measured.read()
        # Biggest first (a measured table by its wall, the others by their
        # static work); deck order breaks ties, so the order is deterministic.
        pending = sorted(tables, key=lambda it: (-self._cost(it[1].name)[0], it[0]))
        state = {"done": set(), "parts": {}, "failed": [], "summary": [],
                 "written": set()}
        workers = {}
        # Objects alive now belong to the shared setup: frozen, the workers'
        # garbage collector never writes to their pages (no copy-on-write).
        gc.collect()
        gc.freeze()
        own = _process_memory(os.getpid())
        if own is None:
            raise TablesFailed("the run's memory cannot be read (/proc/self/smaps_rollup)")
        self.base_bytes = self.own_pss = own[0]
        if self.given_ceiling is None:
            self.ceiling = self.base_bytes + _free_bytes() // 2
        self.reserve = max(int(self.ceiling * self.RESERVE_FRACTION), self.MIN_RESERVE)
        self.admission_budget = self._measured_admission_budget(pending)
        self.logger.info(
            f"Parallel tables: {len(tables)} tables, at most {self.jobs} at once, "
            f"{self.max_threads} threads in all; shared setup "
            f"{self.base_bytes / 2**20:.0f} MiB; memory ceiling "
            f"{self.ceiling / 2**20:.0f} MiB "
            f"({'given' if self.given_ceiling is not None else 'default: setup + half the free memory'}), "
            f"tables start below {self._admission_line() / 2**20:.0f} MiB"
            f"{' (the measured costs: a lower budget would cost time)' if self.admission_budget is not None else ''}, "
            f"workers stopped at {(self.ceiling - self.reserve) / 2**20:.0f} MiB")
        run_started = time.perf_counter()
        own_cpu = resource.getrusage(resource.RUSAGE_SELF)
        own_cpu = own_cpu.ru_utime + own_cpu.ru_stime
        self.forker = _Forker()
        # SIGTERM ends this loop through the cleanup below, not abruptly.
        previous = signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(128 + signum))
        try:
            self._schedule(pending, tables, releases, workers, state)
        except BaseException:
            # Interrupted (a signal, an error here): no worker outlives the
            # run, and nothing it wrote is left looking like a result.
            self._kill_all(workers)
            discard_outputs(state["written"])
            raise
        finally:
            signal.signal(signal.SIGTERM, previous)
            self.forker.close()
        if state["failed"]:
            discard_outputs(state["written"])
        else:
            for _, release in releases:
                release.body()
        gc.unfreeze()
        usage = resource.getrusage(resource.RUSAGE_SELF)
        self.logger.info(
            f"Parallel tables done in {time.perf_counter() - run_started:.1f} s; "
            f"this process's CPU meanwhile {usage.ru_utime + usage.ru_stime - own_cpu:.1f} s; "
            f"run total at most {self.peak_total / 2**20:.0f} MiB as read "
            f"(ceiling {self.ceiling / 2**20:.0f} MiB); paused {self.events['paused']}, "
            f"stopped {self.events['stopped']}, out of their share "
            f"{self.events['out_of_share']}, re-run alone {self.events['retried_alone']}, "
            f"re-run alone with private bytes not counted {self.events['alone_uncounted']}; "
            f"thread shares raised {self.events['threads_raised']}, given back "
            f"{self.events['threads_taken_back']}")
        # threads= is the share a table started with, threads_max= the largest
        # it was raised to.
        for name, wall, cpu, threads, peak, code, most in sorted(state["summary"],
                                                                 key=lambda r: -r[1]):
            self.logger.info(
                f"[PAR] table={name} wall={wall:.2f} cpu={cpu:.2f} threads={threads} "
                f"peak_private_mib={peak / 2**20:.0f} base_mib={self.base_bytes / 2**20:.0f} "
                f"exit={code} threads_max={most}")
        if self.measured is not None and not state["failed"]:
            self.measured.write(state["summary"], self.base_bytes, engine=_engine_version())
        if state["failed"]:
            raise TablesFailed(f"tables failed: {', '.join(sorted(state['failed']))}")
        return [state["parts"][i] for i in sorted(state["parts"])]

    def _kill_all(self, workers):
        """Kill every running worker and reap it (so none writes after this returns)."""
        for worker in workers.values():
            self._signal(worker, signal.SIGKILL)
        for pid in list(workers):
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
            if workers[pid].grant is not None:
                workers[pid].grant.close()
            del workers[pid]

    def _reap(self, workers):
        """Collect the workers that ended, waiting on their own pids only.

        Returns
        -------
        list of (_Worker, int, resource.struct_rusage)
            Each ended worker, its exit code (negative: the signal that
            killed it) and its resource usage.
        """
        ended = []
        for pid in list(workers):
            got, status, usage = os.wait4(pid, os.WNOHANG)
            if got == pid:
                worker = workers.pop(pid)
                if worker.grant is not None:
                    worker.grant.close()
                ended.append((worker, os.waitstatus_to_exitcode(status), usage))
        return ended

    def _schedule(self, pending, tables, releases, workers, state):
        """Start tables as limits allow and reap finished workers until all are done.

        Fills `state` (done, parts, failed, summary, written) and empties
        `pending`, `releases` (as far as deck order allows) and `workers`; at
        the first failure it kills the running workers and leaves the rest
        of `pending` unrun.
        """
        freed = False
        while pending or workers:
            worker = self._try_start(pending, workers)
            if worker is not None:
                workers[worker.pid] = worker
                state["written"].update(worker.outputs)
                continue
            # Nothing more starts now: the threads no table takes go to the
            # running workers while no queued table can start, and so does
            # the memory a table that ended left.
            self._share_threads(pending, workers)
            if freed:
                self._share_room(pending, workers)
                freed = False
            ended = self._reap(workers)
            if not ended:
                time.sleep(self.POLL_SECONDS)
                self._watch(workers, bool(pending))
                continue
            for worker, code, usage in ended:
                self._finish(worker, code, usage, pending, state)
            freed = True
            if state["failed"]:
                self._kill_all(workers)
                pending.clear()
                return
            # A release runs once every table before it has FINISHED: a table
            # that is stopped and run again must find the layers it uses.
            while releases and all(i in state["done"] for i, _ in tables if i < releases[0][0]):
                releases.pop(0)[1].body()

    def _finish(self, worker, code, usage, pending, state):
        """Account for one ended worker: done, failed, or queued again.

        Queued again: a stopped worker's table, a table out of its share
        beside others, and an alone table the engine refused while its
        private bytes counted (once, with them not counted). An alone table
        refused with them not counted -- or with no ceiling at all -- fails.
        """
        wall = time.perf_counter() - worker.started
        cpu = usage.ru_utime + usage.ru_stime
        name, index = worker.step.name, worker.index
        self._learn(worker)
        state["summary"].append((name, wall, cpu, worker.start_threads, worker.peak_private, code,
                                 worker.peak_threads))
        shares = (f"{worker.start_threads}" if worker.peak_threads == worker.start_threads
                  else f"{worker.start_threads} raised to {worker.peak_threads}")
        if worker.room is None:
            rooms = "not limited"
        elif worker.room == worker.start_room:
            rooms = f"{worker.room / 2**20:.0f} MiB"
        else:
            rooms = (f"{worker.start_room / 2**20:.0f} MiB raised to "
                     f"{worker.room / 2**20:.0f} MiB")
        self.logger.info(
            f"Table {name}: {'stopped' if worker.stopped else 'done'} in {wall:.1f} s, "
            f"{cpu:.1f} CPU-s ({cpu / max(wall, 1e-9):.2f} CPUs of {shares}), "
            f"peak private {worker.peak_private / 2**20:.0f} MiB (room {rooms}), exit {code}")
        refused = code == RETRY_ALONE_EXIT and not worker.stopped
        # Refused alone while its private bytes counted: once more alone,
        # with the ceiling a serial run's guard has (class Notes, 2).
        uncount = refused and worker.alone and worker.counts_private
        again = worker.stopped or (refused and not worker.alone)
        if uncount:
            discard_outputs(worker.outputs)
            self.private_uncounted.add(index)
            self.alone.add(index)
            self.events["alone_uncounted"] += 1
            self.logger.warning(
                f"Table {name}: refused while running alone within "
                f"{worker.room / 2**20:.0f} MiB of private bytes (pages of the shared "
                f"setup it wrote or freed and reused count against it). It runs once more "
                f"alone with its engine ceiling at its resident size at the start + "
                f"{worker.room / 2**20:.0f} MiB, as a serial run's guard sees it; the run "
                f"may then pass its ceiling of {self.ceiling / 2**20:.0f} MiB by the setup "
                f"pages this table copies.")
            pending.append((index, worker.step))
            pending.sort(key=lambda it: (-self._cost(it[1].name)[0], it[0]))
        elif again:
            # Run from scratch: what this attempt wrote is removed first.
            discard_outputs(worker.outputs)
            self.known_peak[index] = max(self.known_peak.get(index, 0), worker.peak_private)
            # Stopped by the watchdog, or out of its share: the first time it
            # runs again beside others (out of its share: with at least twice
            # the room it had), the second time alone.
            self.stops[index] = self.stops.get(index, 0) + 1
            if code == RETRY_ALONE_EXIT and not worker.stopped:
                self.known_peak[index] = max(self.known_peak[index], 2 * worker.room)
                self.events["out_of_share"] += 1
            if self.stops[index] >= self.STOPS_BEFORE_ALONE:
                self.alone.add(index)
                self.events["retried_alone"] += 1
            pending.append((index, worker.step))
            pending.sort(key=lambda it: (-self._cost(it[1].name)[0], it[0]))
        elif code == 0:
            state["done"].add(index)
            if not worker.step.own_report:
                state["parts"][index] = worker.outputs[0]
        else:
            state["failed"].append(name)
