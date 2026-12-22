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

from rule_decks.layers_def import thickgateox_drw


def run(
    *,
    drc_rules,
    logger,
) -> None:
    # ==============================================================================================
    # 5.7. ThickGateOx
    # ==============================================================================================
    logger.info("Starting 5.7. ThickGateOx table")

    # ----------------------------------------------------------------------------------------------
    # Rule TGO.f
    # Min. ThickGateOx width is 0.86 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule TGO.f")
    tgo_f_value = float(drc_rules["TGO_f"])
    tgof_l1 = thickgateox_drw.width(tgo_f_value, metric=davinci.euclidean)
    tgof_l1.output("TGO.f", f"5.7. TGO.f : Min. ThickGateOx width: {tgo_f_value} µm")
    tgof_l1.forget()
    # ---------------------------------------------------------------------------- end of rule TGO.f
