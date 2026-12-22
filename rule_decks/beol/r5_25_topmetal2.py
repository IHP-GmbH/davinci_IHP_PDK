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

from rule_decks.layers_def import ind_drw, topmetal2_drw, topmetal2_filler


def run(
    *,
    PRECHECK_DRC,
    RECOMMENDED,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.25. TopMetal2
    # ==============================================================================================
    logger.info("Starting 5.25. TopMetal2 table")

    # ----------------------------------------------------------------------------------------------
    # Rule TM2.a
    # Min. TopMetal2 width is 2.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM2.a")
    tm2_a_value = float(drc_rules["TM2_a"])
    tm2_a_l = topmetal2_drw.width(tm2_a_value, metric=davinci.euclidean)
    tm2_a_l.output("TM2.a", f"5.25. TM2.a: Min. TopMetal2 width: {tm2_a_value} μm.")
    tm2_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule TM2.a

    # ----------------------------------------------------------------------------------------------
    # Rule TM2.b
    # Min. TopMetal2 (drawing + filler) space or notch is 2.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM2.b")
    tm2_b_value = float(drc_rules["TM2_b"])
    tm2_b_l = topmetal2_drw.join(topmetal2_filler).space(tm2_b_value, metric=davinci.euclidean)
    tm2_b_l.output(
        "TM2.b",
        f"5.25. TM2.b: Min. TopMetal2 (drawing + filler) space or notch: {tm2_b_value} μm.",
    )
    tm2_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule TM2.b

    if not (PRECHECK_DRC):
        if RECOMMENDED:
            # --------------------------------------------------------------------------------------
            # Rule TM2.bR
            # Min. space of TopMetal2 lines if, at least one line is wider than 5.0 µm and the
            # parallel run is more than 50.0 µm is 5.00 um
            # --------------------------------------------------------------------------------------
            logger.info("Executing rule TM2.bR")
            tm2_br_value = float(drc_rules["TM2_bR"])
            tm2_br_width = float(drc_rules["TM2_bR_w"])
            tm2_br_length = float(drc_rules["TM2_bR_cr"])
            tm2_br_l1 = topmetal2_drw - ind_drw
            tm2_br_l2 = tm2_br_l1.sized(-0.5 * tm2_br_width).sized(0.5 * tm2_br_width)
            tm2_br_l = topmetal2_drw.separation(
                tm2_br_l2,
                tm2_br_value,
                projection_limits=davinci.projection_limits(
                    (tm2_br_length + 0.001), None
                ),
            )
            tm2_br_l.output(
                "TM2.bR",
                f"5.25. TM2.bR : Min. space of TopMetal2 lines if, at least one line is wider than {tm2_br_width} µm and the parallel run is more than {tm2_br_length} µm is {tm2_br_value} um",
            )
            tm2_br_l1.forget()
            tm2_br_l2.forget()
            tm2_br_l.forget()
            # ------------------------------------------------------------------- end of rule TM2.bR
