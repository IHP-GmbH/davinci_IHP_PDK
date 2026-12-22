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
"""Maximal rules of 5.17 Metal(n=2-5); run inside the metaln table.

The vias inside EdgeSeal are the sealring's (6.10: the standard metal and
via rules are not checked there).
"""

from __future__ import annotations

from rule_decks.layers_def import (
    edgeseal_drw,
    metal2_drw,
    metal3_drw,
    metal4_drw,
    metal5_drw,
    via1_drw,
    via2_drw,
    via3_drw,
    via4_drw,
)
from rule_decks.maximal import checks

# Metal(n) and the Via(n-1) below it, n = 2..5.
_METALS_AND_VIAS_BELOW = (
    (2, metal2_drw, via1_drw),
    (3, metal3_drw, via2_drw),
    (4, metal4_drw, via3_drw),
    (5, metal5_drw, via4_drw),
)


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Mn.c, Mn.c1 and Mn.d for Metal2 to Metal5 into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns, square microns for areas).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.17 Metal(n=2-5) -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.17 Metal(n=2-5) maximal rules")
    mn_c_value = float(drc_rules["Mn_c"])
    mn_c1_value = float(drc_rules["Mn_c1"])
    mn_d_value = float(drc_rules["Mn_d"])
    for met_no, metal, via_below in _METALS_AND_VIAS_BELOW:
        via_below_nseal = via_below - edgeseal_drw

        # ------------------------------------------------------------------------------------------
        # Rule Mn.c
        # Min. Metal(n) enclosure of Via(n-1) is 0.005 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.c")
        mn_c_l = checks.cut_cover_violations(metal, via_below_nseal, mn_c_value)
        mn_c_l.output(
            f"M{met_no}.c",
            f"5.17. M{met_no}.c : Min. Metal{met_no} enclosure of Via{met_no - 1}: {mn_c_value} µm",
        )
        # ------------------------------------------------------------------------- end of rule Mn.c

        # ------------------------------------------------------------------------------------------
        # Rule Mn.c1
        # Min. Metal(n) endcap enclosure of Via(n-1) is 0.05 µm (Note 1: at a Metal(n) corner at
        # least one side is an endcap; the other sides need Mn.c only)
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.c1")
        mn_c1_l = checks.endcap_enclosure_violations(metal, via_below_nseal, mn_c1_value)
        mn_c1_l.output(
            f"M{met_no}.c1",
            f"5.17. M{met_no}.c1 : Min. Metal{met_no} endcap enclosure of Via{met_no - 1}: {mn_c1_value} µm",
        )
        mn_c1_l.forget()
        # ------------------------------------------------------------------------ end of rule Mn.c1

        # ------------------------------------------------------------------------------------------
        # Rule Mn.d
        # Min. Metal(n) area is 0.144 µm²
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule M{met_no}.d")
        mn_d_l = checks.area_below(metal, mn_d_value)
        mn_d_l.output(f"M{met_no}.d", f"5.17. M{met_no}.d : Min. Metal{met_no} area: {mn_d_value} µm²")
        # ------------------------------------------------------------------------- end of rule Mn.d
