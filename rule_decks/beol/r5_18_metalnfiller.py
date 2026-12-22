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
    metal1_drw,
    metal1_filler,
    metal2_drw,
    metal2_filler,
    metal3_drw,
    metal3_filler,
    metal4_drw,
    metal4_filler,
    metal5_drw,
    metal5_filler,
)


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.18 Metaln:filler
    # ==============================================================================================
    logger.info("Starting 5.18 Metaln:filler table")
    # Metaln:filler derivations
    # metalfiller lists
    metalfillers_lay = [
        metal1_filler,
        metal2_filler,
        metal3_filler,
        metal4_filler,
        metal5_filler,
    ]
    metal_lay = [metal1_drw, metal2_drw, metal3_drw, metal4_drw, metal5_drw]
    metalfiller_start_index = 1
    for index, (metalfiller_lay, metal_layer) in enumerate(
        zip(metalfillers_lay[: process.current().metals], metal_lay)
    ):
        # Derivations shared by MFil.c and MFil.a2
        metalfiller_no = metalfiller_start_index + index

        # ------------------------------------------------------------------------------------------
        # Rule MFil.c
        # Min. Metal(n):filler space to Metal(n) is 0.42 um
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{metalfiller_no}Fil.c")
        mfil_c_value = float(drc_rules["MFil_c"])
        mnfil_c_l = metal_layer.separation(
            metalfiller_lay, mfil_c_value, metric=davinci.euclidean
        )
        mnfil_c_text = f"5.18. M{metalfiller_no}Fil.c : Min. Metal{metalfiller_no}:filler space to Metal{metalfiller_no} is {mfil_c_value} um"
        mnfil_c_l.output(f"M{metalfiller_no}Fil.c", mnfil_c_text)
        if process.current().is_cmos5l:
            # The spacing check does not see filler drawn over the layer.
            mnfil_c_ovl = metal_layer & metalfiller_lay
            mnfil_c_ovl.output(f"M{metalfiller_no}Fil.c", mnfil_c_text)
        mnfil_c_l.forget()
        # ----------------------------------------------------------------------- end of rule MFil.c

        if PRECHECK_DRC:
            continue

        # ------------------------------------------------------------------------------------------
        # Rule MFil.a2
        # Max. Metal(n):filler width is 5.00 um
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{metalfiller_no}Fil.a2")
        mfil_a2_value = float(drc_rules["MFil_a2"])
        mnfil_a2_l = metalfiller_lay.with_bbox_max((mfil_a2_value + 0.001), None)
        mnfil_a2_l.output(
            f"M{metalfiller_no}Fil.a2",
            f"5.18. M{metalfiller_no}Fil.a2 : Max. Metal{metalfiller_no}:filler width is {mfil_a2_value} um",
        )
        mnfil_a2_l.forget()
        # ---------------------------------------------------------------------- end of rule MFil.a2
