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

"""The IHP SG13G2 deck's check process: entry point and table dispatcher.

run_drc.py starts it as ``python3 ihp_sg13g2.py --input <layout> --report
<report> --log <log> --tables "<names>" ...`` (the switches `run_drc.py`
builds; a user runs run_drc.py, not this script). Run as a script, it is a
module with side effects, top to bottom:

1. parse the switches, hand ``--run_mode`` to the engine
   (`run_support.apply_run_mode`: a refused mode exits with status 2) and
   open the layout, which settles the top cell (a layout with several tops
   and no ``--topcell`` exits with status 1) and reports it to run_drc.py;
2. plan the run -- the deck's auto setup (`run_support.auto_setup`): the
   engine decides the tables run at once and the threads and memory they
   share, the engine's device setting is the run's ``--device``, and a
   ``--table_jobs``, ``--max_threads`` or
   ``--max_memory_gb`` given is named in the ``[PLAN]`` line, not used --
   then set the engine's thread and memory ceilings, load the rule values
   (`get_drc_values`), and derive the layers the tables share;
3. register every table as a STEP in deck order (``@_table``), with release
   steps that drop layers no later table uses (``@_release``);
4. run the steps: serially in this process when the plan runs one table at
   a time (`table_runner.run_serial`), then the antenna and density decks
   the run asked for, in this process on the same layout
   (`_run_followup_decks`); or, when it runs more, in forked workers
   (`_run_tables_in_workers`), the antenna and density decks among them;
5. leave through `run_support.finish_process`: status 0, or 2 when a table
   failed in a worker. A table that raises in a serial run ends the process
   with Python's status 1. run_drc.py turns any non-zero status into its own
   exit status 2.

The rule modules under ``rule_decks/`` import ``layout`` and ``logger`` from
this module (it registers itself as ``ihp_sg13g2`` even when run as
``__main__``). `RULE_GROUPS` and `TABLE_COST` steer the parallel run.
"""

from __future__ import annotations

import argparse
import json
import math
import logging
import os
import platform
import sys
import time
import uuid
from pathlib import Path

import davinci
from davinci.report import report as davinci_report


from rule_decks.logging_utils import memory_formatter
from rule_decks.perf_logging import layer_count
from rule_decks.run_support import case_insensitive_glob
from rule_decks import process
from rule_decks import run_support
from rule_decks import table_runner

# Register this module under its package name so the generated rule decks can do
# `from ihp_sg13g2 import layout, logger` even when the file is run as __main__.
sys.modules.setdefault("ihp_sg13g2", sys.modules[__name__])


# ================================================
# ------------------ ARGUMENTS -------------------
# ================================================
_FLAG_ARGS = (
    "density",
    "density_only",
    "maximal",
    "no_angle",
    "no_beol",
    "no_feol",
    "no_forbidden",
    "no_offgrid",
    "no_pin",
    "no_recommended",
    "precheck_drc",
)
_VALUE_ARGS = (
    "antenna_log",
    "antenna_report",
    "density_log",
    "density_report",
    # The engine's device setting for this run: auto, gpu or cpu (run_drc.py's
    # --device; the plan names it).
    "device",
    "drc_json",
    "drc_json_default",
    "input",
    "log",
    "python_version",
    "report",
    # The run's id, written into the part list (--table_jobs above 1) so
    # run_drc.py merges only its own run's parts.
    "run_id",
    "tables",
    "topcell",
    "topcell_fd",
)


def _positive_int(value):
    """Parse a strictly positive integer resource ceiling."""
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return parsed


def _positive_float(value):
    """Parse a strictly positive finite resource ceiling."""
    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a finite value greater than 0")
    return parsed


def _non_negative_int(value):
    """Parse an integer of 0 or more."""
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return parsed


def _parse_args(argv=None) -> argparse.Namespace:
    """Parse the switches run_drc.py passes (unknown ones are ignored); return the namespace."""
    parser = argparse.ArgumentParser(description="Run converted Davinci rule deck.")
    for name in _VALUE_ARGS:
        parser.add_argument(f"--{name}", default=None)
    parser.add_argument(
        "--max_threads",
        "--thr",
        "--density_thr",
        "--threads",
        dest="max_threads",
        type=_positive_int,
        default=None,
    )
    parser.add_argument(
        "--max_memory_gb", type=_positive_float, default=None
    )
    # How many tables run at once (rule_decks/table_runner.py; 1 runs them
    # one after another in this process): the deck's auto setup decides it
    # (`run_support.auto_setup`), and a value given here is named as
    # overridden; it is used only by an engine without the planner.
    parser.add_argument("--table_jobs", type=_positive_int, default=None)
    # With --table_jobs above 1: a design of at most this many placed points
    # (the probe's count at open) runs its tables in this process instead of
    # forking (SMALL RUNS below); None keeps SMALL_RUN_PLACED_POINTS, 0
    # always forks.
    parser.add_argument("--small_run_points", type=_non_negative_int, default=None)
    # Handed to the engine's own setting (run_support.apply_run_mode), which
    # accepts or refuses it; an engine with no flat mode refuses "flat".
    parser.add_argument("--run_mode", choices=("deep", "flat"), default=None)
    # The process to check (rule_decks/process.py).
    parser.add_argument(
        "--process", choices=sorted(process.PROCESSES), default=process.SG13G2.name
    )
    for name in _FLAG_ARGS:
        parser.add_argument(f"--{name}", action="store_true")
    args, _unknown = parser.parse_known_args(argv)
    if args.python_version is None:
        args.python_version = f"Davinci/Python {platform.python_version()}"
    return args


def _setup_logger(log_path: object) -> logging.Logger:
    """The deck's logger: stdout, plus `log_path` when given, in the memory-stamped format."""
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False
    if run_support.rule_boundary_trim not in logger.filters:
        logger.addFilter(run_support.rule_boundary_trim)

    formatter = memory_formatter()
    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    logger.addHandler(stdout_handler)

    if log_path:
        path = Path(str(log_path))
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


_args = _parse_args()
PROCESS = process.select(_args.process)
drc_json = _args.drc_json
drc_json_default = _args.drc_json_default
input_path = _args.input
log = _args.log
max_memory_gb = (
    None if _args.max_memory_gb is None else max(1.5, _args.max_memory_gb)
)
max_threads = None if _args.max_threads is None else max(1, _args.max_threads)
table_jobs = _args.table_jobs or 1
python_version = _args.python_version
report = _args.report
tables = _args.tables
topcell = _args.topcell
no_angle = _args.no_angle
no_beol = _args.no_beol
no_feol = _args.no_feol
no_forbidden = _args.no_forbidden
no_offgrid = _args.no_offgrid
no_pin = _args.no_pin
no_recommended = _args.no_recommended
precheck_drc = _args.precheck_drc

exec_start_time = time.time()

# ================================================
# ----------------- FILE SETUP -------------------
# ================================================
# THE READ COMES BEFORE THE LOG FILE: when run_drc.py was not given a top
# cell, this read is what settles it, and the report and log names carry it
# (run_support.TOPCELL_TOKEN). The read is lazy -- layers load on first use
# -- so moving it ahead of the first log line moves no work. Until the log
# file exists, a refusal is written to stdout only.
logger = _setup_logger(None)
run_support.apply_run_mode(davinci, _args.run_mode, logger)
if input_path:
    layout, topcell = run_support.open_layout(davinci, input_path, topcell, logger)
    log = run_support.resolve_path(log, topcell)
    report = run_support.resolve_path(report, topcell)
    run_support.announce_topcell(_args.topcell_fd, topcell)
    # The netter is built where CONNECTIVITY_RULES is decided, below --
    # a table that runs no net rule must not need the subsystem at all.
    connectivity = None
logger = _setup_logger(log)
logger.info(f"Starting running {PROCESS.label} Davinci DRC runset on {input_path}")
logger.info(f"Python Version for Davinci: {python_version}")
if _args.run_mode:
    logger.info(f"Run mode: {_args.run_mode}")
logger.info("Loading database to memory is complete.")
# THE DECK'S AUTO SETUP (`run_support.auto_setup`): the engine plans the run --
# the tables at once, the threads they share, their memory budget, the device
# setting -- and a --table_jobs, --max_threads or --max_memory_gb given is
# named in the plan's [PLAN] line, not used. The followup decks of a serial
# run get the plan's values (_PLAN_SWITCHES); a table worker gets its share.
_PLAN_SWITCHES = []
_plan = run_support.auto_setup(
    davinci,
    logger,
    given=(
        ("--table_jobs", _args.table_jobs),
        ("--max_threads", _args.max_threads),
        ("--max_memory_gb", _args.max_memory_gb),
    ),
    device=_args.device,
)
if _plan is not None:
    table_jobs = int(_plan["tables"])
    max_threads = int(_plan["threads"])
    _PLAN_SWITCHES = ["--max_threads", str(max_threads)]
    if _plan["memory_bytes"] > 0:  # 0: the engine could not measure the memory
        max_memory_gb = _plan["memory_bytes"] / 2**30
        _PLAN_SWITCHES += ["--max_memory_gb", f"{max_memory_gb:.4f}"]
if table_jobs > 1 and not sys.platform.startswith("linux"):
    # The table workers are forked and watched through /proc (Linux only).
    logger.warning(f"{table_jobs} tables at once need Linux; the tables run one after another")
    table_jobs = 1
# THE DEVICE AND THE FORK (the engine's rule): a process that has opened the GPU cannot hand a
# working device lane to the table workers it forks (the engine refuses the inherited driver), so
# a run whose tables run in workers keeps every command of this process on the host until it has
# forked; each worker restores the run's gpu switch first thing (_start_table_worker). On a
# machine without a GPU this changes nothing.
_GPU_SWITCH = davinci.settings.gpu if table_jobs > 1 else None
if _GPU_SWITCH is not None:
    davinci.settings.gpu = "off"

if report:
    report_path = report
else:
    report_path = str(Path(input_path).parent.resolve() / f"{PROCESS.name}_drc_main.lyrdb")
logger.info(f"{PROCESS.label} Davinci DRC runset output at: {report_path}")
# Nothing an earlier run left under this run's report names -- a part list
# and its parts above all, which would otherwise be merged into this run --
# survives into it. Before any report is declared, so no live file is hit.
table_runner.discard_stale_run(
    path for path in (
        report_path,
        run_support.resolve_path(_args.antenna_report, topcell),
        run_support.resolve_path(_args.density_report, topcell),
    ) if path
)
# With --table_jobs above 1 each table's worker declares its own part report,
# and this process declares one only if no table runs (see
# _run_tables_in_workers).
writer = (
    davinci_report(report_path, layout, description="Main DRC Run Report at")
    if table_jobs <= 1
    else None
)

# ================================================
# ------------------ SWITCHES --------------------
# ================================================
logger.info("Evaluate switches.")
# The serial ceilings. `memory_ceiling_gb` is the engine's deprecated alias of
# `max_memory_gb` (which the table workers set, `_start_table_worker`), and
# `threads` is the engine's pool size, not its `max_threads` ceiling.
if max_threads is not None:
    davinci.settings.threads = int(max_threads)
if max_memory_gb is not None:
    davinci.settings.memory_ceiling_gb = float(max_memory_gb)

TABLES = set((tables or "main").split())
logger.info(f"tables selected: {' '.join(TABLES)}")


FEOL = not no_feol
BEOL = not no_beol
OFFGRID = not no_offgrid
ANGLE = not no_angle
PIN = not no_pin
FORBIDDEN = not no_forbidden
RECOMMENDED = not no_recommended
PRECHECK_DRC = precheck_drc
# The maximal rules (rule_decks/maximal/): the SG13G2 layout rules this deck
# implements beyond the main rule set. Off unless --maximal is given, and
# never part of a precheck run (the foundry's minimal subset).
# Written for SG13G2 only (run_drc.py refuses them for another process).
MAXIMAL = _args.maximal and not PRECHECK_DRC and not PROCESS.is_cmos5l
for _name, _value in (
    ("FEOL", FEOL),
    ("BEOL", BEOL),
    ("OFFGRID", OFFGRID),
    ("ANGLE", ANGLE),
    ("PIN", PIN),
    ("FORBIDDEN", FORBIDDEN),
    ("RECOMMENDED", RECOMMENDED),
    ("Minimum DRC", PRECHECK_DRC),
):
    logger.info(f"{_name} enabled: {_value}")
if MAXIMAL:
    # Logged only when on, so a default run's log is the one it always was.
    logger.info("MAXIMAL enabled: True")

# Connectivity rules are needed for full FEOL runs and for explicit
# nwell/nbulay runs -- the reference's own `conn_tables`, and the same
# condition. NW.b/NW.b1 and NBL.b..NBL.e are all distance checks between
# NETS under a same-net/different-net property constraint, and the
# derivations the netter is fed (pwell, ptap, nactiv, res_mk,
# nbuLay_gen_nbulay) are themselves derived only for those tables -- so
# a wider condition here reaches them as None.
CONN_TABLES = {"nwell", "nbulay"}
CONNECTIVITY_RULES = FEOL or bool(TABLES & CONN_TABLES)
logger.info(f"CONNECTIVITY_RULES enabled: {CONNECTIVITY_RULES}.")

# ================================================
# ------------- LAYERS DEFINITIONS ---------------
# ================================================
# layers_def reads `layout` and `logger` back from this module (registered above),
# and loads individual layers only when their symbols are accessed.
from rule_decks import layers_def as L  # noqa: E402


# ================================================
# -------------------- UTILS --------------------
# ================================================
def get_drc_values(logger):
    """Load the rule values: the default file's, each replaced by the chosen file's when it has one.

    Parameters
    ----------
    logger : logging.Logger
        Logs the files read and every rule the chosen file lacks.

    Returns
    -------
    dict
        Rule name -> value: the ``drc_rules`` object of ``--drc_json_default``
        (``rule_decks/<process>_tech_default.json``) merged with that of
        ``--drc_json`` (run_drc.py's choice), the latter winning.

    Raises
    ------
    RuntimeError
        When a file cannot be read or parsed.
    """
    rule_decks_dir = Path(__file__).resolve().parent / "rule_decks"
    default_json = drc_json_default or str(
        PROCESS.default_json(rule_decks_dir).resolve()
    )
    tech_json = drc_json or str(PROCESS.tech_json(rule_decks_dir).resolve())

    tech_rules = {}
    if tech_json and tech_json != default_json:
        try:
            tech_rules = (
                json.loads(Path(tech_json).read_text(encoding="utf-8")).get("drc_rules")
                or {}
            )
            logger.info(f"Loaded TECH DRC rules values from {tech_json}")
        except Exception as e:
            logger.error(f"Error reading TECH DRC rules from {tech_json}: {e}")
            raise RuntimeError(f"Error reading TECH DRC rules from {tech_json}: {e}")
    try:
        default_rules = (
            json.loads(Path(default_json).read_text(encoding="utf-8")).get("drc_rules")
            or {}
        )
        logger.info(f"Loaded default DRC rules values from {default_json}")
    except Exception as e:
        logger.error(f"Error reading default DRC rules from {default_json}: {e}")
        raise RuntimeError(f"Error reading default DRC rules from {default_json}: {e}")

    # Defaults are the baseline; TECH values override them when provided.
    merged_rules = default_rules | tech_rules
    missing_keys = default_rules.keys() - tech_rules.keys()
    if missing_keys:
        logger.warning(
            "The following rules values were missing in tech json and default values were used:"
        )
        for rule in missing_keys:
            logger.warning(f"  - {rule}")
    return merged_rules


drc_rules = get_drc_values(logger)


# ================================================
# -------------- COMMON DERIVATIONS --------------
# ================================================
# === LAYOUT EXTENT ===
# Upstream's own first line: `CHIP = extent.sized(0.0)`, here. `layout.extent`
# is the reference's extent (decision 349): the chosen top cell's box over
# every layer and text of the layout, read or not, built by probing -- asking
# reads nothing, and no read moves it. It answers a `Box` -- the only thing
# that can state an EMPTY design, which a layer cannot -- and
# `to_polygon_set()` is the step back to geometry.
#
# `CHIP.total_area` was the OLD interface's spelling and does not exist;
# `area()` is this engine's, and it answers exactly, in dbu**2 with the
# scale beside it, so the micron value is taken from it rather than
# divided out here.
#
# THE TABLES THAT USE THE CHIP -- through PWell (_PWELL_TABLES), or directly
# (npnsubstratetie, pad, sealring; FEOL / BEOL enable them in a full run) --
# and the density report have every layer this deck defines read here, once,
# before the tables run, so their workers share the reads (`L.read_all()`);
# any other run (`--table=metal1`, say) reads only the layers its rules use
# and leaves CHIP undefined.
_PWELL_TABLES = {
    "main",
    "pwellblock",
    "gatpoly",
    "cont",
    "psd",
    "npnsubstratetie",
    "latchup",
    "nwell",
    "nbulay",
    "schottkydiode",
    "contbar",
    "via1",
}
_CHIP_TABLES = _PWELL_TABLES | {"pad", "sealring"}
if FEOL or BEOL or TABLES & _CHIP_TABLES or _args.density_report:
    L.read_all()
    CHIP = layout.extent.to_polygon_set().sized(0.0)
    chip_bbox = CHIP.bbox
    chip_area = float(CHIP.area().microns)
    chip_w = float(chip_bbox.width.microns)
    chip_l = float(chip_bbox.height.microns)
    logger.info(f"Total area of the design is {chip_area} um^2.")
    logger.info(f"The design dimensions are {chip_w} µm * {chip_l} µm.")


# Conditionally-derived layers, predefined so they can always be passed to rule decks.
pwell = nactiv = pactiv = ptap = ntap = pact_fet = nact_fet = None
ngate = pgate = nbuLay_gen_nbulay = contbar = cont_sq = None
cu_pillarpad = sbumppad = pad = svaricap = npn_mk = None
npn13g2 = npn13g2l = schottky_nbl_rec = schottky_nbl1 = schottky_nbl1_or_schottky_nw1 = None
nwell_nets = None

# === General Derivations ===
logger.info(f"Starting general {PROCESS.label} derivations.")
# Pwell
if TABLES & _PWELL_TABLES:
    logger.info("Starting Pwell derivations")
    pwell_allowed = CHIP - L.pwell_block
    digisub_gap = L.digisub_drw - L.digisub_drw.sized(-1 / 1000.0)
    pwell = (pwell_allowed - L.nwell_drw) - digisub_gap


def _activ_inside_chip():
    """Whether every Activ shape lies inside CHIP (the die box).

    CHIP is the box of every layer the deck reads (Activ among them), so
    this holds by construction; it is checked on the two boxes (one comparison, no
    geometry) so that `_in_pwell` stays exact if CHIP is ever built another
    way.
    """
    activ_box = L.activ_drw.bbox
    if activ_box.empty:
        return True
    ax0, ay0, ax1, ay1 = activ_box.coords_dbu
    cx0, cy0, cx1, cy1 = chip_bbox.coords_dbu
    return cx0 <= ax0 and cy0 <= ay0 and ax1 <= cx1 and ay1 <= cy1


def _in_pwell(layer):
    """The part of `layer` (a layer derived from Activ) that lies in PWell.

    PWell is CHIP minus pwell_block, nwell_drw and digisub_gap: a single
    polygon that covers the die except the wells, so `layer & pwell`
    intersects every shape of `layer` with one die-sized polygon. For a
    layer inside CHIP the same set is `layer` minus those three, and the
    subtractions only touch the shapes of `layer` that meet them. Returns
    the merged result either way.
    """
    if not ACTIV_INSIDE_CHIP:
        return layer & pwell
    return ((layer - L.pwell_block) - L.nwell_drw) - digisub_gap


ACTIV_INSIDE_CHIP = pwell is not None and _activ_inside_chip()

# nBulay (a forbidden layer of SG13CMOS5L)
if not PROCESS.is_cmos5l and TABLES & {"main", "nbulay", "nwell", "activfiller", "schottkydiode"}:
    nbulay_gen_sized = L.nwell_drw.sized(-1.495).sized(0.495)
    nbuLay_gen = nbulay_gen_sized - L.nbulay_block.join(L.res_drw)
    nbuLay_gen_nbulay = nbuLay_gen.join(L.nbulay_drw)

# n activ
if TABLES & {"main", "pwellblock", "gatpoly", "cont", "latchup", "nwell", "nbulay"}:
    logger.info("Starting n-Activ derivations")
    nactiv = L.activ_drw - L.psd_drw.join(L.nsd_block)

# p activ
if TABLES & {
    "main",
    "pwellblock",
    "gatpoly",
    "cont",
    "npnsubstratetie",
    "latchup",
    "nwell",
    "nbulay",
    "schottkydiode",
    "contbar",
    "via1",
}:
    logger.info("Starting p-Activ derivations")
    pactiv = L.activ_drw & L.psd_drw

# p tap
if TABLES & {
    "main",
    "pwellblock",
    "npnsubstratetie",
    "latchup",
    "nwell",
    "nbulay",
    "schottkydiode",
    "contbar",
    "via1",
}:
    logger.info("Starting ptap derivations")
    ptap = _in_pwell(pactiv)

# n tap
if TABLES & {"main", "nwell", "nbulay"}:
    logger.info("Starting ntap derivations")
    ntap = nactiv & L.nwell_drw

# activ FETs
if TABLES & {"main", "gatpoly", "nwell", "nbulay"}:
    logger.info("Starting pact FET derivations")
    pact_fet = pactiv & L.nwell_drw
if TABLES & {"main", "pwellblock", "gatpoly", "latchup", "nwell", "nbulay", "cont"}:
    logger.info("Starting nact FET derivations")
    nact_fet = _in_pwell(nactiv)

# Gate FETs
if TABLES & {"main", "gatpoly", "nwell", "nbulay"}:
    logger.info("Starting Gate derivations")
    res_mk = L.polyres_drw.join(L.res_drw)
    ngate = nact_fet & L.gatpoly_drw
    pgate = pact_fet & L.gatpoly_drw

# Cont derivations: `_derive_cont_split`, run as the setup of the "cont" group
# (below), not here.

# Pad derivations
if TABLES & {"main", "pad", "solderbump", "copperpillar"}:
    logger.info("Starting pad general derivations")
    top_metal = getattr(L, PROCESS.top_metal)
    cu_pillarpad = L.passiv_pillar & L.dfpad_pillar & top_metal
    sbumppad = L.dfpad_sbump & L.passiv_sbump & top_metal
    pad = L.passiv_drw & L.dfpad_drw & top_metal


# schottky_nbl derivations (no Schottky diode in SG13CMOS5L)
if not PROCESS.is_cmos5l and TABLES & {"main", "schottkydiode", "pwellblock", "contbar"}:
    logger.info("Starting schottky_nbl general derivations")
    schottky_nbl_mk = L.recog_diode & L.thickgateox_drw & L.salblock_drw & L.nsd_block
    schottky_nbl_rec = (L.nbulay_drw - L.nwell_drw).not_outside(schottky_nbl_mk)
    schottky_nbl1 = ptap.holes().covering(schottky_nbl_rec)
    # schottky_nw1: NWell-based Schottky diode recognition
    schottky_nw1_rect = (
        L.nwell_drw.not_outside(L.nsd_block).not_interacting(schottky_nbl_rec)
        & L.recog_diode
    )
    schottky_nw1_sized = schottky_nw1_rect.sized(1.36) & L.thickgateox_drw
    schottky_nw1 = schottky_nw1_sized.interacting(
        L.text_drw.texts(case_insensitive_glob("schottky_nw1"), davinci.as_boxes)
    )
    schottky_nbl1_or_schottky_nw1 = schottky_nbl1.join(schottky_nw1)
    schottky_nw1_rect.forget()
    schottky_nw1_sized.forget()

# SVaricap derivations


if TABLES & {"main", "cont", "nbulay", "nwell"}:
    logger.info("Starting SVaricap general derivations")
    if PROCESS.is_cmos5l:
        # ThickGateOx marks the device in place of nBuLay. It is on every HV
        # device, so the n-Activ term is what keeps the HV PMOS out.
        svaricap_gate = L.gatpoly_drw & nactiv & L.nwell_drw & L.thickgateox_drw
    else:
        svaricap_gate = L.gatpoly_drw & L.nwell_drw & L.nbulay_drw
    # The reference matches the label case-insensitively and interacts the
    # labels themselves; `as_boxes` is its own Texts-to-polygons conversion.
    svaricap_text = L.text_drw.texts(
        case_insensitive_glob("SVaricap"), davinci.as_boxes
    )
    svaricap_recog = L.activ_drw.not_outside(svaricap_gate).interacting(svaricap_text)
    svaricap = L.nwell_drw.not_outside(svaricap_recog)

# HBT derivations (no HBT in SG13CMOS5L)
if not PROCESS.is_cmos5l and TABLES & {"main", "npnsubstratetie", "contbar", "via1"}:
    logger.info("Starting HBT general derivations")
    npn_mk = L.trans_drw & ptap.holes()
if not PROCESS.is_cmos5l and TABLES & {"main", "contbar", "via1"}:
    npn13g2 = npn_mk.interacting(
        L.text_drw.texts(case_insensitive_glob("npn13G2"), davinci.as_boxes)
    ).covering(L.emwind_drw & L.activ_mask & L.nsd_block)
    npn13g2l = npn_mk.interacting(
        L.text_drw.texts(case_insensitive_glob("npn13G2L"), davinci.as_boxes)
    ).covering(L.emwind_drw & L.activ_drw)
    npn13g2v = npn_mk.interacting(
        L.text_drw.texts(case_insensitive_glob("npn13G2V"), davinci.as_boxes)
    ).covering(L.emwihv_drw & L.activ_drw)

# DRC tolerance value
drc_tole = 0.005


# ================================================
# ------------- LAYERS CONNECTIONS ---------------
# ================================================
def _timed_connectivity_layer(name, builder):
    """Build one connection layer with `builder()`, log a [PERF] line for `name`, return the layer."""
    started = time.perf_counter()
    layer = builder()
    elapsed = time.perf_counter() - started
    logger.info(
        f"[PERF] area=connectivity phase=derive operation={name} "
        f"seconds={elapsed:.3f} paths={layer_count(layer)}"
    )
    return layer


def _conductor(drawn, *cuts):
    """`drawn` minus every layer of `cuts`, skipping the cuts that are empty.

    The result only feeds the connectivity, and nets do not depend on how a
    conductor's area is split into shapes: two shapes that overlap or touch
    belong to one net whether or not they are merged first (the extractor
    already takes the drawn Cont, Via and NWell shapes as they are). So with
    every cut empty the drawn layer itself is the conductor, and no merged
    copy of the whole metal layer is built; on most designs the resistor
    and inductor markers are empty or tiny.
    """
    layer = drawn
    for cut in cuts:
        if not cut.is_empty():
            layer = layer - cut
    if layer is drawn:
        _DRAWN_CONDUCTORS.append(drawn)
    return layer


# The drawn layers `_conductor` handed out as conductors themselves; the
# connectivity release must not forget them.
_DRAWN_CONDUCTORS = []


def _build_connectivity():
    """Derive the connection layers, register the connections and extract the NWell nets.

    Only the net-aware tables (nwell, nbulay) use what this builds, and
    _release_connectivity_state drops it after their last use. It is the
    setup of the "connectivity" group: run serially, it is built before the
    group's first step (nwell, the deck's first table); with --table_jobs
    above 1 the worker that runs those tables builds it, so the setup the
    other workers share does not carry it.
    """
    global connectivity, nwell_nets, nwell_ring_niso, nwell_holes, isoPWell
    global pwell_sub, poly_con, metal1_con, metal2_con, metal3_con, metal4_con
    global metal5_con, topmetal1_con, topmetal2_con, mim_via, topvia1_n_cap
    if not CONNECTIVITY_RULES:
        return
    connectivity = layout.connectivity()
    connectivity.cache_rule_pairs(False)
    connectivity_derivations_started = time.perf_counter()
    logger.info(f"Starting {PROCESS.label} DRC connectivity related derivations.")
    # Wells
    if PROCESS.is_cmos5l:
        # No nBuLay, so no isolated PWell.
        nwell_ring_niso = _timed_connectivity_layer(
            "nwell_ring_niso", lambda: L.nwell_drw.with_holes()
        )
        pwell_sub = _timed_connectivity_layer(
            "pwell_sub", lambda: pwell.join(nwell_ring_niso)
        )
    else:
        nwell_ring_niso = _timed_connectivity_layer(
            "nwell_ring_niso", lambda: L.nwell_drw.with_holes() - L.nbulay_drw
        )
        nwell_holes = _timed_connectivity_layer(
            "nwell_holes", lambda: L.nwell_drw.holes() - L.nwell_drw
        )
        isoPWell = _timed_connectivity_layer("isoPWell", lambda: L.nbulay_drw & nwell_holes)
        pwell_sub = _timed_connectivity_layer(
            "pwell_sub", lambda: (pwell - isoPWell).join(nwell_ring_niso)
        )
    # conn layers
    poly_con = _timed_connectivity_layer(
        "poly_con", lambda: _conductor(L.gatpoly_drw, res_mk)
    )
    metal1_con = _timed_connectivity_layer(
        "metal1_con", lambda: _conductor(L.metal1_drw, L.metal1_res)
    )
    metal2_con = _timed_connectivity_layer(
        "metal2_con", lambda: _conductor(L.metal2_drw, L.metal2_res)
    )
    metal3_con = _timed_connectivity_layer(
        "metal3_con", lambda: _conductor(L.metal3_drw, L.metal3_res)
    )
    metal4_con = _timed_connectivity_layer(
        "metal4_con", lambda: _conductor(L.metal4_drw, L.metal4_res)
    )
    if PROCESS.is_cmos5l:
        topmetal1_con = _timed_connectivity_layer(
            "topmetal1_con", lambda: _conductor(L.topmetal1_drw, L.topmetal1_res)
        )
    else:
        metal5_con = _timed_connectivity_layer(
            "metal5_con", lambda: _conductor(L.metal5_drw, L.metal5_res)
        )
        topmetal1_con = _timed_connectivity_layer(
            "topmetal1_con",
            lambda: _conductor(L.topmetal1_drw, L.topmetal1_res, L.ind_drw),
        )
        topmetal2_con = _timed_connectivity_layer(
            "topmetal2_con",
            lambda: _conductor(L.topmetal2_drw, L.topmetal2_res, L.ind_drw),
        )
        # Mimcap
        mim_via = _timed_connectivity_layer(
            "mim_via", lambda: L.vmim_drw.join(L.topvia1_drw) & L.mim_drw
        )
        topvia1_n_cap = _timed_connectivity_layer(
            "topvia1_n_cap", lambda: L.topvia1_drw - mim_via
        )
    logger.info(
        f"[PERF] area=connectivity phase=derive_total "
        f"seconds={time.perf_counter() - connectivity_derivations_started:.3f}"
    )
    logger.info(f"Starting {PROCESS.label} DRC connectivity setup")
    # Inter-layer connections
    connectivity_registration_started = time.perf_counter()
    connectivity.connect(pwell_sub, pwell)
    connectivity.connect(pwell, ptap)
    connectivity.connect(L.nwell_drw, ntap)
    connectivity.connect(L.cont_drw, nactiv)
    connectivity.connect(L.cont_drw, pactiv)
    if not PROCESS.is_cmos5l:
        connectivity.connect(L.nbulay_drw, nbuLay_gen_nbulay)
        connectivity.connect(nbuLay_gen_nbulay, L.nwell_drw)
    connectivity.connect(ntap, L.cont_drw)
    connectivity.connect(ptap, L.cont_drw)
    connectivity.connect(poly_con, L.cont_drw)
    connectivity.connect(nact_fet, L.cont_drw)
    connectivity.connect(pact_fet, L.cont_drw)
    connectivity.connect(L.cont_drw, metal1_con)
    connectivity.connect(metal1_con, L.via1_drw)
    connectivity.connect(L.via1_drw, metal2_con)
    connectivity.connect(metal2_con, L.via2_drw)
    connectivity.connect(L.via2_drw, metal3_con)
    connectivity.connect(metal3_con, L.via3_drw)
    connectivity.connect(L.via3_drw, metal4_con)
    if PROCESS.is_cmos5l:
        connectivity.connect(metal4_con, L.topvia1_drw)
        connectivity.connect(L.topvia1_drw, topmetal1_con)
    else:
        connectivity.connect(metal4_con, L.via4_drw)
        connectivity.connect(L.via4_drw, metal5_con)
        connectivity.connect(metal5_con, topvia1_n_cap)
        connectivity.connect(topvia1_n_cap, topmetal1_con)
        connectivity.connect(topmetal1_con, L.topvia2_drw)
        connectivity.connect(L.topvia2_drw, topmetal2_con)
    logger.info(
        f"[PERF] area=connectivity phase=register_connections "
        f"seconds={time.perf_counter() - connectivity_registration_started:.3f}"
    )
    # nwell nets
    connectivity_nets_started = time.perf_counter()
    nwell_nets = connectivity.nets(L.nwell_drw)
    logger.info(
        f"[PERF] area=connectivity phase=nets operation=nwell "
        f"seconds={time.perf_counter() - connectivity_nets_started:.3f} "
        f"paths={layer_count(nwell_nets)}"
    )


def _derive_cont_split(halves=("contbar", "cont_sq")):
    """Split the Cont layer into its squares (`cont_sq`) and non-squares (`contbar`).

    Only the cont, contbar and schottkydiode tables read the two halves (the
    "cont" group below), and they are by far the largest derived layers on a
    contact-dense design: on SRAMBlocksTest_filled (586,908 Cont shapes read,
    14.7 M contacts once flattened) they take the process from 1.1 to 6.2
    GB. So they are derived as that group's setup: serially just before the
    cont table, and with --table_jobs above 1 in the group's worker -- the
    setup every worker shares does not carry them. With --table_jobs above
    1 the cont table also runs as rule groups (RULE_GROUPS), each in a
    worker of its own: each of those derives only `cont_sq`, and the
    group's worker only `contbar` (`halves`).
    """
    global contbar, cont_sq
    want_contbar = "contbar" in halves and (
        FEOL or bool(TABLES & {"contbar", "schottkydiode"}))
    want_cont_sq = "cont_sq" in halves and (FEOL or "cont" in TABLES)
    if not (want_contbar or want_cont_sq):
        return
    logger.info("Starting cont/contbar general derivations")
    cont_nseal = L.cont_drw - L.edgeseal_drw
    # The reference splits the merged Cont two ways: `contbar` is its
    # non-squares and `cont_sq` is `cont_nseal.not(contbar)` -- on a merged
    # layer exactly the squares, so they are read off the same rows.
    if want_contbar:
        contbar = cont_nseal.non_squares()
    if want_cont_sq:
        cont_sq = cont_nseal.squares()
    cont_nseal.forget()


# What a group's tables alone need, built at the group's first step (serially)
# or first thing in the group's worker (--table_jobs above 1).
GROUP_SETUP = {"connectivity": _build_connectivity, "cont": _derive_cont_split}


def _release_connectivity_state():
    """Forget the connection layers and the NWell nets and clear the registered connections (no-op without CONNECTIVITY_RULES)."""
    if not CONNECTIVITY_RULES:
        return

    # A conductor with no cut IS its drawn layer (`_conductor`), which later
    # tables still read: only the derived copies are forgotten.
    drawn = list(_DRAWN_CONDUCTORS)
    _DRAWN_CONDUCTORS.clear()
    for _name in (
        "nwell_nets",
        "nwell_ring_niso",
        "nwell_holes",
        "isoPWell",
        "pwell_sub",
        "poly_con",
        "metal1_con",
        "metal2_con",
        "metal3_con",
        "metal4_con",
        "metal5_con",
        "topmetal1_con",
        "topmetal2_con",
        "mim_via",
        "topvia1_n_cap",
    ):
        _layer = globals().get(_name)
        if _layer is not None:
            if not any(_layer is d for d in drawn):
                _layer.forget()
            globals()[_name] = None

    connectivity.clear_connections()


# ================================================
# ------------ PRE-DEFINED FUNCTIONS -------------
# ================================================
def _rows_with_vertices(layer, at_least=None, exactly=None):
    """Row positions whose ring carries the wanted vertex count.

    `select` takes ROW POSITIONS, not a per-polygon predicate: the
    reference's `select { |polygon| polygon.num_points ... }` runs an
    interpreter callback per row; the engine answers the same test over
    the vertex-count column in C++ (`Layer.rows_with_vertices`).
    """
    return layer.rows_with_vertices(at_least=at_least, exactly=exactly)


def get_circle(polygon_check):
    """Select the polygons of a layer that are drawn circles.

    Parameters
    ----------
    polygon_check : davinci.Layer
        A polygon layer.

    Returns
    -------
    davinci.Layer
        Its polygons with no hole, a square bounding box, a bbox-area /
        area ratio within [1.270, 1.276] (a circle's is 4/pi) and at least
        16 vertices.
    """
    # Circle detection from bbox-area / shape-area ≈ 4/π ≈ 1.2732
    # (Derived from: d^2 / (π * d^2 / 4) = 4/π)
    # Apply the selective native filters before the vertex-count test.
    # Large Manhattan layers contain millions of rectangles, while only a
    # tiny fraction can have a circle-like area ratio.
    maybe_circle = (
        polygon_check.area_ratio(1.270, 1.276).without_holes().bbox_aspect_ratio(1, 1)
    )
    return maybe_circle.select(_rows_with_vertices(maybe_circle, at_least=16))


def get_octagon(polygon_check):
    """Select the polygons of a layer that are regular octagons.

    Parameters
    ----------
    polygon_check : davinci.Layer
        A polygon layer.

    Returns
    -------
    davinci.Layer
        Its polygons with a square bounding box and exactly 8 vertices, of
        which 2 edges are horizontal, 2 vertical and 4 at 44.5-45.5 degrees.
    """
    maybe_oct = polygon_check.bbox_aspect_ratio(1, 1)
    maybe_oct = maybe_oct.select(_rows_with_vertices(maybe_oct, exactly=8))
    h_edges = maybe_oct.to_edges().with_angle(0, True)
    maybe_oct = maybe_oct.interacting(h_edges, 2, 2)
    v_edges = maybe_oct.to_edges().with_angle(90, True)
    maybe_oct = maybe_oct.interacting(v_edges, 2, 2)
    diag_edges = maybe_oct.to_edges().with_angle(44.5, 45.5, True)
    return maybe_oct.interacting(diag_edges, 4, 4)


# ================================================
# ----------------- MAIN RUNSET ------------------
# ================================================
logger.info(f"Starting {PROCESS.label} DRC rules.")
if FEOL:
    logger.info("Running all FEOL rules")
if BEOL:
    logger.info("Running all BEOL rules")
if PIN:
    logger.info("Running all PIN rules")
if FORBIDDEN:
    logger.info("Running all FORBIDDEN rules")

# ================================================
# ------------------- INCLUDES -------------------
# ================================================
# Every table is a STEP, in deck order; a release step drops layers no later
# table uses. rule_decks/table_runner.py runs them: one after another in this
# process (the default), or, with --table_jobs above 1, each table in a worker
# forked after the shared setup above. Steps of one GROUP run in one worker,
# after the group's own setup (GROUP_SETUP): the net-aware tables share
# the connectivity, which no other table needs. With --table_jobs above 1
# the longest tables run as RULE GROUPS, each in a worker of its own
# (RULE_GROUPS, below TABLE_COST); their bodies take ``rules=``.
STEPS = []


def _table(name, enabled, group=None):
    """Register the decorated function as the body of table `name`.

    Parameters
    ----------
    name : str
        The table's name (``--table`` value, part report and log label).
    enabled : bool
        Whether this run runs the table (never, for a table the process
        does not have).
    group : str, optional
        Steps of one group run in one worker after the group's setup
        (`GROUP_SETUP`).

    Returns
    -------
    callable
        The decorator; it appends a `table_runner.TableStep` to `STEPS` and
        returns the body unchanged.
    """

    def register(body):
        """Append the table's step to STEPS; return `body`."""
        runs = enabled and name not in PROCESS.tables_off
        STEPS.append(table_runner.TableStep(name, runs, body, group=group))
        return body

    return register


def _release(body):
    """Register a release at this point of deck order."""
    STEPS.append(table_runner.ReleaseStep(body))
    return body


def _release_in(group):
    """Register a release at this point of deck order, inside `group`."""

    def register(body):
        """Append the release step to STEPS; return `body`."""
        STEPS.append(table_runner.ReleaseStep(body, group=group))
        return body

    return register


def _run_maximal(module_name, **layers):
    """Run the maximal rules of one rule group, when --maximal is on.

    Parameters
    ----------
    module_name : str
        The module under ``rule_decks/maximal/`` that holds the group's
        maximal rules (``m5_1_nwell`` for 5.1 NWell).
    **layers
        What the module's ``run`` takes beside ``drc_rules`` and ``logger``:
        layers this process already derived, ``rules=`` for a split table.

    Returns
    -------
    None
        Without --maximal (or in a precheck run) nothing is imported or run,
        so a default run is the run it was before these rules existed.
    """
    if not MAXIMAL:
        return
    import importlib

    module = importlib.import_module(f"rule_decks.maximal.{module_name}")
    module.run(drc_rules=drc_rules, logger=logger, **layers)


def _runs_main_rules(rules, table):
    """Whether a split table's body must run its main-deck module for `rules`.

    None (the whole table) does; a rule group made only of the table's
    maximal rules (`MAXIMAL_RULE_GROUPS`) does not, so its worker runs
    nothing of the main module.
    """
    if rules is None:
        return True
    maximal = {rule for group in MAXIMAL_RULE_GROUPS.get(table, ()) for rule in group}
    return any(rule not in maximal for rule in rules)


@_table("nwell", FEOL or "nwell" in TABLES, group="connectivity")
def _run_nwell():
    """Run the nwell table (rule_decks/feol/r5_1_nwell.py)."""
    from rule_decks.feol import r5_1_nwell

    r5_1_nwell.run(
        CONNECTIVITY_RULES=CONNECTIVITY_RULES,
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
        nwell_nets=nwell_nets,
        ptap=ptap,
        pwell=pwell,
        svaricap=svaricap,
    )
    _run_maximal("m5_1_nwell")


@_release_in("connectivity")
def _release_after_nwell():
    """Release the connectivity state after nwell when no nbulay table follows it."""
    if (FEOL or "nwell" in TABLES) and not (FEOL or "nbulay" in TABLES):
        _release_connectivity_state()


@_table("pwellblock", FEOL or "pwellblock" in TABLES, group="connectivity")
def _run_pwellblock():
    """Run the pwellblock table (rule_decks/feol/r5_2_pwellblock.py)."""
    from rule_decks.feol import r5_2_pwellblock

    r5_2_pwellblock.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
        nact_fet=nact_fet,
        ptap=ptap,
        schottky_nbl1=schottky_nbl1,
    )
    _run_maximal("m5_2_pwellblock")


@_table("nbulay", FEOL or "nbulay" in TABLES, group="connectivity")
def _run_nbulay():
    """Run the nbulay table (rule_decks/feol/r5_3_nbulay.py)."""
    from rule_decks.feol import r5_3_nbulay

    r5_3_nbulay.run(
        CONNECTIVITY_RULES=CONNECTIVITY_RULES,
        PRECHECK_DRC=PRECHECK_DRC,
        connectivity=connectivity,
        drc_rules=drc_rules,
        logger=logger,
        nactiv=nactiv,
        nbuLay_gen_nbulay=nbuLay_gen_nbulay,
        nwell_nets=nwell_nets,
        ptap=ptap,
        pwell=pwell,
        svaricap=svaricap,
    )
    _run_maximal("m5_3_nbulay")


@_release_in("connectivity")
def _release_after_nbulay():
    """Release the connectivity state after the nbulay table, its last user."""
    if FEOL or "nbulay" in TABLES:
        _release_connectivity_state()


@_table("nbulayblock", MAXIMAL and (FEOL or "nbulayblock" in TABLES))
def _run_nbulayblock():
    """Run the nbulayblock table, maximal rules only (rule_decks/maximal/m5_4_nbulayblock.py)."""
    _run_maximal("m5_4_nbulayblock")


@_table("activ", FEOL or "activ" in TABLES)
def _run_activ():
    """Run the activ table (rule_decks/feol/r5_5_activ.py)."""
    from rule_decks.feol import r5_5_activ

    r5_5_activ.run(drc_rules=drc_rules, logger=logger)
    _run_maximal("m5_5_activ")


@_table("activfiller", FEOL or "activfiller" in TABLES)
def _run_activfiller():
    """Run the activfiller table (rule_decks/feol/r5_6_activfiller.py)."""
    from rule_decks.feol import r5_6_activfiller

    r5_6_activfiller.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m5_6_activfiller")


@_table("thickgateox", FEOL or "thickgateox" in TABLES)
def _run_thickgateox():
    """Run the thickgateox table (rule_decks/feol/r5_7_thickgateox.py)."""
    from rule_decks.feol import r5_7_thickgateox

    r5_7_thickgateox.run(drc_rules=drc_rules, logger=logger)
    _run_maximal("m5_7_thickgateox")


# Run the gatpoly table (rule_decks/feol/r5_8_gatpoly.py); `rules`: None for all, else one
# rule group's rules. A split table's body carries its summary here, not as a docstring:
# testing/check_table_runner.py (9b) reads the body's first lines as written.
@_table("gatpoly", FEOL or "gatpoly" in TABLES)
def _run_gatpoly(rules=None):
    from rule_decks.feol import r5_8_gatpoly

    if _runs_main_rules(rules, "gatpoly"):
        r5_8_gatpoly.run(
            PRECHECK_DRC=PRECHECK_DRC,
            drc_rules=drc_rules,
            logger=logger,
            ngate=ngate,
            pgate=pgate,
            rules=rules,
        )

    _run_maximal("m5_8_gatpoly", rules=rules)


@_release
def _release_gates():
    """Forget the derived ngate and pgate layers after their last table."""
    # The gates' last use. Each is a derived layer of every transistor gate
    # (ngate is 3.6 M rows and 0.3-0.5 GB on OpenTestChip), and the module
    # would otherwise keep both to the end of the run.
    global ngate, pgate
    for gate in (ngate, pgate):
        if gate is not None:
            gate.forget()
    ngate = pgate = None


@_table("gatpolyfiller", FEOL or "gatpolyfiller" in TABLES)
def _run_gatpolyfiller():
    """Run the gatpolyfiller table (rule_decks/feol/r5_9_gatpolyfiller.py)."""
    from rule_decks.feol import r5_9_gatpolyfiller

    r5_9_gatpolyfiller.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m5_9_gatpolyfiller")


@_table("psd", FEOL or "psd" in TABLES)
def _run_psd():
    """Run the psd table (rule_decks/feol/r5_10_psd.py)."""
    from rule_decks.feol import r5_10_psd

    r5_10_psd.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
        in_pwell=_in_pwell,
    )
    _run_maximal("m5_10_psd")


@_table("nsdblock", MAXIMAL and (FEOL or "nsdblock" in TABLES))
def _run_nsdblock():
    """Run the nsdblock table, maximal rules only (rule_decks/maximal/m5_11_nsdblock.py)."""
    _run_maximal("m5_11_nsdblock")


@_table("extblock", MAXIMAL and (FEOL or "extblock" in TABLES))
def _run_extblock():
    """Run the extblock table, maximal rules only (rule_decks/maximal/m5_12_extblock.py)."""
    _run_maximal("m5_12_extblock")


@_table("salblock", MAXIMAL and (FEOL or "salblock" in TABLES))
def _run_salblock():
    """Run the salblock table, maximal rules only (rule_decks/maximal/m5_13_salblock.py)."""
    _run_maximal("m5_13_salblock")


# The "cont" group: the tables that read the Cont split (`_derive_cont_split`,
# the group's setup), with npnsubstratetie, which sits between them in deck
# order and is tiny.
# Run the cont table (rule_decks/feol/r5_14_cont.py); `rules`: None for all, else one rule
# group's rules (summary as a comment: see _run_gatpoly).
@_table("cont", FEOL or "cont" in TABLES, group="cont")
def _run_cont(rules=None):
    from rule_decks.feol import r5_14_cont

    if _runs_main_rules(rules, "cont"):
        r5_14_cont.run(
            PRECHECK_DRC=PRECHECK_DRC,
            cont_sq=cont_sq,
            drc_rules=drc_rules,
            logger=logger,
            nactiv=nactiv,
            pactiv=pactiv,
            svaricap=svaricap,
            rules=rules,
        )

    _run_maximal("m5_14_cont", cont_sq=cont_sq, rules=rules)


@_release_in("cont")
def _release_cont_sq():
    """Forget the Cont squares (`cont_sq`) after the cont table."""
    global cont_sq
    if (FEOL or "cont" in TABLES) and cont_sq is not None:
        cont_sq.forget()
        cont_sq = None


@_table("contbar", FEOL or "contbar" in TABLES, group="cont")
def _run_contbar():
    """Run the contbar table (rule_decks/feol/r5_15_contbar.py)."""
    from rule_decks.feol import r5_15_contbar

    r5_15_contbar.run(
        PRECHECK_DRC=PRECHECK_DRC,
        contbar=contbar,
        drc_rules=drc_rules,
        logger=logger,
        npn13g2=npn13g2,
        schottky_nbl1_or_schottky_nw1=schottky_nbl1_or_schottky_nw1,
    )
    _run_maximal(
        "m5_15_contbar",
        contbar=contbar,
        schottky_nbl1_or_schottky_nw1=schottky_nbl1_or_schottky_nw1,
    )


@_table("npnsubstratetie", FEOL or "npnsubstratetie" in TABLES, group="cont")
def _run_npnsubstratetie():
    """Run the npnsubstratetie table (rule_decks/feol/r6_1_npnsubstratetie.py)."""
    from rule_decks.feol import r6_1_npnsubstratetie

    r6_1_npnsubstratetie.run(
        CHIP=CHIP,
        PRECHECK_DRC=PRECHECK_DRC,
        RECOMMENDED=RECOMMENDED,
        drc_rules=drc_rules,
        logger=logger,
        npn_mk=npn_mk,
    )
    _run_maximal("m6_1_npn")


@_table("schottkydiode", FEOL or "schottkydiode" in TABLES, group="cont")
def _run_schottkydiode():
    """Run the schottkydiode table (rule_decks/feol/r6_7_schottkydiode.py)."""
    from rule_decks.feol import r6_7_schottkydiode

    r6_7_schottkydiode.run(
        PRECHECK_DRC=PRECHECK_DRC,
        contbar=contbar,
        drc_rules=drc_rules,
        logger=logger,
        schottky_nbl1=schottky_nbl1,
        schottky_nbl_rec=schottky_nbl_rec,
    )
    _run_maximal("m6_7_schottkydiode", contbar=contbar)


@_release_in("cont")
def _release_contbar():
    """Forget the Cont non-squares (`contbar`) after their last table."""
    # contbar's last use. It is a selection of the split contacts, and while
    # it lives it keeps every row of the layer it was selected from (on a 2 M-
    # contact design, ~110 MB of columns for the whole run).
    global contbar
    if contbar is not None:
        contbar.forget()
        contbar = None


@_table("latchup", FEOL or "latchup" in TABLES)
def _run_latchup():
    """Run the latchup table (rule_decks/feol/r7_2_latchup.py)."""
    from rule_decks.feol import r7_2_latchup

    r7_2_latchup.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
        nact_fet=nact_fet,
        ptap=ptap,
    )
    _run_maximal("m7_2_latchup", pactiv=pactiv, nactiv=nactiv)


@_table("rsil", MAXIMAL and (FEOL or "rsil" in TABLES))
def _run_rsil():
    """Run the rsil table, maximal rules only (rule_decks/maximal/m6_2_rsil.py)."""
    _run_maximal("m6_2_rsil")


@_table("rppd", MAXIMAL and (FEOL or "rppd" in TABLES))
def _run_rppd():
    """Run the rppd table, maximal rules only (rule_decks/maximal/m6_3_rppd.py)."""
    _run_maximal("m6_3_rppd")


@_table("rhigh", MAXIMAL and (FEOL or "rhigh" in TABLES))
def _run_rhigh():
    """Run the rhigh table, maximal rules only (rule_decks/maximal/m6_4_rhigh.py)."""
    _run_maximal("m6_4_rhigh")


@_table("nmosi", MAXIMAL and (FEOL or "nmosi" in TABLES))
def _run_nmosi():
    """Run the nmosi table, maximal rules only (rule_decks/maximal/m6_5_nmosi.py)."""
    _run_maximal("m6_5_nmosi")


# Run the metal1 table (rule_decks/beol/r5_16_metal1.py); `rules`: None for all, else one
# rule group's rules (summary as a comment: see _run_gatpoly).
@_table("metal1", BEOL or "metal1" in TABLES)
def _run_metal1(rules=None):
    from rule_decks.beol import r5_16_metal1

    if _runs_main_rules(rules, "metal1"):
        r5_16_metal1.run(
            PRECHECK_DRC=PRECHECK_DRC,
            drc_rules=drc_rules,
            logger=logger,
            rules=rules,
        )

    _run_maximal("m5_16_metal1", rules=rules)


@_table("metaln", BEOL or "metaln" in TABLES)
def _run_metaln():
    """Run the metaln table, Metal2-Metal5 (rule_decks/beol/r5_17_metaln.py)."""
    from rule_decks.beol import r5_17_metaln

    r5_17_metaln.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m5_17_metaln")


@_table("metalnfiller", BEOL or "metalnfiller" in TABLES)
def _run_metalnfiller():
    """Run the metalnfiller table (rule_decks/beol/r5_18_metalnfiller.py)."""
    from rule_decks.beol import r5_18_metalnfiller

    r5_18_metalnfiller.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m5_18_metalnfiller")


@_table("via1", BEOL or "via1" in TABLES)
def _run_via1():
    """Run the via1 table (rule_decks/beol/r5_19_via1.py)."""
    from rule_decks.beol import r5_19_via1

    r5_19_via1.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
        npn13g2l=npn13g2l,
    )
    _run_maximal("m5_19_via1")


@_table("vian", BEOL or "vian" in TABLES)
def _run_vian():
    """Run the vian table, Via2-Via4 (rule_decks/beol/r5_20_vian.py)."""
    from rule_decks.beol import r5_20_vian

    r5_20_vian.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m5_20_vian")


@_table("topvia1", BEOL or "topvia1" in TABLES)
def _run_topvia1():
    """Run the topvia1 table (rule_decks/beol/r5_21_topvia1.py)."""
    from rule_decks.beol import r5_21_topvia1

    r5_21_topvia1.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )


@_table("topmetal1", BEOL or "topmetal1" in TABLES)
def _run_topmetal1():
    """Run the topmetal1 table (rule_decks/beol/r5_22_topmetal1.py)."""
    from rule_decks.beol import r5_22_topmetal1

    r5_22_topmetal1.run(drc_rules=drc_rules, logger=logger)


@_table("topmetal1filler", BEOL or "topmetal1filler" in TABLES)
def _run_topmetal1filler():
    """Run the topmetal1filler table (rule_decks/beol/r5_23_topmetal1filler.py)."""
    from rule_decks.beol import r5_23_topmetal1filler

    r5_23_topmetal1filler.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m5_23_topmetal1filler")


@_table("topvia2", BEOL or "topvia2" in TABLES)
def _run_topvia2():
    """Run the topvia2 table (rule_decks/beol/r5_24_topvia2.py)."""
    from rule_decks.beol import r5_24_topvia2

    r5_24_topvia2.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )


@_table("topmetal2", BEOL or "topmetal2" in TABLES)
def _run_topmetal2():
    """Run the topmetal2 table (rule_decks/beol/r5_25_topmetal2.py)."""
    from rule_decks.beol import r5_25_topmetal2

    r5_25_topmetal2.run(
        PRECHECK_DRC=PRECHECK_DRC,
        RECOMMENDED=RECOMMENDED,
        drc_rules=drc_rules,
        logger=logger,
    )


@_table("topmetal2filler", BEOL or "topmetal2filler" in TABLES)
def _run_topmetal2filler():
    """Run the topmetal2filler table (rule_decks/beol/r5_26_topmetal2filler.py)."""
    from rule_decks.beol import r5_26_topmetal2filler

    r5_26_topmetal2filler.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m5_26_topmetal2filler")


@_table("passiv", BEOL or "passiv" in TABLES)
def _run_passiv():
    """Run the passiv table (rule_decks/beol/r5_27_passiv.py)."""
    from rule_decks.beol import r5_27_passiv

    r5_27_passiv.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )


@_table("copperpillar", BEOL or "copperpillar" in TABLES)
def _run_copperpillar():
    """Run the copperpillar table (rule_decks/beol/r6_9_copperpillar.py)."""
    from rule_decks.beol import r6_9_copperpillar

    r6_9_copperpillar.run(
        cu_pillarpad=cu_pillarpad,
        drc_rules=drc_rules,
        drc_tole=drc_tole,
        get_circle=get_circle,
        logger=logger,
    )
    _run_maximal("m6_9_copperpillar")


@_table("pad", BEOL or "pad" in TABLES)
def _run_pad():
    """Run the pad table (rule_decks/beol/r6_9_pad.py)."""
    from rule_decks.beol import r6_9_pad

    r6_9_pad.run(
        CHIP=CHIP,
        PRECHECK_DRC=PRECHECK_DRC,
        RECOMMENDED=RECOMMENDED,
        cu_pillarpad=cu_pillarpad,
        drc_rules=drc_rules,
        logger=logger,
        pad=pad,
        sbumppad=sbumppad,
    )
    _run_maximal("m6_9_pad", RECOMMENDED=RECOMMENDED)


@_table("solderbump", BEOL or "solderbump" in TABLES)
def _run_solderbump():
    """Run the solderbump table (rule_decks/beol/r6_9_solderbump.py)."""
    from rule_decks.beol import r6_9_solderbump

    r6_9_solderbump.run(
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        drc_tole=drc_tole,
        get_circle=get_circle,
        get_octagon=get_octagon,
        logger=logger,
        sbumppad=sbumppad,
    )


@_table("sealring", BEOL or "sealring" in TABLES)
def _run_sealring():
    """Run the sealring table (rule_decks/beol/r6_10_sealring.py)."""
    from rule_decks.beol import r6_10_sealring

    r6_10_sealring.run(
        CHIP=CHIP,
        PRECHECK_DRC=PRECHECK_DRC,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m6_10_sealring")


@_table("mim", BEOL or "mim" in TABLES)
def _run_mim():
    """Run the mim table (rule_decks/beol/r6_11_mim.py)."""
    from rule_decks.beol import r6_11_mim

    r6_11_mim.run(
        PRECHECK_DRC=PRECHECK_DRC,
        RECOMMENDED=RECOMMENDED,
        drc_rules=drc_rules,
        logger=logger,
    )
    _run_maximal("m6_11_mim")


@_table("metalslits", BEOL or "metalslits" in TABLES)
def _run_metalslits():
    """Run the metalslits table (rule_decks/beol/r7_3_metalslits.py)."""
    from rule_decks.beol import r7_3_metalslits

    r7_3_metalslits.run(PRECHECK_DRC=PRECHECK_DRC, logger=logger)
    _run_maximal("m7_3_metalslits")


@_table("lbe", BEOL or "lbe" in TABLES)
def _run_lbe():
    """Run the lbe table (rule_decks/beol/r9_1_lbe.py)."""
    from rule_decks.beol import r9_1_lbe

    r9_1_lbe.run(drc_rules=drc_rules, logger=logger)
    _run_maximal("m9_1_lbe")


@_table("pin", PIN or "pin" in TABLES)
def _run_pin():
    """Run the pin table (rule_decks/pin/r7_4_pin.py)."""
    from rule_decks.pin import r7_4_pin

    r7_4_pin.run(logger=logger)


@_table("angle", not PRECHECK_DRC and ("angle" in TABLES or ("main" in TABLES and ANGLE)))
def _run_angle():
    """Run the angle table (rule_decks/geometry/r3_2_angle.py)."""
    from rule_decks.geometry import r3_2_angle

    r3_2_angle.run(get_circle=get_circle, logger=logger)


@_table("offgrid", not PRECHECK_DRC and ("offgrid" in TABLES or ("main" in TABLES and OFFGRID)))
def _run_offgrid():
    """Run the offgrid table (rule_decks/geometry/r3_1_offgrid.py)."""
    from rule_decks.geometry import r3_1_offgrid

    r3_1_offgrid.run(get_circle=get_circle, logger=logger)


@_table("forbidden", FORBIDDEN or "forbidden" in TABLES)
def _run_forbidden():
    """Run the forbidden-layer table (rule_decks/forbidden/r3_2_forbidden.py)."""
    from rule_decks.forbidden import r3_2_forbidden

    r3_2_forbidden.run(logger=logger)


def _run_followup_decks(names=("antenna", "density"), extra_switches=()):
    """Run the antenna and density decks of this run in THIS process, on this layout.

    run_drc.py asks for them with --antenna_report/--antenna_log and
    --density_report/--density_log; each deck writes its own report and log,
    the same files a separate process wrote. They get this script's own
    switches, with their --report/--log appended (argparse keeps the last),
    so `run_support.open_layout` hands them the layout already open here.
    The order is the one the runner used: antenna first, then density.

    Parameters
    ----------
    names : tuple of str
        Which of the two to run, when the run asked for them.
    extra_switches : sequence of str
        Appended after this script's switches (a table worker's own thread
        and memory share).
    """
    import runpy

    switches = [*sys.argv[1:], *extra_switches]
    deck_dir = Path(__file__).resolve().parent / "rule_decks"
    if "antenna" in names and _args.antenna_report:
        saved_argv = sys.argv
        sys.argv = [
            str(deck_dir / "antenna.py"),
            *switches,
            "--report", run_support.resolve_path(_args.antenna_report, topcell),
            "--log", run_support.resolve_path(_args.antenna_log, topcell),
        ]
        try:
            # Not "__main__": the antenna script ends its process only when it
            # IS the process; here the density deck may still follow.
            runpy.run_path(sys.argv[0], run_name="rule_decks.antenna_followup")
        finally:
            sys.argv = saved_argv
    if "density" in names and _args.density_report:
        from rule_decks import density

        density.main([
            *switches,
            "--report", run_support.resolve_path(_args.density_report, topcell),
            "--log", run_support.resolve_path(_args.density_log, topcell),
        ])


# A table worker's thread share, for the antenna and density decks it runs
# (they read their limits from their switches).
_WORKER_SWITCHES = []


def _start_table_worker(threads, part_report, max_memory_bytes):
    """First thing in a forked table worker: its thread and memory share and its part report.

    Parameters
    ----------
    threads : int
        The worker's share of the thread ceiling.
    part_report : str or None
        Where the worker's report goes; None for antenna and density, which
        declare their own.
    max_memory_bytes : int or None
        The worker's engine memory ceiling: its resident size at the fork
        plus the room the run gave it (rule_decks/table_runner.py).

    Returns
    -------
    Report or None
        The declared part report, saved by the runner when the table is done.
    """
    global writer
    davinci.settings.threads = int(threads)
    if _GPU_SWITCH is not None:
        # a fresh process for the device: the run's gpu switch is back on
        davinci.settings.gpu = _GPU_SWITCH
    # Replaced, not extended: a small run calls this once per table in one
    # process (rule_decks/table_runner.py, SMALL RUNS).
    _WORKER_SWITCHES[:] = ["--max_threads", str(int(threads))]
    if max_memory_bytes is not None:
        davinci.settings.max_memory_gb = max_memory_bytes / 2**30
        _WORKER_SWITCHES.extend(["--max_memory_gb", f"{max_memory_bytes / 2**30:.4f}"])
    if part_report is None:
        return None
    writer = davinci_report(part_report, layout, description="Main DRC Run Report at")
    return writer


def _set_engine_ceiling(max_memory_bytes):
    """In a table worker: set the engine's memory ceiling (bytes of its own resident size)."""
    davinci.settings.max_memory_gb = max_memory_bytes / 2**30


def _set_worker_threads(threads):
    """In a table worker: set the engine's thread count to the worker's new share.

    Called from a thread of the worker beside the running table, when the
    runner raises the share (rule_decks/table_runner.py, THREADS). The
    engine reads ``davinci.settings.threads`` at every command, so the count
    changes at the table's next command; a running command keeps its own.
    """
    davinci.settings.threads = int(threads)


# Per table: (CPU seconds, CPUs kept busy, working set as a fraction of the
# shared setup). Only the ratios matter: the CPU time orders the tables,
# biggest first; the CPUs kept busy is the table's thread demand; the working
# set (a worker's peak private memory over the shared setup's) is its memory
# estimate, corrected by the measured peaks as the run goes
# (rule_decks/table_runner.py). CPU time and thread demand measured on
# OpenTestChip in the workers of a --table_jobs=12 run; the thread demand is
# the larger of what a table used there and in a serial run at 12 threads.
# The working sets were measured again once the Cont split left the shared
# setup (OpenTestChip, --table_jobs=12 --max_memory_gb=7.5: setup 1,477 MiB;
# each table's larger private peak of two runs): every weight is relative to
# THAT setup, so a smaller setup must not shrink them. "nwell" carries the
# connectivity it builds, "cont" the Cont split. "antenna" (the antenna deck,
# with --antenna) was measured later the same way, on OpenTestChip with
# --table_jobs=12 --max_memory_gb=54: 4,698 CPU-s, the longest table by far
# (no other one needs 150), so it starts first; 4.5 CPUs kept busy on average
# while its share went from 2 to 12 threads, 6.0 in an --antenna_only run at
# 12 threads; peak private 11,512 MiB, over the 1,477 MiB setup above 7.79.
# Without an entry it got the median work and 2 threads, started halfway
# through the queue with what memory was left, and ended long after every
# other table. Where its estimate fits beside nothing (a small
# --max_memory_gb) it runs alone, after the tables that fit.
# The rule groups of the split tables (RULE_GROUPS below) have entries of
# their own: the table's CPU time shared out by the groups' share of the
# table's rule seconds on greyhound_09 (the design where these tables are
# long: cont 1,424 s, metal1 1,183 s, gatpoly 717 s; OpenTestChip's are a
# few seconds each and round to whole seconds), the table's thread demand,
# and the group's own working set measured on OpenTestChip like the others
# (--table_jobs=12 --max_memory_gb=11, the larger private peak of two runs,
# over the 1,477 MiB setup above). Each cont group carries the squares half
# of the Cont split it derives (cont~Cnt.g1 1,089 MiB, against 1,120 MiB for
# the whole unsplit group). Gat.a2 found nothing to check on OpenTestChip
# (peak 0), so it takes the weight of Gat.a1, its NFET twin. metal1~M1.e-M1.i
# joins two groups measured apart (M1.e alone, M1.f-M1.i): it takes the sum
# of their seconds and the larger of their two equal peaks. A table's
# whole entry stays for a run that does not split it.
TABLE_COST = {
    "antenna": (4698.0, 6.0, 7.79),
    "density": (179.0, 2.6, 0.54),
    "nwell": (150.0, 6.0, 1.73),
    "vian": (115.0, 2.4, 2.17),
    "angle": (101.0, 1.2, 2.48),
    "cont": (82.0, 2.2, 1.92),
    "metal1": (69.0, 1.4, 0.41),
    "offgrid": (69.0, 1.4, 2.09),
    "via1": (51.0, 2.0, 1.20),
    "gatpoly": (50.0, 2.4, 0.29),
    "nbulay": (36.0, 2.4, 0.30),
    "metaln": (31.0, 1.8, 0.23),
    "pad": (20.0, 1.5, 0.20),
    "topvia1": (20.0, 2.3, 0.75),
    "gatpolyfiller": (18.0, 1.1, 1.92),
    "pin": (14.0, 1.3, 0.17),
    "sealring": (10.0, 1.4, 0.15),
    "mim": (9.0, 2.2, 0.41),
    "contbar": (8.0, 1.4, 0.16),
    "activfiller": (6.0, 1.2, 0.86),
    "metalslits": (4.0, 1.0, 0.27),
    "topvia2": (4.0, 1.7, 0.13),
    "activ": (4.0, 1.3, 0.16),
    "psd": (3.5, 1.6, 0.02),
    "pwellblock": (2.5, 2.0, 0.05),
    "latchup": (2.0, 1.0, 0.08),
    "npnsubstratetie": (0.7, 1.0, 0.0),
    "solderbump": (0.6, 1.0, 0.0),
    "metalnfiller": (0.2, 1.0, 0.0),
    "topmetal1": (0.3, 1.0, 0.0),
    "topmetal1filler": (0.1, 1.0, 0.0),
    "topmetal2": (0.1, 1.0, 0.0),
    "topmetal2filler": (0.1, 1.0, 0.0),
    "copperpillar": (0.1, 1.0, 0.0),
    "passiv": (0.1, 1.0, 0.0),
    "lbe": (0.1, 1.0, 0.0),
    "forbidden": (0.1, 1.0, 0.0),
    "schottkydiode": (0.1, 1.0, 0.0),
    "thickgateox": (0.1, 1.0, 0.0),
    "cont~Cnt.a-Cnt.d": (15.9, 2.2, 0.58),
    "cont~Cnt.e": (24.1, 2.2, 0.46),
    "cont~Cnt.g1": (26.5, 2.2, 0.74),
    "cont~Cnt.g2": (15.5, 2.2, 0.60),
    "contbar_npnsubstratetie_schottkydiode": (8.8, 1.4, 0.17),
    "metal1~M1.a-M1.b": (14.1, 1.4, 0.18),
    "metal1~M1.e-M1.i": (54.9, 1.4, 0.31),
    "gatpoly~Gat.a-Gat.a1": (24.7, 2.4, 0.30),
    "gatpoly~Gat.a2-Gat.g": (25.3, 2.4, 0.30),
    # Maximal-only entries measured on TTIHP0p3 and ocdcpro_poc, laptop,
    # 2026-11-08: --table_jobs=8 --max_threads=12 --max_memory_gb=9.
    # Work is the largest successful CPU time; demand is the largest
    # CPU/wall ratio (one CPU minimum); memory is the largest observed
    # private/setup ratio, including retries. These are rough measurements,
    # not fixed memory guarantees; the runner still learns from actual peaks.
    "nbulayblock": (0.21, 1.0, 0.0),
    "nsdblock": (1.22, 1.0, 0.596),
    "extblock": (0.22, 1.0, 0.0),
    "salblock": (25.45, 3.3, 1.342),
    "rsil": (0.95, 1.0, 0.254),
    "rppd": (6.64, 1.49, 0.353),
    "rhigh": (6.72, 1.45, 0.342),
    "nmosi": (14.92, 1.8, 0.209),
    "cont~Cnt.b1-Cnt.j": (147.02, 2.71, 4.425),
    "metal1~M1.c-M1.d": (89.03, 3.26, 3.312),
    "gatpoly~Gat.a3-Gat.f": (159.64, 2.51, 2.002),
}


# Existing main tables also carry maximal rules. Keep their flag-off cost
# model above; with the flag use the same measured envelope as the new
# entries. Whole split-table entries sum their groups' work/memory and take
# the largest demand; each group's own entry is measured directly.
if MAXIMAL:
    TABLE_COST.update({
        "activ": (3.43, 1.54, 0.135),
        "activfiller": (5.67, 1.5, 0.319),
        "cont": (224.93, 2.71, 6.566),
        "contbar": (32.24, 1.88, 3.514),
        "contbar_npnsubstratetie_schottkydiode": (40.08, 1.8, 2.7),
        "cont~Cnt.a-Cnt.d": (46.8, 1.83, 0.804),
        "cont~Cnt.e": (7.53, 1.52, 0.432),
        "cont~Cnt.g1": (11.67, 1.65, 0.359),
        "cont~Cnt.g2": (11.91, 2.43, 0.546),
        "copperpillar": (0.06, 1.0, 0.0),
        "gatpoly": (196.33, 2.6, 2.592),
        "gatpolyfiller": (11.44, 1.25, 0.599),
        "gatpoly~Gat.a-Gat.a1": (20.71, 2.6, 0.424),
        "gatpoly~Gat.a2-Gat.g": (15.98, 2.18, 0.166),
        "latchup": (1919.02, 10.13, 4.36),
        "lbe": (0.21, 1.0, 0.0),
        "metal1": (234.33, 3.26, 4.851),
        "metal1~M1.a-M1.b": (38.36, 2.13, 0.551),
        "metal1~M1.e-M1.i": (106.94, 1.78, 0.988),
        "metaln": (18.67, 1.85, 0.558),
        "metalnfiller": (36.99, 1.4, 0.55),
        "metalslits": (236.92, 4.2, 4.395),
        "mim": (0.7, 1.0, 0.182),
        "nbulay": (26.85, 2.73, 1.528),
        "npnsubstratetie": (0.36, 1.0, 0.066),
        "nwell": (32.99, 4.5, 1.622),
        "nwell_pwellblock_nbulay": (121.55, 4.18, 1.781),
        "pad": (53.92, 2.11, 0.886),
        "psd": (150.77, 5.58, 0.664),
        "pwellblock": (0.08, 1.0, 0.0),
        "schottkydiode": (0.37, 1.0, 0.204),
        "sealring": (8.18, 1.81, 0.555),
        "thickgateox": (4.45, 1.48, 0.468),
        "topmetal1filler": (0.23, 1.0, 0.0),
        "topmetal2filler": (0.13, 1.0, 0.0),
        "via1": (13.8, 2.52, 0.597),
        "vian": (26.09, 1.77, 0.677),
    })

# The RULE GROUPS of the long tables (--table_jobs above 1;
# rule_decks/table_runner.py, `split_rule_groups`). Each table below is a
# sequence of rules that do not read each other's derivations, and on a
# large design it is one of the longest tables of the deck: on greyhound_09
# (main deck, --table_jobs=12, the rules' own seconds) the cont table took
# 1,424 s (Cnt.g1 461, Cnt.e 418, Cnt.g2 269, Cnt.c 181), metal1 1,183 s
# (M1.e 635, M1.f 276, M1.a 134, M1.b 108) and gatpoly 717 s (Gat.a2 357,
# Gat.a1 328), against a deck total of ~7,200 s. Split, each group runs in a
# worker of its own beside the others, and the run is bound by its longest
# group (M1.e) instead of by those tables. Groups are consecutive in each
# table's rule order (so the merged report keeps it); rules that share a
# derivation stay in one group (Cnt.c, Cnt.c.digibnd and Cnt.c.SRAM read
# the same Activ-side layers), and the cheap rules ride with a long one.
# M1.e and M1.f share one group although each is long: both open the merged
# Metal1, which a worker of their own would each merge again from the read
# (on greyhound_09 a large part of M1.f's time), and M1.f opens its wider
# lines from M1.e's wide Metal1 when that is exact. A
# minimum run (--minimum_drc) skips most of these rules, so it does not
# split.
RULE_GROUPS = {} if PRECHECK_DRC else {
    "cont": (
        ("Cnt.a", "Cnt.b", "Cnt.c", "Cnt.c.digibnd", "Cnt.c.SRAM", "Cnt.d"),
        ("Cnt.e",),
        ("Cnt.g1",),
        ("Cnt.g2",),
    ),
    "metal1": (
        ("M1.a", "M1.b"),
        ("M1.e", "M1.f", "M1.g", "M1.i"),
    ),
    "gatpoly": (
        ("Gat.a", "Gat.b", "Gat.d", "Gat.a1"),
        ("Gat.a2", "Gat.g"),
    ),
}

# With --maximal, each split table's maximal rules (rule_decks/maximal/)
# run as ONE more rule group after its main groups, in a worker of its own;
# the body runs only the maximal module for it (`_runs_main_rules`). Kept
# apart from RULE_GROUPS, which lists the main modules' rules alone.
MAXIMAL_RULE_GROUPS = {
    "cont": (("Cnt.b1", "Cnt.f", "Cnt.g", "Cnt.h", "Cnt.j"),),
    "metal1": (("M1.c", "M1.c1", "M1.d"),),
    "gatpoly": (("Gat.a3", "Gat.a4", "Gat.b1", "Gat.c", "Gat.e", "Gat.f"),),
}
if MAXIMAL and RULE_GROUPS:
    RULE_GROUPS = {
        table: (*groups, *MAXIMAL_RULE_GROUPS.get(table, ()))
        for table, groups in RULE_GROUPS.items()
    }

# What each rule group of a split table derives first: every cont rule reads
# the squares half of the Cont split, which the shared setup does not hold
# (`_derive_cont_split`). Each group derives it for itself: on greyhound_09
# the whole split took 17 s and ~690 MiB, a fraction of any of these groups.
RULE_GROUP_SETUP = {"cont": lambda: _derive_cont_split(("cont_sq",))}


def _part_report_path(index, name):
    """The part report of the table at deck position `index`."""
    return table_runner.part_report_path(report_path, index, name)


# SMALL RUNS (rule_decks/table_runner.py runs the steps in this process when
# asked): a design of at most this many PLACED POINTS -- every cell's points,
# as the probe counts them at open, times the copies of the cell the top
# places -- runs its tables in this process, one after another, on one
# thread. The probe counts them at open, before any layer is read, so the
# decision costs nothing and does not depend on how lazy the setup is (the
# shared setup's memory, which decided it before, fell under its 64 MiB line
# when the engine's setup became lazy: 66 of the bench's IHP chips then ran
# serially, 65 of them slower than forked, median 1.52x, up to 3.8x).
#
# MEASURED on the compute server (engine 1.3.0, this deck, --run_mode=deep
# --thr=12 --table_jobs=12 --antenna, memory 10 GB; one design at a time,
# the two modes back to back; reports byte-identical in every pair).
# Wall s in this process / forked, and their ratio:
#
#   design                    placed points   in process   forked   ratio
#   rcomp                                96         2.62     2.57    1.02
#   shifter                             792         2.60     2.65    0.98
#   biasgen                           3,964         2.90     2.63    1.10
#   ldo_control                       9,587         2.92     4.20    0.70
#   ldo_binary                       11,352   2.93 / 2.97  3.24 / 3.98  0.90 / 0.75
#   ldo_binary_top                   38,809         3.25     4.42    0.73
#   OPEN_TEST_nofill                 65,691   5.23 / 3.85  3.86 / 4.27  1.35 / 0.90
#   LDO                             204,298         8.96     7.34    1.22
#   FMD_QNC_HBT_RO90                471,550         8.73     6.39    1.37
#   UHEE628_S2024_FILL              769,112        49.36    34.61    1.43
#   FMD_QNC_TIA_CASCODE             994,020         7.68     4.04    1.90
#   FMD_QNC_W_Band_BM_IC          1,615,512        10.29     5.39    1.91
#   FMD_QNC_ota_decoup            2,333,029        11.40     7.32    1.56
#   FMD_QNC_Stacked_180GHz_PA     3,682,902        33.04    22.84    1.45
#   FMD_QNC_mWATTBAT              5,631,743        56.09    32.56    1.72
#   FMD_QNC_10_8way_PA_180G       6,264,035        35.85    23.32    1.54
#   FMD_QNC_mmW_detector          7,608,234       113.90    45.03    2.53
#   FMD_QNC_LNA_2_45             10,456,683       326.84   157.89    2.07
#   FMD_QNC_10_gps_lns_fill      16,113,686        59.79    17.22    3.47
#   FMD_QNC_OpenTestChip_R1     144,718,483      1103.07   427.05    2.58
#
# Up to 66 K placed points the two modes tie on wall time within the shared
# host's noise (OPEN_TEST_nofill measured 1.35 and 0.90) and this process
# spends less: 3.4-5.2 CPU-s against 4.7-17 and a 62-73 MB peak against
# 98-129 MB. From 204 K up the forked run wins every design, by 1.2-3.5x.
# No curated IHP design lies between 65,691 and 189,920 placed points; the
# line sits between them (20 of the 116 run in this process, 96 fork).
SMALL_RUN_PLACED_POINTS = 100_000


def _placed_points(design):
    """The design's placed points, from the probe's counts at open; None when the engine cannot say.

    Parameters
    ----------
    design : davinci.Layout
        The opened layout (nothing read yet is needed).

    Returns
    -------
    int or None
        Sum over cells of the points the probe counted in the cell (all
        layers) times the cell's copies under the chosen top, as an exact
        integer computed by the engine (`Layout.placed_points`). O(cells +
        cell-layer pairs); builds no shape. None when the engine cannot
        count them (a placement tree beyond its limit, or counts that do
        not match its cells).
    """
    try:
        return design.placed_points()
    except (OverflowError, ValueError):
        return None


def _small_run(design):
    """Whether this design's tables run in this process (SMALL RUNS above).

    Returns
    -------
    bool
        True when the design holds at most --small_run_points (default
        SMALL_RUN_PLACED_POINTS) placed points; False when it holds more, when
        the limit is 0, or when the engine cannot count them (forking is never
        the slow choice by much; staying in one process can be by 3x).
    """
    limit = SMALL_RUN_PLACED_POINTS if _args.small_run_points is None else _args.small_run_points
    points = _placed_points(design)
    small = bool(limit) and points is not None and points <= limit
    logger.info(f"Small-run decision: {'in this process' if small else 'forked workers'} "
                f"(placed points {'unknown' if points is None else f'{points:,}'}, limit {limit:,})")
    return small


# The drawn metal reads, merged ONCE in the shared setup before the table
# workers are forked (`_premerge_shared_reads`): they are the layers most
# tables read -- the metal tables, metaln, the fillers, pad, offgrid, angle,
# pin, antenna and density -- and each worker that read them merged them again
# for itself. Measured on basilisk (10.3 M merged metal1 polygons): the metal1
# merge ran in at least seven workers, 65-153 s each beside the others and a
# transient of about 4 GiB, against 19 s once here; with it merged here the
# workers' merges vanished and their peaks fell (metal1~M1.a-M1.b 16.6 ->
# 13.6 GiB, offgrid 5.3 -> 2.0, pad 5.6 -> 2.0, metalnfiller 5.3 -> 1.0).
# The engine keeps a region the parent built in every worker (its pages are
# shared copy-on-write; releasing it there would free nothing).
# The fill reads too (Davinci 1.4.0): the Mn.b rules read
# `metalN_drw.join(metalN_filler)`, and the engine's join reads the union of
# its operands' HELD regions as its merged view when one holds at most 1/8 of
# the other's polygons, else merges every row of both when a command first
# reads them. Measured on basilisk's metal1 (10,273,794 merged polygons,
# 545,992 fill squares, no square touching drawn metal): with both held, the
# join unites them in 17 s where the rows' merge took 48 s and +7 GiB at the
# M1.a-M1.b worker's peak (92 -> 31 s, peak private 15.7 -> 8.0 GiB). A fill
# merge here costs 0.1-0.3 s and tens of MB per metal.
PREMERGED_READS = ("metal1_drw", "metal2_drw", "metal3_drw", "metal4_drw", "metal5_drw",
                   "metal1_filler", "metal2_filler", "metal3_filler", "metal4_filler", "metal5_filler")

# The tables whose workers MERGE the metals (measured on basilisk: the metal
# tables' width / space / sized, angle's and offgrid's area_ratio, pin's
# interacting, the fillers' and pad's merges, density's and antenna's unions):
# a --table run of one of these reads and merges them here too (a full run
# has read every layer already), so its workers share the merge as the full
# run's do. A table that merges only some of the metals (_PREMERGE_FOR_TABLE)
# has only those merged. The via tables read the metals but never merge them
# (measured: no region build in their workers), so they are not listed: a
# merge here would cost them 30 s and 3 GiB for nothing.
_METAL_TABLES = {
    "metal1", "metaln", "metalnfiller", "metalslits", "pad", "pin", "offgrid", "angle",
    "antenna", "density",
}
_PREMERGE_FOR_TABLE = {
    "metal1": ("metal1_drw", "metal1_filler"),
    "metaln": ("metal2_drw", "metal3_drw", "metal4_drw", "metal5_drw",
               "metal2_filler", "metal3_filler", "metal4_filler", "metal5_filler"),
}


def _premerge_shared_reads():
    """Merge the reads of PREMERGED_READS once, in the parent before the fork, for the tables that read them.

    The runner calls this just before the first worker is forked (never for
    an in-process run). A full run (FEOL or BEOL) merges every metal; a
    --table run of metal tables merges the metals those tables read
    (_PREMERGE_FOR_TABLE, else all five); other runs merge nothing, and so
    does an engine without the C++ route's region (``_cpp_region``): the
    workers then merge as they did.
    """
    if FEOL or BEOL:
        names = PREMERGED_READS
    else:
        metal_tables = TABLES & _METAL_TABLES
        if not metal_tables:
            return
        if metal_tables <= set(_PREMERGE_FOR_TABLE):
            names = [name for name in PREMERGED_READS
                     if any(name in _PREMERGE_FOR_TABLE[table] for table in metal_tables)]
        else:
            names = PREMERGED_READS
    for name in names:
        layer = getattr(L, name, None)
        build = getattr(layer, "_cpp_region", None)
        if build is None:
            continue
        started = time.perf_counter()
        try:
            count = build().count()
        except NotImplementedError:
            continue
        logger.info(f"Shared setup: {name} merged once for every table worker: "
                    f"{count:,} polygons in {time.perf_counter() - started:.1f} s")


def _measured_costs():
    """This design's measured table costs (rule_decks/table_runner.py, `MeasuredCosts`), for this run's rule set."""
    variant = "precheck" if PRECHECK_DRC else ("maximal" if MAXIMAL else "")
    if not FEOL or not BEOL or TABLES != {"main"}:
        variant += f"+{'feol' if FEOL else ''}{'beol' if BEOL else ''}:{','.join(sorted(TABLES))}"
    return table_runner.MeasuredCosts.for_design(f"ihp_{PROCESS.name}", input_path, variant, logger)


def _run_tables_in_workers():
    """Run every table, antenna and density in forked workers; write the part list.

    A design of at most SMALL_RUN_PLACED_POINTS placed points runs the same
    steps in this process instead, one after another, writing the same part reports
    (rule_decks/table_runner.py, SMALL RUNS).

    The part reports of the main deck's tables are listed, in deck order, in
    `<report>.parts` (headed by the run's id) for run_drc.py to merge with
    the antenna and density reports; a single part simply becomes the report.
    With no table at all the (empty) main report is saved, as the serial run
    does. Raises table_runner.TablesFailed when a table failed; the run's
    reports are then already removed.
    """
    steps = list(STEPS)
    for name in ("antenna", "density"):
        if getattr(_args, f"{name}_report"):
            steps.append(table_runner.TableStep(
                name, True,
                lambda name=name: _run_followup_decks((name,), _WORKER_SWITCHES),
                own_report=True,
                outputs=(run_support.resolve_path(getattr(_args, f"{name}_report"), topcell),),
            ))
    steps = table_runner.split_rule_groups(steps, RULE_GROUPS, RULE_GROUP_SETUP)
    group_setup = dict(GROUP_SETUP)
    if any(step.name.startswith("cont" + table_runner.RULE_GROUP_MARK) for step in steps
           if isinstance(step, table_runner.TableStep)):
        # The cont table's rule groups derive the squares half themselves;
        # the rest of the cont group (contbar, npnsubstratetie,
        # schottkydiode) reads only the non-squares.
        group_setup["cont"] = lambda: _derive_cont_split(("contbar",))
    steps = table_runner.fuse_groups(steps, group_setup)
    if max_threads:
        threads = max_threads
    elif hasattr(os, "sched_getaffinity"):
        threads = len(os.sched_getaffinity(0))
    else:
        threads = os.cpu_count() or 1
    parts = table_runner.ParallelTables(
        jobs=table_jobs,
        max_threads=threads,
        max_memory_gb=max_memory_gb,
        part_report=_part_report_path,
        start_worker=_start_table_worker,
        cost=TABLE_COST,
        logger=logger,
        engine_ceiling=_set_engine_ceiling,
        set_threads=_set_worker_threads,
        in_process=_small_run(layout),
        measured=_measured_costs(),
        before_fork=_premerge_shared_reads,
    ).run(steps)
    if not parts:
        davinci_report(
            report_path, layout, description="Main DRC Run Report at"
        ).save()
    elif len(parts) == 1:
        os.replace(parts[0], report_path)
    else:
        table_runner.write_part_list(report_path, _args.run_id or uuid.uuid4().hex, parts)


if table_jobs <= 1:
    table_runner.run_serial(STEPS, GROUP_SETUP)

    # The main deck's last rule has run.
    run_support.log_heap_trims(logger)

    # ================================================
    # --------------------- TAIL ---------------------
    # ================================================
    run_time = time.time() - exec_start_time
    logger.info(
        f"Davinci DRC run for tables '{' '.join(TABLES)}' completed in {round(run_time, 2)} seconds"
    )

if __name__ == "__main__":
    if table_jobs > 1:
        try:
            _run_tables_in_workers()
        except table_runner.TablesFailed as failure:
            # Each failed table's traceback is in the log already.
            logger.error(f"The run failed and left no report: {failure}")
            run_support.finish_process(2)
        logger.info(
            f"Davinci DRC run for tables '{' '.join(TABLES)}' completed in "
            f"{round(time.time() - exec_start_time, 2)} seconds"
        )
    else:
        if writer is not None:
            writer.save()
        _run_followup_decks(extra_switches=_PLAN_SWITCHES)
    run_support.finish_process(0)
