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
"""Maximal rules of 6.10 Sealring; run inside the sealring table.

EdgeSeal-<layer> is the layer AND EdgeSeal (Fig. 6.12). The ring widths of
the cuts (Seal.c, c1, c2, c3) carry no "Min.": a ring narrower or wider
than the value is reported.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import (
    activ_drw,
    cont_drw,
    edgeseal_drw,
    metal1_drw,
    metal2_drw,
    metal3_drw,
    metal4_drw,
    metal5_drw,
    passiv_drw,
    psd_drw,
    topmetal1_drw,
    topmetal2_drw,
    topvia1_drw,
    topvia2_drw,
    via1_drw,
    via2_drw,
    via3_drw,
    via4_drw,
)
from rule_decks.maximal import checks

# Seal.a: the layers whose EdgeSeal ring has a minimum width, by the name
# their rule id carries.
_SEAL_A_LAYERS = (
    ("Activ", activ_drw),
    ("pSD", psd_drw),
    ("Metal1", metal1_drw),
    ("Metal2", metal2_drw),
    ("Metal3", metal3_drw),
    ("Metal4", metal4_drw),
    ("Metal5", metal5_drw),
    ("TopMetal1", topmetal1_drw),
    ("TopMetal2", topmetal2_drw),
)
# Seal.c1: the Via(n=1-4) rings.
_SEAL_C1_VIAS = (("Via1", via1_drw), ("Via2", via2_drw), ("Via3", via3_drw), ("Via4", via4_drw))


def _ring_width_violations(ring, width):
    """A ring narrower than `width` (edge pairs as polygons) or wider than it."""
    narrow = ring.width(width, metric=davinci.euclidean).polygons()
    return narrow.join(checks.wider_than(ring, width))


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Seal.a_<layer>, Seal.c, Seal.c1.Via<n>, Seal.c2, Seal.c3 and Seal.e into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 6.10 Sealring -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.10 Sealring maximal rules")
    if edgeseal_drw.is_empty():
        logger.info("No EdgeSeal in this layout: the sealring rules have nothing to check")
        return

    seal_a_value = float(drc_rules["Seal_a"])
    for lay_name, layer in _SEAL_A_LAYERS:

        # ------------------------------------------------------------------------------------------
        # Rule Seal.a
        # Min. EdgeSeal-Activ, EdgeSeal-pSD, EdgeSeal-Metal(n=1-5), EdgeSeal-TopMetal1,
        # EdgeSeal-TopMetal2 width is 3.50 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule Seal.a_{lay_name}")
        seal_a_l = (layer & edgeseal_drw).width(seal_a_value, metric=davinci.euclidean)
        seal_a_l.output(
            f"Seal.a_{lay_name}",
            f"6.10. Seal.a_{lay_name} : Min. EdgeSeal-{lay_name} width: {seal_a_value} µm",
        )
        seal_a_l.forget()
        # ----------------------------------------------------------------------- end of rule Seal.a

    # ----------------------------------------------------------------------------------------------
    # Rule Seal.c
    # EdgeSeal-Cont ring width is 0.16 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Seal.c")
    seal_c_value = float(drc_rules["Seal_c"])
    seal_c_l = _ring_width_violations(cont_drw & edgeseal_drw, seal_c_value)
    seal_c_l.output("Seal.c", f"6.10. Seal.c : EdgeSeal-Cont ring width: {seal_c_value} µm")
    # --------------------------------------------------------------------------- end of rule Seal.c

    seal_c1_value = float(drc_rules["Seal_c1"])
    for via_name, via in _SEAL_C1_VIAS:

        # ------------------------------------------------------------------------------------------
        # Rule Seal.c1.{}
        # EdgeSeal-Via(n=1-4) ring width is 0.19 µm ({} is the via: Via1 ... Via4)
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule Seal.c1.{via_name}")
        seal_c1_l = _ring_width_violations(via & edgeseal_drw, seal_c1_value)
        seal_c1_l.output(
            f"Seal.c1.{via_name}",
            f"6.10. Seal.c1.{via_name} : EdgeSeal-{via_name} ring width: {seal_c1_value} µm",
        )
        # ------------------------------------------------------------------- end of rule Seal.c1.{}

    # ----------------------------------------------------------------------------------------------
    # Rule Seal.c2
    # EdgeSeal-TopVia1 ring width is 0.42 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Seal.c2")
    seal_c2_value = float(drc_rules["Seal_c2"])
    seal_c2_l = _ring_width_violations(topvia1_drw & edgeseal_drw, seal_c2_value)
    seal_c2_l.output("Seal.c2", f"6.10. Seal.c2 : EdgeSeal-TopVia1 ring width: {seal_c2_value} µm")
    # -------------------------------------------------------------------------- end of rule Seal.c2

    # ----------------------------------------------------------------------------------------------
    # Rule Seal.c3
    # EdgeSeal-TopVia2 ring width is 0.90 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Seal.c3")
    seal_c3_value = float(drc_rules["Seal_c3"])
    seal_c3_l = _ring_width_violations(topvia2_drw & edgeseal_drw, seal_c3_value)
    seal_c3_l.output("Seal.c3", f"6.10. Seal.c3 : EdgeSeal-TopVia2 ring width: {seal_c3_value} µm")
    # -------------------------------------------------------------------------- end of rule Seal.c3

    # ----------------------------------------------------------------------------------------------
    # Rule Seal.e
    # Min. Passiv ring width outside of sealring is 4.20 µm: the Passiv outside the EdgeSeal and
    # the chip area it encloses.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Seal.e")
    seal_e_value = float(drc_rules["Seal_e"])
    sealed_area = edgeseal_drw.join(edgeseal_drw.holes())
    passiv_ring = passiv_drw - sealed_area
    seal_e_l = passiv_ring.width(seal_e_value, metric=davinci.euclidean)
    seal_e_l.output(
        "Seal.e", f"6.10. Seal.e : Min. Passiv ring width outside of sealring: {seal_e_value} µm"
    )
    seal_e_l.forget()
    # --------------------------------------------------------------------------- end of rule Seal.e
