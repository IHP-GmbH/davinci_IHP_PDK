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

from rule_decks.layers_def import topmetal2_drw, topmetal2_filler


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.26 TopMetal2:filler
    # ==============================================================================================
    logger.info("Starting 5.26 TopMetal2:filler table")

    # ----------------------------------------------------------------------------------------------
    # Rule TM2Fil.c
    # Min. TopMetal2:filler space to TopMetal2 is 3 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM2Fil.c")
    tm2fil_c_value = float(drc_rules["TM2Fil_c"])
    tm2fil_c_l = topmetal2_drw.separation(
        topmetal2_filler, tm2fil_c_value, metric=davinci.euclidean
    )
    tm2fil_c_l.output(
        "TM2Fil.c",
        f"5.26. TM2Fil.c : Min. TopMetal2:filler space to TopMetal2 is {tm2fil_c_value} um",
    )
    tm2fil_c_l.forget()
    # ------------------------------------------------------------------------- end of rule TM2Fil.c

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule TM2Fil.a1
        # Max. TopMetal2:filler width
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule TM2Fil.a1")
        tm2fil_a1_value = float(drc_rules["TM2Fil_a1"])
        tm2fil_a1_l = topmetal2_filler.with_bbox_max((tm2fil_a1_value + 0.001), None)
        tm2fil_a1_l.output(
            "TM2Fil.a1",
            f"5.26. TM2Fil.a1 : Max. TopMetal2:filler width is {tm2fil_a1_value} um",
        )
        tm2fil_a1_l.forget()
        # -------------------------------------------------------------------- end of rule TM2Fil.a1
