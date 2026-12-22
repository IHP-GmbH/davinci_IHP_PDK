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

from rule_decks.layers_def import dfpad_pillar, passiv_pillar, topmetal2_drw


def run(
    *,
    cu_pillarpad,
    drc_rules,
    drc_tole,
    get_circle,
    logger,
) -> None:
    # ==============================================================================================
    # 6.9.2 Copper Pillar
    # ==============================================================================================
    logger.info("Starting 6.9.2 Copper Pillar table")

    # ----------------------------------------------------------------------------------------------
    # Rule Padc.a
    # CuPillarPad size is 35 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padc.a")
    padc_a_value = float(drc_rules["Padc_a"])
    padc_a_l1 = cu_pillarpad.width(
        (padc_a_value - drc_tole),
        projection_limits=davinci.projection_limits(None, (10 * drc_tole)),
        metric=davinci.projection,
    ).polygons()
    padc_a_l2 = cu_pillarpad.with_bbox_width(None, padc_a_value)
    padc_a = padc_a_l1.join(padc_a_l2)
    padc_a.output("Padc.a", f"6.9. Padc.a : CuPillarPad size is {padc_a_value} um")
    padc_a_l1.forget()
    padc_a_l2.forget()
    padc_a.forget()
    # --------------------------------------------------------------------------- end of rule Padc.a

    # ----------------------------------------------------------------------------------------------
    # Rule Padc.b
    # Min. CuPillarPad space is 40 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padc.b")
    padc_b_value = float(drc_rules["Padc_b"])
    padc_b = cu_pillarpad.space(padc_b_value, metric=davinci.euclidean)
    padc_b.output(
        "Padc.b", f"6.9. Padc.b : Min. CuPillarPad space is {padc_b_value} um"
    )
    padc_b.forget()
    # --------------------------------------------------------------------------- end of rule Padc.b

    # ----------------------------------------------------------------------------------------------
    # Rule Padc.c
    # Min. TopMetal2 (within dfpad) enclosure of CuPillarPad is 7.5 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padc.c")
    padc_c_value = float(drc_rules["Padc_c"])
    padc_c_l1 = cu_pillarpad.enclosed(
        topmetal2_drw, padc_c_value, metric=davinci.projection
    ).polygons()
    padc_c_l2 = (dfpad_pillar & passiv_pillar) - topmetal2_drw
    padc_c = padc_c_l1.join(padc_c_l2)
    padc_c.output(
        "Padc.c",
        f"6.9. Padc.c : Min. TopMetal2 (within dfpad) enclosure of CuPillarPad is {padc_c_value} um",
    )
    padc_c_l1.forget()
    padc_c_l2.forget()
    padc_c.forget()
    # --------------------------------------------------------------------------- end of rule Padc.c

    # ----------------------------------------------------------------------------------------------
    # Rule Padc.f
    # Allowed passivation opening shape Circle
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padc.f")
    padc_f_l1 = get_circle(cu_pillarpad)
    padc_f = cu_pillarpad - padc_f_l1
    padc_f.output("Padc.f", "6.9.2. Padc.f: Allowed passivation opening shape Circle")
    padc_f_l1.forget()
    padc_f.forget()
    # --------------------------------------------------------------------------- end of rule Padc.f
