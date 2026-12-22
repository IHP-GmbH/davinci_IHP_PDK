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
    metal2_drw,
    metal3_drw,
    metal4_drw,
    via2_drw,
    via3_drw,
    via4_drw,
)


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.20. Vian
    # ==============================================================================================
    logger.info("Starting 5.20. Vian table")
    # Vian and metal lists
    vias_lay = [via2_drw, via3_drw, via4_drw]
    metals_lay = [metal2_drw, metal3_drw, metal4_drw]
    via_start_index = 2
    proc = process.current()
    for index, (via_lay, metal_lay) in enumerate(
        zip(vias_lay[: proc.metals - 2], metals_lay)
    ):
        # Derivations shared by Vn.a, Vn.b and Vn.c
        via_no = via_start_index + index
        # Vian derivations
        vian_nseal = via_lay - edgeseal_drw

        # ------------------------------------------------------------------------------------------
        # Rule Vn.a
        # Min. and max. Vian width is 0.19 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule V{via_no}.a")
        vn_a_value = float(drc_rules["Vn_a"])
        vn_a_l1 = vian_nseal.without_bbox_min(vn_a_value)
        vn_a_l2 = vian_nseal.without_bbox_max(vn_a_value)
        vn_a_l = vn_a_l1.join(vn_a_l2)
        vn_a_l.output(
            f"V{via_no}.a",
            f"5.20. V{via_no}.a : Min. and max. Via{via_no} width: {vn_a_value} µm",
        )
        vn_a_l1.forget()
        vn_a_l2.forget()
        # vn_a_l is a `.join()` result: it owns its own concatenated arrays
        # (USAGE.md S16), unlike vn_a_l1/vn_a_l2 (`without_bbox_*`
        # selections/references). `.forget()` on it raises
        # NotImplementedError; Python's own GC reclaims it once it goes out
        # of scope.
        # ------------------------------------------------------------------------- end of rule Vn.a

        # ------------------------------------------------------------------------------------------
        # Rule Vn.b
        # Min. Vian space is 0.22 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule V{via_no}.b")
        vn_b_value = float(drc_rules["Vn_b"])
        vn_b_l = vian_nseal.space(vn_b_value, metric=davinci.euclidean)
        vn_b_l.output(
            f"V{via_no}.b",
            f"5.20. V{via_no}.b : Min. Via{via_no} space: {vn_b_value} µm",
        )
        vn_b_l.forget()
        # ------------------------------------------------------------------------- end of rule Vn.b

        if PRECHECK_DRC:
            continue

        # ------------------------------------------------------------------------------------------
        # Rule Vn.c
        # Min. metal enclosure of Via is 0.005 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule V{via_no}.c")
        vn_c_value = float(drc_rules["Vn_c"])
        # SG13CMOS5L checks the vias of the edge seal too.
        vn_c_via = via_lay if proc.is_cmos5l else vian_nseal
        vn_c_l = vn_c_via.enclosed(metal_lay, vn_c_value, metric=davinci.euclidean)
        vn_c_l.output(
            f"V{via_no}.c",
            f"5.20. V{via_no}.c : Min. Metal{via_no} enclosure of Via{via_no} is {vn_c_value} µm",
        )
        vn_c_l.forget()
        # ------------------------------------------------------------------------- end of rule Vn.c
