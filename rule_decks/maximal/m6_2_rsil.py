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
"""Maximal rules of 6.2 Rsil; the rsil table (maximal rules only).

Device recognition: Rsil = RES + GatPoly (the salicided n+ doped GatPoly
resistor). RES marks the resistor body: across the GatPoly, between the two
RES edges that cross it (its length, Fig. 6.3 f).
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import cont_drw, extblock_drw, psd_drw, res_drw
from rule_decks.maximal import checks, derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Rsil.a, Rsil.b, Rsil.c, Rsil.d, Rsil.e and Rsil.f into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 6.2 Rsil -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.2 Rsil maximal rules")
    rsil_poly = derived.rsil_poly()
    rsil_res = res_drw.interacting(rsil_poly)
    # The RES edges inside the GatPoly: the two that cross it (the body's
    # ends), and any RES side that runs inside the GatPoly.
    res_edges_in_poly = rsil_res.to_edges().inside_part(rsil_poly)

    # ----------------------------------------------------------------------------------------------
    # Rule Rsil.a
    # Min. GatPoly width is 0.50 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rsil.a")
    rsil_a_value = float(drc_rules["Rsil_a"])
    rsil_a_l = rsil_poly.width(rsil_a_value, metric=davinci.euclidean)
    rsil_a_l.output("Rsil.a", f"6.2. Rsil.a : Min. GatPoly width: {rsil_a_value} µm")
    rsil_a_l.forget()
    # --------------------------------------------------------------------------- end of rule Rsil.a

    # ----------------------------------------------------------------------------------------------
    # Rule Rsil.b
    # Min. RES space to Cont is 0.12 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rsil.b")
    rsil_b_value = float(drc_rules["Rsil_b"])
    rsil_b_l = rsil_res.separation(cont_drw, rsil_b_value, metric=davinci.euclidean)
    rsil_b_l.output("Rsil.b", f"6.2. Rsil.b : Min. RES space to Cont: {rsil_b_value} µm")
    rsil_b_l.forget()
    # --------------------------------------------------------------------------- end of rule Rsil.b

    # ----------------------------------------------------------------------------------------------
    # Rule Rsil.c
    # Min. RES extension over GatPoly is 0.00 µm: RES reaches across the whole GatPoly width. A RES
    # narrower than its GatPoly has RES edges inside the GatPoly in both directions -- its ends
    # and a side -- where a RES that spans the GatPoly has only its two parallel ends there.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rsil.c")
    rsil_c_value = float(drc_rules["Rsil_c"])
    rsil_c_l = rsil_res.interacting(res_edges_in_poly.with_angle(0.0)).interacting(
        res_edges_in_poly.with_angle(90.0)
    )
    rsil_c_l.output("Rsil.c", f"6.2. Rsil.c : Min. RES extension over GatPoly: {rsil_c_value} µm")
    # --------------------------------------------------------------------------- end of rule Rsil.c

    # ----------------------------------------------------------------------------------------------
    # Rule Rsil.d
    # Min. pSD space to GatPoly is 0.18 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rsil.d")
    rsil_d_value = float(drc_rules["Rsil_d"])
    rsil_d_l = psd_drw.separation(rsil_poly, rsil_d_value, metric=davinci.euclidean)
    rsil_d_l.output("Rsil.d", f"6.2. Rsil.d : Min. pSD space to GatPoly: {rsil_d_value} µm")
    rsil_d_l.forget()
    # --------------------------------------------------------------------------- end of rule Rsil.d

    # ----------------------------------------------------------------------------------------------
    # Rule Rsil.e
    # Min. EXTBlock enclosure of GatPoly is 0.18 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rsil.e")
    rsil_e_value = float(drc_rules["Rsil_e"])
    rsil_e_l = checks.cut_cover_violations(extblock_drw, rsil_poly, rsil_e_value)
    rsil_e_l.output(
        "Rsil.e", f"6.2. Rsil.e : Min. EXTBlock enclosure of GatPoly: {rsil_e_value} µm"
    )
    # --------------------------------------------------------------------------- end of rule Rsil.e

    # ----------------------------------------------------------------------------------------------
    # Rule Rsil.f
    # Min. RES length is 0.50 µm: between the RES edges that cross the GatPoly.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rsil.f")
    rsil_f_value = float(drc_rules["Rsil_f"])
    rsil_f_l = res_edges_in_poly.width(rsil_f_value, metric=davinci.euclidean)
    rsil_f_l.output("Rsil.f", f"6.2. Rsil.f : Min. RES length: {rsil_f_value} µm")
    rsil_f_l.forget()
    # --------------------------------------------------------------------------- end of rule Rsil.f
