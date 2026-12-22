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
"""Maximal rules of 5.20 Via(n=2-4); run inside the vian table.

Vn.c1 is "Min. Metal(n) endcap enclosure of Via(n)": the metal below the
via (Metal2 for Via2). The vias inside EdgeSeal are the sealring's (6.10).
"""

from __future__ import annotations

from rule_decks.layers_def import (
    edgeseal_drw,
    metal2_drw,
    metal3_drw,
    metal4_drw,
    via2_drw,
    via3_drw,
    via4_drw,
)
from rule_decks.maximal import checks

# Via(n) and Metal(n), the metal below it, n = 2..4.
_VIAS_AND_METALS_BELOW = (
    (2, via2_drw, metal2_drw),
    (3, via3_drw, metal3_drw),
    (4, via4_drw, metal4_drw),
)


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Vn.b1 and Vn.c1 for Via2 to Via4 into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.20 Via(n=2-4) -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.20 Via(n=2-4) maximal rules")
    vn_b1_value = float(drc_rules["Vn_b1"])
    vn_b1_rows = int(drc_rules["Vn_b1_nr"])
    vn_c1_value = float(drc_rules["Vn_c1"])
    grid = float(drc_rules["grid"])
    for via_no, via, metal_below in _VIAS_AND_METALS_BELOW:
        via_nseal = via - edgeseal_drw

        # ------------------------------------------------------------------------------------------
        # Rule Vn.b1
        # Min. Via(n) space in an array of more than 3 rows and more then 3 columns is 0.29 µm
        # (Note 1: required in one direction only; the other must be at least Vn.b)
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule V{via_no}.b1")
        vn_b1_l = checks.dense_array_members(
            via_nseal, vn_b1_value, vn_b1_rows + 1, grid, float(drc_rules["Vn_a"])
        )
        vn_b1_l.output(
            f"V{via_no}.b1",
            f"5.20. V{via_no}.b1 : Min. Via{via_no} space in an array of more than {vn_b1_rows} rows and more then {vn_b1_rows} columns: {vn_b1_value} µm",
        )
        # ------------------------------------------------------------------------ end of rule Vn.b1

        # ------------------------------------------------------------------------------------------
        # Rule Vn.c1
        # Min. Metal(n) endcap enclosure of Via(n) is 0.05 µm (Note 2: at a Metal(n) corner at
        # least one side is an endcap; the other sides need Vn.c only)
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule V{via_no}.c1")
        vn_c1_l = checks.endcap_enclosure_violations(metal_below, via_nseal, vn_c1_value)
        vn_c1_l.output(
            f"V{via_no}.c1",
            f"5.20. V{via_no}.c1 : Min. Metal{via_no} endcap enclosure of Via{via_no}: {vn_c1_value} µm",
        )
        vn_c1_l.forget()
        # ------------------------------------------------------------------------ end of rule Vn.c1
