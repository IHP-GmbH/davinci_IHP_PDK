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
"""Maximal rules of 5.23 TopMetal1:filler; run inside the topmetal1filler table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import topmetal1_filler, trans_drw


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run TM1Fil.a, TM1Fil.b and TM1Fil.d into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.23 TopMetal1:filler -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.23 TopMetal1:filler maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule TM1Fil.a
    # Min. TopMetal1:filler width is 5.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM1Fil.a")
    tm1fil_a_value = float(drc_rules["TM1Fil_a"])
    tm1fil_a_l = topmetal1_filler.width(tm1fil_a_value, metric=davinci.euclidean)
    tm1fil_a_l.output(
        "TM1Fil.a", f"5.23. TM1Fil.a : Min. TopMetal1:filler width: {tm1fil_a_value} µm"
    )
    tm1fil_a_l.forget()
    # ------------------------------------------------------------------------- end of rule TM1Fil.a

    # ----------------------------------------------------------------------------------------------
    # Rule TM1Fil.b
    # Min. TopMetal1:filler space is 3.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM1Fil.b")
    tm1fil_b_value = float(drc_rules["TM1Fil_b"])
    tm1fil_b_l = topmetal1_filler.space(tm1fil_b_value, metric=davinci.euclidean)
    tm1fil_b_l.output(
        "TM1Fil.b", f"5.23. TM1Fil.b : Min. TopMetal1:filler space: {tm1fil_b_value} µm"
    )
    tm1fil_b_l.forget()
    # ------------------------------------------------------------------------- end of rule TM1Fil.b

    # ----------------------------------------------------------------------------------------------
    # Rule TM1Fil.d
    # Min. TopMetal1:filler space to TRANS is 4.90 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM1Fil.d")
    tm1fil_d_value = float(drc_rules["TM1Fil_d"])
    tm1fil_d_l = topmetal1_filler.separation(
        trans_drw, tm1fil_d_value, metric=davinci.euclidean
    )
    tm1fil_d_l.output(
        "TM1Fil.d",
        f"5.23. TM1Fil.d : Min. TopMetal1:filler space to TRANS: {tm1fil_d_value} µm",
    )
    tm1fil_d_l.forget()
    # ------------------------------------------------------------------------- end of rule TM1Fil.d
