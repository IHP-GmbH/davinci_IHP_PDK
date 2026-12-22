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
"""Maximal rules of 5.3 nBuLay; run inside the nbulay table."""

from __future__ import annotations

import davinci

from rule_decks.maximal import derived


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run NBL.a into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns), the tech JSON's ``drc_rules``.
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.3 nBuLay -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.3 nBuLay maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule NBL.a
    # Min. nBuLay width is 1.00 µm. nBuLay as section 4.2 defines it: drawn or generated from
    # NWell, minus nBuLay:block.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule NBL.a")
    nbl_a_value = float(drc_rules["NBL_a"])
    nbl_a_l = derived.nbulay().width(nbl_a_value, metric=davinci.euclidean)
    nbl_a_l.output("NBL.a", f"5.3. NBL.a : Min. nBuLay width: {nbl_a_value} µm")
    nbl_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule NBL.a
