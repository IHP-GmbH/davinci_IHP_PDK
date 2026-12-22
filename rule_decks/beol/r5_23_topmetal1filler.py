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
from rule_decks.layers_def import topmetal1_drw, topmetal1_filler


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.23 TopMetal1:filler
    # ==============================================================================================
    logger.info("Starting 5.23 TopMetal1:filler table")

    # ----------------------------------------------------------------------------------------------
    # Rule TM1Fil.c
    # Min. TopMetal1:filler space to TopMetal1 is 3 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM1Fil.c")
    tm1fil_c_value = float(drc_rules["TM1Fil_c"])
    tm1fil_c_l = topmetal1_drw.separation(
        topmetal1_filler, tm1fil_c_value, metric=davinci.euclidean
    )
    tm1fil_c_text = f"5.23. TM1Fil.c : Min. TopMetal1:filler space to TopMetal1 is {tm1fil_c_value} um"
    tm1fil_c_l.output("TM1Fil.c", tm1fil_c_text)
    if process.current().is_cmos5l:
        # The spacing check does not see filler drawn over the layer.
        tm1fil_c_ovl = topmetal1_drw & topmetal1_filler
        tm1fil_c_ovl.output("TM1Fil.c", tm1fil_c_text)
    tm1fil_c_l.forget()
    # ------------------------------------------------------------------------- end of rule TM1Fil.c

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule TM1Fil.a1
        # Max. TopMetal1:filler width is 10.00 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule TM1Fil.a1")
        tm1fil_a1_value = float(drc_rules["TM1Fil_a1"])
        tm1fil_a1_l = topmetal1_filler.with_bbox_max((tm1fil_a1_value + 0.001), None)
        tm1fil_a1_l.output(
            "TM1Fil.a1",
            f"5.23. TM1Fil.a1 : Max. TopMetal1:filler width is {tm1fil_a1_value} um",
        )
        tm1fil_a1_l.forget()
        # -------------------------------------------------------------------- end of rule TM1Fil.a1
