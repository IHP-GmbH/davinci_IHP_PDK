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
"""Maximal rules of 5.26 TopMetal2:filler; run inside the topmetal2filler table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import topmetal2_filler, trans_drw


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run TM2Fil.a, TM2Fil.b and TM2Fil.d into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.26 TopMetal2:filler -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.26 TopMetal2:filler maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule TM2Fil.a
    # Min. TopMetal2:filler width is 5.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM2Fil.a")
    tm2fil_a_value = float(drc_rules["TM2Fil_a"])
    tm2fil_a_l = topmetal2_filler.width(tm2fil_a_value, metric=davinci.euclidean)
    tm2fil_a_l.output(
        "TM2Fil.a", f"5.26. TM2Fil.a : Min. TopMetal2:filler width: {tm2fil_a_value} µm"
    )
    tm2fil_a_l.forget()
    # ------------------------------------------------------------------------- end of rule TM2Fil.a

    # ----------------------------------------------------------------------------------------------
    # Rule TM2Fil.b
    # Min. TopMetal2:filler space is 3.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM2Fil.b")
    tm2fil_b_value = float(drc_rules["TM2Fil_b"])
    tm2fil_b_l = topmetal2_filler.space(tm2fil_b_value, metric=davinci.euclidean)
    tm2fil_b_l.output(
        "TM2Fil.b", f"5.26. TM2Fil.b : Min. TopMetal2:filler space: {tm2fil_b_value} µm"
    )
    tm2fil_b_l.forget()
    # ------------------------------------------------------------------------- end of rule TM2Fil.b

    # ----------------------------------------------------------------------------------------------
    # Rule TM2Fil.d
    # Min. TopMetal2:filler space to TRANS is 4.90 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM2Fil.d")
    tm2fil_d_value = float(drc_rules["TM2Fil_d"])
    tm2fil_d_l = topmetal2_filler.separation(
        trans_drw, tm2fil_d_value, metric=davinci.euclidean
    )
    tm2fil_d_l.output(
        "TM2Fil.d",
        f"5.26. TM2Fil.d : Min. TopMetal2:filler space to TRANS: {tm2fil_d_value} µm",
    )
    tm2fil_d_l.forget()
    # ------------------------------------------------------------------------- end of rule TM2Fil.d
