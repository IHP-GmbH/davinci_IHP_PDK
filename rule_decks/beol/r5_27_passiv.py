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
    edgeseal_drw,
    passiv_drw,
    topmetal1_drw,
    topmetal2_drw,
)


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.27. Passiv
    # ==============================================================================================
    logger.info("Starting 5.27. Passiv table")

    # ----------------------------------------------------------------------------------------------
    # Rule Pas.a
    # Min. Passiv width is 2.10 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Pas.a")
    pas_a_value = float(drc_rules["Pas_a"])
    pas_a_l = passiv_drw.width(pas_a_value, metric=davinci.euclidean)
    pas_a_l.output("Pas.a", f"5.27. Pas.a: Min. Passiv width: {pas_a_value} µm")
    pas_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule Pas.a

    # ----------------------------------------------------------------------------------------------
    # Rule Pas.b
    # Min. Passiv space or notch is 3.50 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Pas.b")
    pas_b_value = float(drc_rules["Pas_b"])
    pas_b_l = passiv_drw.space(pas_b_value, metric=davinci.euclidean)
    pas_b_l.output(
        "Pas.b", f"5.27. Pas.b: Min. Passiv space or notch: {pas_b_value} µm"
    )
    pas_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule Pas.b

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule Pas.c
        # Min. TopMetal2 (SG13CMOS5L: TopMetal1) enclosure of Passiv is 2.10 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pas.c")
        pas_c_value = float(drc_rules["Pas_c"])
        proc = process.current()
        top_metal = topmetal1_drw if proc.is_cmos5l else topmetal2_drw
        pas_c_l1 = passiv_drw & edgeseal_drw.holes()
        pas_c_l2 = pas_c_l1.enclosed(
            top_metal, pas_c_value, metric=davinci.euclidean
        ).polygons()
        pas_c_l3 = pas_c_l1 - top_metal
        pas_c_l = pas_c_l2.join(pas_c_l3)
        pas_c_l.output(
            "Pas.c",
            f"5.27. Pas.c : Min. {proc.top_metal_text} enclosure of Passiv [Not checked outside of sealring (edge-seal-passive)] is {pas_c_value} um ",
        )
        pas_c_l1.forget()
        pas_c_l2.forget()
        pas_c_l3.forget()
        pas_c_l.forget()
        # ------------------------------------------------------------------------ end of rule Pas.c
