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
"""Maximal rules of 6.9 Pad Dimensions; run inside the pad table.

Pad rules are tested only within dfpad (6.9). Fig. 6.8 measures the pad
width on the Passiv opening (aR, a1) and the pad's spaces from its
TopMetal2 (b, d, dR, d1R). So two layers: the pad opening, Passiv AND
dfpad AND TopMetal2 (as the main deck recognises a pad), and the pad metal,
the TopMetal2 inside dfpad that carries an opening. The recommended rules
(the ids ending in R) run unless --no_recommended.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import (
    activ_drw,
    dfpad_drw,
    edgeseal_drw,
    gatpoly_drw,
    mim_drw,
    passiv_drw,
    topmetal1_drw,
    topmetal2_drw,
    topvia2_drw,
    trans_drw,
)
from rule_decks.maximal import checks


def run(
    *,
    drc_rules,
    logger,
    RECOMMENDED=True,
) -> None:
    """Run Pad.aR, Pad.a1, Pad.bR, Pad.d, Pad.dR, Pad.d1R, Pad.gR, Pad.jR and Pad.kR.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    RECOMMENDED : bool
        Whether the recommended rules run (--no_recommended turns them off).
    """
    # ==============================================================================================
    # 6.9 Pad Dimensions -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.9 Pad maximal rules")
    pad_opening = (passiv_drw & dfpad_drw) & topmetal2_drw
    pad_metal = (topmetal2_drw & dfpad_drw).interacting(pad_opening)

    if RECOMMENDED:
        # ------------------------------------------------------------------------------------------
        # Rule Pad.aR
        # Min. recommended Pad width is 30.00 µm (the Passiv opening)
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pad.aR")
        pad_ar_value = float(drc_rules["Pad_aR"])
        pad_ar_l = pad_opening.width(pad_ar_value, metric=davinci.euclidean)
        pad_ar_l.output("Pad.aR", f"6.9. Pad.aR : Min. recommended Pad width: {pad_ar_value} µm")
        pad_ar_l.forget()
        # ----------------------------------------------------------------------- end of rule Pad.aR

    # ----------------------------------------------------------------------------------------------
    # Rule Pad.a1
    # Max. Pad width is 150.00 µm (the Passiv opening)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Pad.a1")
    pad_a1_value = float(drc_rules["Pad_a1"])
    pad_a1_l = checks.wider_than(pad_opening, pad_a1_value)
    pad_a1_l.output("Pad.a1", f"6.9. Pad.a1 : Max. Pad width: {pad_a1_value} µm")
    # --------------------------------------------------------------------------- end of rule Pad.a1

    if RECOMMENDED:
        # ------------------------------------------------------------------------------------------
        # Rule Pad.bR
        # Min. recommended Pad space is 8.40 µm (between pad metals)
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pad.bR")
        pad_br_value = float(drc_rules["Pad_bR"])
        pad_br_l = pad_metal.space(pad_br_value, metric=davinci.euclidean)
        pad_br_l.output("Pad.bR", f"6.9. Pad.bR : Min. recommended Pad space: {pad_br_value} µm")
        pad_br_l.forget()
        # ----------------------------------------------------------------------- end of rule Pad.bR

    # ----------------------------------------------------------------------------------------------
    # Rule Pad.d
    # Min. Pad space to EdgeSeal is 7.50 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Pad.d")
    pad_d_value = float(drc_rules["Pad_d"])
    pad_d_l = pad_metal.separation(edgeseal_drw, pad_d_value, metric=davinci.euclidean)
    pad_d_l.output("Pad.d", f"6.9. Pad.d : Min. Pad space to EdgeSeal: {pad_d_value} µm")
    pad_d_l.forget()
    # ---------------------------------------------------------------------------- end of rule Pad.d

    if RECOMMENDED:
        # ------------------------------------------------------------------------------------------
        # Rule Pad.dR
        # Min. recommended Pad to EdgeSeal space is 25.00 µm (Note 1)
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pad.dR")
        pad_dr_value = float(drc_rules["Pad_dR"])
        pad_dr_l = pad_metal.separation(edgeseal_drw, pad_dr_value, metric=davinci.euclidean)
        pad_dr_l.output(
            "Pad.dR", f"6.9. Pad.dR : Min. recommended Pad to EdgeSeal space: {pad_dr_value} µm"
        )
        pad_dr_l.forget()
        # ----------------------------------------------------------------------- end of rule Pad.dR

        # ------------------------------------------------------------------------------------------
        # Rule Pad.d1R
        # Min. recommended Pad to Activ (inside chip area) space is 11.20 µm: the Activ not under
        # EdgeSeal (the sealring's own Activ is left out).
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pad.d1R")
        pad_d1r_value = float(drc_rules["Pad_d1R"])
        pad_d1r_l = pad_metal.separation(
            activ_drw - edgeseal_drw, pad_d1r_value, metric=davinci.euclidean
        )
        pad_d1r_l.output(
            "Pad.d1R",
            f"6.9. Pad.d1R : Min. recommended Pad to Activ (inside chip area) space: {pad_d1r_value} µm",
        )
        pad_d1r_l.forget()
        # ---------------------------------------------------------------------- end of rule Pad.d1R

        # ------------------------------------------------------------------------------------------
        # Rule Pad.gR
        # Min. recommended TopMetal1 (within dfpad) enclosure of TopVia2 is 1.40 µm
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pad.gR")
        pad_gr_value = float(drc_rules["Pad_gR"])
        pad_topvia2 = topvia2_drw.overlapping(dfpad_drw)
        pad_gr_l = checks.cut_cover_violations(topmetal1_drw, pad_topvia2, pad_gr_value)
        pad_gr_l.output(
            "Pad.gR",
            f"6.9. Pad.gR : Min. recommended TopMetal1 (within dfpad) enclosure of TopVia2: {pad_gr_value} µm",
        )
        # ----------------------------------------------------------------------- end of rule Pad.gR

        # ------------------------------------------------------------------------------------------
        # Rule Pad.jR
        # No devices under Pad allowed (Note 2): the device layers Activ, GatPoly, MIM and TRANS
        # under the pad opening.
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pad.jR")
        device_layers = activ_drw.join(gatpoly_drw).join(mim_drw).join(trans_drw)
        pad_jr_l = device_layers & pad_opening
        pad_jr_l.output("Pad.jR", "6.9. Pad.jR : No devices under Pad allowed")
        # ----------------------------------------------------------------------- end of rule Pad.jR

        # ------------------------------------------------------------------------------------------
        # Rule Pad.kR
        # TopVia2 under Pad not allowed (Note 3)
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pad.kR")
        pad_kr_l = topvia2_drw & pad_opening
        pad_kr_l.output("Pad.kR", "6.9. Pad.kR : TopVia2 under Pad not allowed")
        # ----------------------------------------------------------------------- end of rule Pad.kR
