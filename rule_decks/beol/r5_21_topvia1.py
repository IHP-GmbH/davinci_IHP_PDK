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

from rule_decks.layers_def import edgeseal_drw, metal5_drw, topmetal1_drw, topvia1_drw


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.21. TopVia1
    # ==============================================================================================
    logger.info("Starting 5.21. TopVia1 table")
    # TopVia1 derivations
    topvia1_nseal = topvia1_drw - edgeseal_drw

    # ----------------------------------------------------------------------------------------------
    # Rule TV1.a
    # Min. and max. TopVia1 width is 0.42 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TV1.a")
    tv1_a_value = float(drc_rules["TV1_a"])
    tv1_a_l1 = topvia1_nseal.without_bbox_min(tv1_a_value)
    tv1_a_l2 = topvia1_nseal.without_bbox_max(tv1_a_value)
    tv1_a_l = tv1_a_l1.join(tv1_a_l2)
    tv1_a_l.output(
        "TV1.a", f"5.21. TV1.a : Min. and max. TopVia1 width: {tv1_a_value} µm"
    )
    tv1_a_l1.forget()
    tv1_a_l2.forget()
    # tv1_a_l is a `.join()` result: it owns its own concatenated arrays
    # (USAGE.md S16 -- "a layer that holds arrays is not released"), unlike
    # tv1_a_l1/tv1_a_l2, which are `without_bbox_*` selections/references.
    # `.forget()` on it raises NotImplementedError ("holds arrays and cannot
    # be forgotten"); Python's own GC reclaims it once it goes out of scope.
    # ---------------------------------------------------------------------------- end of rule TV1.a

    # ----------------------------------------------------------------------------------------------
    # Rule TV1.b
    # Min. TopVia1 space is 0.42 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TV1.b")
    tv1_b_value = float(drc_rules["TV1_b"])
    tv1_b_l = topvia1_nseal.space(tv1_b_value, metric=davinci.euclidean)
    tv1_b_l.output("TV1.b", f"5.21. TV1.b : Min. TopVia1 space: {tv1_b_value} µm")
    tv1_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule TV1.b

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule TV1.c
        # Min. Metal5 enclosure of TopVia is 0.10 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule TV1.c")
        tv1_c_value = float(drc_rules["TV1_c"])
        tv1_c_l = topvia1_nseal.enclosed(
            metal5_drw, tv1_c_value, metric=davinci.euclidean
        )
        tv1_c_l.output(
            "TV1.c",
            f"5.21. TV1.c : Min. Metal5 enclosure of TopVia1 is {tv1_c_value} um",
        )
        tv1_c_l.forget()
        # ------------------------------------------------------------------------ end of rule TV1.c

        # ------------------------------------------------------------------------------------------
        # Rule TV1.d
        # Min. TopMetal1 enclosure of TopVia1 is 0.42 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule TV1.d")
        tv1_d_value = float(drc_rules["TV1_d"])
        tv1_d_l = topvia1_nseal.enclosed(
            topmetal1_drw, tv1_d_value, metric=davinci.euclidean
        )
        tv1_d_l.output(
            "TV1.d",
            f"5.21. TV1.d : Min. TopMetal1 enclosure of TopVia1 is {tv1_d_value} um",
        )
        tv1_d_l.forget()
        # ------------------------------------------------------------------------ end of rule TV1.d
