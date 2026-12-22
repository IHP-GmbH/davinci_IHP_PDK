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

from rule_decks import process
from rule_decks.layers_def import (
    baspoly_drw,
    biwind_drw,
    colwind_drw,
    deepco_drw,
    empoly_drw,
    flash_drw,
    ldmos_drw,
    metal5_drw,
    metal5_filler,
    mim_drw,
    nbulay_drw,
    nodrc_drw,
    pbiwind_drw,
    pempoly_drw,
    pemwind_drw,
    topmetal2_drw,
    topmetal2_filler,
    topvia2_drw,
    trans_drw,
    via4_drw,
    vmim_drw,
)


def run(
    *,
    logger,
) -> None:
    # ==============================================================================================
    # 3.2. Forbidden
    # ==============================================================================================
    logger.info("Starting 3.2. FORBIDDEN table")
    forb_lays = {
        "biwind": biwind_drw,
        "pemwind": pemwind_drw,
        "baspoly": baspoly_drw,
        "deepco": deepco_drw,
        "pempoly": pempoly_drw,
        "empoly": empoly_drw,
        "ldmos": ldmos_drw,
        "pbiwind": pbiwind_drw,
        "nodrc": nodrc_drw,
        "flash": flash_drw,
        "colwind": colwind_drw,
    }

    # ----------------------------------------------------------------------------------------------
    # Rule forbidden.{}
    # <layer> is forbidden in designs submitted for all 0.13 um techs.
    # Iterate through each layer and output the forbidden rule
    # ----------------------------------------------------------------------------------------------
    for forb_lay, lay in forb_lays.items():
        logger.info(f"Executing rule forbidden.{forb_lay}")
        lay.output(
            f"forbidden.{forb_lay}",
            f"forbidden.{forb_lay} : 3.2. {forb_lay} is forbidden in designs submitted for all 0.13 um techs.",
        )
    # --------------------------------------------------------------------- end of rule forbidden.{}

    if process.current().is_cmos5l:
        # Layers of the SG13G2 stack and devices that SG13CMOS5L does not have.
        cmos5l_forb_lays = {
            "Metal5": metal5_drw,
            "Via4": via4_drw,
            "TopMetal2": topmetal2_drw,
            "TopVia2": topvia2_drw,
            "TRANS": trans_drw,
            "nBuLay": nbulay_drw,
            "MIM": mim_drw,
            "Vmim": vmim_drw,
        }
        cmos5l_forb_fillers = {"Metal5": metal5_filler, "TopMetal2": topmetal2_filler}

        # ------------------------------------------------------------------------------------------
        # Rule CMOS5L.FORB.{}
        # <layer> is prohibited in SG13CMOS5L (M1-M4-TM1 stack).
        # ------------------------------------------------------------------------------------------
        for forb_lay, lay in cmos5l_forb_lays.items():
            logger.info(f"Executing rule CMOS5L.FORB.{forb_lay}")
            lay.output(
                f"CMOS5L.FORB.{forb_lay}",
                f"CMOS5L.FORB.{forb_lay} : 3.2. {forb_lay} layer is prohibited in CMOS5L (M1-M4-TM1 stack).",
            )
        # --------------------------------------------------------------- end of rule CMOS5L.FORB.{}

        # ------------------------------------------------------------------------------------------
        # Rule CMOS5L.FORB.{}.filler
        # <layer>:filler is prohibited in SG13CMOS5L (M1-M4-TM1 stack).
        # ------------------------------------------------------------------------------------------
        for forb_lay, lay in cmos5l_forb_fillers.items():
            logger.info(f"Executing rule CMOS5L.FORB.{forb_lay}.filler")
            lay.output(
                f"CMOS5L.FORB.{forb_lay}.filler",
                f"CMOS5L.FORB.{forb_lay}.filler : 3.2. {forb_lay}.filler layer is prohibited in CMOS5L (M1-M4-TM1 stack).",
            )
        # -------------------------------------------------------- end of rule CMOS5L.FORB.{}.filler
