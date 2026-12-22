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

# used only by disabled rules
from rule_decks.layers_def import (
    activ_drw,
    activ_mask,
    emwihv_drw,
    emwind_drw,
    nsd_block,
)


def run(
    *,
    CHIP,
    PRECHECK_DRC,
    RECOMMENDED,
    drc_rules,
    logger,
    npn_mk,
) -> None:
    # ==============================================================================================
    # 6.1.3 NPN Substrate-Tie
    # ==============================================================================================
    logger.info("Starting 6.1.3 NPN Substrate-Tie table")
    # NPN Substrate-Tie derivations
    if not (PRECHECK_DRC):
        if RECOMMENDED:
            # --------------------------------------------------------------------------------------
            # Rule npn13G2.bR
            # Max. recommended total number of npn13G2 emitters per chip is 4000
            # --------------------------------------------------------------------------------------
            logger.info("Executing rule npn13G2.bR")
            npn13g2_br_value = int(drc_rules["npn13G2_bR"])
            npn13g2_br_l1 = ((emwind_drw & activ_mask) & nsd_block) & npn_mk
            npn13g2_br_l = CHIP.interacting(npn13g2_br_l1, (npn13g2_br_value + 1))
            npn13g2_br_l.output(
                "npn13G2.bR",
                f"6.1.3. npn13G2.bR : Max. recommended total number of npn13G2 emitters per chip is {npn13g2_br_value}",
            )
            npn13g2_br_l1.forget()
            npn13g2_br_l.forget()
            # --------------------------------------------------------------- end of rule npn13G2.bR

            # --------------------------------------------------------------------------------------
            # Rule npn13G2L.cR
            # Max. recommended total number of npn13G2L emitters per chip is 800
            # --------------------------------------------------------------------------------------
            logger.info("Executing rule npn13G2L.cR")
            npn13g2l_cr_value = int(drc_rules["npn13G2L_cR"])
            npn13g2l_cr_l1 = (emwind_drw & activ_drw) & npn_mk
            npn13g2l_cr_l = CHIP.interacting(npn13g2l_cr_l1, (npn13g2l_cr_value + 1))
            npn13g2l_cr_l.output(
                "npn13G2L.cR",
                f"6.1.3. npn13G2L.cR : Max. recommended total number of npn13G2L emitters per chip is {npn13g2l_cr_value}",
            )
            npn13g2l_cr_l1.forget()
            npn13g2l_cr_l.forget()
            # -------------------------------------------------------------- end of rule npn13G2L.cR

            # --------------------------------------------------------------------------------------
            # Rule npn13G2V.cR
            # Max. recommended total number of npn13G2V emitters per chip is 800
            # --------------------------------------------------------------------------------------
            logger.info("Executing rule npn13G2V.cR")
            npn13g2v_cr_value = int(drc_rules["npn13G2V_cR"])
            npn13g2v_cr_l1 = (emwihv_drw & activ_drw) & npn_mk
            npn13g2v_cr_l = CHIP.interacting(npn13g2v_cr_l1, (npn13g2v_cr_value + 1))
            npn13g2v_cr_l.output(
                "npn13G2V.cR",
                f"6.1.3. npn13G2V.cR : Max. recommended total number of npn13G2V emitters per chip is {npn13g2v_cr_value}",
            )
            npn13g2v_cr_l1.forget()
            npn13g2v_cr_l.forget()
            # -------------------------------------------------------------- end of rule npn13G2V.cR
