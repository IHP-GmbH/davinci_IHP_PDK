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
"""Maximal rules of 5.19 Via1; run inside the via1 table.

The vias inside EdgeSeal are the sealring's (6.10: the standard metal and
via rules are not checked there).
"""

from __future__ import annotations

from rule_decks.layers_def import edgeseal_drw, metal1_drw, via1_drw
from rule_decks.maximal import checks


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run V1.b1 and V1.c1 into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.19 Via1 -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.19 Via1 maximal rules")
    via1_nseal = via1_drw - edgeseal_drw

    # ----------------------------------------------------------------------------------------------
    # Rule V1.b1
    # Min. Via1 space in an array of more than 3 rows and more then 3 columns is 0.29 µm (Note 1:
    # required in one direction only; the other must be at least V1.b)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule V1.b1")
    v1_b1_value = float(drc_rules["V1_b1"])
    v1_b1_rows = int(drc_rules["V1_b1_nr"])
    v1_b1_l = checks.dense_array_members(
        via1_nseal,
        v1_b1_value,
        v1_b1_rows + 1,
        float(drc_rules["grid"]),
        float(drc_rules["V1_a"]),
    )
    v1_b1_l.output(
        "V1.b1",
        f"5.19. V1.b1 : Min. Via1 space in an array of more than {v1_b1_rows} rows and more then {v1_b1_rows} columns: {v1_b1_value} µm",
    )
    # ---------------------------------------------------------------------------- end of rule V1.b1

    # ----------------------------------------------------------------------------------------------
    # Rule V1.c1
    # Min. Metal1 endcap enclosure of Via1 is 0.05 µm (Note 2: at a Metal1 corner at least one
    # side is an endcap; the other sides need V1.c only)
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule V1.c1")
    v1_c1_value = float(drc_rules["V1_c1"])
    v1_c1_l = checks.endcap_enclosure_violations(metal1_drw, via1_nseal, v1_c1_value)
    v1_c1_l.output(
        "V1.c1", f"5.19. V1.c1 : Min. Metal1 endcap enclosure of Via1: {v1_c1_value} µm"
    )
    v1_c1_l.forget()
    # ---------------------------------------------------------------------------- end of rule V1.c1
