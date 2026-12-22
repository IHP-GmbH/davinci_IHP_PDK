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
"""Maximal rules of 5.13 SalBlock; the salblock table (maximal rules only)."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_drw, cont_drw, gatpoly_drw, salblock_drw
from rule_decks.maximal import checks


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Sal.a, Sal.b, Sal.c, Sal.d and Sal.e into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.13 SalBlock -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.13 SalBlock maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule Sal.a
    # Min. SalBlock width is 0.42 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Sal.a")
    sal_a_value = float(drc_rules["Sal_a"])
    sal_a_l = salblock_drw.width(sal_a_value, metric=davinci.euclidean)
    sal_a_l.output("Sal.a", f"5.13. Sal.a : Min. SalBlock width: {sal_a_value} µm")
    sal_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule Sal.a

    # ----------------------------------------------------------------------------------------------
    # Rule Sal.b
    # Min. SalBlock space or notch is 0.42 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Sal.b")
    sal_b_value = float(drc_rules["Sal_b"])
    sal_b_l = salblock_drw.space(sal_b_value, metric=davinci.euclidean)
    sal_b_l.output(
        "Sal.b", f"5.13. Sal.b : Min. SalBlock space or notch: {sal_b_value} µm"
    )
    sal_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule Sal.b

    # Activ or GatPoly: the layers SalBlock blocks (Sal.c, Sal.d).
    activ_or_poly = activ_drw.join(gatpoly_drw)

    # ----------------------------------------------------------------------------------------------
    # Rule Sal.c
    # Min. SalBlock extension over Activ or GatPoly is 0.20 µm: past every Activ or GatPoly edge
    # that lies under SalBlock (Fig. 5.13, c).
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Sal.c")
    sal_c_value = float(drc_rules["Sal_c"])
    sal_c_l = checks.extension_shortfall(salblock_drw, activ_or_poly, sal_c_value)
    sal_c_l.output(
        "Sal.c",
        f"5.13. Sal.c : Min. SalBlock extension over Activ or GatPoly: {sal_c_value} µm",
    )
    # ---------------------------------------------------------------------------- end of rule Sal.c

    # ----------------------------------------------------------------------------------------------
    # Rule Sal.d
    # Min. SalBlock space to unrelated Activ or GatPoly is 0.20 µm. Unrelated: the Activ or GatPoly
    # regions that do not touch SalBlock (4.1).
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Sal.d")
    sal_d_value = float(drc_rules["Sal_d"])
    sal_d_unrelated = activ_or_poly.not_interacting(salblock_drw)
    sal_d_l = salblock_drw.separation(sal_d_unrelated, sal_d_value, metric=davinci.euclidean)
    sal_d_l.output(
        "Sal.d",
        f"5.13. Sal.d : Min. SalBlock space to unrelated Activ or GatPoly: {sal_d_value} µm",
    )
    sal_d_l.forget()
    # ---------------------------------------------------------------------------- end of rule Sal.d

    # ----------------------------------------------------------------------------------------------
    # Rule Sal.e
    # Min. SalBlock space to Cont is 0.20 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Sal.e")
    sal_e_value = float(drc_rules["Sal_e"])
    sal_e_l = salblock_drw.separation(cont_drw, sal_e_value, metric=davinci.euclidean)
    sal_e_l.output("Sal.e", f"5.13. Sal.e : Min. SalBlock space to Cont: {sal_e_value} µm")
    sal_e_l.forget()
    # ---------------------------------------------------------------------------- end of rule Sal.e
