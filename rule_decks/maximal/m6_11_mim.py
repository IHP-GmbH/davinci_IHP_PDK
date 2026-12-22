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
"""Maximal rules of 6.11 MIM; run inside the mim table. A MIM device is one merged MIM polygon."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import mim_drw, topmetal1_drw, topvia1_drw
from rule_decks.maximal import checks


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run MIM.a, MIM.b, MIM.e, MIM.f, MIM.g and MIM.h into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns, square microns for areas).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 6.11 MIM -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.11 MIM maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule MIM.a
    # Min. MIM width is 1.14 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule MIM.a")
    mim_a_value = float(drc_rules["Mim_a"])
    mim_a_l = mim_drw.width(mim_a_value, metric=davinci.euclidean)
    mim_a_l.output("MIM.a", f"6.11. MIM.a : Min. MIM width: {mim_a_value} µm")
    mim_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule MIM.a

    # ----------------------------------------------------------------------------------------------
    # Rule MIM.b
    # Min. MIM space is 0.60 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule MIM.b")
    mim_b_value = float(drc_rules["Mim_b"])
    mim_b_l = mim_drw.space(mim_b_value, metric=davinci.euclidean)
    mim_b_l.output("MIM.b", f"6.11. MIM.b : Min. MIM space: {mim_b_value} µm")
    mim_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule MIM.b

    # ----------------------------------------------------------------------------------------------
    # Rule MIM.e
    # Min. TopMetal1 space to MIM is 0.60 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule MIM.e")
    mim_e_value = float(drc_rules["Mim_e"])
    mim_e_l = topmetal1_drw.separation(mim_drw, mim_e_value, metric=davinci.euclidean)
    mim_e_l.output("MIM.e", f"6.11. MIM.e : Min. TopMetal1 space to MIM: {mim_e_value} µm")
    mim_e_l.forget()
    # ---------------------------------------------------------------------------- end of rule MIM.e

    # ----------------------------------------------------------------------------------------------
    # Rule MIM.f
    # Min. MIM area per MIM device is 1.30 µm²
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule MIM.f")
    mim_f_value = float(drc_rules["Mim_f"])
    mim_f_l = checks.area_below(mim_drw, mim_f_value)
    mim_f_l.output("MIM.f", f"6.11. MIM.f : Min. MIM area per MIM device: {mim_f_value} µm²")
    # ---------------------------------------------------------------------------- end of rule MIM.f

    # ----------------------------------------------------------------------------------------------
    # Rule MIM.g
    # Max. MIM area per MIM device is 5625.00 µm²
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule MIM.g")
    mim_g_value = float(drc_rules["Mim_g"])
    mim_g_l = checks.area_above(mim_drw, mim_g_value)
    mim_g_l.output("MIM.g", f"6.11. MIM.g : Max. MIM area per MIM device: {mim_g_value} µm²")
    # ---------------------------------------------------------------------------- end of rule MIM.g

    # ----------------------------------------------------------------------------------------------
    # Rule MIM.h
    # TopVia1 must be over MIM: a TopVia1 that touches a MIM lies wholly over it.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule MIM.h")
    # Select whole failing vias after locating their uncovered parts.
    mim_h_l = checks.uncovered_shapes(topvia1_drw.interacting(mim_drw), mim_drw)
    mim_h_l.output("MIM.h", "6.11. MIM.h : TopVia1 must be over MIM")
    # ---------------------------------------------------------------------------- end of rule MIM.h
