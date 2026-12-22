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
"""Maximal rules of 6.5 nmosi and nmosiHV; the nmosi table (maximal rules only).

The substrate-isolated nmos: an Iso-PWell-Activ (Activ AND nBuLay AND
PWell, Note 1) inside a closed ring of NWell-nBuLay (NWell AND nBuLay,
Note 2). The rules are tested inside such a ring, so the isolated PWell is
a hole of the ring; an Iso-PWell-Activ in no hole has a broken ring
(nmosi.d). nBuLay is section 4.2's (drawn or generated).
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_drw, nsd_block, nwell_drw, salblock_drw
from rule_decks.maximal import checks, derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run nmosi.b, nmosi.c, nmosi.d, nmosi.f and nmosi.g into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 6.5 nmosi and nmosiHV -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.5 nmosi maximal rules")
    nbulay = derived.nbulay()
    iso_pwell_activ = derived.in_pwell(activ_drw & nbulay)
    ring = nwell_drw & nbulay
    isolated_pwell = ring.holes()
    iso_in_ring = iso_pwell_activ.inside(isolated_pwell)

    # ----------------------------------------------------------------------------------------------
    # Rule nmosi.b
    # Min. nBuLay enclosure of Iso-PWell-Activ is 1.24 µm (Note 1)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nmosi.b")
    nmosi_b_value = float(drc_rules["nmosi_b"])
    nmosi_b_l = checks.enclosure_violations(nbulay, iso_in_ring, nmosi_b_value)
    nmosi_b_l.output(
        "nmosi.b",
        f"6.5. nmosi.b : Min. nBuLay enclosure of Iso-PWell-Activ: {nmosi_b_value} µm",
    )
    # -------------------------------------------------------------------------- end of rule nmosi.b

    # ----------------------------------------------------------------------------------------------
    # Rule nmosi.c
    # Min. NWell space to Iso-PWell-Activ is 0.39 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nmosi.c")
    nmosi_c_value = float(drc_rules["nmosi_c"])
    nmosi_c_l = nwell_drw.separation(iso_in_ring, nmosi_c_value, metric=davinci.euclidean)
    nmosi_c_l.output(
        "nmosi.c", f"6.5. nmosi.c : Min. NWell space to Iso-PWell-Activ: {nmosi_c_value} µm"
    )
    nmosi_c_l.forget()
    # -------------------------------------------------------------------------- end of rule nmosi.c

    # ----------------------------------------------------------------------------------------------
    # Rule nmosi.d
    # Min. NWell-nBuLay width forming an unbroken ring around any Iso-PWell-Activ is 0.62 µm
    # (Note 2): the width of each ring around one, and every Iso-PWell-Activ in no ring.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nmosi.d")
    nmosi_d_value = float(drc_rules["nmosi_d"])
    ring_around = ring.interacting(isolated_pwell.interacting(iso_in_ring))
    nmosi_d_l = (
        ring_around.width(nmosi_d_value, metric=davinci.euclidean)
        .polygons()
        .join(iso_pwell_activ.not_inside(isolated_pwell))
    )
    nmosi_d_l.output(
        "nmosi.d",
        f"6.5. nmosi.d : Min. NWell-nBuLay width forming an unbroken ring around any Iso-PWell-Activ: {nmosi_d_value} µm",
    )
    # -------------------------------------------------------------------------- end of rule nmosi.d

    # ----------------------------------------------------------------------------------------------
    # Rule nmosi.f
    # Min. nSD:block width to separate ptap in nmosi is 0.62 µm: the nSD:block inside a ring.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nmosi.f")
    nmosi_f_value = float(drc_rules["nmosi_f"])
    nmosi_f_l = nsd_block.overlapping(isolated_pwell).width(
        nmosi_f_value, metric=davinci.euclidean
    )
    nmosi_f_l.output(
        "nmosi.f",
        f"6.5. nmosi.f : Min. nSD:block width to separate ptap in nmosi: {nmosi_f_value} µm",
    )
    nmosi_f_l.forget()
    # -------------------------------------------------------------------------- end of rule nmosi.f

    # ----------------------------------------------------------------------------------------------
    # Rule nmosi.g
    # Min. SalBlock overlap of nSD:block over Activ is 0.15 µm: inside a ring, where SalBlock
    # overlaps the nSD:block AND Activ, the overlap is at least 0.15 µm wide.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nmosi.g")
    nmosi_g_value = float(drc_rules["nmosi_g"])
    nsdb_over_activ = (nsd_block & activ_drw).overlapping(isolated_pwell)
    nmosi_g_l = salblock_drw.overlap(nsdb_over_activ, nmosi_g_value, metric=davinci.euclidean)
    nmosi_g_l.output(
        "nmosi.g",
        f"6.5. nmosi.g : Min. SalBlock overlap of nSD:block over Activ: {nmosi_g_value} µm",
    )
    nmosi_g_l.forget()
    # -------------------------------------------------------------------------- end of rule nmosi.g
