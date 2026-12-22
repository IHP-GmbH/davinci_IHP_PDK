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

from rule_decks.layers_def import nwell_drw, pwell_block
from rule_decks.perf_logging import layer_count


def _timed_nets(logger, connectivity, name, layer):
    started = time.perf_counter()
    nets = connectivity.nets(layer)
    logger.info(
        f"[PERF] area=connectivity phase=nets operation={name} "
        f"seconds={time.perf_counter() - started:.3f} "
        f"source_paths={layer_count(layer)} net_paths={layer_count(nets)}"
    )
    return nets


def run(
    *,
    CONNECTIVITY_RULES,
    PRECHECK_DRC,
    connectivity,
    drc_rules,
    logger,
    nactiv,
    nbuLay_gen_nbulay,
    nwell_nets,
    ptap,
    pwell,
    svaricap,
) -> None:
    # ==============================================================================================
    # 5.3 nBuLay
    # ==============================================================================================
    logger.info("Starting 5.3 nBuLay table")
    if (not PRECHECK_DRC) and CONNECTIVITY_RULES:
        # nBulay derivations
        nbl_nets = _timed_nets(logger, connectivity, "nbulay", nbuLay_gen_nbulay)
        nactiv_nets = _timed_nets(logger, connectivity, "nactiv", nactiv)
        ptap_nets = _timed_nets(logger, connectivity, "ptap", ptap)

        # ------------------------------------------------------------------------------------------
        # Rule NBL.b
        # Min. nBuLay space or notch (same net) is 1.50 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule NBL.b")
        nbl_b_value = float(drc_rules["NBL_b"])
        nbl_b = nbl_nets.space(nbl_b_value, prop_constraint=davinci.props_eq)
        nbl_b.output(
            "NBL.b",
            f"5.3.NBL.b : Min. nBuLay space or notch (same net) is {nbl_b_value} um",
        )
        nbl_b.forget()
        # ------------------------------------------------------------------------ end of rule NBL.b

        # ------------------------------------------------------------------------------------------
        # Rule NBL.c
        # Min. PWell width between nBuLay regions (different net) is 3.20 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule NBL.c")
        nbl_c_value = float(drc_rules["NBL_c"])
        nbl_c_pwl = pwell_block.interacting(nbuLay_gen_nbulay)
        nbl_c_l1 = nbl_nets.space(
            nbl_c_value, prop_constraint=davinci.props_ne
        ).polygons()
        nbl_c_l2 = nbl_c_pwl.separation(
            nbuLay_gen_nbulay,
            nbl_c_value,
            davinci.without_touching_edges,
            metric=davinci.euclidean,
        ).polygons()
        nbl_c = nbl_c_l1.join(nbl_c_l2) & pwell
        nbl_c.output(
            "NBL.c",
            f"5.3.NBL.c : Min. PWell width between nBuLay regions (different net) is {nbl_c_value} um",
        )
        nbl_c_l1.forget()
        nbl_c_l2.forget()
        nbl_c.forget()
        nbl_c_pwl.forget()
        # ------------------------------------------------------------------------ end of rule NBL.c

        # ------------------------------------------------------------------------------------------
        # Rule NBL.d
        # Min. PWell width between nBuLay and NWell (different net) is 2.20 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule NBL.d")
        nbl_d_value = float(drc_rules["NBL_d"])
        nbl_d_pwl = pwell_block.interacting(nwell_drw)
        nbl_d_l1 = nbl_nets.separation(
            nwell_nets, nbl_d_value, prop_constraint=davinci.props_ne
        ).polygons()
        nbl_d_l2 = nbl_d_pwl.separation(
            nbuLay_gen_nbulay,
            nbl_d_value,
            davinci.without_touching_edges,
            metric=davinci.euclidean,
        ).polygons()
        nbl_d = nbl_d_l1.join(nbl_d_l2) & pwell
        nbl_d.output(
            "NBL.d",
            f"5.3.NBL.d : Min. PWell width between nBuLay and NWell (different net) is {nbl_d_value} um",
        )
        nbl_d_l1.forget()
        nbl_d_l2.forget()
        nbl_d.forget()
        nbl_d_pwl.forget()
        # ------------------------------------------------------------------------ end of rule NBL.d

        # ------------------------------------------------------------------------------------------
        # Rule NBL.e
        # Min. nBuLay space to unrelated N+Activ is 1.00 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule NBL.e")
        nbl_e_value = float(drc_rules["NBL_e"])
        nbl_e = nbl_nets.separation(
            nactiv_nets, nbl_e_value, prop_constraint=davinci.props_ne
        )
        nbl_e.output(
            "NBL.e",
            f"5.3.NBL.e : Min. nBuLay space to unrelated N+Activ is {nbl_e_value} um",
        )
        nbl_e.forget()
        # ------------------------------------------------------------------------ end of rule NBL.e

        # ------------------------------------------------------------------------------------------
        # Rule NBL.f
        # Min. nBuLay space to unrelated P+Activ is 0.50 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule NBL.f")
        nbl_f_value = float(drc_rules["NBL_f"])
        nbl_f = (
            nbl_nets.separation(
                ptap_nets, nbl_f_value, prop_constraint=davinci.props_ne
            ).polygons()
            - svaricap
        )
        nbl_f.output(
            "NBL.f",
            f"5.3.NBL.f : Min. nBuLay space to unrelated P+Activ is {nbl_f_value} um",
        )
        nbl_f.forget()
        # ------------------------------------------------------------------------ end of rule NBL.f

        # Release the layers kept for NBL.b, NBL.c, NBL.d, NBL.e and NBL.f
        nbl_nets.forget()
        nactiv_nets.forget()
        ptap_nets.forget()
