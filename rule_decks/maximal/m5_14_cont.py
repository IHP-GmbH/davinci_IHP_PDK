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
"""Maximal rules of 5.14 Cont (the square contacts); run inside the cont table.

The cont table is split into rule groups with --table_jobs above 1, and
these rules are one group of their own (ihp_sg13g2.MAXIMAL_RULE_GROUPS):
every rule is guarded by `rule_selected`.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_drw, cont_drw, edgeseal_drw, gatpoly_drw, metal1_drw
from rule_decks.maximal import checks, derived
from rule_decks.run_support import rule_selected


def run(
    *,
    drc_rules,
    logger,
    cont_sq=None,
    rules=None,
) -> None:
    """Run Cnt.b1, Cnt.f, Cnt.g, Cnt.h and Cnt.j into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    cont_sq : davinci.Layer, optional
        The square contacts outside EdgeSeal, when the table derived them
        (ihp_sg13g2._derive_cont_split); derived here otherwise.
    rules : collection of str, optional
        None runs every rule; otherwise only the named ones.
    """
    # ==============================================================================================
    # 5.14 Cont -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.14 Cont maximal rules")
    if cont_sq is None and any(
        rule_selected(rules, name) for name in ("Cnt.b1", "Cnt.f", "Cnt.g", "Cnt.h", "Cnt.j")
    ):
        # Section 5.14 covers the square contacts; the sealring's are 6.10's.
        cont_sq = (cont_drw - edgeseal_drw).squares()

    # ----------------------------------------------------------------------------------------------
    # Rule Cnt.b1
    # Min. Cont space in a contact array of more than 4 rows and more then 4 columns is 0.20 µm
    # (Note 1: required in one direction only; the other must be at least Cnt.b)
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Cnt.b1"):
        logger.info("Executing rule Cnt.b1")
        cnt_b1_value = float(drc_rules["Cnt_b1"])
        cnt_b1_rows = int(drc_rules["Cnt_b1_nr"])
        cnt_b1_l = checks.dense_array_members(
            cont_sq,
            cnt_b1_value,
            cnt_b1_rows + 1,
            float(drc_rules["grid"]),
            float(drc_rules["Cnt_a"]),
        )
        cnt_b1_l.output(
            "Cnt.b1",
            f"5.14. Cnt.b1 : Min. Cont space in a contact array of more than {cnt_b1_rows} rows and more then {cnt_b1_rows} columns: {cnt_b1_value} µm",
        )
    # --------------------------------------------------------------------------- end of rule Cnt.b1

    # ----------------------------------------------------------------------------------------------
    # Rule Cnt.f
    # Min. Cont on Activ space to GatPoly is 0.11 µm
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Cnt.f"):
        logger.info("Executing rule Cnt.f")
        cnt_f_value = float(drc_rules["Cnt_f"])
        cnt_f_l = (cont_sq & activ_drw).separation(
            gatpoly_drw, cnt_f_value, metric=davinci.euclidean
        )
        cnt_f_l.output(
            "Cnt.f", f"5.14. Cnt.f : Min. Cont on Activ space to GatPoly: {cnt_f_value} µm"
        )
        cnt_f_l.forget()
    # ---------------------------------------------------------------------------- end of rule Cnt.f

    # ----------------------------------------------------------------------------------------------
    # Rule Cnt.g
    # Cont must be within Activ or GatPoly
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Cnt.g"):
        logger.info("Executing rule Cnt.g")
        # Locate the uncovered parts by a boolean, then select the whole Cont;
        # `not_inside` over the 7.3 M contacts of FMD_QNC_TTIHP0p3 took 147 s
        # and 9.7 GiB against 3 s and 0.5 GiB.
        cnt_g_l = checks.uncovered_shapes(cont_sq, activ_drw.join(gatpoly_drw))
        cnt_g_l.output("Cnt.g", "5.14. Cnt.g : Cont must be within Activ or GatPoly")
    # ---------------------------------------------------------------------------- end of rule Cnt.g

    # ----------------------------------------------------------------------------------------------
    # Rule Cnt.h
    # Cont must be covered with Metal1
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Cnt.h"):
        logger.info("Executing rule Cnt.h")
        # The whole uncovered contacts, found by a boolean and selected as in Cnt.g.
        cnt_h_l = checks.uncovered_shapes(cont_sq, metal1_drw)
        cnt_h_l.output("Cnt.h", "5.14. Cnt.h : Cont must be covered with Metal1")
    # ---------------------------------------------------------------------------- end of rule Cnt.h

    # ----------------------------------------------------------------------------------------------
    # Rule Cnt.j
    # Cont on GatPoly over Activ is not allowed: a Cont that overlaps a gate (Activ AND GatPoly).
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Cnt.j"):
        logger.info("Executing rule Cnt.j")
        cnt_j_l = cont_sq.overlapping(derived.gate())
        cnt_j_l.output("Cnt.j", "5.14. Cnt.j : Cont on GatPoly over Activ is not allowed")
    # ---------------------------------------------------------------------------- end of rule Cnt.j
