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
"""Maximal rules of 5.4 nBuLay:block; the nbulayblock table (maximal rules only)."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import nbulay_block
from rule_decks.maximal import checks, derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run NBLB.a, NBLB.b, NBLB.c and NBLB.d into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns), the tech JSON's ``drc_rules``.
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.4 nBuLay:block -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.4 nBuLay:block maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule NBLB.a
    # Min. nBuLay:block width is 1.50 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NBLB.a")
    nblb_a_value = float(drc_rules["NBLB_a"])
    nblb_a_l = nbulay_block.width(nblb_a_value, metric=davinci.euclidean)
    nblb_a_l.output("NBLB.a", f"5.4. NBLB.a : Min. nBuLay:block width: {nblb_a_value} µm")
    nblb_a_l.forget()
    # --------------------------------------------------------------------------- end of rule NBLB.a

    # ----------------------------------------------------------------------------------------------
    # Rule NBLB.b
    # Min. nBuLay:block space or notch is 1.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NBLB.b")
    nblb_b_value = float(drc_rules["NBLB_b"])
    nblb_b_l = nbulay_block.space(nblb_b_value, metric=davinci.euclidean)
    nblb_b_l.output(
        "NBLB.b", f"5.4. NBLB.b : Min. nBuLay:block space or notch: {nblb_b_value} µm"
    )
    nblb_b_l.forget()
    # --------------------------------------------------------------------------- end of rule NBLB.b

    # nBuLay before the block is taken out (drawn or generated from NWell): the
    # layer that must enclose the block (NBLB.c), and, minus the block, the
    # nBuLay of section 4.2 (NBLB.d).
    nbl_drawn_or_generated = derived.nbulay_drawn_or_generated()

    # ----------------------------------------------------------------------------------------------
    # Rule NBLB.c
    # Min. nBuLay enclosure of nBuLay:block is 1.00 µm. A block that overlaps nBuLay and sticks
    # out of it is reported as the protruding part.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NBLB.c")
    nblb_c_value = float(drc_rules["NBLB_c"])
    nblb_c_l = checks.enclosure_violations(
        nbl_drawn_or_generated, nbulay_block, nblb_c_value
    )
    nblb_c_l.output(
        "NBLB.c", f"5.4. NBLB.c : Min. nBuLay enclosure of nBuLay:block: {nblb_c_value} µm"
    )
    # --------------------------------------------------------------------------- end of rule NBLB.c

    # ----------------------------------------------------------------------------------------------
    # Rule NBLB.d
    # Min. nBuLay:block space to unrelated nBuLay is 1.50 µm. Unrelated: the nBuLay regions that do
    # not touch the block (4.1).
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NBLB.d")
    nblb_d_value = float(drc_rules["NBLB_d"])
    nbl_unrelated = derived.nbulay(nbl_drawn_or_generated).not_interacting(nbulay_block)
    nblb_d_l = nbulay_block.separation(
        nbl_unrelated, nblb_d_value, metric=davinci.euclidean
    )
    nblb_d_l.output(
        "NBLB.d",
        f"5.4. NBLB.d : Min. nBuLay:block space to unrelated nBuLay: {nblb_d_value} µm",
    )
    nblb_d_l.forget()
    # --------------------------------------------------------------------------- end of rule NBLB.d
