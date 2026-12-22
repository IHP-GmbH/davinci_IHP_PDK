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
"""Maximal rules of 5.12 EXTBlock; the extblock table (maximal rules only).

The rule ids are the rule document's: EXTB.a, EXTB.b, EXTB.c.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import extblock_drw, psd_drw


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run EXTB.a, EXTB.b and EXTB.c into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.12 EXTBlock -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.12 EXTBlock maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule EXTB.a
    # Min. EXTBlock width is 0.31 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule EXTB.a")
    extb_a_value = float(drc_rules["EXTB_a"])
    extb_a_l = extblock_drw.width(extb_a_value, metric=davinci.euclidean)
    extb_a_l.output("EXTB.a", f"5.12. EXTB.a : Min. EXTBlock width: {extb_a_value} µm")
    extb_a_l.forget()
    # --------------------------------------------------------------------------- end of rule EXTB.a

    # ----------------------------------------------------------------------------------------------
    # Rule EXTB.b
    # Min. EXTBlock space or notch is 0.31 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule EXTB.b")
    extb_b_value = float(drc_rules["EXTB_b"])
    extb_b_l = extblock_drw.space(extb_b_value, metric=davinci.euclidean)
    extb_b_l.output(
        "EXTB.b", f"5.12. EXTB.b : Min. EXTBlock space or notch: {extb_b_value} µm"
    )
    extb_b_l.forget()
    # --------------------------------------------------------------------------- end of rule EXTB.b

    # ----------------------------------------------------------------------------------------------
    # Rule EXTB.c
    # Min. EXTBlock space to pSD is 0.31 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule EXTB.c")
    extb_c_value = float(drc_rules["EXTB_c"])
    extb_c_l = extblock_drw.separation(psd_drw, extb_c_value, metric=davinci.euclidean)
    extb_c_l.output(
        "EXTB.c", f"5.12. EXTB.c : Min. EXTBlock space to pSD: {extb_c_value} µm"
    )
    extb_c_l.forget()
    # --------------------------------------------------------------------------- end of rule EXTB.c
