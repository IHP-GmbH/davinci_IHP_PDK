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
"""Maximal rules of 5.8 GatPoly; run inside the gatpoly table.

The gatpoly table is split into rule groups with --table_jobs above 1, and
these rules are one group of their own (ihp_sg13g2.MAXIMAL_RULE_GROUPS):
every rule is guarded by `rule_selected`.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_drw, gatpoly_drw, thickgateox_drw
from rule_decks.maximal import checks, derived
from rule_decks.run_support import rule_selected

# A corner of GatPoly is a bend: `corners` turns of 1 to 179 degrees either way
# (negative convex, positive concave) catch the 45- and 90-degree bends and any
# sharper one; a straight continuation is not a corner.
_BEND_MIN_DEG = 1.0
_BEND_MAX_DEG = 179.0


def run(
    *,
    drc_rules,
    logger,
    rules=None,
) -> None:
    """Run Gat.a3, Gat.a4, Gat.b1, Gat.c, Gat.e and Gat.f into the declared report.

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
    # 5.8 GatPoly -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.8 GatPoly maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.a3
    # Min. GatPoly width for channel length of 3.3 V NFET is 0.45 µm: the NFET gates inside
    # ThickGateOx, measured between their GatPoly sides (the gate edges inside Activ).
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.a3"):
        logger.info("Executing rule Gat.a3")
        gat_a3_value = float(drc_rules["Gat_a3"])
        nfet_hv = derived.nfet_gate() & thickgateox_drw
        gat_a3_l = (
            nfet_hv.to_edges()
            .inside_part(activ_drw)
            .width(gat_a3_value, metric=davinci.euclidean)
        )
        gat_a3_l.output(
            "Gat.a3",
            f"5.8. Gat.a3 : Min. GatPoly width for channel length of 3.3 V NFET: {gat_a3_value} µm",
        )
        gat_a3_l.forget()
    # --------------------------------------------------------------------------- end of rule Gat.a3

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.a4
    # Min. GatPoly width for channel length of 3.3 V PFET is 0.40 µm: the PFET gates inside
    # ThickGateOx, measured as Gat.a3.
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.a4"):
        logger.info("Executing rule Gat.a4")
        gat_a4_value = float(drc_rules["Gat_a4"])
        pfet_hv = derived.pfet_gate(derived.p_activ()) & thickgateox_drw
        gat_a4_l = (
            pfet_hv.to_edges()
            .inside_part(activ_drw)
            .width(gat_a4_value, metric=davinci.euclidean)
        )
        gat_a4_l.output(
            "Gat.a4",
            f"5.8. Gat.a4 : Min. GatPoly width for channel length of 3.3 V PFET: {gat_a4_value} µm",
        )
        gat_a4_l.forget()
    # --------------------------------------------------------------------------- end of rule Gat.a4

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.b1
    # Min. space between unrelated 3.3 V GatPoly over Activ regions is 0.25 µm: the GatPoly shapes
    # that form a gate inside ThickGateOx, between different (not touching) shapes (Fig. 5.8, b1).
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.b1"):
        logger.info("Executing rule Gat.b1")
        gat_b1_value = float(drc_rules["Gat_b1"])
        gate_hv = derived.gate() & thickgateox_drw
        poly_hv = gatpoly_drw.interacting(gate_hv)
        gat_b1_l = poly_hv.isolated(gat_b1_value, metric=davinci.euclidean)
        gat_b1_l.output(
            "Gat.b1",
            f"5.8. Gat.b1 : Min. space between unrelated 3.3 V GatPoly over Activ regions: {gat_b1_value} µm",
        )
        gat_b1_l.forget()
    # --------------------------------------------------------------------------- end of rule Gat.b1

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.c
    # Min. GatPoly extension over Activ (end cap) is 0.18 µm: past every Activ edge that lies under
    # GatPoly (Fig. 5.8, c).
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.c"):
        logger.info("Executing rule Gat.c")
        gat_c_value = float(drc_rules["Gat_c"])
        gat_c_l = checks.extension_shortfall(gatpoly_drw, activ_drw, gat_c_value)
        gat_c_l.output(
            "Gat.c",
            f"5.8. Gat.c : Min. GatPoly extension over Activ (end cap): {gat_c_value} µm",
        )
    # ---------------------------------------------------------------------------- end of rule Gat.c

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.e
    # Min. GatPoly area is 0.09 µm²
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.e"):
        logger.info("Executing rule Gat.e")
        gat_e_value = float(drc_rules["Gat_e"])
        gat_e_l = checks.area_below(gatpoly_drw, gat_e_value)
        gat_e_l.output("Gat.e", f"5.8. Gat.e : Min. GatPoly area: {gat_e_value} µm²")
    # ---------------------------------------------------------------------------- end of rule Gat.e

    # ----------------------------------------------------------------------------------------------
    # Rule Gat.f
    # 45-degree and 90-degree angles for GatPoly on Activ area are not allowed: a corner of the
    # merged GatPoly that lies inside Activ, marked by a corner marker.
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Gat.f"):
        logger.info("Executing rule Gat.f")
        bends = gatpoly_drw.corners(-_BEND_MAX_DEG, -_BEND_MIN_DEG).join(
            gatpoly_drw.corners(_BEND_MIN_DEG, _BEND_MAX_DEG)
        )
        gat_f_l = bends.inside(activ_drw)
        gat_f_l.output(
            "Gat.f",
            "5.8. Gat.f : 45-degree and 90-degree angles for GatPoly on Activ area are not allowed",
        )
    # ---------------------------------------------------------------------------- end of rule Gat.f
