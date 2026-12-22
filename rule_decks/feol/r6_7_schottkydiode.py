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

from rule_decks.layers_def import nsd_block, salblock_drw


def run(
    *,
    PRECHECK_DRC,
    contbar,
    drc_rules,
    logger,
    schottky_nbl1,
    schottky_nbl_rec,
) -> None:
    # ==============================================================================================
    # 6.7 Schottky diode
    # ==============================================================================================
    logger.info("Starting 6.7 Schottky diode table")
    if not (PRECHECK_DRC):
        # Schottky diode derivations
        schottky_contbar = contbar & schottky_nbl_rec
        schottky_nsd_block = nsd_block & schottky_nbl1
        schottky_salblock = salblock_drw & schottky_nbl1

        # ------------------------------------------------------------------------------------------
        # Rule Sdiod.b
        # Min. and max. nSD:block enclosure of ContBar is 0.40 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Sdiod.b")
        sdiod_b_value = float(drc_rules["Sdiod_b"])
        sdiod_b_contbar_sized = schottky_contbar.sized(sdiod_b_value)
        # Min enclosure side: catch ContBar not enclosed by at least the target value.
        sdiod_b_l1 = schottky_contbar.enclosed(
            schottky_nsd_block, sdiod_b_value, metric=davinci.euclidean
        ).polygons()
        # Max enclosure side: catch nSD:block extensions beyond the expected ContBar + enclosure.
        sdiod_b_l2 = (
            schottky_nsd_block.interacting(schottky_contbar) - sdiod_b_contbar_sized
        )
        sdiod_b_l = sdiod_b_l1.join(sdiod_b_l2)
        sdiod_b_l.output(
            "Sdiod.b",
            f"6.7. Sdiod.b : Min. and max. nSD:block enclosure of ContBar = {sdiod_b_value} um",
        )
        sdiod_b_contbar_sized.forget()
        sdiod_b_l1.forget()
        sdiod_b_l2.forget()
        sdiod_b_l.forget()
        # ---------------------------------------------------------------------- end of rule Sdiod.b

        # ------------------------------------------------------------------------------------------
        # Rule Sdiod.c
        # Min. and max. SalBlock enclosure of ContBar is 0.45 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Sdiod.c")
        sdiod_c_value = float(drc_rules["Sdiod_c"])
        sdiod_c_contbar_sized = schottky_contbar.sized(sdiod_c_value)
        # Min enclosure side: catch ContBar not enclosed by at least the target value.
        sdiod_c_l1 = schottky_contbar.enclosed(
            schottky_salblock, sdiod_c_value, metric=davinci.euclidean
        ).polygons()
        # Max enclosure side: catch SalBlock extensions beyond the expected ContBar + enclosure.
        sdiod_c_l2 = (
            schottky_salblock.interacting(schottky_contbar) - sdiod_c_contbar_sized
        )
        sdiod_c_l = sdiod_c_l1.join(sdiod_c_l2)
        sdiod_c_l.output(
            "Sdiod.c",
            f"6.7. Sdiod.c : Min. and max. SalBlock enclosure of ContBar = {sdiod_c_value} um",
        )
        sdiod_c_contbar_sized.forget()
        sdiod_c_l1.forget()
        sdiod_c_l2.forget()
        sdiod_c_l.forget()
        # ---------------------------------------------------------------------- end of rule Sdiod.c

        # ------------------------------------------------------------------------------------------
        # Rule Sdiod.d
        # Min. and max. ContBar width inside nBuLay is 0.30 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Sdiod.d")
        sdiod_d_value = float(drc_rules["Sdiod_d"])
        sdiod_d_l = schottky_contbar.without_bbox_min(sdiod_d_value)
        sdiod_d_l.output(
            "Sdiod.d",
            f"6.7. Sdiod.d : Min. and max. ContBar width inside nBuLay is {sdiod_d_value} um",
        )
        sdiod_d_l.forget()
        # ---------------------------------------------------------------------- end of rule Sdiod.d

        # ------------------------------------------------------------------------------------------
        # Rule Sdiod.e
        # Min. and max. ContBar length inside nBuLay is 1.00 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Sdiod.e")
        sdiod_e_value = float(drc_rules["Sdiod_e"])
        sdiod_e_l = schottky_contbar.without_bbox_max(sdiod_e_value)
        sdiod_e_l.output(
            "Sdiod.e",
            f"6.7. Sdiod.e : Min. and max. ContBar length inside nBuLay is {sdiod_e_value} um",
        )
        sdiod_e_l.forget()
        # ---------------------------------------------------------------------- end of rule Sdiod.e

        # Release the layers kept for Sdiod.b, Sdiod.c, Sdiod.d and Sdiod.e
        schottky_nsd_block.forget()
        schottky_salblock.forget()
        schottky_contbar.forget()
