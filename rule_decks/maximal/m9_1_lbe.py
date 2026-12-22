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
"""Maximal rules of 9 Localized Backside Etching (LBE); run inside the lbe table.

LBE.e ("space to dfpad and Passiv") is checked as two rules, one per
layer: LBE.e.dfPad and LBE.e.Passiv.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_drw, dfpad_drw, lbe_drw, passiv_drw
from rule_decks.maximal import checks


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run LBE.b2, LBE.e.dfPad, LBE.e.Passiv and LBE.f into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns, square microns for areas).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 9 LBE -- maximal rules
    # ==============================================================================================
    logger.info("Starting 9 LBE maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule LBE.b2
    # Min. LBE area is 30000.00 µm²
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule LBE.b2")
    lbe_b2_value = float(drc_rules["LBE_b2"])
    lbe_b2_l = checks.area_below(lbe_drw, lbe_b2_value)
    lbe_b2_l.output("LBE.b2", f"9. LBE.b2 : Min. LBE area: {lbe_b2_value} µm²")
    # --------------------------------------------------------------------------- end of rule LBE.b2

    lbe_e_value = float(drc_rules["LBE_e"])
    for target_name, target in (("dfPad", dfpad_drw), ("Passiv", passiv_drw)):

        # ------------------------------------------------------------------------------------------
        # Rule LBE.e.{}
        # Min. LBE space to dfpad and Passiv is 50.00 µm ({} is dfPad or Passiv)
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule LBE.e.{target_name}")
        lbe_e_l = lbe_drw.separation(target, lbe_e_value, metric=davinci.euclidean)
        lbe_e_l.output(
            f"LBE.e.{target_name}",
            f"9. LBE.e.{target_name} : Min. LBE space to {target_name}: {lbe_e_value} µm",
        )
        lbe_e_l.forget()
        # --------------------------------------------------------------------- end of rule LBE.e.{}

    # ----------------------------------------------------------------------------------------------
    # Rule LBE.f
    # Min. LBE space to Activ is 30.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule LBE.f")
    lbe_f_value = float(drc_rules["LBE_f"])
    lbe_f_l = lbe_drw.separation(activ_drw, lbe_f_value, metric=davinci.euclidean)
    lbe_f_l.output("LBE.f", f"9. LBE.f : Min. LBE space to Activ: {lbe_f_value} µm")
    lbe_f_l.forget()
    # ---------------------------------------------------------------------------- end of rule LBE.f
