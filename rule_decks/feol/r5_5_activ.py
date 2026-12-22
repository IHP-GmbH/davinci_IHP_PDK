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


from rule_decks.layers_def import activ_drw, activ_filler
from rule_decks.perf_logging import timed_space, timed_width


def run(
    *,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.5. Activ
    # ==============================================================================================
    logger.info("Starting 5.5. Activ table")

    # ----------------------------------------------------------------------------------------------
    # Rule Act.a
    # Min. Activ width is 0.15 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Act.a")
    act_a_value = float(drc_rules["Act_a"])
    acta_l1 = timed_width(
        logger=logger, rule_name="Act.a", layer=activ_drw, value=act_a_value
    )
    acta_l1.output("Act.a", f"5.5. Act.a : Min. Activ width : {act_a_value} µm")
    acta_l1.forget()
    # ---------------------------------------------------------------------------- end of rule Act.a

    # ----------------------------------------------------------------------------------------------
    # Rule Act.b
    # Min. Activ (drawing + filler) space or notch is 0.21 µm.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Act.b")
    act_b_value = float(drc_rules["Act_b"])
    actb_l1 = timed_space(
        logger=logger,
        rule_name="Act.b",
        layer=activ_drw.join(activ_filler),
        value=act_b_value,
    )
    actb_l1.output(
        "Act.b",
        f"5.5. Act.b : Min. Activ (drawing + filler) space or notch: {act_b_value} µm.",
    )
    actb_l1.forget()
    # ---------------------------------------------------------------------------- end of rule Act.b
