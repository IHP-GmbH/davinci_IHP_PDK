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

from __future__ import annotations

import argparse
import json
import logging
import math
import platform
import sys
import time
from pathlib import Path

import davinci
from davinci.report import report as davinci_report

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# after the sys.path line above, which is what makes it importable
from rule_decks.logging_utils import memory_formatter  # noqa: E402
from rule_decks import process  # noqa: E402
from rule_decks import run_support  # noqa: E402
from rule_decks.perf_logging import COUNT_OFF, layer_count  # noqa: E402
from rule_decks.run_support import case_insensitive_glob  # noqa: E402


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


def _parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run converted Davinci rule deck."
    )
    parser.add_argument("--drc_json", default=None)
    parser.add_argument("--drc_json_default", default=None)
    parser.add_argument("--density", action="store_true")
    parser.add_argument("--density_only", action="store_true")
    parser.add_argument("--input", default=None)
    parser.add_argument("--log", default=None)
    parser.add_argument(
        "--process", choices=sorted(process.PROCESSES), default=process.SG13G2.name
    )
    parser.add_argument("--python_version", default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument(
        "--max_threads",
        "--thr",
        "--density_thr",
        "--threads",
        dest="max_threads",
        type=_positive_int,
        default=None,
    )
    parser.add_argument("--max_memory_gb", type=_positive_float, default=None)
    parser.add_argument("--topcell", default=None)
    parser.add_argument("--topcell_fd", default=None)
    parser.add_argument("--run_mode", choices=("deep", "flat"), default=None)
    ns, _unknown = parser.parse_known_args(argv)
    if getattr(ns, "python_version", None) is None:
        ns.python_version = f"Davinci/Python {platform.python_version()}"
    return ns


def _setup_logger(log_path: object) -> logging.Logger:
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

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


ARGS = _parse_args()
PROCESS = process.select(ARGS.process)
log = ARGS.log
input_path = ARGS.input

# The engine's max_threads / max_memory_gb settings replace these lines when they land.
if ARGS.max_threads is not None:
    davinci.settings.threads = max(1, int(ARGS.max_threads))
if ARGS.max_memory_gb is not None:
    davinci.settings.memory_ceiling_gb = max(1.5, float(ARGS.max_memory_gb))
python_version = ARGS.python_version
topcell = ARGS.topcell
report = ARGS.report
drc_json_default = ARGS.drc_json_default
drc_json = ARGS.drc_json

exec_start_time = time.time()
# ==================================================================================================
# FILE SETUP
# ==================================================================================================
# The (lazy) read comes before the log file: when run_drc.py was not given a
# top cell, the read settles it and the log and report names carry it
# (run_support.TOPCELL_TOKEN). Until then a refusal goes to stdout only.
logger = _setup_logger(None)
run_support.apply_run_mode(davinci, ARGS.run_mode, logger)
if input_path:
    layout, topcell = run_support.open_layout(davinci, input_path, topcell, logger)
    log = run_support.resolve_path(log, topcell)
    report = run_support.resolve_path(report, topcell)
    run_support.announce_topcell(ARGS.topcell_fd, topcell)
logger = _setup_logger(log)
logger.info(f"Starting running {PROCESS.label} Davinci DRC antenna runset on {input_path}")
logger.info(f"Python Version for Davinci: {python_version}")
if ARGS.run_mode:
    logger.info(f"Run mode: {ARGS.run_mode}")
if input_path:
    connectivity = layout.connectivity()
logger.info("Loading database to memory is complete.")
# The deck's auto setup when this deck IS the run (--antenna_only): the engine
# plans its threads, memory and device setting (run_support.auto_setup), over
# any --max_threads / --max_memory_gb given. Run after the main deck -- in its
# process or in a table worker -- it keeps the main deck's plan.
if __name__ == "__main__":
    run_support.auto_setup(
        davinci, logger, tables=1,
        given=(("--max_threads", ARGS.max_threads), ("--max_memory_gb", ARGS.max_memory_gb)),
    )
if report:
    report_path = report
else:
    report_path = str(Path(input_path).parent.resolve() / f"{PROCESS.name}_drc_antenna.lyrdb")
logger.info(f"{PROCESS.label} Davinci DRC antenna runset output at: {report_path}")
writer = davinci_report(report_path, layout, description="DRC Run Report at")
# ==================================================================================================
# SWITCHES
# ==================================================================================================
logger.info("Evaluate switches.")
# ==================================================================================================
# LAYERS DEFINITIONS
# ==================================================================================================
logger.info("Read in polygons from layers.")
_total_polygons = 0


def _read(reader, layer, data_type, name):
    # Through run_support: after the main deck in one process, the layers it
    # already read are reused, not read again.
    global _total_polygons
    shapes = run_support.read_once(layout, reader, layer, data_type)
    # A count only when switched on (layer_count): "-" otherwise, and the
    # total is then "-" too.
    shape_count = layer_count(shapes)
    logger.info(f"{name} has {shape_count} polygons")
    if isinstance(shape_count, int) and isinstance(_total_polygons, int):
        _total_polygons += shape_count
    else:
        _total_polygons = COUNT_OFF
    return shapes


def _polys(layer, data_type, name):
    # 'deep' run mode keeps the full layout hierarchy.
    return _read("read_layer", layer, data_type, name)


def _labels(layer, data_type, name):
    return _read("read_labels", layer, data_type, name)


activ_drw = _polys(1, 0, "activ_drw")
gatpoly_drw = _polys(5, 0, "gatpoly_drw")
cont_drw = _polys(6, 0, "cont_drw")
nsd_block = _polys(7, 21, "nsd_block")
metal1_drw = _polys(8, 0, "metal1_drw")
metal2_drw = _polys(10, 0, "metal2_drw")
psd_drw = _polys(14, 0, "psd_drw")
digisub_drw = _polys(16, 0, "digisub_drw")
via1_drw = _polys(19, 0, "via1_drw")
via2_drw = _polys(29, 0, "via2_drw")
metal3_drw = _polys(30, 0, "metal3_drw")
nwell_drw = _polys(31, 0, "nwell_drw")
nbulay_drw = _polys(32, 0, "nbulay_drw")
pwell_block = _polys(46, 21, "pwell_block")
via3_drw = _polys(49, 0, "via3_drw")
metal4_drw = _polys(50, 0, "metal4_drw")
via4_drw = _polys(66, 0, "via4_drw")
metal5_drw = _polys(67, 0, "metal5_drw")
recog_diode = _polys(99, 31, "recog_diode")
recog_esd = _polys(99, 30, "recog_esd")
topvia1_drw = _polys(125, 0, "topvia1_drw")
topmetal1_drw = _polys(126, 0, "topmetal1_drw")
topvia2_drw = _polys(133, 0, "topvia2_drw")
topmetal2_drw = _polys(134, 0, "topmetal2_drw")
text_drw = _labels(63, 0, "text_drw")
logger.info(f"Total no. of polygons in the design is {_total_polygons}")


# ==================================================================================================
# UTILS
# ==================================================================================================
def _load_drc_values(logger, *, drc_json, drc_json_default):
    """Load DRC rule values; process-specific TECH values override the defaults."""
    default_path = (
        Path(str(drc_json_default))
        if drc_json_default
        else process.current().default_json(SCRIPT_DIR)
    )
    tech_path = (
        Path(str(drc_json))
        if drc_json
        else process.current().tech_json(SCRIPT_DIR)
    )

    tech_rules = {}
    if tech_path.is_file() and tech_path.resolve() != default_path.resolve():
        try:
            tech_rules = json.loads(tech_path.read_text(encoding="utf-8")).get(
                "drc_rules", {}
            )
            logger.info(f"Loaded TECH DRC rules values from {tech_path}")
        except Exception as exc:
            logger.error(f"Error reading TECH DRC rules from {tech_path}: {exc}")
            raise RuntimeError(
                f"Error reading TECH DRC rules from {tech_path}: {exc}"
            ) from exc

    try:
        default_rules = json.loads(default_path.read_text(encoding="utf-8")).get(
            "drc_rules", {}
        )
        logger.info(f"Loaded default DRC rules values from {default_path}")
    except Exception as exc:
        logger.error(f"Error reading default DRC rules from {default_path}: {exc}")
        raise RuntimeError(
            f"Error reading default DRC rules from {default_path}: {exc}"
        ) from exc

    missing_keys = sorted(set(default_rules) - set(tech_rules))
    if missing_keys and tech_rules:
        logger.warning(
            "The following rules values were missing in tech json and default values were used:"
        )
        for rule in missing_keys:
            logger.warning(f"  - {rule}")
    return default_rules | tech_rules


drc_rules = _load_drc_values(
    logger, drc_json=drc_json, drc_json_default=drc_json_default
)


# ==================================================================================================
# COMMON DERIVATIONS
# ==================================================================================================

# === LAYOUT EXTENT ===
# DISABLED-DEP: CHIP -- was log-only in this file (chip_area/chip_w/chip_l
# were never consumed by a rule, only logged), so it is not taken here; the
# main deck takes `CHIP = layout.extent.to_polygon_set().sized(0.0)` (the
# reference's extent, by probing) where its tables use it. `layout.flush()`
# does not exist anywhere in the engine and had no replacement to rename to
# -- a Layout needs no explicit release, it is freed by normal garbage
# collection.
# CHIP = layout.extent.sized(0.0)
# chip_area = CHIP.total_area
# chip_bbox = CHIP.bbox
# chip_w = chip_bbox.width
# chip_l = chip_bbox.height
# layout.flush()
# logger.info("Released layout reader state after antenna layer extraction.")
# logger.info(f"Total area of the design is {chip_area} um^2.")
# logger.info(f"The design dimensions are {chip_w} µm * {chip_l} µm.")
# END DISABLED-DEP

# === General Derivations ===
logger.info(f"Starting general {PROCESS.label} derivations.")

# Base
gate = gatpoly_drw & activ_drw
poly_on_field = gatpoly_drw - activ_drw
nactiv_con = (activ_drw - gatpoly_drw) - psd_drw.join(nsd_block)
pactiv_con = (activ_drw - gatpoly_drw) & psd_drw

# Diode
dantenna = (nactiv_con & recog_diode) - nwell_drw
dpantenna = (pactiv_con & recog_diode) & nwell_drw
diode = nactiv_con.join(pactiv_con)

# isolbox derivations for Ant.h
nact_nwell = nactiv_con & nwell_drw.join(pwell_block)
schottky_nbl1 = ((nbulay_drw & recog_diode) & nwell_drw) & nsd_block
isolbox_1_a = nbulay_drw.not_outside(recog_diode).not_outside(nact_nwell)
isolbox_1_b = recog_diode.not_outside(nbulay_drw).not_outside(nact_nwell)
isolbox_1 = isolbox_1_a.join(isolbox_1_b)
isolbox_2 = isolbox_1.not_interacting(schottky_nbl1)
isolbox = isolbox_2.interacting(
    text_drw.texts(case_insensitive_glob("isolbox"), davinci.as_boxes)
)

# ==================================================================================================
# MAIN RUNSET
# ==================================================================================================
logger.info(f"Starting {PROCESS.label} DRC rules.")
# ==================================================================================================
# 7.1 Antenna Rules
# ==================================================================================================
logger.info("Starting 7.1 Antenna Rules table")
# ==================================================================================================
# Ant.a/c
# ==================================================================================================

# Initial Connectivity
connectivity.connect(poly_on_field, gate)
connectivity.connect(gate, cont_drw)
connectivity.connect(poly_on_field, cont_drw)
connectivity.connect(dantenna, cont_drw)
connectivity.connect(dpantenna, cont_drw)
connectivity.connect(diode, cont_drw)

# --------------------------------------------------------------------------------------------------
# Rule Ant.a
# Max. ratio of GatPoly over field oxide area to connected Gate area
# --------------------------------------------------------------------------------------------------
logger.info("Executing rule Ant.a")
ant_a_ratio = float(drc_rules["Ant_a"])
connectivity.extract()
ant_a_errors = connectivity.antenna_check(gate, poly_on_field, ant_a_ratio)
ant_a_errors.output(
    "Ant.a",
    f"7.1 Ant.a: Max. ratio of GatPoly over field oxide area to connected Gate area: {ant_a_ratio}",
)
# -------------------------------------------------------------------------------- end of rule Ant.a

# --------------------------------------------------------------------------------------------------
# Rule Ant.c
# Max. ratio of Cont area to connected Gate area
# --------------------------------------------------------------------------------------------------
logger.info("Executing rule Ant.c")
ant_c_ratio = float(drc_rules["Ant_c"])
connectivity.extract()
ant_c_errors = connectivity.antenna_check(gate, cont_drw, ant_c_ratio)
ant_c_errors.output(
    "Ant.c", f"7.1 Ant.c: Max. ratio of Cont area to connected Gate area: {ant_c_ratio}"
)
# -------------------------------------------------------------------------------- end of rule Ant.c

# ==================================================================================================
# Ant.b/e & Ant.d/f
# ==================================================================================================
# Cumulative Antenna Ratio Calculations
logger.info("Starting cumulative antenna ratio calculations")
# Define the sequence of layers with metadata
# Each entry: (layer, ratio name, expression variable).
layers = [
    (metal1_drw, "m1_ratio", "m"),
    (via1_drw, "v1_ratio", "v"),
    (metal2_drw, "m2_ratio", "m"),
    (via2_drw, "v2_ratio", "v"),
    (metal3_drw, "m3_ratio", "m"),
    (via3_drw, "v3_ratio", "v"),
    (metal4_drw, "m4_ratio", "m"),
    (via4_drw, "v4_ratio", "v"),
    (metal5_drw, "m5_ratio", "m"),
    (topvia1_drw, "tv1_ratio", "v"),
    (topmetal1_drw, "tm1_ratio", "m"),
    (topvia2_drw, "tv2_ratio", "v"),
    (topmetal2_drw, "tm2_ratio", "m"),
]
# The steps SG13CMOS5L has no layer for.
_NOT_IN_CMOS5L = {"m5_ratio", "v4_ratio", "tv2_ratio", "tm2_ratio"}
if PROCESS.is_cmos5l:
    layers = [entry for entry in layers if entry[1] not in _NOT_IN_CMOS5L]
ar_all_layers = None
# Start with contact → metal1
previous = cont_drw
# Connect each layer to the previous one and record its per-net antenna ratio
# (this layer's area on the net / connected gate area).
# SG13CMOS5L follows its KLayout deck and looks for the diode at every layer: only
# a diode connected by the layers made so far protects the gate. SG13G2 looks for
# it once, on the finished net.
for layer, ratio_name, var in layers:
    logger.info(f"Evaluating {ratio_name} ratio")
    connectivity.connect(previous, layer)
    connectivity.extract()
    secondary_layers = {var: layer}
    expression = f"put('{ratio_name}', area({var}) / area)"
    if PROCESS.is_cmos5l:
        secondary_layers["d"] = diode
        diode_name = ratio_name.replace("_ratio", "_has_diode")
        expression += f"; put('{diode_name}', area(d) > 0.16 ? 1 : 0)"
    ar_all_layers = connectivity.evaluate_nets(
        primary_layer=gate,
        secondary_layers=secondary_layers,
        expression=expression,
        into=ar_all_layers,
    )
    previous = layer

# Every hard connection is now registered. Later antenna evaluations reuse the
# current extraction result but never add another rule, so the replay pairs are
# dead weight from this point onward.
connectivity.cache_rule_pairs(False)

if not PROCESS.is_cmos5l:
    # diode existence flag, accumulated onto the same layer
    logger.info("Evaluating diode presence")
    connectivity.extract()
    logger.info("Creating base layer with all individual ratios and diode flag")
    ar_all_layers = connectivity.evaluate_nets(
        primary_layer=gate,
        secondary_layers={"d": diode},
        expression="put('has_diode', area(d) > 0.16 ? 1 : 0)",
        into=ar_all_layers,
    )
# The accumulator's polygons carry their source vertex order, where the old
# join-and-merge path emitted whatever the boolean union canonicalized to. The
# geometry is the same either way, but markers are compared verbatim, so one
# normalizing merge is kept -- now over 586k polygons rather than the 8.2M-ring
# concatenation it used to run on.
_ar_normalized = ar_all_layers.merged_props()
ar_all_layers.forget()
ar_all_layers = _ar_normalized
del _ar_normalized
# ==================================================================================================
# Ant.b/e
# ==================================================================================================
logger.info("Executing rules Ant.b and Ant.e")
# Get the Ant.b/e ratio from the JSON rules
ant_b_ratio = float(drc_rules["Ant_b"])
ant_e_ratio = float(drc_rules["Ant_e"])
# Define the cumulative steps
steps = [
    {"met_name": "Metal1", "ratio": "m1_ratio"},
    {"met_name": "Metal2", "ratio": "sum_m1_m2", "add": "m2_ratio"},
    {"met_name": "Metal3", "ratio": "sum_m1_m3", "add": "m3_ratio"},
    {"met_name": "Metal4", "ratio": "sum_m1_m4", "add": "m4_ratio"},
    {"met_name": "Metal5", "ratio": "sum_m1_m5", "add": "m5_ratio"},
    {"met_name": "TopMetal1", "ratio": "sum_m1_tm1", "add": "tm1_ratio"},
    {"met_name": "TopMetal2", "ratio": "sum_m1_tm2", "add": "tm2_ratio"},
]
if PROCESS.is_cmos5l:
    steps = [step for step in steps if step.get("add") not in _NOT_IN_CMOS5L]


def _diode_flag(ratio_name):
    """The property holding the diode flag that goes with `ratio_name`."""
    return ratio_name.replace("_ratio", "_has_diode") if PROCESS.is_cmos5l else "has_diode"


# Loop through each step
for idx, step in enumerate(steps):
    # Derivations shared by Ant.b_{} and Ant.e_{}
    met_name = step["met_name"]
    ratio = step["ratio"]
    has_diode = _diode_flag(step.get("add", "m1_ratio"))
    if step.get("add"):
        prev_ratio = steps[idx - 1]["ratio"]
        logger.info(f"Evaluating cumulative ratio after {met_name}")
        ar_all_layers.evaluate(
            f"put('{ratio}', value('{prev_ratio}') + value('{step['add']}'))",
            {},
            True,
        )

    # ----------------------------------------------------------------------------------------------
    # Rule Ant.b_{}
    # Max. ratio of cumulative metal area (from Metal1 to TopMetal2) to connected Gate area (without
    # protection diode)
    # Ant.b check (no diode)
    # ----------------------------------------------------------------------------------------------
    logger.info(f"Executing Ant.b_{met_name}")
    ant_b = ar_all_layers.selected_if(
        f"(value('{has_diode}') == 0 && value('{ratio}') >= {ant_b_ratio})"
    )
    ant_b.output(
        f"Ant.b_{met_name}",
        f"7.1 Ant.b_{met_name}: Max. ratio of cumulative {met_name} area to connected Gate area (without protection diode) = {ant_b_ratio}.",
    )
    ant_b.forget()
    # ------------------------------------------------------------------------- end of rule Ant.b_{}

    # ----------------------------------------------------------------------------------------------
    # Rule Ant.e_{}
    # Max. ratio of cumulative metal area (from Metal1 to TopMetal2) to connected Gate area (with
    # protection diode)
    # Ant.e check (with diode)
    # ----------------------------------------------------------------------------------------------
    logger.info(f"Executing Ant.e_{met_name}")
    ant_e = ar_all_layers.selected_if(
        f"(value('{has_diode}') == 1 && value('{ratio}') >= {ant_e_ratio})"
    )
    ant_e.output(
        f"Ant.e_{met_name}",
        f"7.1 Ant.e_{met_name}: Max. ratio of cumulative {met_name} area to connected Gate area (with protection diode) = {ant_e_ratio}.",
    )
    ant_e.forget()
    # ------------------------------------------------------------------------- end of rule Ant.e_{}

# ==================================================================================================
# Ant.d/f
# ==================================================================================================
logger.info("Executing rules Ant.d and Ant.f")
# Get the Ant.d/f ratio from the JSON rules
ant_d_ratio = float(drc_rules["Ant_d"])
ant_f_ratio = float(drc_rules["Ant_f"])
# Define the cumulative steps for vias
via_steps = [
    {"via_name": "Via1", "ratio": "sum_v1", "add": "v1_ratio", "first": True},
    {"via_name": "Via2", "ratio": "sum_v1_v2", "add": "v2_ratio"},
    {"via_name": "Via3", "ratio": "sum_v1_v3", "add": "v3_ratio"},
    {"via_name": "Via4", "ratio": "sum_v1_v4", "add": "v4_ratio"},
    {"via_name": "TopVia1", "ratio": "sum_v1_tv1", "add": "tv1_ratio"},
    {"via_name": "TopVia2", "ratio": "sum_v1_tv2", "add": "tv2_ratio"},
]
if PROCESS.is_cmos5l:
    via_steps = [step for step in via_steps if step["add"] not in _NOT_IN_CMOS5L]
# Loop through each via step
for idx, step in enumerate(via_steps):
    # Derivations shared by Ant.d_{} and Ant.f_{}
    via_name = step["via_name"]
    ratio = step["ratio"]
    has_diode = _diode_flag(step["add"])
    if step.get("first"):
        logger.info(f"Evaluating cumulative ratio after {via_name}")
        ar_all_layers.evaluate(
            f"put('{ratio}', value('{step['add']}'))",
            {},
            True,
        )
    else:
        prev_ratio = via_steps[idx - 1]["ratio"]
        logger.info(f"Evaluating cumulative ratio after {via_name}")
        ar_all_layers.evaluate(
            f"put('{ratio}', value('{prev_ratio}') + value('{step['add']}'))",
            {},
            True,
        )

    # ----------------------------------------------------------------------------------------------
    # Rule Ant.d_{}
    # Max. ratio of cumulative via area (from Via1 to TopVia2) to connected Gate area (without
    # protection diode)
    # Ant.d check (no diode)
    # ----------------------------------------------------------------------------------------------
    logger.info(f"Executing Ant.d_{via_name}")
    ant_d = ar_all_layers.selected_if(
        f"(value('{has_diode}') == 0 && value('{ratio}') >= {ant_d_ratio})"
    )
    ant_d.output(
        f"Ant.d_{via_name}",
        f"7.1 Ant.d_{via_name}: Max. ratio of cumulative {via_name} area to connected Gate area (without protection diode) = {ant_d_ratio}.",
    )
    ant_d.forget()
    # ------------------------------------------------------------------------- end of rule Ant.d_{}

    # ----------------------------------------------------------------------------------------------
    # Rule Ant.f_{}
    # Max. ratio of cumulative via area (from Via1 to TopVia2) to connected Gate area (with
    # protection diode)
    # Ant.f check (with diode)
    # ----------------------------------------------------------------------------------------------
    logger.info(f"Executing Ant.f_{via_name}")
    ant_f = ar_all_layers.selected_if(
        f"(value('{has_diode}') == 1 && value('{ratio}') >= {ant_f_ratio})"
    )
    ant_f.output(
        f"Ant.f_{via_name}",
        f"7.1 Ant.f_{via_name}: Max. ratio of cumulative {via_name} area to connected Gate area (with protection diode) = {ant_f_ratio}.",
    )
    ant_f.forget()
    # ------------------------------------------------------------------------- end of rule Ant.f_{}

ar_all_layers.forget()

# --------------------------------------------------------------------------------------------------
# Rule Ant.g
# Minimum Diode Size
# --------------------------------------------------------------------------------------------------
logger.info("Executing rule Ant.g")
ant_g_min_area = float(drc_rules["Ant_g"])
connectivity.extract()
dantenna_connected = connectivity.antenna_check(gate, dantenna, 0)
connectivity.extract()
dpantenna_connected = connectivity.antenna_check(gate, dpantenna, 0)
ant_g_l1 = dantenna_connected.area(0, ant_g_min_area)
ant_g_l2 = dpantenna_connected.area(0, ant_g_min_area)
ant_g = ant_g_l1.join(ant_g_l2)
ant_g.output(
    "Ant.g", f"7.1 Ant.g: Minimum Size of protection diode (µm²): {ant_g_min_area}"
)
ant_g_l1.forget()
ant_g_l2.forget()
ant_g.forget()
# -------------------------------------------------------------------------------- end of rule Ant.g

# --------------------------------------------------------------------------------------------------
# Rule Ant.h
# dantenna in NWell not allowed
# --------------------------------------------------------------------------------------------------
logger.info("Executing rule Ant.h")
ant_h_errors = ((nactiv_con & recog_diode) - recog_esd).not_interacting(
    isolbox
) & nwell_drw
ant_h_errors.output("Ant.h", "7.1. Ant.h: dantenna in NWell not allowed.")
ant_h_errors.forget()
# -------------------------------------------------------------------------------- end of rule Ant.h

# --------------------------------------------------------------------------------------------------
# Rule Ant.i
# dpantenna in PWell not allowed
# --------------------------------------------------------------------------------------------------
logger.info("Executing rule Ant.i")
ant_i_errors = ((pactiv_con & recog_diode) - recog_esd) - nwell_drw.join(pwell_block)
ant_i_errors.output("Ant.i", "7.1. Ant.i: dpantenna in PWell not allowed.")
# ant_i_errors is a boolean/generation result: it owns its own arrays
# (USAGE.md S16), so `.forget()` on it raises NotImplementedError; Python's
# own GC reclaims it once it goes out of scope.
# -------------------------------------------------------------------------------- end of rule Ant.i

if writer is not None:
    writer.save()
# Only when this script IS the process: run by ihp_sg13g2.py after the main
# checks (another __name__), the density deck may still follow.
if __name__ == "__main__":
    run_support.finish_process(0)
