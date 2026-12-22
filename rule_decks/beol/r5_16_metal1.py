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

from rule_decks.layers_def import metal1_drw, metal1_filler
from rule_decks.perf_logging import (
    openings_nest,
    timed_space,
    timed_wide_line_separation,
    timed_width,
)
from rule_decks.run_support import rule_selected


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
    rules=None,
) -> None:
    """Run the 5.16 Metal1 rules into the declared report.

    `rules` None runs every rule; a collection of rule names runs only those
    (one rule group of the table, in a worker of its own). M1.b also reads
    `metal1_filler`; no rule depends on another.
    """
    # ==============================================================================================
    # 5.16. Metal1
    # ==============================================================================================
    logger.info("Starting 5.16. Metal1 table")

    # ----------------------------------------------------------------------------------------------
    # Rule M1.a
    # Min. Metal1 width is 0.16 µm
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "M1.a"):
        logger.info("Executing rule M1.a")
        m1_a_value = float(drc_rules["M1_a"])
        m1_a_l = timed_width(
            logger=logger, rule_name="M1.a", layer=metal1_drw, value=m1_a_value
        )
        m1_a_l.output("M1.a", f"5.16. M1.a: Min. Metal1 width: {m1_a_value} μm.")
        m1_a_l.forget()
    # ----------------------------------------------------------------------------- end of rule M1.a

    # ----------------------------------------------------------------------------------------------
    # Rule M1.b
    # Min. Metal1 (drawing + filler) space or notch is 0.18 µm
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "M1.b"):
        logger.info("Executing rule M1.b")
        m1_b_value = float(drc_rules["M1_b"])
        m1_b_l = timed_space(
            logger=logger,
            rule_name="M1.b",
            layer=metal1_drw.join(metal1_filler),
            value=m1_b_value,
        )
        m1_b_l.output(
            "M1.b",
            f"5.16. M1.b: Min. Metal1 (drawing + filler) space or notch: {m1_b_value} μm.",
        )
        m1_b_l.forget()
    # ----------------------------------------------------------------------------- end of rule M1.b

    if not (PRECHECK_DRC):
        # M1.e's wide Metal1, kept for M1.f (which may open from it) and
        # forgotten after M1.f's block, whether M1.f runs in this call or not.
        m1_e_wide = None

        # ------------------------------------------------------------------------------------------
        # Rule M1.e
        # Min. space of Metal1 lines if, at least one line is wider than 0.3 µm and the parallel run
        # is more than 1.0 µm is 0.22 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "M1.e"):
            logger.info("Executing rule M1.e")
            m1_e_value = float(drc_rules["M1_e"])
            m1_e_width = float(drc_rules["M1_e_w"])
            m1_e_length = float(drc_rules["M1_e_cr"])
            m1_e_l1, m1_e_l = timed_wide_line_separation(
                logger=logger,
                rule_name="M1.e",
                layer=metal1_drw,
                half_width=0.5 * m1_e_width,
                separation=m1_e_value,
                projection_length=m1_e_length,
            )
            m1_e_l.output(
                "M1.e",
                f"5.16. M1.e Min. space of Metal1 lines if, at least one line is wider than {m1_e_width} µm and the parallel run is more than {m1_e_length} µm is {m1_e_value} um",
            )
            m1_e_l.forget()
            m1_e_wide = m1_e_l1
        # ------------------------------------------------------------------------- end of rule M1.e

        # ------------------------------------------------------------------------------------------
        # Rule M1.f
        # Min. space of Metal1 lines if, at least one line is wider than 10.0 µm and the parallel
        # run is more than 10.0 µm is 0.60 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "M1.f"):
            logger.info("Executing rule M1.f")
            m1_f_value = float(drc_rules["M1_f"])
            m1_f_width = float(drc_rules["M1_f_w"])
            m1_f_length = float(drc_rules["M1_f_cr"])
            # M1.f's wide Metal1 is opened from M1.e's when that is exact. A
            # rule group without M1.e has no such layer and opens the metal.
            m1_f_from_e = (
                m1_e_wide is not None
                and m1_e_width <= m1_f_width
                and openings_nest(metal1_drw)
            )
            m1_f_l1, m1_f_l = timed_wide_line_separation(
                logger=logger,
                rule_name="M1.f",
                layer=metal1_drw,
                half_width=0.5 * m1_f_width,
                separation=m1_f_value,
                projection_length=m1_f_length,
                narrower_wide=m1_e_wide if m1_f_from_e else None,
            )
            if m1_e_wide is not None:
                m1_e_wide.forget()
                m1_e_wide = None
            m1_f_l.output(
                "M1.f",
                f"5.16. M1.f Min. space of Metal1 lines if, at least one line is wider than {m1_f_width} µm and the parallel run is more than {m1_f_length} µm is {m1_f_value} um",
            )
            m1_f_l1.forget()
            m1_f_l.forget()
        # ------------------------------------------------------------------------- end of rule M1.f

        # Release the layers kept for M1.e and M1.f
        if m1_e_wide is not None:
            m1_e_wide.forget()

        # ------------------------------------------------------------------------------------------
        # Rule M1.g
        # Min. 45-degree bent Metal1 width if the bent metal length is > 0.5 µm is 0.20 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "M1.g"):
            logger.info("Executing rule M1.g")
            m1_g_value = float(drc_rules["M1_g"])
            m1_g_length = float(drc_rules["M1_g_min"])
            m1_g_l1 = metal1_drw.to_edges().with_angle(45, True)
            m1_g_l2 = m1_g_l1.with_length((m1_g_length + 0.001), None)
            m1_g_l = m1_g_l2.width(m1_g_value, metric=davinci.euclidean)
            m1_g_l.output(
                "M1.g",
                f"5.16. M1.g Min. 45-degree bent Metal1 width if the bent metal length is > {m1_g_length} µm is {m1_g_value} um",
            )
            m1_g_l1.forget()
            m1_g_l2.forget()
            m1_g_l.forget()
        # ------------------------------------------------------------------------- end of rule M1.g

        # ------------------------------------------------------------------------------------------
        # Rule M1.i
        # Min. space of Metal1 lines of which at least one is bent by 45-degree is 0.22 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "M1.i"):
            logger.info("Executing rule M1.i")
            m1_i_value = float(drc_rules["M1_i"])
            m1_i_l1 = metal1_drw.to_edges().with_angle(45, True)
            m1_i_l = metal1_drw.to_edges().separation(
                m1_i_l1, m1_i_value, metric=davinci.euclidean
            )
            m1_i_l.output(
                "M1.i",
                f"5.16. M1.i Min. space of Metal1 lines of which at least one is bent by 45-degree is {m1_i_value} um",
            )
            m1_i_l1.forget()
            m1_i_l.forget()
        # ------------------------------------------------------------------------- end of rule M1.i
