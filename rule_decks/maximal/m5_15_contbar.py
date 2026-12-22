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
"""Maximal rules of 5.15 ContBar (every Cont shape that is not a square); run inside the contbar table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import (
    activ_drw,
    cont_drw,
    edgeseal_drw,
    gatpoly_drw,
    metal1_drw,
    psd_drw,
)
from rule_decks.maximal import checks, derived


def run(
    *,
    drc_rules,
    logger,
    contbar=None,
    schottky_nbl1_or_schottky_nw1,
) -> None:
    """Run CntB.b, CntB.b2, CntB.e, CntB.f, CntB.g, CntB.g1, CntB.g2, CntB.h and CntB.j.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    contbar : davinci.Layer, optional
        The non-square contacts outside EdgeSeal, when the table derived
        them (ihp_sg13g2._derive_cont_split); derived here otherwise.
    schottky_nbl1_or_schottky_nw1 : davinci.Layer
        Accepted for compatibility with the ContBar table caller.
    """
    # ==============================================================================================
    # 5.15 ContBar -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.15 ContBar maximal rules")
    # Sections 5.14 and 5.15 cover the contacts outside the sealring (6.10).
    cont_nseal = cont_drw - edgeseal_drw
    if contbar is None:
        contbar = cont_nseal.non_squares()

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.b
    # Min. ContBar space is 0.28 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.b")
    cntb_b_value = float(drc_rules["CntB_b"])
    cntb_b_l = contbar.space(cntb_b_value, metric=davinci.euclidean)
    cntb_b_l.output("CntB.b", f"5.15. CntB.b : Min. ContBar space: {cntb_b_value} µm")
    cntb_b_l.forget()
    # --------------------------------------------------------------------------- end of rule CntB.b

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.b2
    # Min. ContBar space to Cont is 0.22 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.b2")
    cntb_b2_value = float(drc_rules["CntB_b2"])
    cntb_b2_l = contbar.separation(
        cont_nseal.squares(), cntb_b2_value, metric=davinci.euclidean
    )
    cntb_b2_l.output(
        "CntB.b2", f"5.15. CntB.b2 : Min. ContBar space to Cont: {cntb_b2_value} µm"
    )
    cntb_b2_l.forget()
    # -------------------------------------------------------------------------- end of rule CntB.b2

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.e
    # Min. ContBar on GatPoly space to Activ is 0.14 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.e")
    cntb_e_value = float(drc_rules["CntB_e"])
    cntb_e_l = (contbar & gatpoly_drw).separation(
        activ_drw, cntb_e_value, metric=davinci.euclidean
    )
    cntb_e_l.output(
        "CntB.e", f"5.15. CntB.e : Min. ContBar on GatPoly space to Activ: {cntb_e_value} µm"
    )
    cntb_e_l.forget()
    # --------------------------------------------------------------------------- end of rule CntB.e

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.f
    # Min. ContBar on Activ space to GatPoly is 0.11 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.f")
    cntb_f_value = float(drc_rules["CntB_f"])
    cntb_f_l = (contbar & activ_drw).separation(
        gatpoly_drw, cntb_f_value, metric=davinci.euclidean
    )
    cntb_f_l.output(
        "CntB.f", f"5.15. CntB.f : Min. ContBar on Activ space to GatPoly: {cntb_f_value} µm"
    )
    cntb_f_l.forget()
    # --------------------------------------------------------------------------- end of rule CntB.f

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.g
    # ContBar must be within Activ or GatPoly
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.g")
    # Locate uncovered parts by a boolean, then select whole bars: far
    # cheaper on a large design than `not_inside` (see Cnt.g).
    cntb_g_l = checks.uncovered_shapes(contbar, activ_drw.join(gatpoly_drw))
    cntb_g_l.output("CntB.g", "5.15. CntB.g : ContBar must be within Activ or GatPoly")
    # --------------------------------------------------------------------------- end of rule CntB.g

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.g1
    # Min. pSD space to ContBar on nSD-Activ is 0.09 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.g1")
    cntb_g1_value = float(drc_rules["CntB_g1"])
    cntb_g1_l = (contbar & derived.n_activ()).separation(
        psd_drw, cntb_g1_value, metric=davinci.euclidean
    )
    cntb_g1_l.output(
        "CntB.g1", f"5.15. CntB.g1 : Min. pSD space to ContBar on nSD-Activ: {cntb_g1_value} µm"
    )
    cntb_g1_l.forget()
    # -------------------------------------------------------------------------- end of rule CntB.g1

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.g2
    # Min. pSD overlap of ContBar on pSD-Activ is 0.09 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.g2")
    cntb_g2_value = float(drc_rules["CntB_g2"])
    cntb_g2_l = (contbar & derived.p_activ()).enclosed(
        psd_drw, cntb_g2_value, metric=davinci.euclidean
    )
    cntb_g2_l.output(
        "CntB.g2", f"5.15. CntB.g2 : Min. pSD overlap of ContBar on pSD-Activ: {cntb_g2_value} µm"
    )
    cntb_g2_l.forget()
    # -------------------------------------------------------------------------- end of rule CntB.g2

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.h
    # ContBar must be covered with Metal1
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.h")
    # Select whole failing bars after locating their uncovered parts.
    cntb_h_l = checks.uncovered_shapes(contbar, metal1_drw)
    cntb_h_l.output("CntB.h", "5.15. CntB.h : ContBar must be covered with Metal1")
    # --------------------------------------------------------------------------- end of rule CntB.h

    # ----------------------------------------------------------------------------------------------
    # Rule CntB.j
    # ContBar on GatPoly over Activ is not allowed: a ContBar that overlaps a gate.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule CntB.j")
    cntb_j_l = contbar.overlapping(derived.gate())
    cntb_j_l.output("CntB.j", "5.15. CntB.j : ContBar on GatPoly over Activ is not allowed")
    # --------------------------------------------------------------------------- end of rule CntB.j
