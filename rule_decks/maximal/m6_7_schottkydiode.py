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
"""Maximal rules of 6.7 Schottky diode; run inside the schottkydiode table.

Device recognition as section 6.7 states it: schottky_nbl1 = ContBar
enclosed by (SalBlock and nSD:block and PWell:block and nBuLay), nBuLay as
section 4.2 defines it.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import cont_drw, edgeseal_drw, pwell_block
from rule_decks.maximal import derived


def run(
    *,
    drc_rules,
    logger,
    contbar=None,
) -> None:
    """Run Sdiod.a into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    contbar : davinci.Layer, optional
        The non-square contacts outside EdgeSeal, when the table derived
        them (ihp_sg13g2._derive_cont_split); derived here otherwise.
    """
    # ==============================================================================================
    # 6.7 Schottky diode -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.7 Schottky diode maximal rules")
    if contbar is None:
        contbar = (cont_drw - edgeseal_drw).non_squares()

    # ----------------------------------------------------------------------------------------------
    # Rule Sdiod.a
    # Min. and max. PWell:block enclosure of ContBar is 0.25 µm: the device's PWell:block reaches
    # exactly 0.25 µm past its ContBar.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Sdiod.a")
    sdiod_a_value = float(drc_rules["Sdiod_a"])
    schottky_contbar = derived.schottky_contbar(contbar)
    schottky_pwell_block = pwell_block.interacting(schottky_contbar)
    too_little = schottky_contbar.enclosed(
        schottky_pwell_block, sdiod_a_value, metric=davinci.euclidean
    ).polygons()
    too_much = schottky_pwell_block - schottky_contbar.sized(sdiod_a_value)
    sdiod_a_l = too_little.join(too_much)
    sdiod_a_l.output(
        "Sdiod.a",
        f"6.7. Sdiod.a : Min. and max. PWell:block enclosure of ContBar: {sdiod_a_value} µm",
    )
    # -------------------------------------------------------------------------- end of rule Sdiod.a
