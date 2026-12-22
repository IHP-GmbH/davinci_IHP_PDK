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
from fractions import Fraction
from pathlib import Path
from typing import Any

import davinci
from davinci.report import report as davinci_report
from davinci.writer.density_notes import global_density_notes

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# after the sys.path line above, which is what makes it importable
from rule_decks.logging_utils import memory_formatter  # noqa: E402
from rule_decks import process  # noqa: E402
from rule_decks import run_support  # noqa: E402
from rule_decks.perf_logging import layer_count  # noqa: E402

LAYER_SPECS = [
    ("activ_drw", 1, 0),
    ("activ_mask", 1, 20),
    ("activ_filler", 1, 22),
    ("gatpoly_drw", 5, 0),
    ("gatpoly_filler", 5, 22),
    ("metal1_drw", 8, 0),
    ("metal1_filler", 8, 22),
    ("metal1_slit", 8, 24),
    ("metal2_drw", 10, 0),
    ("metal2_filler", 10, 22),
    ("metal2_slit", 10, 24),
    ("metal3_drw", 30, 0),
    ("metal3_filler", 30, 22),
    ("metal3_slit", 30, 24),
    ("metal4_drw", 50, 0),
    ("metal4_filler", 50, 22),
    ("metal4_slit", 50, 24),
    ("metal5_drw", 67, 0),
    ("metal5_filler", 67, 22),
    ("metal5_slit", 67, 24),
    ("topmetal1_drw", 126, 0),
    ("topmetal1_filler", 126, 22),
    ("topmetal1_slit", 126, 24),
    ("topmetal2_drw", 134, 0),
    ("topmetal2_filler", 134, 22),
    ("topmetal2_slit", 134, 24),
    ("lbe_drw", 157, 0),
    ("prboundary_drw", 189, 0),
    ("edgeseal_bound", 39, 4),
]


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
        description="Run Davinci IHP SG13G2 density deck.",
        allow_abbrev=False,
    )
    # nargs/const, not store_true: run_drc.py may pass these as `--flag false`,
    # which store_true would read as True while dropping the `false`.

    def _flag(v):
        return str(v).strip().lower() in {"true", "1", "yes", "on"}

    parser.add_argument(
        "--density_sanity", nargs="?", const=True, default=False, type=_flag
    )
    parser.add_argument("--drc_json", default=None)
    parser.add_argument("--drc_json_default", default=None)
    parser.add_argument("--input", default=None)
    parser.add_argument("--log", default=None)
    parser.add_argument(
        "--precheck_drc", nargs="?", const=True, default=False, type=_flag
    )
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


def _format_percent(value: float, digits: int = 2) -> str:
    return f"{value * 100.0:.{digits}f}"


def _as_float(rules: dict[str, Any], key: str) -> float:
    try:
        return float(rules[key])
    except KeyError as exc:
        raise KeyError(f"Missing density DRC rule value: {key}") from exc


def _as_fraction(rules: dict[str, Any], key: str) -> Fraction:
    """A rule value as the EXACT decimal the tech JSON wrote.

    Only for a value the deck then INVERTS. The engine reads a deck's
    number as the decimal its `repr` shows rather than as the binary
    double, which is the right call for a literal -- but a reciprocal
    taken in float first is no longer a literal: `1.0 / 0.06` reprs as
    `16.666666666666668`, so the engine faithfully reads a rational with
    a denominator of 2.5e14, and `antenna_check` refuses it for leaving
    the 2**62 window a wide limb pair holds. Taken exactly, the same
    number is `50/3`. The reference computes this reciprocal in Ruby
    floats; an exact rational is that value's limit, not a departure
    from it.
    """
    try:
        return Fraction(str(rules[key]))
    except KeyError as exc:
        raise KeyError(f"Missing density DRC rule value: {key}") from exc


def _load_drc_values(
    logger: logging.Logger,
    *,
    drc_json: object,
    drc_json_default: object,
) -> dict[str, Any]:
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

    tech_rules: dict[str, Any] = {}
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


def _layer_area(layer: davinci.PolygonSet) -> float:
    return float(layer.area().microns)


def _um(value: Any) -> float:
    """A `Box` measurement as a plain float in microns.

    `Box.left`/`.width` and friends answer a `ScaledInteger` -- an exact
    integer in dbu carrying its own scale -- not a float, so mixing one
    into the tile arithmetic below raises `TypeError: unsupported operand
    type(s) for +: 'ScaledInteger' and 'float'`. The reference works in
    micron floats here (`DBox#left` is a Float), so this is where the two
    domains meet, and it is the ONLY place the conversion happens.
    """
    return float(value.microns)


def _output_global_density_violation(
    rule_name: str,
    description: str,
    chip_bbox: davinci.DBox,
    *,
    layer_area: float,
    chip_area: float,
    ratio: float,
    limit: float,
    mode: str,
) -> None:
    """The chip box as the marker, with the reference deck's eight lines.

    `output_global_density_violation` in the reference `density.drc`
    writes, beside the chip polygon, the text values naming the chip
    box, its area, the layer's area, the ratio, the limit and its mode,
    the gap and the area that gap stands for; the engine spells them
    from the same scalars this deck already holds.
    """
    notes = global_density_notes(
        (
            _um(chip_bbox.left),
            _um(chip_bbox.bottom),
            _um(chip_bbox.right),
            _um(chip_bbox.top),
        ),
        chip_area,
        layer_area,
        ratio,
        limit,
        mode,
    )
    chip_bbox.to_polygon_set().output(rule_name, description, notes=notes)


def _density_tiles_with_backup(
    material_layer: davinci.PolygonSet,
    min_density: float,
    max_density: float,
    *,
    tile_size: float,
    tile_step: float,
    tile_boundary: davinci.PolygonSet,
    bbox: davinci.DBox,
) -> davinci.PolygonSet:
    tile_width = tile_size
    tile_height = tile_size
    tile_step_x = tile_step
    tile_step_y = tile_step

    bbox_left = _um(bbox.left)
    bbox_bottom = _um(bbox.bottom)
    bbox_width = _um(bbox.width)
    bbox_height = _um(bbox.height)

    base_origin_x = bbox_left + (
        (tile_width - tile_step_x) / 2.0 if bbox_width >= tile_width else 0.0
    )
    base_origin_y = bbox_bottom + (
        (tile_height - tile_step_y) / 2.0 if bbox_height >= tile_height else 0.0
    )

    tile_count_x = max(1 + int((bbox_width - tile_width) // tile_step_x), 1)
    tile_count_y = max(1 + int((bbox_height - tile_height) // tile_step_y), 1)

    def scan(
        origin_x: float, origin_y: float, count_x: int, count_y: int
    ) -> davinci.PolygonSet:
        return material_layer.with_density(
            min_density,
            max_density,
            tile_size=(tile_width, tile_height),
            tile_step=(tile_step_x, tile_step_y),
            tile_origin=(origin_x, origin_y),
            tile_count=(count_x, count_y),
            tile_boundary=tile_boundary,
            padding="zero",
        )

    bbox_layer = bbox.to_polygon_set()
    parts: list[davinci.PolygonSet] = []

    # KLayout emits no window for the explicit 1x1 base scan. The backup
    # scans below use at least two windows on one axis to cover that case.
    #
    # RAW before the clip, as the reference spells it (`result.raw.
    # select_inside(boundary_layer)`): the windows overlap by half a
    # step, and a clip on the merged receiver would test their UNION
    # against the chip -- one polygon per rule, dropped whole when any
    # window of it crosses the boundary. Raw, each window is tested
    # alone and each keeps its own measurements for the report.
    if tile_count_x != 1 or tile_count_y != 1:
        parts.append(
            scan(base_origin_x, base_origin_y, tile_count_x, tile_count_y)
            .raw()
            .inside(bbox_layer)
        )

    need_top_row = bbox_height > tile_height + (tile_count_y - 1) * tile_step_y
    need_right_column = bbox_width > tile_width + (tile_count_x - 1) * tile_step_x
    top_origin_y = base_origin_y + max(bbox_height - tile_height, 0.0)
    right_origin_x = base_origin_x + max(bbox_width - tile_width, 0.0)

    if need_top_row:
        parts.append(
            scan(base_origin_x, top_origin_y, max(2, tile_count_x), 1)
            .raw()
            .inside(bbox_layer)
        )
    if need_right_column:
        parts.append(
            scan(right_origin_x, base_origin_y, 1, max(2, tile_count_y))
            .raw()
            .inside(bbox_layer)
        )
    if (need_top_row and bbox_width > tile_width) or (
        need_right_column and bbox_height > tile_height
    ):
        parts.append(
            scan(right_origin_x, top_origin_y, 1, 2).raw().inside(bbox_layer)
        )

    if not parts:
        return material_layer - material_layer

    result = parts[0]
    for part in parts[1:]:
        result = result.join(part)
    return result


def _output_local_density_violations(
    rule_name: str,
    description: str,
    material_layer: davinci.PolygonSet,
    *,
    min_density: float,
    max_density: float,
    tile_size: float,
    tile_step: float,
    chip_layer: davinci.PolygonSet,
    chip_bbox: davinci.DBox,
) -> davinci.PolygonSet:
    violations = _local_density_violations(
        material_layer,
        min_density=min_density,
        max_density=max_density,
        tile_size=tile_size,
        tile_step=tile_step,
        chip_layer=chip_layer,
        chip_bbox=chip_bbox,
    )

    if int(violations.size) > 0:
        violations.output(rule_name, description)
    return violations


def _local_density_violations(
    material_layer: davinci.PolygonSet,
    *,
    min_density: float,
    max_density: float,
    tile_size: float,
    tile_step: float,
    chip_layer: davinci.PolygonSet,
    chip_bbox: davinci.DBox,
) -> davinci.PolygonSet:
    return _density_tiles_with_backup(
        material_layer,
        min_density,
        max_density,
        tile_size=tile_size,
        tile_step=tile_step,
        tile_boundary=chip_layer,
        bbox=chip_bbox,
    )


def _load_layers(
    layout: davinci.Layout, logger: logging.Logger
) -> dict[str, davinci.PolygonSet]:
    logger.info("Read in polygons from layers.")
    layers: dict[str, davinci.PolygonSet] = {}
    for name, layer, datatype in LAYER_SPECS:
        # Through run_support: after the main deck in one process, the layers
        # it already read are reused, not read again.
        polygons = run_support.read_once(layout, "read_layer", layer, datatype)
        layers[name] = polygons
        logger.info(f"{name} has {layer_count(polygons)} polygons")
    return layers


def _log_layer_density(
    logger: logging.Logger,
    layer_name: str,
    area: float,
    ratio: float,
    min_limit: float | None = None,
    max_limit: float | None = None,
) -> None:
    percentage = ratio * 100.0
    if min_limit is not None and max_limit is not None:
        limits = f"[Min = {min_limit * 100.0:.2f}%,  Max = {max_limit * 100.0:.2f}%]"
    elif min_limit is not None:
        limits = f"[Min = {min_limit * 100.0:.2f}%]"
    elif max_limit is not None:
        limits = f"[Max = {max_limit * 100.0:.2f}%]"
    else:
        limits = ""

    logger.info(f"{layer_name:<10} Area      = {area:5.2f} um^2")
    logger.info(f"{layer_name:<10} Density % = {percentage:5.2f}%  {limits}")
    logger.info("")


def _run_global_check(
    logger: logging.Logger,
    *,
    rule_name: str,
    description: str,
    area: float,
    chip_area: float,
    chip_bbox: davinci.DBox,
    limit: float,
    mode: str,
) -> None:
    # ----------------------------------------------------------------------------------------------
    # Rule AFil.g, AFil.g1, GFil.g, M{}.j, M{}.k, TM1.c, TM1.d, TM2.c, TM2.d, LBE.i
    # Min. or Max. global density [%] of the layer the caller names.
    # This function's body IS the rule (AFil.g, AFil.g1, GFil.g, M{}.j,
    # M{}.k, TM1.c, TM1.d, TM2.c, TM2.d, LBE.i -- every global density
    # ratio check shares this one call site, so the style checker sees it
    # as a single templated rule id "{}").
    # ----------------------------------------------------------------------------------------------
    ratio = area / chip_area if chip_area > 0.0 else 0.0
    logger.info(f"Executing rule {rule_name}")
    if (mode == "min" and ratio < limit) or (mode == "max" and ratio > limit):
        _output_global_density_violation(
            rule_name,
            description,
            chip_bbox,
            layer_area=area,
            chip_area=chip_area,
            ratio=ratio,
            limit=limit,
            mode=mode,
        )
    # --------- end of rule AFil.g, AFil.g1, GFil.g, M{}.j, M{}.k, TM1.c, TM1.d, TM2.c, TM2.d, LBE.i


def _slit_density_violation(
    logger: logging.Logger,
    layout: davinci.Layout,
    *,
    drc_rules: dict[str, Any],
    metal_slit: davinci.PolygonSet,
    metal_drawn: davinci.PolygonSet,
    metal_name: str,
    metal_abbrev: str,
) -> tuple[str, str, davinci.PolygonSet]:
    slt_i_val = _as_float(drc_rules, "Slt_i")
    slt_i_inverse = Fraction(1) / _as_fraction(drc_rules, "Slt_i")
    slt_i_half_window = 0.5 * _as_float(drc_rules, "Slt_i_w")

    rule_name = f"Slt.i_{metal_abbrev}"
    logger.info(f"Preparing rule {rule_name}")
    slt_i_l1 = metal_drawn.sized(-slt_i_half_window).sized(slt_i_half_window)
    slt_i_l2 = metal_slit & slt_i_l1

    connectivity = layout.connectivity()
    connectivity.clear_connections()
    connectivity.connect(slt_i_l2, slt_i_l1)
    connectivity.extract()
    slt_i_l3 = connectivity.antenna_check(slt_i_l2, slt_i_l1, slt_i_inverse)

    description = (
        f"Min. {metal_name}:slit density for any Metal plate bigger than "
        f"35µm x 35µm [%] is {_format_percent(slt_i_val)}."
    )
    slt_i_l1.forget()
    slt_i_l2.forget()
    # The ABBREVIATION, not the composed id: the style gate reads a rule id
    # off the literal parts of the `Executing rule ...` f-string, so the
    # caller has to spell `Slt.i_` there. Handing back a fully computed name
    # made this family read as the bare template `{}` -- which is what the
    # global-ratio helper above already is, and two blocks cannot share one
    # id.
    return metal_abbrev, description, slt_i_l3


def main(argv=None, auto=False) -> None:
    """Run the density deck.

    Parameters
    ----------
    argv : list of str, optional
        The switches; None reads the command line. ihp_sg13g2.py passes its
        own when it runs this deck in its process after the main checks, and
        the layout it already opened is then reused (run_support.open_layout).
    auto : bool, optional
        This deck IS the run (--density_only): the deck's auto setup plans
        its threads, memory and device setting (run_support.auto_setup) over
        any --max_threads / --max_memory_gb given. False (the default) after
        the main deck, which keeps the main deck's plan.
    """
    args = _parse_args(argv)
    proc = process.select(args.process)
    exec_start_time = time.time()

    log = args.log
    input_path = args.input
    python_version = args.python_version
    topcell = args.topcell
    report = args.report
    max_memory_gb = args.max_memory_gb
    max_threads = args.max_threads
    precheck_drc = args.precheck_drc
    density_sanity = args.density_sanity

    # The engine settings and the (lazy) read come before the log file: when
    # run_drc.py was not given a top cell, the read settles it and the log
    # and report names carry it (run_support.TOPCELL_TOKEN).
    logger = _setup_logger(None)
    if max_threads is not None:
        davinci.settings.threads = max(1, int(max_threads))
    if max_memory_gb is not None:
        davinci.settings.memory_ceiling_gb = max(1.5, float(max_memory_gb))
    run_support.apply_run_mode(davinci, args.run_mode, logger)
    if not input_path:
        raise ValueError("Density deck requires --input=<layout path>.")
    layout, topcell = run_support.open_layout(davinci, input_path, topcell, logger)
    log = run_support.resolve_path(log, topcell)
    report = run_support.resolve_path(report, topcell)
    run_support.announce_topcell(args.topcell_fd, topcell)

    logger = _setup_logger(log)
    logger.info(
        f"Starting running {proc.label} Davinci DRC Density runset on {input_path}"
    )
    logger.info(f"Python Version for Davinci: {python_version}")
    if auto:
        run_support.auto_setup(
            davinci, logger, tables=1,
            given=(("--max_threads", max_threads), ("--max_memory_gb", max_memory_gb)),
        )
    logger.info("Evaluate switches.")
    if args.run_mode:
        logger.info(f"Run mode: {args.run_mode}")
    logger.info("Deep mode enabled: reading layers and preparing general derivations.")
    logger.info(f"Minimum DRC enabled: {precheck_drc}")
    logger.info(f"Density sanity checks enabled: {density_sanity}")

    # DISABLED-DEP: connectivity warm-up call -- its result was already
    # discarded even before the engine gap (bare `layout.connectivity()`,
    # no assignment), and `layout.connectivity()` does not exist at all.
    # layout.connectivity()
    # END DISABLED-DEP
    logger.info("Loading database to memory is complete.")

    if report:
        report_path = Path(str(report))
        logger.info(f"{proc.label} Davinci DRC Density runset output at: {report_path}")
    else:
        report_path = (
            Path(str(input_path)).parent.resolve() / f"{proc.name}_drc_density.lyrdb"
        )
        logger.info(
            f"{proc.label} Davinci DRC Density runset output at default location: {report_path}"
        )
    report_channel = davinci_report(
        str(report_path), layout, description="Density DRC Run Report at"
    )
    # No `.top_cell` setter exists on davinci's Report -- it is not needed:
    # a report is declared against its layout once, at construction above,
    # and every later call reads cell/topcell context off that layout
    # directly (see davinci.report.report's docstring). This assignment
    # targeted a Cython extension object with no __dict__, so it always
    # raised AttributeError and crashed every density.py invocation, live
    # rules included -- ihp_sg13g2.py and antenna.py never did this.
    drc_rules = _load_drc_values(
        logger,
        drc_json=args.drc_json,
        drc_json_default=args.drc_json_default,
    )
    layers = _load_layers(layout, logger)

    activ_drw = layers["activ_drw"]
    activ_mask = layers["activ_mask"]
    activ_filler = layers["activ_filler"]
    gatpoly_drw = layers["gatpoly_drw"]
    gatpoly_filler = layers["gatpoly_filler"]
    metal1_drw = layers["metal1_drw"]
    metal1_filler = layers["metal1_filler"]
    metal1_slit = layers["metal1_slit"]
    metal2_drw = layers["metal2_drw"]
    metal2_filler = layers["metal2_filler"]
    metal2_slit = layers["metal2_slit"]
    metal3_drw = layers["metal3_drw"]
    metal3_filler = layers["metal3_filler"]
    metal3_slit = layers["metal3_slit"]
    metal4_drw = layers["metal4_drw"]
    metal4_filler = layers["metal4_filler"]
    metal4_slit = layers["metal4_slit"]
    metal5_drw = layers["metal5_drw"]
    metal5_filler = layers["metal5_filler"]
    metal5_slit = layers["metal5_slit"]
    topmetal1_drw = layers["topmetal1_drw"]
    topmetal1_filler = layers["topmetal1_filler"]
    topmetal1_slit = layers["topmetal1_slit"]
    topmetal2_drw = layers["topmetal2_drw"]
    topmetal2_filler = layers["topmetal2_filler"]
    topmetal2_slit = layers["topmetal2_slit"]
    lbe_drw = layers["lbe_drw"]
    prboundary_drw = layers["prboundary_drw"]
    edgeseal_bound = layers["edgeseal_bound"]

    # THE CHIP RECTANGLE, upstream's `CHIP = extent.sized(0.0)` in its place.
    # `layout.extent` is the reference's extent (decision 349): the top cell's
    # box over every layer and text of the layout, read or not, built by
    # probing -- no layer is read for it, and the answer is the same alone
    # and after the main deck in one process. It answers a `Box` -- which is
    # what states an EMPTY design, a thing a layer cannot say -- and
    # `to_polygon_set()` is the one step back to geometry.
    #
    # `layout.flush()` IS NOT UPSTREAM and is gone: `grep -rn flush` over
    # original_klayout_rule_decks/ returns nothing, and a Layout here needs
    # no explicit release.
    chip_extent = layout.extent.to_polygon_set().sized(0.0)
    prboundary_count = int(prboundary_drw.size)
    edgeseal_count = int(edgeseal_bound.size)

    if density_sanity:
        # ------------------------------------------------------------------------------------------
        # Rule DEN.BND.1
        # the density area must be unambiguous -- exactly one prBoundary (189/0) polygon in the cell
        # under test.
        #
        # THE SCOPING NOTE THAT USED TO STAND HERE IS GONE, because the
        # machine no longer agrees with it. It said `Layout(path,
        # top_cell=X).read_layer()` returned the WHOLE file's shapes on
        # this repo's multi-top unit files. Re-measured 2026-09-04 on
        # testing/testcases/unit/density/fail/density_fail.gds:
        #   top_cell="DEN.BND.1" -> 189/0 = 2, 39/4 = 0
        #   top_cell="DEN.BND.2" -> 189/0 = 0, 39/4 = 2
        #   whole file          -> 189/0 = 3, 39/4 = 33
        # which is exactly the isolated-cell answer upstream KLayout gives
        # through `source($input, $topcell)`. The read scopes correctly.
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule DEN.BND.1")
        if prboundary_count > 1:
            logger.warning(
                f"Sanity check: found {prboundary_count} prBoundary polygons on layer 189/0. "
                "Density area may be ambiguous."
            )
            prboundary_drw.output(
                "DEN.BND.1",
                f"Sanity check: expected a single prBoundary (189/0), found {prboundary_count}.",
            )
        # -------------------------------------------------------------------- end of rule DEN.BND.1

        # ------------------------------------------------------------------------------------------
        # Rule DEN.BND.2
        # the density area must be unambiguous -- exactly one
        # EdgeSeal.boundary (39/4) polygon in the cell under test.
        #
        # Same story as DEN.BND.1 just above: the scoping the old note
        # called a bug is measured correct. Upstream oracle cross-check for
        # this cell: -rd topcell=DEN.BND.2 -> exactly 2 DEN.BND.2 items,
        # 0 DEN.BND.1 items, which is what the read gives.
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule DEN.BND.2")
        if edgeseal_count > 1:
            logger.warning(
                f"Sanity check: found {edgeseal_count} EdgeSeal.boundary polygons on layer 39/4. "
                "Density area may be ambiguous."
            )
            edgeseal_bound.output(
                "DEN.BND.2",
                f"Sanity check: expected a single EdgeSeal.boundary (39/4), found {edgeseal_count}.",
            )
        # -------------------------------------------------------------------- end of rule DEN.BND.2

        if prboundary_count > 0 and edgeseal_count > 0:
            # `.area()` (via `_layer_area`) used to raise `RuntimeError:
            # flatten needs exactly one top cell` on this file's 37 tops.
            # FIXED IN THE ENGINE 2026-09-04: the flatten is rooted at the
            # top the open settled on rather than re-derived from the graph.
            pr_area = _layer_area(prboundary_drw)
            edgeseal_area = _layer_area(edgeseal_bound)
            ref_area = max(abs(pr_area), abs(edgeseal_area))
            area_delta_ratio = (
                0.0 if ref_area == 0.0 else abs(pr_area - edgeseal_area) / ref_area
            )
            logger.warning(
                "Sanity check: both prBoundary (189/0) and EdgeSeal.boundary (39/4) are present. "
                "prBoundary takes precedence for density area."
            )
            if area_delta_ratio > 0.01:
                chip_extent.output(
                    "DEN.BND.3",
                    (
                        "Sanity check: both boundary layers exist and differ in area by "
                        f"{_format_percent(area_delta_ratio)}%. prBoundary is used for density."
                    ),
                )
    else:
        logger.info(
            "Density sanity markers are disabled (set -rd density_sanity=true to enable)."
        )

    # Chip area selection priority: prBoundary > EdgeSeal.boundary > full
    # layout extent. This is the reference deck's own order, stated in
    # `rule_decks/density.drc` both as that comment and, for the case where
    # both boundaries exist, in words: "prBoundary takes precedence for
    # density area." It is a three-tier FALLBACK, not a choice, so the
    # both-present case needs no decision -- the sanity block above already
    # warns and emits DEN.BND.3 when the two disagree by more than 1%.
    if prboundary_count > 0:
        chip_for_density = prboundary_drw
        chip_area = _layer_area(chip_for_density)
        logger.info(f"Using prBoundary (189/0) for chip area: {chip_area} um^2.")
    elif edgeseal_count > 0:
        chip_for_density = edgeseal_bound
        chip_area = _layer_area(chip_for_density)
        logger.info(f"Using EdgeSeal.boundary (39/4) for chip area: {chip_area} um^2.")
    else:
        chip_for_density = chip_extent
        chip_area = _layer_area(chip_for_density)
        logger.info(
            f"No prBoundary found. Using layout extent for chip area: {chip_area} um^2."
        )

    if chip_area <= 0.0:
        # NOTHING TO MEASURE (the owner, 08 Dec 2026): no prBoundary, no
        # EdgeSeal.boundary and an extent of no area (a layout with no shape),
        # so the chip area is zero and a density -- a share of that area -- is not
        # defined. The density rules report no markers and the run goes on to
        # its verdict, instead of failing the whole run (a small structure
        # without density layers, such as the maximal-rule testcases).
        logger.info(
            "Density: the chip area is zero (no prBoundary, no EdgeSeal.boundary "
            "and an extent of no area); the density rules have "
            "nothing to measure and report no markers."
        )
        report_channel.save()
        return

    chip_bbox = chip_for_density.bbox
    logger.info(f"Using bbox {chip_bbox} for density window origin.")
    extent_area = _layer_area(chip_extent)
    if chip_area < extent_area * 0.99:
        logger.warning(
            f"Layout extent ({extent_area} um^2) > chip boundary ({chip_area} um^2). "
            "Shapes exist outside boundary."
        )
    logger.info(f"Total area of the design is {chip_area} um^2.")

    logger.info(f"Starting density {proc.label} derivations.")
    activ = activ_drw | activ_filler | activ_mask
    activ_drw.forget()
    activ_filler.forget()
    activ_mask.forget()

    logger.info(f"Starting {proc.label} DENSITY DRC rules.")

    logger.info("Computing activ area and density...")
    act_area = _layer_area(activ)
    act_dens_ratio = act_area / chip_area
    afil_g_val = _as_float(drc_rules, "AFil_g")
    afil_g1_val = _as_float(drc_rules, "AFil_g1")
    _run_global_check(
        logger,
        rule_name="AFil.g",
        description=f"5.6. AFil.g: Min. global Activ density [%]: {_format_percent(afil_g_val)}.",
        area=act_area,
        chip_area=chip_area,
        chip_bbox=chip_bbox,
        limit=afil_g_val,
        mode="min",
    )
    _run_global_check(
        logger,
        rule_name="AFil.g1",
        description=f"5.6. AFil.g1: Max. global Activ density [%]: {_format_percent(afil_g1_val)}.",
        area=act_area,
        chip_area=chip_area,
        chip_bbox=chip_bbox,
        limit=afil_g1_val,
        mode="max",
    )

    afil_g_w = _as_float(drc_rules, "AFil_g_w")
    act_step = 0.5 * afil_g_w
    afil_g2_val = _as_float(drc_rules, "AFil_g2")

    # ----------------------------------------------------------------------------------------------
    # Rule AFil.g2
    # Min. Activ coverage ratio for any 800 x 800 µm2 chip area [%]= 25.00.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule AFil.g2")
    afilg2_min = _output_local_density_violations(
        "AFil.g2",
        (
            f"5.6. AFil.g2: Min. Activ coverage ratio for any {afil_g_w} x {afil_g_w} "
            f"um2 chip area [%]: {_format_percent(afil_g2_val)}."
        ),
        activ,
        min_density=0.0,
        max_density=afil_g2_val,
        tile_size=afil_g_w,
        tile_step=act_step,
        chip_layer=chip_for_density,
        chip_bbox=chip_bbox,
    )
    afilg2_min.forget()
    # -------------------------------------------------------------------------- end of rule AFil.g2

    # Derivations used by AFil.g3
    afil_g3_val = _as_float(drc_rules, "AFil_g3")

    # ----------------------------------------------------------------------------------------------
    # Rule AFil.g3
    # Max. Activ coverage ratio for any 800 x 800 µm2 chip area [%]= 65.00.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule AFil.g3")
    afilg3_max = _output_local_density_violations(
        "AFil.g3",
        (
            f"5.6. AFil.g3: Max. Activ coverage ratio for any {afil_g_w} x {afil_g_w} "
            f"um2 chip area [%]: {_format_percent(afil_g3_val)}."
        ),
        activ,
        min_density=afil_g3_val,
        max_density=1.0,
        tile_size=afil_g_w,
        tile_step=act_step,
        chip_layer=chip_for_density,
        chip_bbox=chip_bbox,
    )
    afilg3_max.forget()
    # -------------------------------------------------------------------------- end of rule AFil.g3

    activ.forget()

    poly = gatpoly_drw | gatpoly_filler
    gatpoly_drw.forget()
    gatpoly_filler.forget()
    logger.info("Computing poly area and density...")
    poly_area = _layer_area(poly)
    poly_dens_ratio = poly_area / chip_area
    gfil_g_val = _as_float(drc_rules, "GFil_g")
    _run_global_check(
        logger,
        rule_name="GFil.g",
        description=f"5.9. GFil.g: Min. global GatPoly density [%]: {_format_percent(gfil_g_val)}.",
        area=poly_area,
        chip_area=chip_area,
        chip_bbox=chip_bbox,
        limit=gfil_g_val,
        mode="min",
    )
    poly.forget()

    m1_j_val = _as_float(drc_rules, "M1_j")
    m1_k_val = _as_float(drc_rules, "M1_k")
    mn_j_val = _as_float(drc_rules, "Mn_j")
    mn_k_val = _as_float(drc_rules, "Mn_k")
    mfil_h_w = _as_float(drc_rules, "MFil_h_w")
    met_step = 0.5 * mfil_h_w
    mfil_h_val = _as_float(drc_rules, "MFil_h")
    mfil_k_val = _as_float(drc_rules, "MFil_k")

    metal_specs = [
        (1, "metal1", "M1", metal1_drw, metal1_filler, metal1_slit),
        (2, "metal2", "M2", metal2_drw, metal2_filler, metal2_slit),
        (3, "metal3", "M3", metal3_drw, metal3_filler, metal3_slit),
        (4, "metal4", "M4", metal4_drw, metal4_filler, metal4_slit),
        (5, "metal5", "M5", metal5_drw, metal5_filler, metal5_slit),
    ]
    metal_areas: list[float] = []
    metal_dens_ratios: list[float] = []
    metal_local_violations: list[tuple[str, str, davinci.PolygonSet]] = []
    slit_violations: list[tuple[str, str, davinci.PolygonSet]] = []

    for metal_no, metal_name, metal_abbrev, drawn, filler, slit in metal_specs[: proc.metals]:
        # Derivations shared by MFil.h and MFil.k
        material = (drawn | filler) - slit
        filler.forget()
        logger.info(f"Computing metal{metal_no} area and density...")
        metal_area = _layer_area(material)
        metal_ratio = metal_area / chip_area
        metal_areas.append(metal_area)
        metal_dens_ratios.append(metal_ratio)

        min_limit = m1_j_val if metal_no == 1 else mn_j_val
        max_limit = m1_k_val if metal_no == 1 else mn_k_val
        section = "5.16" if metal_no == 1 else "5.17"
        _run_global_check(
            logger,
            rule_name=f"M{metal_no}.j",
            description=(
                f"{section}. M{metal_no}.j: Min. global Metal{metal_no} density [%]: "
                f"{_format_percent(min_limit)}."
            ),
            area=metal_area,
            chip_area=chip_area,
            chip_bbox=chip_bbox,
            limit=min_limit,
            mode="min",
        )
        _run_global_check(
            logger,
            rule_name=f"M{metal_no}.k",
            description=(
                f"{section}. M{metal_no}.k: Max. global Metal{metal_no} density [%]: "
                f"{_format_percent(max_limit)}."
            ),
            area=metal_area,
            chip_area=chip_area,
            chip_bbox=chip_bbox,
            limit=max_limit,
            mode="max",
        )

        # ------------------------------------------------------------------------------------------
        # Rule MFil.h
        # Min. Metal(n) and Metal(n):filler coverage ratio for any 800 x 800 µm2 chip area [%]=
        # 25.0.
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{metal_no}Fil.h")
        mfilh_description = (
            f"5.18. M{metal_no}Fil.h: Min. Metal{metal_no} and Metal{metal_no}:filler "
            f"coverage ratio for any {mfil_h_w} x {mfil_h_w} um2 chip area [%]: "
            f"{_format_percent(mfil_h_val)}"
        )
        mfilh_min = _local_density_violations(
            material,
            min_density=0.0,
            max_density=mfil_h_val,
            tile_size=mfil_h_w,
            tile_step=met_step,
            chip_layer=chip_for_density,
            chip_bbox=chip_bbox,
        )
        metal_local_violations.append(
            (f"M{metal_no}Fil.h", mfilh_description, mfilh_min)
        )
        # ----------------------------------------------------------------------- end of rule MFil.h

        # ------------------------------------------------------------------------------------------
        # Rule MFil.k
        # Max. Metal(n) and Metal(n):filler coverage ratio for any 800 x 800 µm2 chip area [%]=
        # 75.0.
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{metal_no}Fil.k")
        mfilk_description = (
            f"5.18. M{metal_no}Fil.k: Max. Metal{metal_no} and Metal{metal_no}:filler "
            f"coverage ratio for any {mfil_h_w} x {mfil_h_w} um2 chip area [%]: "
            f"{_format_percent(mfil_k_val)}."
        )
        mfilk_max = _local_density_violations(
            material,
            min_density=mfil_k_val,
            max_density=1.0,
            tile_size=mfil_h_w,
            tile_step=met_step,
            chip_layer=chip_for_density,
            chip_bbox=chip_bbox,
        )
        metal_local_violations.append(
            (f"M{metal_no}Fil.k", mfilk_description, mfilk_max)
        )
        # ----------------------------------------------------------------------- end of rule MFil.k

        material.forget()

        if not precheck_drc:
            slit_violations.append(
                _slit_density_violation(
                    logger,
                    layout,
                    drc_rules=drc_rules,
                    metal_slit=slit,
                    metal_drawn=drawn,
                    metal_name=metal_name,
                    metal_abbrev=metal_abbrev,
                )
            )
        drawn.forget()
        slit.forget()

    for rule_name, description, violations in metal_local_violations:
        if int(violations.size) > 0:
            violations.output(rule_name, description)
        violations.forget()

    topmetal1 = (topmetal1_drw | topmetal1_filler) - topmetal1_slit
    topmetal1_filler.forget()
    logger.info("Computing TopMetal1 area and density...")
    tm1_area = _layer_area(topmetal1)
    tm1_dens_ratio = tm1_area / chip_area
    tm1_c_val = _as_float(drc_rules, "TM1_c")
    tm1_d_val = _as_float(drc_rules, "TM1_d")
    _run_global_check(
        logger,
        rule_name="TM1.c",
        description=f"5.22. TM1.c: Min. global TopMetal1 density [%]: {_format_percent(tm1_c_val)}.",
        area=tm1_area,
        chip_area=chip_area,
        chip_bbox=chip_bbox,
        limit=tm1_c_val,
        mode="min",
    )
    _run_global_check(
        logger,
        rule_name="TM1.d",
        description=f"5.22. TM1.d: Max. global TopMetal1 density [%]: {_format_percent(tm1_d_val)}",
        area=tm1_area,
        chip_area=chip_area,
        chip_bbox=chip_bbox,
        limit=tm1_d_val,
        mode="max",
    )
    topmetal1.forget()
    if not precheck_drc:
        slit_violations.append(
            _slit_density_violation(
                logger,
                layout,
                drc_rules=drc_rules,
                metal_slit=topmetal1_slit,
                metal_drawn=topmetal1_drw,
                metal_name="topmetal1",
                metal_abbrev="TM1",
            )
        )
    topmetal1_drw.forget()
    topmetal1_slit.forget()

    if not proc.is_cmos5l:
        topmetal2 = (topmetal2_drw | topmetal2_filler) - topmetal2_slit
        topmetal2_filler.forget()
        logger.info("Computing TopMetal2 area and density...")
        tm2_area = _layer_area(topmetal2)
        tm2_dens_ratio = tm2_area / chip_area
        tm2_c_val = _as_float(drc_rules, "TM2_c")
        tm2_d_val = _as_float(drc_rules, "TM2_d")
        _run_global_check(
            logger,
            rule_name="TM2.c",
            description=f"5.25. TM2.c: Min. global TopMetal2 density [%]: {_format_percent(tm2_c_val)}.",
            area=tm2_area,
            chip_area=chip_area,
            chip_bbox=chip_bbox,
            limit=tm2_c_val,
            mode="min",
        )
        _run_global_check(
            logger,
            rule_name="TM2.d",
            description=f"5.25. TM2.d: Max. global TopMetal2 density [%]: {_format_percent(tm2_d_val)}.",
            area=tm2_area,
            chip_area=chip_area,
            chip_bbox=chip_bbox,
            limit=tm2_d_val,
            mode="max",
        )
        topmetal2.forget()
        if not precheck_drc:
            slit_violations.append(
                _slit_density_violation(
                    logger,
                    layout,
                    drc_rules=drc_rules,
                    metal_slit=topmetal2_slit,
                    metal_drawn=topmetal2_drw,
                    metal_name="topmetal2",
                    metal_abbrev="TM2",
                )
            )
        topmetal2_drw.forget()
        topmetal2_slit.forget()

    logger.info("Computing LBE area and density...")
    lbe_area = _layer_area(lbe_drw)
    lbe_dens_ratio = lbe_area / chip_area
    lbe_i_val = _as_float(drc_rules, "LBE_i")
    _run_global_check(
        logger,
        rule_name="LBE.i",
        description=f"9.1. LBE.i: Max. global LBE density [%]: {_format_percent(lbe_i_val)}.",
        area=lbe_area,
        chip_area=chip_area,
        chip_bbox=chip_bbox,
        limit=lbe_i_val,
        mode="max",
    )
    lbe_drw.forget()

    if not precheck_drc:
        # ------------------------------------------------------------------------------------------
        # Rule Slt.i_{}
        # Min. Metal:slit density for any Metal plate bigger than 35 µm x 35 µm [%] is 6.00 %
        # ------------------------------------------------------------------------------------------
        for metal_abbrev, description, violations in slit_violations:
            # The id is spelled out in the log line and computed in the
            # emit. That asymmetry is deliberate. A rule BLOCK runs to the
            # next `Executing rule` line IN ITS OWN SUITE, but the ids it
            # emits are collected from the whole subtree -- so AFil.g3, the
            # last marker in this function's top suite, reaches down into
            # this loop. Spelling the id here would make AFil.g3 read as
            # emitting `Slt.i_{}`; spelling it above is what keeps this
            # family from colliding with the global-ratio helper's own
            # computed `{}`.
            rule_name = f"Slt.i_{metal_abbrev}"
            logger.info(f"Executing rule Slt.i_{metal_abbrev}")
            violations.output(rule_name, description)
            violations.forget()
        # --------------------------------------------------------------------- end of rule Slt.i_{}

    logger.info("#" * 50)
    logger.info(f"{'Density Report'.center(48)}#")
    logger.info("#" * 50)
    logger.info("")
    logger.info("Layer areas and percentages (units: um^2)")
    logger.info("-" * 50)
    logger.info("")
    logger.info(f"Total Area     = {chip_area:.2f} um^2")
    logger.info("")
    _log_layer_density(
        logger, "Activ", act_area, act_dens_ratio, afil_g_val, afil_g1_val
    )
    _log_layer_density(logger, "GatPoly", poly_area, poly_dens_ratio, gfil_g_val)
    for metal_no, (metal_area, metal_ratio) in enumerate(
        zip(metal_areas, metal_dens_ratios), start=1
    ):
        _log_layer_density(
            logger,
            f"Metal{metal_no}",
            metal_area,
            metal_ratio,
            m1_j_val if metal_no == 1 else mn_j_val,
            m1_k_val if metal_no == 1 else mn_k_val,
        )
    _log_layer_density(
        logger, "TopMetal1", tm1_area, tm1_dens_ratio, tm1_c_val, tm1_d_val
    )
    if not proc.is_cmos5l:
        _log_layer_density(
            logger, "TopMetal2", tm2_area, tm2_dens_ratio, tm2_c_val, tm2_d_val
        )
    _log_layer_density(logger, "LBE", lbe_area, lbe_dens_ratio, None, lbe_i_val)

    run_time = time.time() - exec_start_time
    logger.info(
        f"Davinci DRC run for density table completed in {round(run_time, 2)} seconds"
    )
    report_channel.save()


if __name__ == "__main__":
    main(auto=True)
    run_support.finish_process(0)
