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
from rule_decks.layers_def import pwell_block, thickgateox_drw


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
    nact_fet,
    ptap,
    schottky_nbl1,
) -> None:
    # ==============================================================================================
    # 5.2 PWell:block
    # ==============================================================================================
    logger.info("Starting 5.2 PWell:block")
    # Pwell:block derivations
    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule PWB.e
        # Min. PWell:block space to (N+Activ not inside ThickGateOx) in PWell is 0.31 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule PWB.e")
        pwb_e_value = float(drc_rules["PWB_e"])
        pwb_e_l1 = nact_fet - thickgateox_drw
        pwb_l = pwell_block.separation(pwb_e_l1, pwb_e_value, metric=davinci.euclidean)
        pwb_l.output(
            "PWB.e",
            f"5.2. PWB.e Min. PWell:block space to (N+Activ not inside ThickGateOx) in PWell is {pwb_e_value} um",
        )
        pwb_e_l1.forget()
        pwb_l.forget()
        # ------------------------------------------------------------------------ end of rule PWB.e

        # ------------------------------------------------------------------------------------------
        # Rule PWB.e1
        # Min. PWell:block space to (N+Activ inside ThickGateOx) in PWell is 0.62 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule PWB.e1")
        pwb_e1_value = float(drc_rules["PWB_e1"])
        pwb_e1_l1 = nact_fet & thickgateox_drw
        pwb_e1_l = pwell_block.separation(
            pwb_e1_l1, pwb_e1_value, metric=davinci.euclidean
        )
        pwb_e1_l.output(
            "PWB.e1",
            f"5.2. PWB.e1 Min. PWell:block space to (N+Activ inside ThickGateOx) in PWell is {pwb_e1_value} um",
        )
        pwb_e1_l1.forget()
        pwb_e1_l.forget()
        # ----------------------------------------------------------------------- end of rule PWB.e1

        # ------------------------------------------------------------------------------------------
        # Rule PWB.f
        # Min. PWell:block space to (P+Activ not inside ThickGateOx) in PWell is 0.24 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule PWB.f")
        pwb_f_value = float(drc_rules["PWB_f"])
        pwb_f_l1 = ptap - thickgateox_drw
        pwb_f_l = pwell_block.separation(
            pwb_f_l1, pwb_f_value, metric=davinci.euclidean
        )
        pwb_f_l.output(
            "PWB.f",
            f"5.2. PWB.f Min. PWell:block space to (P+Activ not inside ThickGateOx) in PWell is {pwb_f_value} um",
        )
        pwb_f_l1.forget()
        pwb_f_l.forget()
        # ------------------------------------------------------------------------ end of rule PWB.f

        # ------------------------------------------------------------------------------------------
        # Rule PWB.f1
        # Min. PWell:block space to (P+Activ inside ThickGateOx) in PWell 0.62 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule PWB.f1")
        pwb_f1_value = float(drc_rules["PWB_f1"])
        pwb_f1_l1 = ptap & thickgateox_drw
        # SG13CMOS5L has no Schottky diode to exclude.
        cmos5l = process.current().is_cmos5l
        pwb_f1_l2 = pwell_block if cmos5l else pwell_block.outside(schottky_nbl1)
        pwb_f1_l = pwb_f1_l2.separation(
            pwb_f1_l1, pwb_f1_value, metric=davinci.euclidean
        )
        pwb_f1_l.output(
            "PWB.f1",
            f"5.2. PWB.f1 Min. PWell:block space to (P+Activ inside ThickGateOx) in PWell {pwb_f1_value} um",
        )
        pwb_f1_l1.forget()
        if not cmos5l:
            pwb_f1_l2.forget()
        pwb_f1_l.forget()
        # ----------------------------------------------------------------------- end of rule PWB.f1
