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

from rule_decks.layers_def import (
    edgeseal_drw,
    topmetal1_drw,
    topmetal2_drw,
    topvia2_drw,
)


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.24. TopVia2
    # ==============================================================================================
    logger.info("Starting 5.24. TopVia2 table")
    # TopVia2 derivations
    topvia2_nseal = topvia2_drw - edgeseal_drw

    # ----------------------------------------------------------------------------------------------
    # Rule TV2.a
    # Min. and max. TopVia2 width is 0.90 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TV2.a")
    tv2_a_value = float(drc_rules["TV2_a"])
    tv2_a_l1 = topvia2_nseal.without_bbox_min(tv2_a_value)
    tv2_a_l2 = topvia2_nseal.without_bbox_max(tv2_a_value)
    tv2_a_l = tv2_a_l1.join(tv2_a_l2)
    tv2_a_l.output(
        "TV2.a", f"5.24. TV2.a : Min. and max. TopVia2 width: {tv2_a_value} µm"
    )
    tv2_a_l1.forget()
    tv2_a_l2.forget()
    # tv2_a_l is a `.join()` result: it owns its own concatenated arrays
    # (USAGE.md S16), unlike tv2_a_l1/tv2_a_l2 (`without_bbox_*`
    # selections/references). `.forget()` on it raises NotImplementedError;
    # Python's own GC reclaims it once it goes out of scope.
    # ---------------------------------------------------------------------------- end of rule TV2.a

    # ----------------------------------------------------------------------------------------------
    # Rule TV2.b
    # Min. TopVia2 space is 1.06 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TV2.b")
    tv2_b_value = float(drc_rules["TV2_b"])
    tv2_b_l = topvia2_nseal.space(tv2_b_value, metric=davinci.euclidean)
    tv2_b_l.output("TV2.b", f"5.24. TV2.b : Min. TopVia2 space: {tv2_b_value} µm")
    tv2_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule TV2.b

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule TV2.c
        # Min. TopMetal1 enclosure of TopVia2 is 0.50 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule TV2.c")
        tv2_c_value = float(drc_rules["TV2_c"])
        tv2_c_l = topvia2_nseal.enclosed(
            topmetal1_drw, tv2_c_value, metric=davinci.euclidean
        )
        tv2_c_l.output(
            "TV2.c",
            f"5.24. TV2.c : Min. TopMetal1 enclosure of TopVia2 is {tv2_c_value} um",
        )
        tv2_c_l.forget()
        # ------------------------------------------------------------------------ end of rule TV2.c

        # ------------------------------------------------------------------------------------------
        # Rule TV2.d
        # Min. TopMetal2 enclosure of TopVia2 is 0.50 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule TV2.d")
        tv2_d_value = float(drc_rules["TV2_d"])
        tv2_d_l = topvia2_nseal.enclosed(
            topmetal2_drw, tv2_d_value, metric=davinci.euclidean
        )
        tv2_d_l.output(
            "TV2.d",
            f"5.24. TV2.d : Min. TopMetal2 enclosure of TopVia2 is {tv2_d_value} um",
        )
        tv2_d_l.forget()
        # ------------------------------------------------------------------------ end of rule TV2.d
