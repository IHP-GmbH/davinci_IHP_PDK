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

"""What the deck's check scripts share when run_drc.py runs them in ONE process.

run_drc.py starts a single check process per run: the main deck
(ihp_sg13g2.py), and in the same interpreter the antenna and density decks
when the run asks for them. That saves, per run, a second and third
`import davinci`, a second and third read of the layout, and two
interpreter teardowns. The helpers below are what makes that work:

* `open_layout` -- the layout is opened once per process and handed to
  every deck that asks for the same file and top cell;
* `read_once` -- each layer of it is read once per process, and the decks
  share the handle;
* the top cell is settled HERE, by the read the check needs anyway, so the
  runner no longer starts a probe process to learn it (`TOPCELL_TOKEN`,
  `announce_topcell`);
* `apply_run_mode` -- `--run_mode` reaches the engine's own setting;
* `auto_setup` -- the deck's auto setup: the engine plans the run (tables
  at once, threads, memory, devices) and the plan wins over the values
  given; the engine's device setting is the run's `--device`;
* `finish_process` -- ends the process once every report and log is
  complete, without the slow interpreter teardown;
* `rule_selected` -- a table whose rules were split into rule groups runs
  only the group it was asked for.

Every script still runs on its own exactly as before: with no shared
layout registered, `open_layout` simply reads.
"""

from __future__ import annotations

import atexit
import logging
import os
import sys

# Written into a --report / --log path by run_drc.py when the top cell is not
# known before the read; replaced by the top cell's name in the check process.
TOPCELL_TOKEN = "{topcell}"

# The one layout of this process: (input path, requested top cell, layout).
_shared_layout = None

# The layers read from the shared layout: (reader, layer, datatype) -> handle.
_read_handles = {}

# Whether this process already told run_drc.py its top cell (announce_topcell).
_topcell_announced = False


def case_insensitive_glob(glob):
    """Expand each letter into a case-insensitive glob character class.

    Parameters
    ----------
    glob : str
        Label pattern. ``*`` and ``?`` retain their wildcard meanings;
        an opening bracket is escaped to match a literal bracket.

    Returns
    -------
    str
        Pattern with each letter replaced by its upper/lowercase pair.
        No wildcard is added, so a device name still matches a whole label.
    """
    out = []
    for ch in glob:
        if ch.isalpha():
            out.append(f"[{ch.upper()}{ch.lower()}]")
        elif ch == "[":
            out.append("[[]")
        else:
            out.append(ch)
    return "".join(out)


def apply_run_mode(davinci, run_mode, logger):
    """Hand --run_mode to the engine, which decides whether it can honour it.

    Parameters
    ----------
    davinci : module
        The imported engine package.
    run_mode : str or None
        "deep" or "flat" as given on the command line; None leaves the
        engine's default.
    logger : logging.Logger
        The deck's logger, for the refusal.

    Notes
    -----
    The hierarchical engine accepts "deep" and REFUSES "flat" in its own
    setter (NotImplementedError, saying why); an engine whose settings accept
    the value takes it. The refusal ends the run before the layout is read,
    with exit status 2, because a switch that is silently dropped tells the
    user a run mode was used that was not.
    """
    if run_mode is None:
        return
    try:
        davinci.settings.mode = run_mode
    except (NotImplementedError, ValueError) as refusal:
        logger.error(f"--run_mode={run_mode} is not supported by this engine: {refusal}")
        sys.exit(2)


# THE DECK'S AUTO SETUP: the default, also spelled --auto; no switch turns it
# off. The engine plans the run from the machine (davinci.machine.plan_run):
# the rule tables run at once, the threads they share, the memory their
# admission keeps the measured peaks under (never an OOM), and the devices;
# and the engine's device setting is the run's --device ("auto" unless given).
# A --table_jobs, --max_threads or --max_memory_gb given on the command line is
# accepted, so callers keep working, but the plan is what runs: the run's
# [PLAN] line names each value the plan overrides, and the device. (The device
# setting "auto" is the engine's own word for letting each command take the
# GPU where it is measured to pay; "gpu" asks for it, "cpu" keeps the host;
# the deck's auto setup is this whole plan, of which that setting is one part.)


def auto_setup(davinci, logger, tables=0, given=(), device=None):
    """Plan this run from the machine (the deck's auto setup); return the plan.

    Called once, by the process the runner started: the main deck, or the
    antenna or density deck run alone. A table worker keeps the share the
    plan gives it, and a deck run inside the main deck's process keeps the
    main deck's plan.

    Parameters
    ----------
    davinci : module
        The imported engine package.
    logger : logging.Logger
        The deck's logger; the plan's one ``[PLAN]`` line goes to it.
    tables : int
        The run's rule tables (0: as many as the threads).
    given : sequence of (str, object)
        The values given on the command line that the plan overrides, as
        ``(option, value)``; a value of None was not given.
    device : str or None
        The run's ``--device``: ``"auto"``, ``"gpu"`` or ``"cpu"``, set as
        the engine's device setting here and, through ``DAVINCI_DEVICE``,
        in every process this one starts; None (not given) is ``"auto"``,
        and names a setting found otherwise as overridden.

    Returns
    -------
    dict or None
        The engine's plan: ``tables`` (at once), ``threads`` (the run's
        ceiling, shared among them), ``memory_bytes`` (the admission
        budget), the GPU, the NPUs and ``line``. The engine's ``threads``,
        ``max_memory_gb`` and ``device`` settings are set from it. None
        when the engine has no planner (a release before 1.4.0): the run
        then takes the values given, as it always did.
    """
    overridden = [f"{option}={value}" for option, value in given if value is not None]
    if device is None and davinci.settings.device != "auto":
        overridden.append(f"device={davinci.settings.device}")
    device = device or "auto"
    davinci.settings.device = device
    os.environ["DAVINCI_DEVICE"] = device  # the setting of every process this one starts
    try:
        from davinci import machine
    except ImportError:
        return None
    plan_run = getattr(machine, "plan_run", None)
    if plan_run is None:
        return None
    # Every resource on auto: what this process may use (its affinity, a cgroup
    # quota, the memory measured now), never a ceiling given to the run.
    plan = plan_run(int(tables), max_threads=0, max_memory_gb=0.0)
    plan.setdefault("threads", plan["tables"] * plan["threads_per_table"])
    davinci.settings.threads = int(plan["threads"])
    if plan["memory_bytes"] > 0:  # 0: the engine could not measure the memory
        davinci.settings.max_memory_gb = plan["memory_bytes"] / 2**30
    logger.info(plan["line"] + f" device={device}"
                + (f"; overridden: {', '.join(overridden)}" if overridden else ""))
    return plan


def open_layout(davinci, input_path, topcell, logger):
    """Open the layout once per process and return it with its top cell's name.

    Parameters
    ----------
    davinci : module
        The imported engine package.
    input_path : str
        The layout file.
    topcell : str or None
        The top cell asked for; None lets the engine settle it from the file
        (the cell nothing references).
    logger : logging.Logger
        The deck's logger, for a layout with no usable top cell.

    Returns
    -------
    (layout, str)
        The opened layout and the name of the top cell it was opened on.

    Notes
    -----
    A second call for the same file and the same requested top cell -- the
    antenna or density deck after the main deck, in one run -- gets the SAME
    layout object back: the engine reads layers lazily and keeps them, so the
    later decks reuse the reads already made. Any other request opens anew.
    A layout without a single top cell ends this process with exit status 1
    (run_drc.py then exits with status 2: nothing was checked).
    """
    global _shared_layout
    key = (str(input_path), None if topcell is None else str(topcell))
    if _shared_layout is not None and _shared_layout[:2] == key:
        layout = _shared_layout[2]
    else:
        try:
            layout = (
                davinci.Layout(key[0], top_cell=key[1])
                if key[1]
                else davinci.Layout(key[0])
            )
        except RuntimeError as refusal:
            logger.error(f"{refusal} Please specify one using --topcell.")
            sys.exit(1)
        _shared_layout = (key[0], key[1], layout)
    name = key[1] or getattr(layout, "top_cell", None)
    if not name:
        logger.error("No topcell found in layout. Invalid or empty GDS/OAS file?")
        sys.exit(1)
    return layout, str(name)


def read_once(layout, reader, layer, datatype):
    """Read a layer of the shared layout once per process; later decks get the same handle.

    Parameters
    ----------
    layout : Layout
        The layout to read from.
    reader : str
        The layout method: "read_layer" (polygons) or "read_labels" (texts).
    layer, datatype : int
        The GDS layer and datatype.

    Returns
    -------
    Layer
        The handle; for the shared layout, the one the first deck to ask for
        this layer received.

    Notes
    -----
    ONE READ PER LAYER PER PROCESS. The hierarchical engine refuses to read
    a layer a second time from one layout (two handles on the same arrays),
    and a read layer cannot be released (`forget()` leaves an owning layer
    live). So the antenna and density decks, running after the main deck on
    its layout, use the main deck's handles; that is also what keeps the
    geometry in memory once instead of once per deck. Read layers are never
    changed in place by a deck -- every command answers a new layer -- so a
    handle is safe to share. A layout other than the shared one is read
    directly, uncached.
    """
    if _shared_layout is None or layout is not _shared_layout[2]:
        return getattr(layout, reader)(layer, datatype)
    key = (reader, int(layer), int(datatype))
    handle = _read_handles.get(key)
    if handle is None:
        handle = getattr(layout, reader)(layer, datatype)
        _read_handles[key] = handle
    return handle


#: The engine's heap module, looked up once per process: Python does not cache a
#: failed import, so an engine without the module would be searched for it again
#: at every rule.
_ENGINE_HEAP = {}


def _engine_heap():
    """The engine's heap module, or None on an engine that has none.

    Returns
    -------
    module or None
        ``davinci.heap`` when the installed engine provides it.

    Notes
    -----
    THE DECK ALSO RUNS ON ENGINES WITHOUT IT, among them the archived flat
    engine that deep runs are measured against. The trims only hand freed
    memory back to the system, so on such an engine they are skipped rather
    than failing the run.
    """
    if "module" not in _ENGINE_HEAP:
        try:
            from davinci import heap
        except ImportError:
            heap = None
        _ENGINE_HEAP["module"] = heap
    return _ENGINE_HEAP["module"]


class _RuleBoundaryTrim(logging.Filter):
    """Hand the heap a finished rule freed back to the system, at the next rule's start.

    Notes
    -----
    THE DECK OWNS THE RULE BOUNDARY: every rule opens with its `Executing rule`
    line, and the engine has no notion of a rule. glibc keeps what a rule's
    transients freed in its arenas, so without a trim the resident size at a
    rule's start carries the previous rules' freed heap.

    A trim walks every free chunk (130-160 ms on a fragmented heap of ~1e5
    chunks, measured on the server), so it does not run at every one of the
    ~600 rules: it runs when the process grew by `_TRIM_GROWTH` since the last
    trim (`davinci.heap.release_freed_heap`), and unconditionally every
    `_TRIM_EVERY`-th rule, which also returns what a released layer freed
    without the process growing. On an engine without `davinci.heap` the
    filter does nothing.
    """

    _TRIM_GROWTH = 64 << 20
    _TRIM_EVERY = 16

    def __init__(self):
        """Start counting rules from zero."""
        super().__init__()
        self.rules = 0

    def filter(self, record):
        """Trim at a rule's opening line; never drop the record.

        Parameters
        ----------
        record : logging.LogRecord
            Any record the deck's logger handles.

        Returns
        -------
        bool
            Always True.
        """
        message = record.msg
        if isinstance(message, str) and message.startswith("Executing rule"):
            heap = _engine_heap()
            if heap is not None:
                self.rules += 1
                floor = 0 if self.rules % self._TRIM_EVERY == 0 else self._TRIM_GROWTH
                heap.release_freed_heap(floor)
        return True


#: One filter per process: the main deck re-creates its logger once the log
#: path is known, and the count runs on across both.
rule_boundary_trim = _RuleBoundaryTrim()


def log_heap_trims(logger):
    """Write what the heap trims of this process did.

    Parameters
    ----------
    logger : logging.Logger
        Where the line goes.
    """
    heap = _engine_heap()
    if heap is None:
        logger.info("Heap trims: none (this engine has no davinci.heap)")
        return
    stats = heap.trim_stats()
    logger.info(
        f"Heap trims: {stats['trims']} trims, "
        f"{stats['released'] / 2**20:.0f} MiB handed back "
        f"in {stats['seconds']:.2f} s"
    )


def rule_selected(rules, name):
    """Whether a table body runs rule `name`.

    Parameters
    ----------
    rules : collection of str or None
        The rules the body was asked for: None runs every rule of the table
        (a serial run, or a table that is not split); otherwise only the
        named ones (one RULE GROUP of the table, run in a worker of its own;
        see rule_decks/table_runner.py, `split_rule_groups`).
    name : str
        The rule's name, as its ``output`` names it.

    Returns
    -------
    bool
    """
    return rules is None or name in rules


def resolve_path(path, topcell):
    """Return `path` with TOPCELL_TOKEN replaced by the top cell's name.

    Parameters
    ----------
    path : str or None
        A report or log path, possibly holding TOPCELL_TOKEN.
    topcell : str
        The settled top cell.

    Returns
    -------
    str or None
        The concrete path; None stays None.
    """
    if path is None:
        return None
    return str(path).replace(TOPCELL_TOKEN, topcell)


def announce_topcell(fd, topcell):
    """Tell run_drc.py which top cell the read settled, through the pipe it passed.

    Parameters
    ----------
    fd : int or None
        The write end of run_drc.py's pipe (`--topcell_fd`); None when the
        script was started some other way.
    topcell : str
        The settled top cell.

    Notes
    -----
    Written once, as one short line (far below the pipe's buffer, so it never
    blocks), and the descriptor is closed at once so no process started later
    can hold the pipe open and keep the runner from seeing its end.

    ONCE PER PROCESS. The antenna and density decks that follow the main deck
    in the same process receive the same switches, `--topcell_fd` included;
    by then that descriptor number is closed and may already name another
    open file (a log), which a second write would corrupt and close.
    """
    global _topcell_announced
    if fd is None or _topcell_announced:
        return
    _topcell_announced = True
    with os.fdopen(int(fd), "w", encoding="utf-8") as pipe:
        pipe.write(topcell + "\n")


def finish_process(exit_code=0):
    """End the check process once its reports and logs are complete.

    Parameters
    ----------
    exit_code : int
        The process's exit status.

    Notes
    -----
    Call it only after every report's `save()` has returned. It runs the
    exit handlers the engine registered (the C++ route's call summary is one),
    flushes the standard streams and closes every log handler, then leaves
    with `os._exit`, skipping the interpreter teardown, which produces
    nothing.
    """
    atexit._run_exitfuncs()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError):
            pass
    logging.shutdown()
    os._exit(exit_code)
