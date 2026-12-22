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
"""Maximal rules of 5.16 Metal1; run inside the metal1 table.

The metal1 table is split into rule groups with --table_jobs above 1, and
these rules are one group of their own (ihp_sg13g2.MAXIMAL_RULE_GROUPS):
every rule is guarded by `rule_selected`. The contacts inside EdgeSeal are
the sealring's (6.10: the standard metal and via rules are not checked
there).
"""

from __future__ import annotations

from rule_decks.layers_def import cont_drw, edgeseal_drw, metal1_drw
from rule_decks.maximal import checks
from rule_decks.run_support import rule_selected


def run(
    *,
    drc_rules,
    logger,
    rules=None,
) -> None:
    """Run M1.c, M1.c1 and M1.d into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns, square microns for areas).
    logger : logging.Logger
        The deck's logger.
    rules : collection of str, optional
        None runs every rule; otherwise only the named ones.
    """
    # ==============================================================================================
    # 5.16 Metal1 -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.16 Metal1 maximal rules")
    cont_nseal = cont_drw - edgeseal_drw

    # ----------------------------------------------------------------------------------------------
    # Rule M1.c
    # Min. Metal1 enclosure of Cont is 0.00 µm: every Cont covered by Metal1.
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "M1.c"):
        logger.info("Executing rule M1.c")
        m1_c_value = float(drc_rules["M1_c"])
        m1_c_l = checks.cut_cover_violations(metal1_drw, cont_nseal, m1_c_value)
        m1_c_l.output("M1.c", f"5.16. M1.c : Min. Metal1 enclosure of Cont: {m1_c_value} µm")
    # ----------------------------------------------------------------------------- end of rule M1.c

    # ----------------------------------------------------------------------------------------------
    # Rule M1.c1
    # Min. Metal1 endcap enclosure of Cont is 0.05 µm (Note 1: at a Metal1 corner at least one
    # side is an endcap; the other sides need M1.c only)
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "M1.c1"):
        logger.info("Executing rule M1.c1")
        m1_c1_value = float(drc_rules["M1_c1"])
        m1_c1_l = checks.endcap_enclosure_violations(metal1_drw, cont_nseal, m1_c1_value)
        m1_c1_l.output(
            "M1.c1", f"5.16. M1.c1 : Min. Metal1 endcap enclosure of Cont: {m1_c1_value} µm"
        )
        m1_c1_l.forget()
    # ---------------------------------------------------------------------------- end of rule M1.c1

    # ----------------------------------------------------------------------------------------------
    # Rule M1.d
    # Min. Metal1 area is 0.09 µm²
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "M1.d"):
        logger.info("Executing rule M1.d")
        m1_d_value = float(drc_rules["M1_d"])
        m1_d_l = checks.area_below(metal1_drw, m1_d_value)
        m1_d_l.output("M1.d", f"5.16. M1.d : Min. Metal1 area: {m1_d_value} µm²")
    # ----------------------------------------------------------------------------- end of rule M1.d
