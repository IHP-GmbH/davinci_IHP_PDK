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

import davinci

from rule_decks import process
from rule_decks.layers_def import (
    metal2_drw,
    metal2_filler,
    metal3_drw,
    metal3_filler,
    metal4_drw,
    metal4_filler,
    metal5_drw,
    metal5_filler,
    via1_drw,
    via2_drw,
    via3_drw,
    via4_drw,
)
from rule_decks.perf_logging import (
    openings_nest,
    timed_space,
    timed_wide_line_separation,
    timed_width,
)


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.17 Metaln
    # ==============================================================================================
    logger.info("Starting 5.17 Metaln table")
    # Metaln derivations
    # Metals/Vias/Fillers lists
    mets_lay = [metal2_drw, metal3_drw, metal4_drw, metal5_drw]
    mets_filler_lay = [metal2_filler, metal3_filler, metal4_filler, metal5_filler]
    vias_lay = [via1_drw, via2_drw, via3_drw, via4_drw]
    metal_start_index = 2
    proc = process.current()
    for index, (met_lay, met_filler_lay, via_lay) in enumerate(
        zip(mets_lay[: proc.metals - 1], mets_filler_lay, vias_lay)
    ):
        # this file's loop body is now disabled -- see below).
        met_no = index + metal_start_index

        # ------------------------------------------------------------------------------------------
        # Rule Mn.a
        # Min. Metaln width is 0.20 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.a")
        mn_a_value = float(drc_rules["Mn_a"])
        mn_a_l = timed_width(
            logger=logger,
            rule_name=f"M{met_no}.a",
            layer=met_lay,
            value=mn_a_value,
        )
        mn_a_l.output(
            f"M{met_no}.a",
            f"5.17. M{met_no}.a: Min. Metal{met_no} width: {mn_a_value} μm.",
        )
        mn_a_l.forget()
        # ------------------------------------------------------------------------- end of rule Mn.a

        # ------------------------------------------------------------------------------------------
        # Rule Mn.b
        # Min. Metaln (drawing + filler) space or notch is 0.21 µm (SG13CMOS5L: drawing only)
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.b")
        mn_b_value = float(drc_rules["Mn_b"])
        mn_b_l = timed_space(
            logger=logger,
            rule_name=f"M{met_no}.b",
            layer=met_lay if proc.is_cmos5l else met_lay.join(met_filler_lay),
            value=mn_b_value,
        )
        mn_b_scope = "" if proc.is_cmos5l else " (drawing + filler)"
        mn_b_l.output(
            f"M{met_no}.b",
            f"5.17. M{met_no}.b: Min. Metal{met_no}{mn_b_scope} space or notch: {mn_b_value} μm.",
        )
        mn_b_l.forget()
        # ------------------------------------------------------------------------- end of rule Mn.b

        if PRECHECK_DRC:
            continue

        # ------------------------------------------------------------------------------------------
        # Rule Mn.e
        # Min. space of Metal(n) lines if, at least one line is wider than 0.39 µm and the parallel
        # run is more than 1.0 µm is 0.24 um
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.e")
        mn_e_value = float(drc_rules["Mn_e"])
        mn_e_width = float(drc_rules["Mn_e_w"])
        mn_e_length = float(drc_rules["Mn_e_cr"])
        mn_e_l1, mn_e_l = timed_wide_line_separation(
            logger=logger,
            rule_name=f"M{met_no}.e",
            layer=met_lay,
            half_width=0.5 * mn_e_width,
            separation=mn_e_value,
            projection_length=mn_e_length,
        )
        mn_e_l.output(
            f"M{met_no}.e",
            f"5.17. M{met_no}.e Min. space of Metal{met_no} lines if, at least one line is wider than {mn_e_width} µm and the parallel run is more than {mn_e_length} µm is {mn_e_value} um",
        )
        mn_e_l.forget()
        # ------------------------------------------------------------------------- end of rule Mn.e

        # ------------------------------------------------------------------------------------------
        # Rule Mn.f
        # Min. space of Metal(n) lines if, at least one line is wider than 10.0 µm and the parallel
        # run is more than 10.0 µm is 0.60 um
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.f")
        mn_f_value = float(drc_rules["Mn_f"])
        mn_f_width = float(drc_rules["Mn_f_w"])
        mn_f_length = float(drc_rules["Mn_f_cr"])
        # Mn.f's wide Metal(n) is opened from Mn.e's when that is exact.
        mn_f_from_e = mn_e_width <= mn_f_width and openings_nest(met_lay)
        mn_f_l1, mn_f_l = timed_wide_line_separation(
            logger=logger,
            rule_name=f"M{met_no}.f",
            layer=met_lay,
            half_width=0.5 * mn_f_width,
            separation=mn_f_value,
            projection_length=mn_f_length,
            narrower_wide=mn_e_l1 if mn_f_from_e else None,
        )
        mn_e_l1.forget()
        mn_f_l.output(
            f"M{met_no}.f",
            f"5.17. M{met_no}.f Min. space of Metal{met_no} lines if, at least one line is wider than {mn_f_width} µm and the parallel run is more than {mn_f_length} µm is {mn_f_value} um",
        )
        mn_f_l1.forget()
        mn_f_l.forget()
        # ------------------------------------------------------------------------- end of rule Mn.f

        # ------------------------------------------------------------------------------------------
        # Rule Mn.g
        # Min. 45-degree bent Metal(n) width if the bent metal length is > 0.5 µm is 0.24 um
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.g")
        mn_g_value = float(drc_rules["Mn_g"])
        mn_g_length = float(drc_rules["Mn_g_min"])
        mn_g_l1 = met_lay.to_edges().with_angle(45, True)
        mn_g_l2 = mn_g_l1.with_length((mn_g_length + 0.001), None)
        mn_g_l = mn_g_l2.width(mn_g_value, metric=davinci.euclidean)
        mn_g_l.output(
            f"M{met_no}.g",
            f"5.17. M{met_no}.g Min. 45-degree bent Metal{met_no} width if the bent metal length is > {mn_g_length} µm is {mn_g_value} um",
        )
        mn_g_l1.forget()
        mn_g_l2.forget()
        mn_g_l.forget()
        # ------------------------------------------------------------------------- end of rule Mn.g

        # ------------------------------------------------------------------------------------------
        # Rule Mn.i
        # Min. space of Metal(n) lines of which at least one is bent by 45-degree is 0.24 um
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.i")
        mn_i_value = float(drc_rules["Mn_i"])
        mn_i_l1 = met_lay.to_edges().with_angle(45, True)
        mn_i_l = met_lay.to_edges().separation(
            mn_i_l1, mn_i_value, metric=davinci.euclidean
        )
        mn_i_l.output(
            f"M{met_no}.i",
            f"5.17. M{met_no}.i Min. space of Metal{met_no} lines of which at least one is bent by 45-degree is {mn_i_value} um",
        )
        mn_i_l1.forget()
        mn_i_l.forget()
        # ------------------------------------------------------------------------- end of rule Mn.i
