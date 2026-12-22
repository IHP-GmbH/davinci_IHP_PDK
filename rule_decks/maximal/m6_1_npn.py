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
"""Maximal rules of 6.1.3 (bipolar device rules): emitter lengths; run inside the npnsubstratetie table.

The devices are recognised as the main deck recognises them: a TRANS region
inside the NPN substrate tie ring, named by its TEXT label (npn13G2,
npn13G2L, npn13G2V) and holding the device's emitter window. The emitter is
the EmWind shape (EmWiHV for npn13G2V) and its length LE the longer side of
the emitter (6.1.1: the emitter width WE is the shorter, 0.07 or 0.12 um).
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import (
    activ_drw,
    activ_mask,
    emwihv_drw,
    emwind_drw,
    nsd_block,
    text_drw,
    trans_drw,
)
from rule_decks.maximal import derived
from rule_decks.run_support import case_insensitive_glob


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run npn13G2.a, npn13G2L.a, npn13G2L.b, npn13G2V.a and npn13G2V.b into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 6.1.3 Bipolar device rules -- maximal rules
    # ==============================================================================================
    logger.info("Starting 6.1.3 bipolar device maximal rules")
    # Half a grid step: a window [v, v + half) holds exactly the lengths equal
    # to v, every drawn length being on the grid.
    half_grid = float(drc_rules["grid"]) / 2.0
    npn_mk = trans_drw & derived.substrate_tie(derived.p_activ()).holes()

    def emitters(device_name, emitter_layer, window):
        """The emitter shapes of the devices labelled `device_name` that hold `window`."""
        labels = text_drw.texts(case_insensitive_glob(device_name), davinci.as_boxes)
        devices = npn_mk.interacting(labels).covering(window)
        return emitter_layer.inside(devices)

    # ----------------------------------------------------------------------------------------------
    # Rule npn13G2.a
    # Min. and max. npn13G2 emitter length is 0.90 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule npn13G2.a")
    npn13g2_a_value = float(drc_rules["npn13G2_a"])
    em_13g2 = emitters("npn13G2", emwind_drw, emwind_drw & activ_mask & nsd_block)
    npn13g2_a_l = em_13g2.without_bbox_max(npn13g2_a_value, npn13g2_a_value + half_grid)
    npn13g2_a_l.output(
        "npn13G2.a",
        f"6.1.3. npn13G2.a : Min. and max. npn13G2 emitter length: {npn13g2_a_value} µm",
    )
    # ------------------------------------------------------------------------ end of rule npn13G2.a

    em_13g2l = emitters("npn13G2L", emwind_drw, emwind_drw & activ_drw)

    # ----------------------------------------------------------------------------------------------
    # Rule npn13G2L.a
    # Min. npn13G2L emitter length is 1.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule npn13G2L.a")
    npn13g2l_a_value = float(drc_rules["npn13G2L_a"])
    npn13g2l_a_l = em_13g2l.with_bbox_max(None, npn13g2l_a_value)
    npn13g2l_a_l.output(
        "npn13G2L.a",
        f"6.1.3. npn13G2L.a : Min. npn13G2L emitter length: {npn13g2l_a_value} µm",
    )
    # ----------------------------------------------------------------------- end of rule npn13G2L.a

    # ----------------------------------------------------------------------------------------------
    # Rule npn13G2L.b
    # Max. npn13G2L emitter length is 2.50 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule npn13G2L.b")
    npn13g2l_b_value = float(drc_rules["npn13G2L_b"])
    npn13g2l_b_l = em_13g2l.with_bbox_max(npn13g2l_b_value + half_grid, None)
    npn13g2l_b_l.output(
        "npn13G2L.b",
        f"6.1.3. npn13G2L.b : Max. npn13G2L emitter length: {npn13g2l_b_value} µm",
    )
    # ----------------------------------------------------------------------- end of rule npn13G2L.b

    em_13g2v = emitters("npn13G2V", emwihv_drw, emwihv_drw & activ_drw)

    # ----------------------------------------------------------------------------------------------
    # Rule npn13G2V.a
    # Min. npn13G2V emitter length is 1.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule npn13G2V.a")
    npn13g2v_a_value = float(drc_rules["npn13G2V_a"])
    npn13g2v_a_l = em_13g2v.with_bbox_max(None, npn13g2v_a_value)
    npn13g2v_a_l.output(
        "npn13G2V.a",
        f"6.1.3. npn13G2V.a : Min. npn13G2V emitter length: {npn13g2v_a_value} µm",
    )
    # ----------------------------------------------------------------------- end of rule npn13G2V.a

    # ----------------------------------------------------------------------------------------------
    # Rule npn13G2V.b
    # Max. npn13G2V emitter length is 5.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule npn13G2V.b")
    npn13g2v_b_value = float(drc_rules["npn13G2V_b"])
    npn13g2v_b_l = em_13g2v.with_bbox_max(npn13g2v_b_value + half_grid, None)
    npn13g2v_b_l.output(
        "npn13G2V.b",
        f"6.1.3. npn13G2V.b : Max. npn13G2V emitter length: {npn13g2v_b_value} µm",
    )
    # ----------------------------------------------------------------------- end of rule npn13G2V.b
