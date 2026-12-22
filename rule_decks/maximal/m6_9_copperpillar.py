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
"""Maximal rules of 6.9.2 Copper Pillar Rules; run inside the copperpillar table.

CuPillarPad = Passiv:pillar + dfpad (6.9.2). As for the pads of 6.9 (Fig.
6.8), its space is measured from the pad's TopMetal2: the TopMetal2 inside
dfpad:pillar that carries a pillar opening.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import dfpad_pillar, edgeseal_drw, passiv_pillar, topmetal2_drw


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Padc.d into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 6.9.2 Copper Pillar Rules -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.9.2 Copper Pillar maximal rules")
    pillar_opening = (passiv_pillar & dfpad_pillar) & topmetal2_drw
    pillar_metal = (topmetal2_drw & dfpad_pillar).interacting(pillar_opening)

    # ----------------------------------------------------------------------------------------------
    # Rule Padc.d
    # Min. CuPillarPad space to EdgeSeal is 30.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padc.d")
    padc_d_value = float(drc_rules["Padc_d"])
    padc_d_l = pillar_metal.separation(edgeseal_drw, padc_d_value, metric=davinci.euclidean)
    padc_d_l.output(
        "Padc.d", f"6.9.2. Padc.d : Min. CuPillarPad space to EdgeSeal: {padc_d_value} µm"
    )
    padc_d_l.forget()
    # --------------------------------------------------------------------------- end of rule Padc.d
