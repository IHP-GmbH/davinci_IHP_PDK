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

from rule_decks.layers_def import (
    dfpad_sbump,
    edgeseal_drw,
    passiv_sbump,
    topmetal2_drw,
)


def run(
    *,
    PRECHECK_DRC,
    drc_rules,
    drc_tole,
    get_circle,
    get_octagon,
    logger,
    sbumppad,
) -> None:
    # ==============================================================================================
    # 6.9.1 Solder Bump
    # ==============================================================================================
    logger.info("Starting 6.9.1 Solder Bump")

    # ----------------------------------------------------------------------------------------------
    # Rule Padb.a
    # SBumpPad size is 60.00 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padb.a")
    padb_a_value = float(drc_rules["Padb_a"])
    padb_a_l1 = sbumppad.width(
        (padb_a_value - drc_tole),
        projection_limits=davinci.projection_limits(None, (10 * drc_tole)),
        metric=davinci.projection,
    ).polygons()
    padb_a_l2 = sbumppad.with_bbox_width(None, padb_a_value)
    padb_a = padb_a_l1.join(padb_a_l2)
    padb_a.output("Padb.a", f"6.9. Padb.a : SBumpPad size is {padb_a_value} um")
    padb_a_l1.forget()
    padb_a_l2.forget()
    padb_a.forget()
    # --------------------------------------------------------------------------- end of rule Padb.a

    # ----------------------------------------------------------------------------------------------
    # Rule Padb.b
    # Min. SBumpPad space is 70.00 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padb.b")
    padb_b_value = float(drc_rules["Padb_b"])
    padb_b = sbumppad.space(padb_b_value, metric=davinci.euclidean)
    padb_b.output("Padb.b", f"6.9. Padb.b : Min. SBumpPad space is {padb_b_value} um")
    padb_b.forget()
    # --------------------------------------------------------------------------- end of rule Padb.b

    # ----------------------------------------------------------------------------------------------
    # Rule Padb.c
    # Min. TopMetal2 (within dfpad) enclosure of SBumpPad is 10.00 um
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padb.c")
    padb_c_value = float(drc_rules["Padb_c"])
    padb_c_l1 = sbumppad.enclosed(
        topmetal2_drw, (padb_c_value - (2 * drc_tole)), metric=davinci.projection
    ).polygons()
    padb_c_l2 = (dfpad_sbump & passiv_sbump) - topmetal2_drw
    padb_c = padb_c_l1.join(padb_c_l2)
    padb_c.output(
        "Padb.c",
        f"6.9. Padb.c : Min. TopMetal2 (within dfpad) enclosure of SBumpPad is {padb_c_value} um",
    )
    padb_c_l1.forget()
    padb_c_l2.forget()
    padb_c.forget()
    # --------------------------------------------------------------------------- end of rule Padb.c

    # ----------------------------------------------------------------------------------------------
    # Rule Padb.f
    # Allowed passivation opening shape Octagon , Circle
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Padb.f")
    padb_f_l1 = get_circle(sbumppad)
    padb_f_l2 = get_octagon(sbumppad)
    padb_f = (sbumppad - padb_f_l1) - padb_f_l2
    padb_f.output(
        "Padb.f", "6.9. Padb.f: Allowed passivation opening shape Octagon , Circle"
    )
    padb_f_l1.forget()
    padb_f_l2.forget()
    padb_f.forget()
    # --------------------------------------------------------------------------- end of rule Padb.f

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule Padb.d
        # Min. SBumpPad space to EdgeSeal is 50.00 um
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Padb.d")
        padb_d_value = float(drc_rules["Padb_d"])
        padb_d = sbumppad.separation(
            edgeseal_drw, padb_d_value, metric=davinci.euclidean
        )
        padb_d.output(
            "Padb.d",
            f"6.9. Padb.d : Min. SBumpPad space to EdgeSeal is {padb_d_value} um",
        )
        padb_d.forget()
        # ----------------------------------------------------------------------- end of rule Padb.d
