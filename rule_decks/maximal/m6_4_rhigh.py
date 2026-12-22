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
"""Maximal rules of 6.4 Rhigh; the rhigh table (maximal rules only).

Device recognition: Rhigh = SalBlock + GatPoly + pSD + nSD (the unsalicided
low n-doped GatPoly resistor; nSD drawn, Note 1). Lengths and spaces are
measured as for Rppd (6.3).
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import cont_drw, gatpoly_drw, nsd_drw, psd_drw, salblock_drw
from rule_decks.maximal import checks, derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Rhi.a, Rhi.b, Rhi.c, Rhi.d and Rhi.f into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 6.4 Rhigh -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.4 Rhigh maximal rules")
    rhigh_body = derived.rhigh_body()
    rhigh_poly = gatpoly_drw.interacting(rhigh_body)
    rhigh_salblock = salblock_drw.interacting(rhigh_body)

    # ----------------------------------------------------------------------------------------------
    # Rule Rhi.a
    # Min. GatPoly width is 0.50 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rhi.a")
    rhi_a_value = float(drc_rules["Rhi_a"])
    rhi_a_l = rhigh_poly.width(rhi_a_value, metric=davinci.euclidean)
    rhi_a_l.output("Rhi.a", f"6.4. Rhi.a : Min. GatPoly width: {rhi_a_value} µm")
    rhi_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule Rhi.a

    # ----------------------------------------------------------------------------------------------
    # Rule Rhi.b
    # pSD and nSD are identical (Note 1): over each Rhigh, the area that only one of the two covers;
    # and every nSD:drawing that is not part of an Rhigh (Note 1: nSD:drawing is only permitted
    # within Rhigh resistors; 4.2: nSD as a drawing layer is valid only where pSD and nSD are
    # identical).
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rhi.b")
    rhigh_psd = psd_drw.interacting(rhigh_body)
    rhigh_nsd = nsd_drw.interacting(rhigh_body)
    rhi_b_l = rhigh_psd.xor(rhigh_nsd).join(nsd_drw.not_interacting(rhigh_body))
    rhi_b_l.output("Rhi.b", "6.4. Rhi.b : pSD and nSD are identical")
    # ---------------------------------------------------------------------------- end of rule Rhi.b

    # ----------------------------------------------------------------------------------------------
    # Rule Rhi.c
    # Min. pSD and nSD enclosure of GatPoly is 0.18 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rhi.c")
    rhi_c_value = float(drc_rules["Rhi_c"])
    rhi_c_l = checks.cut_cover_violations(psd_drw, rhigh_poly, rhi_c_value).join(
        checks.cut_cover_violations(nsd_drw, rhigh_poly, rhi_c_value)
    )
    rhi_c_l.output(
        "Rhi.c", f"6.4. Rhi.c : Min. pSD and nSD enclosure of GatPoly: {rhi_c_value} µm"
    )
    # ---------------------------------------------------------------------------- end of rule Rhi.c

    # ----------------------------------------------------------------------------------------------
    # Rule Rhi.d
    # Min. and max. SalBlock space to Cont is 0.20 µm: every Cont on the resistor's GatPoly is
    # exactly 0.20 µm from its SalBlock.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rhi.d")
    rhi_d_value = float(drc_rules["Rhi_d"])
    rhigh_cont = cont_drw.interacting(rhigh_poly)
    rhi_d_l = checks.exact_space_violations(rhigh_salblock, rhigh_cont, rhi_d_value)
    rhi_d_l.output(
        "Rhi.d", f"6.4. Rhi.d : Min. and max. SalBlock space to Cont: {rhi_d_value} µm"
    )
    # ---------------------------------------------------------------------------- end of rule Rhi.d

    # ----------------------------------------------------------------------------------------------
    # Rule Rhi.f
    # Min. SalBlock length is 0.50 µm: between the SalBlock edges that cross the GatPoly.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Rhi.f")
    rhi_f_value = float(drc_rules["Rhi_f"])
    rhi_f_l = (
        rhigh_salblock.to_edges()
        .inside_part(rhigh_poly)
        .width(rhi_f_value, metric=davinci.euclidean)
    )
    rhi_f_l.output("Rhi.f", f"6.4. Rhi.f : Min. SalBlock length: {rhi_f_value} µm")
    rhi_f_l.forget()
    # ---------------------------------------------------------------------------- end of rule Rhi.f
