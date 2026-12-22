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

import davinci

from rule_decks import layers_def, process
from rule_decks.layers_def import (
    activ_drw,
    edgeseal_bound,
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
)


def run(
    *,
    CHIP,
    PRECHECK_DRC,
    drc_rules,
    logger,
) -> None:
    logger.info("Starting 6.10 Sealring table")

    # ----------------------------------------------------------------------------------------------
    # Rule Seal.l
    # No structures outside sealring boundary allowed.
    # Every drawing (polygon) layer's geometry outside the boundary is a violation.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Seal.l")
    seal_l_l1 = edgeseal_bound.interacting(CHIP)
    if not seal_l_l1.is_empty():
        for layer in layers_def.LAYERS.values():
            seal_l = layer - seal_l_l1
            seal_l.output(
                "Seal.l",
                "6.10. Seal.l : No structures outside sealring boundary allowed",
            )
            seal_l.forget()
        seal_l_l1.forget()
    # --------------------------------------------------------------------------- end of rule Seal.l

    # ----------------------------------------------------------------------------------------------
    # Rule Seal.n
    # Sealring must be enclosed by an unbroken Passiv ring
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Seal.n")
    seal_n_l1 = (passiv_drw - edgeseal_drw).holes()
    seal_n_l = edgeseal_drw - seal_n_l1
    seal_n_l.output(
        "Seal.n", "6.10. Seal.n : Sealring must be enclosed by an unbroken Passiv ring"
    )
    seal_n_l.forget()
    seal_n_l1.forget()
    # --------------------------------------------------------------------------- end of rule Seal.n

    if not (PRECHECK_DRC):
        # Derivations used by Seal.b_{}
        seal_b_lays = [
            metal1_drw,
            metal2_drw,
            metal3_drw,
            metal4_drw,
            metal5_drw,
            topmetal1_drw,
            topmetal2_drw,
            activ_drw,
            psd_drw,
        ]
        seal_b_names = [
            "metal1",
            "metal2",
            "metal3",
            "metal4",
            "metal5",
            "topmetal1",
            "topmetal2",
            "activ",
            "psd",
        ]
        seal_b_value = float(drc_rules["Seal_b"])

        # ------------------------------------------------------------------------------------------
        # Rule Seal.b_{}
        # Min. Activ space to EdgeSeal-Activ, EdgeSeal-pSD, EdgeSeal-Metal(n=1-5),
        # EdgeSeal-TopMetal1, EdgeSeal-TopMetal2 is 4.90 um
        # ------------------------------------------------------------------------------------------
        for seal_b_lay, lay in zip(seal_b_names, seal_b_lays):
            if process.current().is_cmos5l and seal_b_lay in ("metal5", "topmetal2"):
                continue
            logger.info(f"Executing rule seal.b_{seal_b_lay}")
            seal_b_l1 = lay & edgeseal_drw
            seal_b_l = activ_drw.separation(
                seal_b_l1, seal_b_value, metric=davinci.euclidean
            )
            seal_b_l.output(
                f"Seal.b_{seal_b_lay}",
                f"6.10. Seal.b_{seal_b_lay} : Min. Activ space to EdgeSeal-{seal_b_lay} is {seal_b_value} um",
            )
            seal_b_l1.forget()
            seal_b_l.forget()
        # -------------------------------------------------------------------- end of rule Seal.b_{}

        # ------------------------------------------------------------------------------------------
        # Rule Seal.k
        # Min. EdgeSeal 45-degree corner length is 21.00 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Seal.k")
        seal_k_value = float(drc_rules["Seal_k"])
        seal_k_l1 = edgeseal_drw.to_edges().with_angle(45, True)
        seal_k_l = seal_k_l1.with_length(None, seal_k_value)
        seal_k_l.output(
            "Seal.k",
            f"6.10. Seal.k : Min. EdgeSeal 45-degree corner length is {seal_k_value} um",
        )
        seal_k_l1.forget()
        seal_k_l.forget()
        # ----------------------------------------------------------------------- end of rule Seal.k

        # ------------------------------------------------------------------------------------------
        # Rule Seal.m
        # Only one sealring per chip allowed
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Seal.m")
        seal_m_l1 = CHIP.interacting(edgeseal_drw, 2)
        seal_m_l = edgeseal_drw & seal_m_l1
        seal_m_l.output("Seal.m", "6.10. Seal.m : Only one sealring per chip allowed")
        seal_m_l.forget()
        seal_m_l1.forget()
        # ----------------------------------------------------------------------- end of rule Seal.m
