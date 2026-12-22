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

from rule_decks.layers_def import topmetal1_drw, topmetal1_filler


def run(
    *,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.22. TopMetal1
    # ==============================================================================================
    logger.info("Starting 5.22. TopMetal1 table")

    # ----------------------------------------------------------------------------------------------
    # Rule TM1.a
    # Min. TopMetal1 width is 1.64 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM1.a")
    tm1_a_value = float(drc_rules["TM1_a"])
    tm1_a_l = topmetal1_drw.width(tm1_a_value, metric=davinci.euclidean)
    tm1_a_l.output("TM1.a", f"5.22. TM1.a: Min. TopMetal1 width: {tm1_a_value} μm.")
    tm1_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule TM1.a

    # ----------------------------------------------------------------------------------------------
    # Rule TM1.b
    # Min. TopMetal1 (drawing + filler) space or notch is 1.64 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TM1.b")
    tm1_b_value = float(drc_rules["TM1_b"])
    tm1_b_l = topmetal1_drw.join(topmetal1_filler).space(tm1_b_value, metric=davinci.euclidean)
    tm1_b_l.output(
        "TM1.b",
        f"5.22. TM1.b: Min. TopMetal1 (drawing + filler) space or notch: {tm1_b_value} μm.",
    )
    tm1_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule TM1.b
