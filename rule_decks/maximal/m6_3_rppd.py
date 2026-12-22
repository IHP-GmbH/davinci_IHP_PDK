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
"""Maximal rules of 6.3 Rppd; the rppd table (maximal rules only).

Device recognition: Rppd = SalBlock + GatPoly + pSD (the unsalicided p+
doped GatPoly resistor; with nSD drawn as well it is Rhigh, 6.4). The
resistor's GatPoly is the GatPoly shape the body lies in; its SalBlock the
SalBlock over the body, whose length is measured between the SalBlock edges
that cross the GatPoly (Fig. 6.4, e).
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import cont_drw, gatpoly_drw, psd_drw, salblock_drw
from rule_decks.maximal import checks, derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Rppd.a, Rppd.b, Rppd.c and Rppd.e into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 6.3 Rppd -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.3 Rppd maximal rules")
    rppd_body = derived.rppd_body()
    rppd_poly = gatpoly_drw.interacting(rppd_body)
    rppd_salblock = salblock_drw.interacting(rppd_body)

    # ----------------------------------------------------------------------------------------------
    # Rule Rppd.a
    # Min. GatPoly width is 0.50 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rppd.a")
    rppd_a_value = float(drc_rules["Rppd_a"])
    rppd_a_l = rppd_poly.width(rppd_a_value, metric=davinci.euclidean)
    rppd_a_l.output("Rppd.a", f"6.3. Rppd.a : Min. GatPoly width: {rppd_a_value} µm")
    rppd_a_l.forget()
    # --------------------------------------------------------------------------- end of rule Rppd.a

    # ----------------------------------------------------------------------------------------------
    # Rule Rppd.b
    # Min. pSD enclosure of GatPoly is 0.18 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rppd.b")
    rppd_b_value = float(drc_rules["Rppd_b"])
    rppd_b_l = checks.cut_cover_violations(psd_drw, rppd_poly, rppd_b_value)
    rppd_b_l.output("Rppd.b", f"6.3. Rppd.b : Min. pSD enclosure of GatPoly: {rppd_b_value} µm")
    # --------------------------------------------------------------------------- end of rule Rppd.b

    # ----------------------------------------------------------------------------------------------
    # Rule Rppd.c
    # Min. and max. SalBlock space to Cont is 0.20 µm: every Cont on the resistor's GatPoly is
    # exactly 0.20 µm from its SalBlock.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rppd.c")
    rppd_c_value = float(drc_rules["Rppd_c"])
    rppd_cont = cont_drw.interacting(rppd_poly)
    rppd_c_l = checks.exact_space_violations(rppd_salblock, rppd_cont, rppd_c_value)
    rppd_c_l.output(
        "Rppd.c", f"6.3. Rppd.c : Min. and max. SalBlock space to Cont: {rppd_c_value} µm"
    )
    # --------------------------------------------------------------------------- end of rule Rppd.c

    # ----------------------------------------------------------------------------------------------
    # Rule Rppd.e
    # Min. SalBlock length is 0.50 µm: between the SalBlock edges that cross the GatPoly.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rppd.e")
    rppd_e_value = float(drc_rules["Rppd_e"])
    rppd_e_l = (
        rppd_salblock.to_edges()
        .inside_part(rppd_poly)
        .width(rppd_e_value, metric=davinci.euclidean)
    )
    rppd_e_l.output("Rppd.e", f"6.3. Rppd.e : Min. SalBlock length: {rppd_e_value} µm")
    rppd_e_l.forget()
    # --------------------------------------------------------------------------- end of rule Rppd.e
