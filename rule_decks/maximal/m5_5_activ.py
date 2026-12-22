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
"""Maximal rules of 5.5 Activ; run inside the activ table."""

from __future__ import annotations

from rule_decks.layers_def import activ_drw
from rule_decks.maximal import checks


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run Act.d and Act.e into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns, square microns for areas).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.5 Activ -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.5 Activ maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule Act.d
    # Min. Activ area is 0.122 µm²
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Act.d")
    act_d_value = float(drc_rules["Act_d"])
    act_d_l = checks.area_below(activ_drw, act_d_value)
    act_d_l.output("Act.d", f"5.5. Act.d : Min. Activ area: {act_d_value} µm²")
    # ---------------------------------------------------------------------------- end of rule Act.d

    # ----------------------------------------------------------------------------------------------
    # Rule Act.e
    # Min. Activ enclosed area is 0.15 µm² (a hole of the merged Activ)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Act.e")
    act_e_value = float(drc_rules["Act_e"])
    act_e_l = checks.area_below(activ_drw.holes(), act_e_value)
    act_e_l.output("Act.e", f"5.5. Act.e : Min. Activ enclosed area: {act_e_value} µm²")
    # ---------------------------------------------------------------------------- end of rule Act.e
