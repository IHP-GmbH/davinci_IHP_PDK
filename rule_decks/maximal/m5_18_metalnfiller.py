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
"""Maximal rules of 5.18 Metal(n=1-5):filler; run inside the metalnfiller table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import (
    metal1_filler,
    metal2_filler,
    metal3_filler,
    metal4_filler,
    metal5_filler,
    trans_drw,
)

_FILLERS = (
    (1, metal1_filler),
    (2, metal2_filler),
    (3, metal3_filler),
    (4, metal4_filler),
    (5, metal5_filler),
)


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run MFil.a1, MFil.b and MFil.d for Metal1:filler to Metal5:filler into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.18 Metal(n=1-5):filler -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.18 Metal(n=1-5):filler maximal rules")
    mfil_a1_value = float(drc_rules["MFil_a1"])
    mfil_b_value = float(drc_rules["MFil_b"])
    mfil_d_value = float(drc_rules["MFil_d"])
    for met_no, filler in _FILLERS:

        # ------------------------------------------------------------------------------------------
        # Rule MFil.a1
        # Min. Metal(n):filler width is 1.00 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}Fil.a1")
        mfil_a1_l = filler.width(mfil_a1_value, metric=davinci.euclidean)
        mfil_a1_l.output(
            f"M{met_no}Fil.a1",
            f"5.18. M{met_no}Fil.a1 : Min. Metal{met_no}:filler width: {mfil_a1_value} µm",
        )
        mfil_a1_l.forget()
        # ---------------------------------------------------------------------- end of rule MFil.a1

        # ------------------------------------------------------------------------------------------
        # Rule MFil.b
        # Min. Metal(n):filler space is 0.42 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}Fil.b")
        mfil_b_l = filler.space(mfil_b_value, metric=davinci.euclidean)
        mfil_b_l.output(
            f"M{met_no}Fil.b",
            f"5.18. M{met_no}Fil.b : Min. Metal{met_no}:filler space: {mfil_b_value} µm",
        )
        mfil_b_l.forget()
        # ----------------------------------------------------------------------- end of rule MFil.b

        # ------------------------------------------------------------------------------------------
        # Rule MFil.d
        # Min. Metal(n):filler space to TRANS is 1.00 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}Fil.d")
        mfil_d_l = filler.separation(trans_drw, mfil_d_value, metric=davinci.euclidean)
        mfil_d_l.output(
            f"M{met_no}Fil.d",
            f"5.18. M{met_no}Fil.d : Min. Metal{met_no}:filler space to TRANS: {mfil_d_value} µm",
        )
        mfil_d_l.forget()
        # ----------------------------------------------------------------------- end of rule MFil.d
