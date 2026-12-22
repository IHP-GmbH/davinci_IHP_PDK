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
"""Maximal rules of 5.7 ThickGateOx; run inside the thickgateox table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_drw, thickgateox_drw
from rule_decks.maximal import derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run TGO.a, TGO.b, TGO.c, TGO.d and TGO.e into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.7 ThickGateOx -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.7 ThickGateOx maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule TGO.a
    # Min. ThickGateOx extension over Activ is 0.27 µm. An Activ may cross the ThickGateOx edge
    # (Fig. 5.7: one Activ holds a gate outside, d, and one inside, c), so only the Activ edges
    # inside ThickGateOx are measured.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TGO.a")
    tgo_a_value = float(drc_rules["TGO_a"])
    tgo_a_l = thickgateox_drw.enclosing(
        activ_drw.overlapping(thickgateox_drw), tgo_a_value, metric=davinci.euclidean
    )
    tgo_a_l.output(
        "TGO.a", f"5.7. TGO.a : Min. ThickGateOx extension over Activ: {tgo_a_value} µm"
    )
    tgo_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule TGO.a

    # ----------------------------------------------------------------------------------------------
    # Rule TGO.b
    # Min. space between ThickGateOx and Activ outside thick gate oxide region is 0.27 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TGO.b")
    tgo_b_value = float(drc_rules["TGO_b"])
    tgo_b_l = thickgateox_drw.separation(
        activ_drw.outside(thickgateox_drw), tgo_b_value, metric=davinci.euclidean
    )
    tgo_b_l.output(
        "TGO.b",
        f"5.7. TGO.b : Min. space between ThickGateOx and Activ outside thick gate oxide region: {tgo_b_value} µm",
    )
    tgo_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule TGO.b

    # Gate = Activ AND GatPoly (4.2).
    gate = derived.gate()

    # ----------------------------------------------------------------------------------------------
    # Rule TGO.c
    # Min. ThickGateOx extension over GatPoly over Activ is 0.34 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TGO.c")
    tgo_c_value = float(drc_rules["TGO_c"])
    tgo_c_l = thickgateox_drw.enclosing(
        gate.overlapping(thickgateox_drw), tgo_c_value, metric=davinci.euclidean
    )
    tgo_c_l.output(
        "TGO.c",
        f"5.7. TGO.c : Min. ThickGateOx extension over GatPoly over Activ: {tgo_c_value} µm",
    )
    tgo_c_l.forget()
    # ---------------------------------------------------------------------------- end of rule TGO.c

    # ----------------------------------------------------------------------------------------------
    # Rule TGO.d
    # Min. space between ThickGateOx and GatPoly over Activ outside thick gate oxide region is
    # 0.34 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TGO.d")
    tgo_d_value = float(drc_rules["TGO_d"])
    tgo_d_l = thickgateox_drw.separation(
        gate.outside(thickgateox_drw), tgo_d_value, metric=davinci.euclidean
    )
    tgo_d_l.output(
        "TGO.d",
        f"5.7. TGO.d : Min. space between ThickGateOx and GatPoly over Activ outside thick gate oxide region: {tgo_d_value} µm",
    )
    tgo_d_l.forget()
    # ---------------------------------------------------------------------------- end of rule TGO.d

    # ----------------------------------------------------------------------------------------------
    # Rule TGO.e
    # Min. ThickGateOx space (merge if less than this value) is 0.86 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TGO.e")
    tgo_e_value = float(drc_rules["TGO_e"])
    tgo_e_l = thickgateox_drw.space(tgo_e_value, metric=davinci.euclidean)
    tgo_e_l.output(
        "TGO.e",
        f"5.7. TGO.e : Min. ThickGateOx space (merge if less than this value): {tgo_e_value} µm",
    )
    tgo_e_l.forget()
    # ---------------------------------------------------------------------------- end of rule TGO.e
