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
"""Maximal rules of 5.1 NWell (and 8.1.1, NWell inside DigiBnd); run inside the nwell table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import digibnd_drw, nwell_drw, thickgateox_drw
from rule_decks.maximal import derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run NW.a, NW.d1, NW.d1.dig and NW.f into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns), the tech JSON's ``drc_rules``.
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.1 NWell -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.1 NWell maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule NW.a
    # Min. NWell width is 0.62 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NW.a")
    nw_a_value = float(drc_rules["NW_a"])
    nw_a_l = nwell_drw.width(nw_a_value, metric=davinci.euclidean)
    nw_a_l.output("NW.a", f"5.1. NW.a : Min. NWell width: {nw_a_value} µm")
    nw_a_l.forget()
    # ----------------------------------------------------------------------------- end of rule NW.a

    # External N+Activ inside ThickGateOx: the N+Activ (Activ AND nSD) that lies
    # in ThickGateOx and outside NWell. NW.d1 measures the part outside
    # DigiBnd, NW.d1.dig (8.1.1) the part inside it.
    nactiv = derived.n_activ()
    nactiv_tgo_ext = (nactiv & thickgateox_drw) - nwell_drw

    # ----------------------------------------------------------------------------------------------
    # Rule NW.d1
    # Min. NWell space to external N+Activ inside ThickGateOx is 0.62 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NW.d1")
    nw_d1_value = float(drc_rules["NW_d1"])
    nw_d1_l = nwell_drw.separation(
        nactiv_tgo_ext - digibnd_drw, nw_d1_value, metric=davinci.euclidean
    )
    nw_d1_l.output(
        "NW.d1",
        f"5.1. NW.d1 : Min. NWell space to external N+Activ inside ThickGateOx: {nw_d1_value} µm",
    )
    nw_d1_l.forget()
    # ---------------------------------------------------------------------------- end of rule NW.d1

    # ----------------------------------------------------------------------------------------------
    # Rule NW.d1.dig
    # Min. NWell space to external N+Activ inside ThickGateOx inside DigiBnd is 0.31 µm (8.1.1)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NW.d1.dig")
    nw_d1_dig_value = float(drc_rules["NW_d1_digibnd"])
    nw_d1_dig_l = nwell_drw.separation(
        nactiv_tgo_ext & digibnd_drw, nw_d1_dig_value, metric=davinci.euclidean
    )
    nw_d1_dig_l.output(
        "NW.d1.dig",
        f"8.1.1. NW.d1.dig : Min. NWell space to external N+Activ inside ThickGateOx inside DigiBnd: {nw_d1_dig_value} µm",
    )
    nw_d1_dig_l.forget()
    # ------------------------------------------------------------------------ end of rule NW.d1.dig

    # ----------------------------------------------------------------------------------------------
    # Rule NW.f
    # Min. NWell space to substrate tie in P+Activ not inside ThickGateOx is 0.24 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NW.f")
    nw_f_value = float(drc_rules["NW_f"])
    ptap_thin = derived.substrate_tie(derived.p_activ()) - thickgateox_drw
    nw_f_l = nwell_drw.separation(ptap_thin, nw_f_value, metric=davinci.euclidean)
    nw_f_l.output(
        "NW.f",
        f"5.1. NW.f : Min. NWell space to substrate tie in P+Activ not inside ThickGateOx: {nw_f_value} µm",
    )
    nw_f_l.forget()
    # ----------------------------------------------------------------------------- end of rule NW.f
