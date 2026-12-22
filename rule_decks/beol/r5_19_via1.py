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
from rule_decks.layers_def import edgeseal_drw, metal1_drw, via1_drw


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
    npn13g2l,
) -> None:
    # ==============================================================================================
    # 5.19. Via1
    # ==============================================================================================
    logger.info("Starting 5.19. Via1 table")
    # Via1 derivations
    logger.info("Starting 5.19. Via1 table derivations")
    via1_nseal = via1_drw - edgeseal_drw

    # ----------------------------------------------------------------------------------------------
    # Rule V1.a
    # Min. and max. Via1 width is 0.19 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule V1.a")
    v1_a_value = float(drc_rules["V1_a"])
    via1_nseal_a = via1_nseal if process.current().is_cmos5l else via1_nseal - npn13g2l
    v1a_l1 = via1_nseal_a.without_bbox_min(v1_a_value)
    v1a_l2 = via1_nseal_a.without_bbox_max(v1_a_value)
    v1a_l = v1a_l1.join(v1a_l2)
    v1a_l.output("V1.a", f"5.19. V1.a : Min. and max. Via1 width: {v1_a_value} µm")
    v1a_l1.forget()
    v1a_l2.forget()
    v1a_l.forget()
    if via1_nseal_a is not via1_nseal:
        via1_nseal_a.forget()
    # ----------------------------------------------------------------------------- end of rule V1.a

    # ----------------------------------------------------------------------------------------------
    # Rule V1.b
    # Min. Via1 space is 0.22 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule V1.b")
    v1_b_value = float(drc_rules["V1_b"])
    v1b_l = via1_nseal.space(v1_b_value, metric=davinci.euclidean)
    v1b_l.output("V1.b", f"5.19. V1.b : Min. Via1 space: {v1_b_value} µm")
    v1b_l.forget()
    # ----------------------------------------------------------------------------- end of rule V1.b

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule V1.c
        # Min. Metal1 enclosure of Via1 is 0.01 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule V1.c")
        v1_c_value = float(drc_rules["V1_c"])
        v1_c_l = via1_nseal.enclosed(
            metal1_drw, v1_c_value, metric=davinci.euclidean
        )
        v1_c_l.output(
            "V1.c", f"5.19.  V1.c Min. Metal1 enclosure of Via1 is {v1_c_value} um"
        )
        v1_c_l.forget()
        # ------------------------------------------------------------------------- end of rule V1.c
