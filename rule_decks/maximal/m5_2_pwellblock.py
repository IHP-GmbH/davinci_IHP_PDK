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
"""Maximal rules of 5.2 PWell:block; run inside the pwellblock table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import nwell_drw, pwell_block


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run PWB.a, PWB.b and PWB.c into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns), the tech JSON's ``drc_rules``.
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.2 PWell:block -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.2 PWell:block maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule PWB.a
    # Min. PWell:block width is 0.62 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule PWB.a")
    pwb_a_value = float(drc_rules["PWB_a"])
    pwb_a_l = pwell_block.width(pwb_a_value, metric=davinci.euclidean)
    pwb_a_l.output("PWB.a", f"5.2. PWB.a : Min. PWell:block width: {pwb_a_value} µm")
    pwb_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule PWB.a

    # ----------------------------------------------------------------------------------------------
    # Rule PWB.b
    # Min. PWell:block space or notch is 0.62 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule PWB.b")
    pwb_b_value = float(drc_rules["PWB_b"])
    pwb_b_l = pwell_block.space(pwb_b_value, metric=davinci.euclidean)
    pwb_b_l.output(
        "PWB.b", f"5.2. PWB.b : Min. PWell:block space or notch: {pwb_b_value} µm"
    )
    pwb_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule PWB.b

    # ----------------------------------------------------------------------------------------------
    # Rule PWB.c
    # Min. PWell:block space to NWell is 0.62 µm. PWB.d allows PWell:block and NWell to overlap,
    # so a block that overlaps or abuts NWell is not a space violation.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule PWB.c")
    pwb_c_value = float(drc_rules["PWB_c"])
    pwb_c_l = pwell_block.separation(
        nwell_drw,
        pwb_c_value,
        davinci.without_touching_edges,
        metric=davinci.euclidean,
    )
    pwb_c_l.output(
        "PWB.c", f"5.2. PWB.c : Min. PWell:block space to NWell: {pwb_c_value} µm"
    )
    pwb_c_l.forget()
    # ---------------------------------------------------------------------------- end of rule PWB.c
