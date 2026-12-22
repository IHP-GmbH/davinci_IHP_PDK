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

import time

import davinci

from rule_decks import process
from rule_decks.layers_def import cont_drw, edgeseal_drw, metal1_drw
from rule_decks.perf_logging import layer_count


def run(
    *,
    PRECHECK_DRC,
    contbar,
    drc_rules,
    logger,
    npn13g2,
    schottky_nbl1_or_schottky_nw1,
) -> None:
    # ==============================================================================================
    # 5.15. ContBar
    # ==============================================================================================
    logger.info("Starting 5.15. ContBar table")

    cmos5l = process.current().is_cmos5l
    # The SG13CMOS5L KLayout deck has CntB.a and CntB.a1 in its maximal set only.
    if not (PRECHECK_DRC or cmos5l):
        # ------------------------------------------------------------------------------------------
        # Rule CntB.a
        # Min. and max. ContBar width is 0.16 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule CntB.a")
        cntb_a_value = float(drc_rules["CntB_a"])
        cntb_a_l1 = ((contbar - edgeseal_drw) - schottky_nbl1_or_schottky_nw1).width(
            cntb_a_value, metric=davinci.euclidean
        )
        cntb_a_l2 = (
            ((cont_drw - edgeseal_drw) - schottky_nbl1_or_schottky_nw1)
            .sized((-(cntb_a_value / 2.0)))
            .sized((cntb_a_value / 2.0))
        )
        cntb_a_l1.output(
            "CntB.a", f"5.15. CntB.a Min. and max. ContBar width is {cntb_a_value} um"
        )
        cntb_a_l2.output(
            "CntB.a", f"5.15. CntB.a Min. and max. ContBar width is {cntb_a_value} um"
        )
        cntb_a_l1.forget()
        cntb_a_l2.forget()
        # ----------------------------------------------------------------------- end of rule CntB.a

        # ------------------------------------------------------------------------------------------
        # Rule CntB.a1
        # Min. ContBar area is the configured width times the configured length
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule CntB.a1")
        cntb_a1_value = float(drc_rules["CntB_a1"])
        cntb_a1_area = cntb_a_value * cntb_a1_value
        cntb_a1_l = contbar.with_area(None, cntb_a1_area)
        cntb_a1_l.output(
            "CntB.a1",
            f"5.15. CntB.a1: ContBar area below {cntb_a1_area:g} µm² "
            f"(width {cntb_a_value:g} µm, length {cntb_a1_value:g} µm)."
        )
        cntb_a1_l.forget()
        # ---------------------------------------------------------------------- end of rule CntB.a1

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule CntB.b1
        # Min. ContBar space with common run > 5 µm is 0.36 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule CntB.b1")
        cntb_b1_value = float(drc_rules["CntB_b1"])
        cntb_b1_length = float(drc_rules["CntB_b1_l"])
        cntb_b1_l = contbar.space(
            cntb_b1_value,
            projection_limits=davinci.projection_limits((cntb_b1_length + 0.001), None),
        )
        cntb_b1_l.output(
            "CntB.b1",
            f"5.15. CntB.b1 Min. ContBar space with common run > {cntb_b1_length} µm is {cntb_b1_value} um",
        )
        # ---------------------------------------------------------------------- end of rule CntB.b1

        # ------------------------------------------------------------------------------------------
        # Rule CntB.h1
        # Min. Metal1 enclosure of ContBar is 0.05 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule CntB.h1")
        cntb_h1_value = float(drc_rules["CntB_h1"])
        cntb_h1_inner_started = time.perf_counter()
        cntb_h1_inner = contbar if cmos5l else contbar - npn13g2
        logger.info(
            f"[PERF] rule=CntB.h1 phase=inner_derivation "
            f"seconds={time.perf_counter() - cntb_h1_inner_started:.3f} "
            # Counts only when switched on (layer_count); off, each field
            # is "-" and no layer is built for this line.
            f"contbar_paths={layer_count(contbar)} "
            f"npn_paths={'-' if cmos5l else layer_count(npn13g2)} "
            f"inner_paths={layer_count(cntb_h1_inner)} "
            f"outer_paths={layer_count(metal1_drw)}"
        )
        cntb_h1_check_started = time.perf_counter()
        cntb_h1_l = cntb_h1_inner.enclosed(
            metal1_drw, cntb_h1_value, metric=davinci.euclidean
        )
        logger.info(
            f"[PERF] rule=CntB.h1 phase=enclosed_by "
            f"seconds={time.perf_counter() - cntb_h1_check_started:.3f} "
            f"markers={len(cntb_h1_l)}"
        )
        cntb_h1_l.output(
            "CntB.h1",
            f"5.15. CntB.h1 Min. Metal1 enclosure of ContBar is {cntb_h1_value} um",
        )
        # ---------------------------------------------------------------------- end of rule CntB.h1
