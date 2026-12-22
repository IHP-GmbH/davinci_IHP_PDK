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
"""Maximal rules of 5.9 GatPoly:filler; run inside the gatpolyfiller table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_filler, gatpoly_filler, trans_drw
from rule_decks.maximal import checks


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run GFil.a, GFil.b, GFil.c, GFil.f and GFil.j into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.9 GatPoly:filler -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.9 GatPoly:filler maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule GFil.a
    # Max. GatPoly:filler width is 5.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule GFil.a")
    gfil_a_value = float(drc_rules["GFil_a"])
    gfil_a_l = checks.wider_than(gatpoly_filler, gfil_a_value)
    gfil_a_l.output(
        "GFil.a", f"5.9. GFil.a : Max. GatPoly:filler width: {gfil_a_value} µm"
    )
    # --------------------------------------------------------------------------- end of rule GFil.a

    # ----------------------------------------------------------------------------------------------
    # Rule GFil.b
    # Min. GatPoly:filler width is 0.70 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule GFil.b")
    gfil_b_value = float(drc_rules["GFil_b"])
    gfil_b_l = gatpoly_filler.width(gfil_b_value, metric=davinci.euclidean)
    gfil_b_l.output(
        "GFil.b", f"5.9. GFil.b : Min. GatPoly:filler width: {gfil_b_value} µm"
    )
    gfil_b_l.forget()
    # --------------------------------------------------------------------------- end of rule GFil.b

    # ----------------------------------------------------------------------------------------------
    # Rule GFil.c
    # Min. GatPoly:filler space is 0.80 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule GFil.c")
    gfil_c_value = float(drc_rules["GFil_c"])
    gfil_c_l = gatpoly_filler.space(gfil_c_value, metric=davinci.euclidean)
    gfil_c_l.output(
        "GFil.c", f"5.9. GFil.c : Min. GatPoly:filler space: {gfil_c_value} µm"
    )
    gfil_c_l.forget()
    # --------------------------------------------------------------------------- end of rule GFil.c

    # ----------------------------------------------------------------------------------------------
    # Rule GFil.f
    # Min. GatPoly:filler space to TRANS is 1.10 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule GFil.f")
    gfil_f_value = float(drc_rules["GFil_f"])
    gfil_f_l = gatpoly_filler.separation(trans_drw, gfil_f_value, metric=davinci.euclidean)
    gfil_f_l.output(
        "GFil.f", f"5.9. GFil.f : Min. GatPoly:filler space to TRANS: {gfil_f_value} µm"
    )
    gfil_f_l.forget()
    # --------------------------------------------------------------------------- end of rule GFil.f

    # ----------------------------------------------------------------------------------------------
    # Rule GFil.j
    # Min. GatPoly:filler extension over Activ:filler (end cap) is 0.18 µm: past every
    # Activ:filler edge that lies under GatPoly:filler.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule GFil.j")
    gfil_j_value = float(drc_rules["GFil_j"])
    gfil_j_l = checks.extension_shortfall(gatpoly_filler, activ_filler, gfil_j_value)
    gfil_j_l.output(
        "GFil.j",
        f"5.9. GFil.j : Min. GatPoly:filler extension over Activ:filler (end cap): {gfil_j_value} µm",
    )
    # --------------------------------------------------------------------------- end of rule GFil.j
