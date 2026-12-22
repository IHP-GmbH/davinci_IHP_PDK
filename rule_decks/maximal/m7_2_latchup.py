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
"""Maximal rules of 7.2.2 Additional Rules for Substrate and NWell Ties; run inside the latchup table.

The "Max." rules report what lies farther than the value: the part of a
layer outside the original stepped octagon growth (checks.beyond_reach).
A conservative square cover prunes only points certainly in reach.
The ties follow 4.2; a tie is abutted (Note 2 of 5.10) when its Activ goes
on past it as the opposite implant -- it has an edge inside Activ -- and
its Cont may sit on that
joined Activ (Fig. 7.4). The rule ids follow the table's wording: LU.c is
the abutted NWell tie, LU.c1 the abutted substrate tie.
"""

from __future__ import annotations

from rule_decks.layers_def import activ_drw, cont_drw, nsd_drw, nwell_drw
from rule_decks.maximal import checks, derived


def _far_from_cont(ties, max_extension):
    """The part of `ties` farther than `max_extension` from every Cont on their Activ."""
    if ties.is_empty():
        return ties
    tie_activ = activ_drw.interacting(ties)
    tie_cont = cont_drw.interacting(tie_activ)
    return checks.beyond_reach(ties, tie_cont, max_extension)


def run(
    *,
    drc_rules,
    logger,
    pactiv=None,
    nactiv=None,
) -> None:
    """Run LU.a, LU.c, LU.c1, LU.d and LU.d1 into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    pactiv, nactiv : davinci.Layer, optional
        The main deck's existing Activ derivations, reused when equivalent.
    """
    # ==============================================================================================
    # 7.2.2 Substrate and NWell ties -- maximal rules
    # ==============================================================================================
    logger.info("Starting 7.2.2 latch-up maximal rules")
    if pactiv is None:
        pactiv = derived.p_activ()
    # The main deck's nactiv omits the explicit nSD:drawing override.
    # Reuse it only when that override is empty; otherwise use 4.2 in full.
    nplus = nactiv if nactiv is not None and nsd_drw.is_empty() else derived.n_activ()
    nwell_tie = derived.nwell_tie(nplus)
    substrate_tie = derived.substrate_tie(pactiv)
    nwell_tie_abut = nwell_tie.to_edges().inside_part(activ_drw)
    substrate_tie_abut = substrate_tie.to_edges().inside_part(activ_drw)

    # ----------------------------------------------------------------------------------------------
    # Rule LU.a
    # Max. space from any portion of P+Activ inside NWell to an nSD-NWell tie is 20.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule LU.a")
    lu_a_value = float(drc_rules["LU_a"])
    pactiv_nwell = pactiv & nwell_drw
    lu_a_l = checks.beyond_reach(pactiv_nwell, nwell_tie, lu_a_value)
    lu_a_l.output(
        "LU.a",
        f"7.2.2. LU.a : Max. space from any portion of P+Activ inside NWell to an nSD-NWell tie: {lu_a_value} µm",
    )
    # ----------------------------------------------------------------------------- end of rule LU.a

    # ----------------------------------------------------------------------------------------------
    # Rule LU.c
    # Max. extension of an abutted NWell tie beyond Cont is 6.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule LU.c")
    lu_c_value = float(drc_rules["LU_c"])
    lu_c_l = _far_from_cont(nwell_tie.interacting(nwell_tie_abut), lu_c_value)
    lu_c_l.output(
        "LU.c", f"7.2.2. LU.c : Max. extension of an abutted NWell tie beyond Cont: {lu_c_value} µm"
    )
    # ----------------------------------------------------------------------------- end of rule LU.c

    # ----------------------------------------------------------------------------------------------
    # Rule LU.c1
    # Max. extension of an abutted substrate tie beyond Cont is 6.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule LU.c1")
    lu_c1_value = float(drc_rules["LU_c1"])
    lu_c1_l = _far_from_cont(substrate_tie.interacting(substrate_tie_abut), lu_c1_value)
    lu_c1_l.output(
        "LU.c1",
        f"7.2.2. LU.c1 : Max. extension of an abutted substrate tie beyond Cont: {lu_c1_value} µm",
    )
    # ---------------------------------------------------------------------------- end of rule LU.c1

    # ----------------------------------------------------------------------------------------------
    # Rule LU.d
    # Max. extension of NWell tie Activ tie beyond Cont is 6.00 µm (the ties that are not abutted)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule LU.d")
    lu_d_value = float(drc_rules["LU_d"])
    lu_d_l = _far_from_cont(nwell_tie.not_interacting(nwell_tie_abut), lu_d_value)
    lu_d_l.output(
        "LU.d", f"7.2.2. LU.d : Max. extension of NWell tie Activ tie beyond Cont: {lu_d_value} µm"
    )
    # ----------------------------------------------------------------------------- end of rule LU.d

    # ----------------------------------------------------------------------------------------------
    # Rule LU.d1
    # Max. extension of an substrate tie Activ beyond Cont is 6.00 µm (the ties that are not
    # abutted)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule LU.d1")
    lu_d1_value = float(drc_rules["LU_d1"])
    lu_d1_l = _far_from_cont(substrate_tie.not_interacting(substrate_tie_abut), lu_d1_value)
    lu_d1_l.output(
        "LU.d1",
        f"7.2.2. LU.d1 : Max. extension of an substrate tie Activ beyond Cont: {lu_d1_value} µm",
    )
    # ---------------------------------------------------------------------------- end of rule LU.d1
