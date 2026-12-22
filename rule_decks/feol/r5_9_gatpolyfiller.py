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

import time

import davinci

from rule_decks import process
from rule_decks.layers_def import (
    activ_drw,
    cont_drw,
    gatpoly_drw,
    gatpoly_filler,
    gatpoly_nofill,
    nbulay_drw,
    nsd_block,
    nwell_drw,
    psd_drw,
    salblock_drw,
)
from rule_decks.perf_logging import layer_count


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.9 GatPoly:filler
    # ==============================================================================================
    logger.info("Starting 5.9 GatPoly:filler")
    # GatPoly filler derivations
    # CHAINED, WHICH IS THE REFERENCE'S OWN LINE. `5_9_gatpolyfiller.drc:27`
    # reads
    #   gfil_d_g = activ_drw.join(gatpoly_drw).join(cont_drw)
    #                       .join(psd_drw).join(nsd_block).join(salblock_drw)
    # and the port passed a five-element LIST to one `join` instead, which
    # `TypeError: join needs a Layer, got list` reported the moment GFil.d
    # came back. `join` takes one layer here as it does there.
    # The same six layers, joined smallest first: where a `join` builds a
    # layer holding both operands, a chain copies its first operands once
    # per later step, so Cont (the largest, tens of millions of shapes on a
    # contact-dense design) goes last. A join concatenates and the check
    # after it reads the joined area, so the order changes no result.
    gfil_d_join_started = time.perf_counter()
    gfil_d_g = (
        nsd_block.join(salblock_drw)
        .join(psd_drw)
        .join(activ_drw)
        .join(gatpoly_drw)
        .join(cont_drw)
    )
    logger.info(
        f"[PERF] rule=GFil.d phase=join "
        f"seconds={time.perf_counter() - gfil_d_join_started:.3f} "
        f"activ_paths={layer_count(activ_drw)} "
        f"gatpoly_paths={layer_count(gatpoly_drw)} "
        f"cont_paths={layer_count(cont_drw)} psd_paths={layer_count(psd_drw)} "
        f"nsd_block_paths={layer_count(nsd_block)} "
        f"salblock_paths={layer_count(salblock_drw)} "
        f"joined_paths={layer_count(gfil_d_g)}"
    )
    cmos5l = process.current().is_cmos5l
    # SG13CMOS5L has no nBuLay.
    gfil_e_g = nwell_drw if cmos5l else nwell_drw.join(nbulay_drw)

    # ----------------------------------------------------------------------------------------------
    # Rule GFil.d
    # Min. GatPoly:filler space to Activ, GatPoly, Cont, pSD, nSD:block, SalBlock is 1.1 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule GFil.d")
    gfil_d_value = float(drc_rules["GFil_d"])
    gfil_d_check_started = time.perf_counter()
    gfil_d = gfil_d_g.separation(gatpoly_filler, gfil_d_value, metric=davinci.euclidean)
    logger.info(
        f"[PERF] rule=GFil.d phase=separation "
        f"seconds={time.perf_counter() - gfil_d_check_started:.3f} "
        f"subject_paths={layer_count(gfil_d_g)} "
        f"partner_paths={layer_count(gatpoly_filler)} markers={len(gfil_d)}"
    )
    gfil_d_text = f"5.9. GFil.d : Min. GatPoly:filler space to Activ, GatPoly, Cont, pSD, nSD:block, SalBlock is {gfil_d_value} um"
    gfil_d.output("GFil.d", gfil_d_text)
    if cmos5l:
        # The spacing check does not see filler drawn over the layers.
        gfil_d_ovl = gfil_d_g & gatpoly_filler
        gfil_d_ovl.output("GFil.d", gfil_d_text)
    # --------------------------------------------------------------------------- end of rule GFil.d

    # Release the layers kept for GFil.d
    gfil_d_g.forget()
    gfil_d.forget()
    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule GFil.e
        # Min. GatPoly:filler space to NWell, nBuLay is 1.10 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule GFil.e")
        gfil_e_value = float(drc_rules["GFil_e"])
        gfil_e_l = gfil_e_g.separation(
            gatpoly_filler, gfil_e_value, metric=davinci.euclidean
        )
        gfil_e_wells = "NWell" if cmos5l else "NWell, nBuLay"
        gfil_e_l.output(
            "GFil.e",
            f"5.9. GFil.e Min. GatPoly:filler space to {gfil_e_wells} is {gfil_e_value} um",
        )
        gfil_e_l.forget()
        # ----------------------------------------------------------------------- end of rule GFil.e

        # ------------------------------------------------------------------------------------------
        # Rule GFil.i
        # Max. GatPoly:nofill area (µm²) is 400 um x 400 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule GFil.i")
        gfil_i_value = float(drc_rules["GFil_i"])
        gfil_i = gatpoly_nofill.with_bbox_max((gfil_i_value + 0.001), None)
        gfil_i.output(
            "GFil.i",
            f"5.9. GFil.i Max. GatPoly:nofill area (µm²) is {gfil_i_value} um x {gfil_i_value} um",
        )
        gfil_i.forget()
        # ----------------------------------------------------------------------- end of rule GFil.i
