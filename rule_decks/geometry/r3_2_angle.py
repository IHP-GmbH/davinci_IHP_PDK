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

from __future__ import annotations

from rule_decks import process
from rule_decks.layers_def import (
    activ_drw,
    activ_filler,
    activ_iopc,
    activ_mask,
    activ_nofill,
    activ_noqrc,
    activ_opc,
    activ_pin,
    alcustop_drw,
    antmetal1_drw,
    backmetal1_diffprb,
    backmetal1_drw,
    backmetal1_filler,
    backmetal1_iprobe,
    backmetal1_mask,
    backmetal1_nofill,
    backmetal1_noqrc,
    backmetal1_opc,
    backmetal1_pin,
    backmetal1_res,
    backmetal1_slit,
    backpassiv_drw,
    baspoly_drw,
    baspoly_pin,
    biwind_drw,
    biwind_opc,
    colopen_drw,
    colwind_drw,
    cont_drw,
    cont_opc,
    ctrgat_drw,
    deepco_drw,
    deepvia_drw,
    empoly_drw,
    emwihv_drw,
    emwind_drw,
    emwind_opc,
    exchange0_drw,
    exchange0_pin,
    exchange1_drw,
    exchange1_pin,
    exchange2_drw,
    exchange2_pin,
    exchange3_drw,
    exchange3_pin,
    exchange4_drw,
    exchange4_pin,
    extblock_drw,
    fbe_drw,
    fgetch_drw,
    fgimp_drw,
    flm_drw,
    gatpoly_drw,
    gatpoly_filler,
    gatpoly_iopc,
    gatpoly_nofill,
    gatpoly_noqrc,
    gatpoly_opc,
    gatpoly_pin,
    graphgate_drw,
    hafniumox_drw,
    ic_drw,
    inldpwl_drw,
    isonwell_drw,
    lbe_drw,
    ldmos_drw,
    mempad_drw,
    memvia_drw,
    metal1_diffprb,
    metal1_drw,
    metal1_filler,
    metal1_iprobe,
    metal1_mask,
    metal1_nofill,
    metal1_noqrc,
    metal1_opc,
    metal1_pin,
    metal1_res,
    metal1_slit,
    metal2_diffprb,
    metal2_drw,
    metal2_filler,
    metal2_iprobe,
    metal2_mask,
    metal2_nofill,
    metal2_noqrc,
    metal2_opc,
    metal2_pin,
    metal2_res,
    metal2_slit,
    metal3_diffprb,
    metal3_drw,
    metal3_filler,
    metal3_iprobe,
    metal3_mask,
    metal3_nofill,
    metal3_noqrc,
    metal3_opc,
    metal3_pin,
    metal3_res,
    metal3_slit,
    metal4_diffprb,
    metal4_drw,
    metal4_filler,
    metal4_iprobe,
    metal4_mask,
    metal4_nofill,
    metal4_noqrc,
    metal4_opc,
    metal4_pin,
    metal4_res,
    metal4_slit,
    metal5_diffprb,
    metal5_drw,
    metal5_filler,
    metal5_iprobe,
    metal5_mask,
    metal5_nofill,
    metal5_noqrc,
    metal5_opc,
    metal5_pin,
    metal5_res,
    metal5_slit,
    mim_drw,
    nbulay_block,
    nbulay_drw,
    nbulay_pin,
    nbulaycut_drw,
    next_drw,
    nexthv_drw,
    nldb_drw,
    nldd_drw,
    nsd_block,
    nsd_drw,
    nwell_drw,
    nwell_pin,
    passiv_drw,
    passiv_pdl,
    passiv_pillar,
    passiv_pin,
    passiv_sbump,
    pbiwind_drw,
    pempoly_drw,
    pemwind_drw,
    pext_drw,
    pexthv_drw,
    pldb_drw,
    pldd_drw,
    polyres_drw,
    polyres_pin,
    prboundary_drw,
    psd_drw,
    pwell_block,
    pwell_drw,
    pwell_pin,
    rfmem_drw,
    salblock_drw,
    sensor_drw,
    snsarms_drw,
    snsbotvia_drw,
    snscmosvia_drw,
    snsring_drw,
    snstopvia_drw,
    substrate_drw,
    thickgateox_drw,
    thinfilmres_drw,
    topmetal1_diffprb,
    topmetal1_drw,
    topmetal1_filler,
    topmetal1_iprobe,
    topmetal1_mask,
    topmetal1_nofill,
    topmetal1_noqrc,
    topmetal1_pin,
    topmetal1_res,
    topmetal1_slit,
    topmetal2_diffprb,
    topmetal2_drw,
    topmetal2_filler,
    topmetal2_iprobe,
    topmetal2_mask,
    topmetal2_nofill,
    topmetal2_noqrc,
    topmetal2_pin,
    topmetal2_res,
    topmetal2_slit,
    topvia1_drw,
    topvia2_drw,
    via1_drw,
    via2_drw,
    via3_drw,
    via4_drw,
    vmim_drw,
)


def run(
    *,
    get_circle,
    logger,
) -> None:
    # ==============================================================================================
    # ANGLE CHECKS
    # ==============================================================================================
    #
    logger.info("Starting 3.2. angle table")
    # Rule intent:
    # 1) Acute corners < 87 degree are not allowed.
    # 2) Specific layers allow only orthogonal edge angles (0/90).
    # 3) Specific layers allow only 0/45/90 edge angles.
    # NOTE (per PDK note):
    # Offgrid and angle checks are NOT applied on:
    # DigiBnd, DigiSub, dfpad, EdgeSeal, HeatRes, HeatTrans, IND, NoDRC,
    # NoMetFiller, NoRCX, RadHard, Recog, RES, Scribe, SRAM, TEXT.
    #
    # Circular polygons are excluded from geometry checks by design.
    ACUTE_LIMIT_DEG = 87.0
    # Layers explicitly constrained to orthogonal edges only.
    ORTHO_ONLY_LAYERS = {
        "cont_drw": cont_drw,
        "via1_drw": via1_drw,
        "via2_drw": via2_drw,
        "via3_drw": via3_drw,
        "via4_drw": via4_drw,
        "vmim_drw": vmim_drw,
        "topvia1_drw": topvia1_drw,
        "topvia2_drw": topvia2_drw,
    }
    # Layers explicitly constrained to orthogonal + 45-degree edges.
    ORTHO_45_LAYERS = {
        "gatpoly_drw": gatpoly_drw,
        "activ_drw": activ_drw,
        "metal1_drw": metal1_drw,
        "metal2_drw": metal2_drw,
        "metal3_drw": metal3_drw,
        "metal4_drw": metal4_drw,
        "metal5_drw": metal5_drw,
        "topmetal1_drw": topmetal1_drw,
        "topmetal2_drw": topmetal2_drw,
    }
    # Acute-angle checks apply on the same geometry scope as offgrid
    # (all non-excluded polygon layers used for mask generation).
    ACUTE_SCOPE_LAYERS = {
        "activ_drw": activ_drw,
        "activ_pin": activ_pin,
        "activ_mask": activ_mask,
        "activ_filler": activ_filler,
        "activ_nofill": activ_nofill,
        "activ_opc": activ_opc,
        "activ_iopc": activ_iopc,
        "activ_noqrc": activ_noqrc,
        "biwind_drw": biwind_drw,
        "biwind_opc": biwind_opc,
        "pemwind_drw": pemwind_drw,
        "gatpoly_drw": gatpoly_drw,
        "gatpoly_pin": gatpoly_pin,
        "gatpoly_filler": gatpoly_filler,
        "gatpoly_nofill": gatpoly_nofill,
        "gatpoly_opc": gatpoly_opc,
        "gatpoly_iopc": gatpoly_iopc,
        "gatpoly_noqrc": gatpoly_noqrc,
        "cont_drw": cont_drw,
        "cont_opc": cont_opc,
        "nsd_drw": nsd_drw,
        "nsd_block": nsd_block,
        "metal1_drw": metal1_drw,
        "metal1_pin": metal1_pin,
        "metal1_mask": metal1_mask,
        "metal1_filler": metal1_filler,
        "metal1_nofill": metal1_nofill,
        "metal1_slit": metal1_slit,
        "metal1_opc": metal1_opc,
        "metal1_noqrc": metal1_noqrc,
        "metal1_res": metal1_res,
        "metal1_iprobe": metal1_iprobe,
        "metal1_diffprb": metal1_diffprb,
        "passiv_drw": passiv_drw,
        "passiv_pin": passiv_pin,
        "passiv_pillar": passiv_pillar,
        "passiv_sbump": passiv_sbump,
        "passiv_pdl": passiv_pdl,
        "metal2_drw": metal2_drw,
        "metal2_pin": metal2_pin,
        "metal2_mask": metal2_mask,
        "metal2_filler": metal2_filler,
        "metal2_nofill": metal2_nofill,
        "metal2_slit": metal2_slit,
        "metal2_opc": metal2_opc,
        "metal2_noqrc": metal2_noqrc,
        "metal2_res": metal2_res,
        "metal2_iprobe": metal2_iprobe,
        "metal2_diffprb": metal2_diffprb,
        "baspoly_drw": baspoly_drw,
        "baspoly_pin": baspoly_pin,
        "psd_drw": psd_drw,
        "nldb_drw": nldb_drw,
        "via1_drw": via1_drw,
        "backmetal1_drw": backmetal1_drw,
        "backmetal1_pin": backmetal1_pin,
        "backmetal1_mask": backmetal1_mask,
        "backmetal1_filler": backmetal1_filler,
        "backmetal1_nofill": backmetal1_nofill,
        "backmetal1_slit": backmetal1_slit,
        "backmetal1_opc": backmetal1_opc,
        "backmetal1_noqrc": backmetal1_noqrc,
        "backmetal1_res": backmetal1_res,
        "backmetal1_iprobe": backmetal1_iprobe,
        "backmetal1_diffprb": backmetal1_diffprb,
        "backpassiv_drw": backpassiv_drw,
        "salblock_drw": salblock_drw,
        "via2_drw": via2_drw,
        "metal3_drw": metal3_drw,
        "metal3_pin": metal3_pin,
        "metal3_mask": metal3_mask,
        "metal3_filler": metal3_filler,
        "metal3_nofill": metal3_nofill,
        "metal3_slit": metal3_slit,
        "metal3_opc": metal3_opc,
        "metal3_noqrc": metal3_noqrc,
        "metal3_res": metal3_res,
        "metal3_iprobe": metal3_iprobe,
        "metal3_diffprb": metal3_diffprb,
        "nwell_drw": nwell_drw,
        "nwell_pin": nwell_pin,
        "nbulay_drw": nbulay_drw,
        "nbulay_pin": nbulay_pin,
        "nbulay_block": nbulay_block,
        "pwell_drw": pwell_drw,
        "pwell_pin": pwell_pin,
        "pwell_block": pwell_block,
        "emwind_drw": emwind_drw,
        "emwind_opc": emwind_opc,
        "deepco_drw": deepco_drw,
        "mim_drw": mim_drw,
        "substrate_drw": substrate_drw,
        "ic_drw": ic_drw,
        "via3_drw": via3_drw,
        "pldb_drw": pldb_drw,
        "metal4_drw": metal4_drw,
        "metal4_pin": metal4_pin,
        "metal4_mask": metal4_mask,
        "metal4_filler": metal4_filler,
        "metal4_nofill": metal4_nofill,
        "metal4_slit": metal4_slit,
        "metal4_opc": metal4_opc,
        "metal4_noqrc": metal4_noqrc,
        "metal4_res": metal4_res,
        "metal4_iprobe": metal4_iprobe,
        "metal4_diffprb": metal4_diffprb,
        "via4_drw": via4_drw,
        "metal5_drw": metal5_drw,
        "metal5_pin": metal5_pin,
        "metal5_mask": metal5_mask,
        "metal5_filler": metal5_filler,
        "metal5_nofill": metal5_nofill,
        "metal5_slit": metal5_slit,
        "metal5_opc": metal5_opc,
        "metal5_noqrc": metal5_noqrc,
        "metal5_res": metal5_res,
        "metal5_iprobe": metal5_iprobe,
        "metal5_diffprb": metal5_diffprb,
        "prboundary_drw": prboundary_drw,
        "exchange0_drw": exchange0_drw,
        "exchange0_pin": exchange0_pin,
        "exchange1_drw": exchange1_drw,
        "exchange1_pin": exchange1_pin,
        "exchange2_drw": exchange2_drw,
        "exchange2_pin": exchange2_pin,
        "exchange3_drw": exchange3_drw,
        "exchange3_pin": exchange3_pin,
        "exchange4_drw": exchange4_drw,
        "exchange4_pin": exchange4_pin,
        "isonwell_drw": isonwell_drw,
        "thickgateox_drw": thickgateox_drw,
        "pempoly_drw": pempoly_drw,
        "fbe_drw": fbe_drw,
        "empoly_drw": empoly_drw,
        "ldmos_drw": ldmos_drw,
        "pbiwind_drw": pbiwind_drw,
        "colopen_drw": colopen_drw,
        "extblock_drw": extblock_drw,
        "nldd_drw": nldd_drw,
        "pldd_drw": pldd_drw,
        "next_drw": next_drw,
        "pext_drw": pext_drw,
        "nexthv_drw": nexthv_drw,
        "pexthv_drw": pexthv_drw,
        "graphgate_drw": graphgate_drw,
        "mempad_drw": mempad_drw,
        "topvia1_drw": topvia1_drw,
        "topmetal1_drw": topmetal1_drw,
        "topmetal1_pin": topmetal1_pin,
        "topmetal1_mask": topmetal1_mask,
        "topmetal1_filler": topmetal1_filler,
        "topmetal1_nofill": topmetal1_nofill,
        "topmetal1_slit": topmetal1_slit,
        "topmetal1_noqrc": topmetal1_noqrc,
        "topmetal1_res": topmetal1_res,
        "topmetal1_iprobe": topmetal1_iprobe,
        "topmetal1_diffprb": topmetal1_diffprb,
        "inldpwl_drw": inldpwl_drw,
        "polyres_drw": polyres_drw,
        "polyres_pin": polyres_pin,
        "vmim_drw": vmim_drw,
        "nbulaycut_drw": nbulaycut_drw,
        "antmetal1_drw": antmetal1_drw,
        "topvia2_drw": topvia2_drw,
        "topmetal2_drw": topmetal2_drw,
        "topmetal2_pin": topmetal2_pin,
        "topmetal2_mask": topmetal2_mask,
        "topmetal2_filler": topmetal2_filler,
        "topmetal2_nofill": topmetal2_nofill,
        "topmetal2_slit": topmetal2_slit,
        "topmetal2_noqrc": topmetal2_noqrc,
        "topmetal2_res": topmetal2_res,
        "topmetal2_iprobe": topmetal2_iprobe,
        "topmetal2_diffprb": topmetal2_diffprb,
        "snsring_drw": snsring_drw,
        "sensor_drw": sensor_drw,
        "snsarms_drw": snsarms_drw,
        "snscmosvia_drw": snscmosvia_drw,
        "colwind_drw": colwind_drw,
        "flm_drw": flm_drw,
        "hafniumox_drw": hafniumox_drw,
        "memvia_drw": memvia_drw,
        "thinfilmres_drw": thinfilmres_drw,
        "rfmem_drw": rfmem_drw,
        "snsbotvia_drw": snsbotvia_drw,
        "snstopvia_drw": snstopvia_drw,
        "deepvia_drw": deepvia_drw,
        "fgetch_drw": fgetch_drw,
        "ctrgat_drw": ctrgat_drw,
        "fgimp_drw": fgimp_drw,
        "emwihv_drw": emwihv_drw,
        "lbe_drw": lbe_drw,
        "alcustop_drw": alcustop_drw,
    }

    def non_circular_polys(layer_polys, circle_cache):
        if layer_polys is None:
            return None
        cache_key = id(layer_polys)
        if cache_key not in circle_cache:
            circles = get_circle(layer_polys)
            circle_cache[cache_key] = circles
            # The first empty subtraction normalizes the source in place.
            # Later edge-angle scans reuse that normalized geometry and avoid
            # walking millions of overlapping raw instance polygons.
            return layer_polys - circles
        circles = circle_cache[cache_key]
        # Most IC layers have no circles. Reuse the source rather than copying
        # millions of normalized paths through another empty difference.
        return layer_polys - circles if circles else layer_polys

    def acute_angle_check(layer_polys, base_name, acute_limit_deg, circle_cache):
        if layer_polys is None:
            return
        # Polygon `with_angle` returns corners in the specified angle interval.
        # Here we flag corners with angle < 87 degree.
        non_circular = non_circular_polys(layer_polys, circle_cache)
        acute_corners = non_circular.with_angle(0.0, acute_limit_deg)
        return acute_corners.output(
            f"{base_name}_Acute",
            f"3.2 {base_name}_Acute: acute corner angle below {acute_limit_deg} degree is not allowed.",
        )

    def orthogonal_edge_angle_check(layer_polys, base_name, circle_cache):
        if layer_polys is None:
            return
        # Allowed edge angles: 0 and 90 degree (absolute mode).
        non_circular = non_circular_polys(layer_polys, circle_cache)
        invalid_edges = (
            non_circular.to_edges().without_angle(0, True).without_angle(90, True)
        )
        return invalid_edges.output(
            f"{base_name}_Angle90",
            f"3.2 {base_name}_Angle90: only orthogonal edges (0/90 degree) are allowed.",
        )

    def orthogonal_45_edge_angle_check(layer_polys, base_name, circle_cache):
        if layer_polys is None:
            return
        # Allowed edge angles: 0, 45 and 90 degree (absolute mode).
        non_circular = non_circular_polys(layer_polys, circle_cache)
        invalid_edges = (
            non_circular.to_edges()
            .without_angle(0, True)
            .without_angle(45, True)
            .without_angle(90, True)
        )
        return invalid_edges.output(
            f"{base_name}_Angle45",
            f"3.2 {base_name}_Angle45: only 0/45/90 degree edges are allowed.",
        )

    circle_cache = {}
    scope = process.current().geometry_scope

    # ----------------------------------------------------------------------------------------------
    # Rule {}_Acute
    # no corner may be sharper than 87 degree
    # 1) Global acute-angle checks.
    # ----------------------------------------------------------------------------------------------
    for name, layer_polys in scope(ACUTE_SCOPE_LAYERS).items():
        logger.info(f"Executing rule {name}_Acute")
        acute_angle_check(layer_polys, name, ACUTE_LIMIT_DEG, circle_cache)
    # ------------------------------------------------------------------------- end of rule {}_Acute

    # ----------------------------------------------------------------------------------------------
    # Rule {}_Angle90
    # only orthogonal edges (0/90 degree) are allowed
    # 2) Edge-angle restrictions for orthogonal-only layers.
    # ----------------------------------------------------------------------------------------------
    for name, layer_polys in scope(ORTHO_ONLY_LAYERS).items():
        logger.info(f"Executing rule {name}_Angle90")
        orthogonal_edge_angle_check(layer_polys, name, circle_cache)
    # ----------------------------------------------------------------------- end of rule {}_Angle90

    # ----------------------------------------------------------------------------------------------
    # Rule {}_Angle45
    # only 0/45/90 degree edges are allowed
    # 3) Edge-angle restrictions for 0/45/90 layers.
    # ----------------------------------------------------------------------------------------------
    for name, layer_polys in scope(ORTHO_45_LAYERS).items():
        logger.info(f"Executing rule {name}_Angle45")
        orthogonal_45_edge_angle_check(layer_polys, name, circle_cache)
    # ----------------------------------------------------------------------- end of rule {}_Angle45

    # ==============================================================================================
    # END OF FILE
    # ==============================================================================================
