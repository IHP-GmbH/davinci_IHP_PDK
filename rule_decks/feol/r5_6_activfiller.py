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
    activ_drw,
    activ_filler,
    cont_drw,
    gatpoly_drw,
    nbulay_drw,
    nsd_block,
    nwell_drw,
    pwell_block,
    salblock_drw,
    trans_drw,
)


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.6 Activ:filler
    # ==============================================================================================
    logger.info("Starting 5.6 Activ:filler table")
    # Activ:filler derivations
    afil_c_g = cont_drw.join(gatpoly_drw)
    cmos5l = process.current().is_cmos5l
    # SG13CMOS5L has no nBuLay.
    afil_d_g = nwell_drw if cmos5l else nwell_drw.join(nbulay_drw)

    # ----------------------------------------------------------------------------------------------
    # Rule AFil.c1
    # Min. Activ:filler space to Activ is 0.42 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule AFil.c1")
    afil_c1_value = float(drc_rules["AFil_c1"])
    afil_c1 = activ_drw.separation(
        activ_filler, afil_c1_value, metric=davinci.euclidean
    )
    afil_c1_text = (
        f"5.6. AFil.c1 Min. Activ:filler space to Activ is {afil_c1_value} um"
    )
    afil_c1.output("AFil.c1", afil_c1_text)
    if cmos5l:
        # The spacing check does not see filler drawn over the layer.
        afil_c1_ovl = activ_drw & activ_filler
        afil_c1_ovl.output("AFil.c1", afil_c1_text)
    afil_c1.forget()
    # -------------------------------------------------------------------------- end of rule AFil.c1

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule AFil.c
        # Min. Activ:filler space to Cont, GatPoly is 1.10 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule AFil.c")
        afil_c_value = float(drc_rules["AFil_c"])
        afil_c_l = afil_c_g.separation(
            activ_filler, afil_c_value, metric=davinci.euclidean
        )
        afil_c_l.output(
            "AFil.c",
            f"5.6. AFil.c Min. Activ:filler space to Cont, GatPoly is {afil_c_value} um",
        )
        # ----------------------------------------------------------------------- end of rule AFil.c

        # Release the layers kept for AFil.c
        afil_c_g.forget()
        afil_c_l.forget()

        # ------------------------------------------------------------------------------------------
        # Rule AFil.d
        # Min. Activ:filler space to NWell, nBuLay is 1.00 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule AFil.d")
        afil_d_value = float(drc_rules["AFil_d"])
        afil_d_l1 = afil_d_g.separation(
            activ_filler, afil_d_value, metric=davinci.euclidean
        )
        afil_d_l2 = activ_filler.enclosed(
            nwell_drw, afil_d_value, metric=davinci.euclidean
        )
        afil_d_l = afil_d_l1.join(afil_d_l2)
        if not cmos5l:
            afil_d_l3 = activ_filler.enclosed(
                nbulay_drw, afil_d_value, metric=davinci.euclidean
            )
            afil_d_l = afil_d_l.join(afil_d_l3)
        afil_d_wells = "NWell" if cmos5l else "NWell, nBuLay"
        afil_d_l.output(
            "AFil.d",
            f"5.6. AFil.d Min. Activ:filler space to {afil_d_wells} is {afil_d_value} um",
        )
        # ----------------------------------------------------------------------- end of rule AFil.d

        # Release the layers kept for AFil.d
        if not cmos5l:
            afil_d_g.forget()
            afil_d_l3.forget()
        afil_d_l1.forget()
        afil_d_l2.forget()
        afil_d_l.forget()

        # ------------------------------------------------------------------------------------------
        # Rule AFil.e
        # Min. Activ:filler space to TRANS is 1.00 um
        # ------------------------------------------------------------------------------------------
        # Not in SG13CMOS5L, where TRANS itself is forbidden.
        if not cmos5l:
            logger.info("Executing rule AFil.e")
            afil_e_value = float(drc_rules["AFil_e"])
            afil_e = trans_drw.separation(
                activ_filler, afil_e_value, metric=davinci.euclidean
            )
            afil_e.output(
                "AFil.e",
                f"5.6. AFil.e Min. Activ:filler space to TRANS is {afil_e_value} um",
            )
            afil_e.forget()
        # ----------------------------------------------------------------------- end of rule AFil.e

        # ------------------------------------------------------------------------------------------
        # Rule AFil.j
        # Min. nSD:block and SalBlock enclosure of Activ:filler inside PWell:block is 0.25 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule AFil.j")
        afil_j_value = float(drc_rules["AFil_j"])
        afil_j_l1 = nsd_block & pwell_block
        afil_j_l2 = salblock_drw & pwell_block
        afil_j_l3 = activ_filler.enclosed(
            afil_j_l1, afil_j_value, metric=davinci.euclidean
        )
        afil_j_l4 = activ_filler.enclosed(
            afil_j_l2, afil_j_value, metric=davinci.euclidean
        )
        afil_j_l = afil_j_l3.join(afil_j_l4)
        afil_j_l.output(
            "AFil.j",
            f"5.6. AFil.j Min. nSD:block and SalBlock enclosure of Activ:filler inside PWell:block is {afil_j_value} um",
        )
        afil_j_l1.forget()
        afil_j_l2.forget()
        afil_j_l3.forget()
        afil_j_l4.forget()
        afil_j_l.forget()
        # ----------------------------------------------------------------------- end of rule AFil.j
