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
"""Maximal rules of 5.10 pSD; run inside the psd table.

An abutted tie (Note 2, Fig. 5.10) is an Activ split by a pSD edge into a
tie part and a device part: a substrate tie (P+Activ in PWell) abutting
N+Activ, or an NWell tie (N+Activ in NWell) abutting P+Activ. Its abutting
edge is the tie part's edge that lies inside Activ.
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_drw, gatpoly_drw, nwell_drw, psd_drw, thickgateox_drw
from rule_decks.maximal import checks, derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run the sixteen maximal pSD rules (pSD.a - pSD.n) into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns, square microns for areas).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.10 pSD -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.10 pSD maximal rules")
    grid = float(drc_rules["grid"])

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.a
    # Min. pSD width is 0.31 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.a")
    psd_a_value = float(drc_rules["pSD_a"])
    psd_a_l = psd_drw.width(psd_a_value, metric=davinci.euclidean)
    psd_a_l.output("pSD.a", f"5.10. pSD.a : Min. pSD width: {psd_a_value} µm")
    psd_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule pSD.a

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.b
    # Min. pSD space or notch is 0.31 µm (Note 1: closer regions are merged)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.b")
    psd_b_value = float(drc_rules["pSD_b"])
    psd_b_l = psd_drw.space(psd_b_value, metric=davinci.euclidean)
    psd_b_l.output("pSD.b", f"5.10. pSD.b : Min. pSD space or notch: {psd_b_value} µm")
    psd_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule pSD.b

    # The Activ split by pSD (4.2): P+Activ and N+Activ, and their parts in
    # NWell and in PWell.
    pactiv = derived.p_activ()
    nactiv = derived.n_activ()
    pactiv_nwell = pactiv & nwell_drw
    nactiv_nwell = derived.nwell_tie(nactiv)
    ptap = derived.substrate_tie(pactiv)

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.c
    # Min. pSD enclosure of P+Activ in NWell is 0.18 µm: past the Activ edges of the P+Activ (not
    # the pSD edge where an abutted tie's Activ goes on as N+Activ).
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.c")
    psd_c_value = float(drc_rules["pSD_c"])
    pactiv_nwell_activ_edges = pactiv_nwell.to_edges() & activ_drw.to_edges()
    psd_c_l = checks.edge_enclosure_shortfall(pactiv_nwell_activ_edges, psd_drw, psd_c_value)
    psd_c_l.output(
        "pSD.c", f"5.10. pSD.c : Min. pSD enclosure of P+Activ in NWell: {psd_c_value} µm"
    )
    # ---------------------------------------------------------------------------- end of rule pSD.c

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.d
    # Min. pSD space to unrelated N+Activ in PWell is 0.18 µm. Unrelated: the N+Activ that does not
    # touch pSD (4.1).
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.d")
    psd_d_value = float(drc_rules["pSD_d"])
    nactiv_pwell_unrelated = derived.in_pwell(nactiv).not_interacting(psd_drw)
    psd_d_l = psd_drw.separation(
        nactiv_pwell_unrelated, psd_d_value, metric=davinci.euclidean
    )
    psd_d_l.output(
        "pSD.d",
        f"5.10. pSD.d : Min. pSD space to unrelated N+Activ in PWell: {psd_d_value} µm",
    )
    psd_d_l.forget()
    # ---------------------------------------------------------------------------- end of rule pSD.d

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.d1
    # Min. pSD space to N+Activ in NWell is 0.03 µm. The N+Activ of an abutted NWell tie (it touches
    # P+Activ) is joined to the pSD by design and is not measured.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.d1")
    psd_d1_value = float(drc_rules["pSD_d1"])
    nactiv_nwell_alone = nactiv_nwell.not_interacting(pactiv)
    psd_d1_l = psd_drw.separation(
        nactiv_nwell_alone, psd_d1_value, metric=davinci.euclidean
    )
    psd_d1_l.output(
        "pSD.d1", f"5.10. pSD.d1 : Min. pSD space to N+Activ in NWell: {psd_d1_value} µm"
    )
    psd_d1_l.forget()
    # --------------------------------------------------------------------------- end of rule pSD.d1

    # The abutted ties: a tie part's abutting edges are its edges inside Activ.
    ptap_abut_edges = ptap.to_edges().inside_part(activ_drw)
    ntap_abut_edges = nactiv_nwell.to_edges().inside_part(activ_drw)
    abutted_ptap = ptap.interacting(ptap_abut_edges)
    abutted_ntap = nactiv_nwell.interacting(ntap_abut_edges)

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.e
    # Min. pSD overlap of Activ at one position when forming abutted substrate tie is 0.30 µm
    # (Note 2): the substrate tie part must be 0.30 µm deep across its abutting edge somewhere.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.e")
    psd_e_value = float(drc_rules["pSD_e"])
    psd_e_l = checks.depth_shortfall(abutted_ptap, ptap_abut_edges, psd_e_value, grid)
    psd_e_l.output(
        "pSD.e",
        f"5.10. pSD.e : Min. pSD overlap of Activ at one position when forming abutted substrate tie: {psd_e_value} µm",
    )
    # ---------------------------------------------------------------------------- end of rule pSD.e

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.f
    # Min. Activ extension over pSD at one position when forming abutted NWell tie is 0.30 µm
    # (Note 2): the NWell tie part must be 0.30 µm deep across its abutting edge somewhere.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.f")
    psd_f_value = float(drc_rules["pSD_f"])
    psd_f_l = checks.depth_shortfall(abutted_ntap, ntap_abut_edges, psd_f_value, grid)
    psd_f_l.output(
        "pSD.f",
        f"5.10. pSD.f : Min. Activ extension over pSD at one position when forming abutted NWell tie: {psd_f_value} µm",
    )
    # ---------------------------------------------------------------------------- end of rule pSD.f

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.g
    # Min. N+Activ or P+Activ area when forming abutted tie is 0.09 µm² (Note 2): the tie part of
    # each abutted tie.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.g")
    psd_g_value = float(drc_rules["pSD_g"])
    psd_g_l = checks.area_below(abutted_ptap, psd_g_value).join(
        checks.area_below(abutted_ntap, psd_g_value)
    )
    psd_g_l.output(
        "pSD.g",
        f"5.10. pSD.g : Min. N+Activ or P+Activ area when forming abutted tie: {psd_g_value} µm²",
    )
    # ---------------------------------------------------------------------------- end of rule pSD.g

    # The gates (4.2). The pSD enclosure of a PFET gate is measured past every
    # edge of the gate: its GatPoly sides (Fig. 5.10, i) and its Activ ends.
    pfet_gate = derived.pfet_gate(pactiv)
    nfet_gate = derived.nfet_gate()

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.i
    # Min. pSD enclosure of PFET gate not inside ThickGateOx is 0.30 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.i")
    psd_i_value = float(drc_rules["pSD_i"])
    pfet_lv_edges = (pfet_gate - thickgateox_drw).to_edges()
    psd_i_l = checks.edge_enclosure_shortfall(pfet_lv_edges, psd_drw, psd_i_value)
    psd_i_l.output(
        "pSD.i",
        f"5.10. pSD.i : Min. pSD enclosure of PFET gate not inside ThickGateOx: {psd_i_value} µm",
    )
    # ---------------------------------------------------------------------------- end of rule pSD.i

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.i1
    # Min. pSD enclosure of PFET gate inside ThickGateOx is 0.40 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.i1")
    psd_i1_value = float(drc_rules["pSD_i1"])
    pfet_hv_edges = (pfet_gate & thickgateox_drw).to_edges()
    psd_i1_l = checks.edge_enclosure_shortfall(pfet_hv_edges, psd_drw, psd_i1_value)
    psd_i1_l.output(
        "pSD.i1",
        f"5.10. pSD.i1 : Min. pSD enclosure of PFET gate inside ThickGateOx: {psd_i1_value} µm",
    )
    # --------------------------------------------------------------------------- end of rule pSD.i1

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.j
    # Min. pSD space to NFET gate not inside ThickGateOx is 0.30 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.j")
    psd_j_value = float(drc_rules["pSD_j"])
    psd_j_l = psd_drw.separation(
        nfet_gate - thickgateox_drw, psd_j_value, metric=davinci.euclidean
    )
    psd_j_l.output(
        "pSD.j",
        f"5.10. pSD.j : Min. pSD space to NFET gate not inside ThickGateOx: {psd_j_value} µm",
    )
    psd_j_l.forget()
    # ---------------------------------------------------------------------------- end of rule pSD.j

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.j1
    # Min. pSD space to NFET gate inside ThickGateOx is 0.40 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.j1")
    psd_j1_value = float(drc_rules["pSD_j1"])
    psd_j1_l = psd_drw.separation(
        nfet_gate & thickgateox_drw, psd_j1_value, metric=davinci.euclidean
    )
    psd_j1_l.output(
        "pSD.j1",
        f"5.10. pSD.j1 : Min. pSD space to NFET gate inside ThickGateOx: {psd_j1_value} µm",
    )
    psd_j1_l.forget()
    # --------------------------------------------------------------------------- end of rule pSD.j1

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.k
    # Min. pSD area is 0.25 µm²
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.k")
    psd_k_value = float(drc_rules["pSD_k"])
    psd_k_l = checks.area_below(psd_drw, psd_k_value)
    psd_k_l.output("pSD.k", f"5.10. pSD.k : Min. pSD area: {psd_k_value} µm²")
    # ---------------------------------------------------------------------------- end of rule pSD.k

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.l
    # Min. pSD enclosed area is 0.25 µm² (a hole of the merged pSD)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.l")
    psd_l_value = float(drc_rules["pSD_l"])
    psd_l_l = checks.area_below(psd_drw.holes(), psd_l_value)
    psd_l_l.output("pSD.l", f"5.10. pSD.l : Min. pSD enclosed area: {psd_l_value} µm²")
    # ---------------------------------------------------------------------------- end of rule pSD.l

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.m
    # Min. pSD space to n-type poly resistors is 0.18 µm: the Rsil GatPoly (6.2, the n+ doped
    # resistor).
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.m")
    psd_m_value = float(drc_rules["pSD_m"])
    psd_m_l = psd_drw.separation(derived.rsil_poly(), psd_m_value, metric=davinci.euclidean)
    psd_m_l.output(
        "pSD.m", f"5.10. pSD.m : Min. pSD space to n-type poly resistors: {psd_m_value} µm"
    )
    psd_m_l.forget()
    # ---------------------------------------------------------------------------- end of rule pSD.m

    # ----------------------------------------------------------------------------------------------
    # Rule pSD.n
    # Min. pSD enclosure of p-type poly resistors is 0.18 µm: the GatPoly of the Rppd resistors
    # (6.3, the p+ doped resistor).
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule pSD.n")
    psd_n_value = float(drc_rules["pSD_n"])
    rppd_poly = gatpoly_drw.interacting(derived.rppd_body())
    psd_n_l = checks.enclosure_violations(psd_drw, rppd_poly, psd_n_value)
    psd_n_l.output(
        "pSD.n", f"5.10. pSD.n : Min. pSD enclosure of p-type poly resistors: {psd_n_value} µm"
    )
    # ---------------------------------------------------------------------------- end of rule pSD.n
