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

from rule_decks.layers_def import (
    activ_drw,
    gatpoly_drw,
    gatpoly_filler,
    thickgateox_drw,
)
from rule_decks.perf_logging import timed_space, timed_width
from rule_decks.run_support import rule_selected


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
    ngate,
    pgate,
    rules=None,
) -> None:
    """Run the 5.8 GatPoly rules into the declared report.

    `rules` None runs every rule; a collection of rule names runs only those
    (one rule group of the table, in a worker of its own). No rule reads
    another's derivation: Gat.a1 reads `ngate`, Gat.a2 `pgate`, the others
    read layers only.
    """
    # ==============================================================================================
    # 5.8. GatPoly
    # ==============================================================================================
    logger.info("Starting 5.8. GatPoly table")

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.a
    # Min. GatPoly width is 0.13 µm
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.a"):
        logger.info("Executing rule Gat.a")
        gat_a_value = float(drc_rules["Gat_a"])
        gata_l1 = timed_width(
            logger=logger,
            rule_name="Gat.a",
            layer=gatpoly_drw,
            value=gat_a_value,
        )
        gata_l1.output("Gat.a", f"5.8. Gat.a : Min. GatPoly width: {gat_a_value} µm")
        gata_l1.forget()
    # ---------------------------------------------------------------------------- end of rule Gat.a

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.b
    # Min. GatPoly (drawing + filler) space or notch is 0.18 µm.
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.b"):
        logger.info("Executing rule Gat.b")
        gat_b_value = float(drc_rules["Gat_b"])
        gatb_l1 = timed_space(
            logger=logger,
            rule_name="Gat.b",
            layer=gatpoly_drw.join(gatpoly_filler),
            value=gat_b_value,
        )
        gatb_l1.output(
            "Gat.b",
            f"5.8. Gat.b : Min. GatPoly (drawing + filler) space or notch: {gat_b_value} µm.",
        )
        gatb_l1.forget()
    # ---------------------------------------------------------------------------- end of rule Gat.b

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.d
    # Min. GatPoly space to Activ is 0.07 µm.
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.d"):
        logger.info("Executing rule Gat.d")
        gat_d_value = float(drc_rules["Gat_d"])
        gatd_l1 = gatpoly_drw.separation(activ_drw, gat_d_value, metric=davinci.euclidean)
        gatd_l1.output(
            "Gat.d", f"5.8. Gat.d :Min. GatPoly space to Activ: {gat_d_value} µm."
        )
        gatd_l1.forget()
    # ---------------------------------------------------------------------------- end of rule Gat.d

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule Gat.a1
        # Min. GatPoly width for channel length of 1.2 V NFET is 0.13 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Gat.a1"):
            logger.info("Executing rule Gat.a1")
            gat_a1_value = float(drc_rules["Gat_a1"])
            ngate_lv = ngate - thickgateox_drw
            gat_a1 = (
                ngate_lv.to_edges()
                .inside_part(activ_drw)
                .width(gat_a1_value, metric=davinci.euclidean)
            )
            gat_a1.output(
                "Gat.a1",
                f"5.8. Gat.a1 Min. GatPoly width for channel length of 1.2V NFET is {gat_a1_value} um",
            )
            gat_a1.forget()
        # ----------------------------------------------------------------------- end of rule Gat.a1

        # ------------------------------------------------------------------------------------------
        # Rule Gat.a2
        # Min. GatPoly width for channel length of 1.2 V PFET is 0.13 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Gat.a2"):
            logger.info("Executing rule Gat.a2")
            gat_a2_value = float(drc_rules["Gat_a2"])
            pgate_lv = pgate - thickgateox_drw
            gat_a2 = (
                pgate_lv.to_edges()
                .inside_part(activ_drw)
                .width(gat_a2_value, metric=davinci.euclidean)
            )
            gat_a2.output(
                "Gat.a2",
                f"5.8. Gat.a2 Min. GatPoly width for channel length of 1.2V PFET is {gat_a2_value} um",
            )
            gat_a2.forget()
        # ----------------------------------------------------------------------- end of rule Gat.a2

        # ------------------------------------------------------------------------------------------
        # Rule Gat.g
        # Min. GatPoly width for 45-degree bent shapes if the bend GatPoly length is > 0.39 µm
        # is 0.16 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Gat.g"):
            logger.info("Executing rule Gat.g")
            gat_g_value = float(drc_rules["Gat_g"])
            gat_g_length = float(drc_rules["Gat_g_min"])
            gat_g_p1 = gatpoly_drw.to_edges().with_angle(45, True)
            gat_g_p2 = gat_g_p1.with_length(gat_g_length, None)
            gat_g = gat_g_p2.width(gat_g_value, metric=davinci.euclidean)
            gat_g.output(
                "Gat.g",
                f"5.8. Gat.g Min. GatPoly width for 45-degree bent shapes if the bend GatPoly,length is > 0.39 µm is {gat_g_value} um",
            )
            gat_g_p1.forget()
            gat_g_p2.forget()
            gat_g.forget()
        # ------------------------------------------------------------------------ end of rule Gat.g
