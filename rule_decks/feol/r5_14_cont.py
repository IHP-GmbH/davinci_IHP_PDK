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

import time

import davinci

from rule_decks.layers_def import (
    activ_drw,
    activ_mask,
    digibnd_drw,
    gatpoly_drw,
    psd_drw,
    sram_drw,
)
from rule_decks.perf_logging import layer_count
from rule_decks.run_support import rule_selected

# The rules that read the Activ-side derivations and `cont_nsvaricap` below.
_ACTIV_ENCLOSURE_RULES = ("Cnt.c", "Cnt.c.digibnd", "Cnt.c.SRAM")


def _timed_enclosed_by(logger, rule_name, inner, outer, value):
    inner_paths = layer_count(inner)
    outer_paths = layer_count(outer)
    logger.info(
        f"[PERF] rule={rule_name} phase=enclosed_by_inputs "
        f"inner_paths={inner_paths} outer_paths={outer_paths}"
    )
    started = time.perf_counter()
    result = inner.enclosed(outer, value, metric=davinci.euclidean)
    logger.info(
        f"[PERF] rule={rule_name} phase=enclosed_by "
        f"seconds={time.perf_counter() - started:.3f} markers={len(result)}"
    )
    return result


def run(
    *,
    PRECHECK_DRC,
    cont_sq,
    drc_rules,
    logger,
    nactiv,
    pactiv,
    svaricap,
    rules=None,
) -> None:
    """Run the 5.14 Cont rules into the declared report.

    `rules` None runs every rule; a collection of rule names runs only those
    (one rule group of the table, in a worker of its own), and derives only
    what they read. Every rule reads `cont_sq`, the squares half of Cont;
    Cnt.c, Cnt.c.digibnd and Cnt.c.SRAM also read the Activ-side derivations
    and `cont_nsvaricap`.
    """
    # ==============================================================================================
    # 5.14. Cont
    # ==============================================================================================
    logger.info("Starting 5.14. Cont table")
    # Cont derivations
    # cont_sq is the orchestrator's squares half of Cont (non-squares are
    # ContBar); svaricap is its SVaricap recognition, empty when the layout
    # draws none.
    act_sram_owned = act_nsram_owned = cont_nsvaricap_owned = False
    if any(rule_selected(rules, name) for name in _ACTIV_ENCLOSURE_RULES):
        if sram_drw.size:
            act_sram = activ_drw & sram_drw
            act_nsram = activ_drw - sram_drw
            act_sram_owned = True
            act_nsram_owned = True
        else:
            act_sram = sram_drw
            act_nsram = activ_drw

        if svaricap is not None and svaricap.size:
            cont_nsvaricap_started = time.perf_counter()
            cont_nsvaricap = cont_sq - svaricap
            logger.info(
                f"[PERF] rule=Cnt.c_family phase=inner_derivation "
                f"seconds={time.perf_counter() - cont_nsvaricap_started:.3f} "
                f"source_paths={layer_count(cont_sq)} "
                f"result_paths={layer_count(cont_nsvaricap)}"
            )
            cont_nsvaricap_owned = True
        else:
            cont_nsvaricap = cont_sq

    # ----------------------------------------------------------------------------------------------
    # Rule Cnt.a
    # Min. and max. Cont width is 0.16 µm
    # Per spec section 5.14: applies only to square-shaped Cont (non-squares are ContBar).
    # cont_sq = squares only (from orchestrator non_squares split).
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Cnt.a"):
        logger.info("Executing rule Cnt.a")
        cnt_a_value = float(drc_rules["Cnt_a"])
        cnt_a_l = cont_sq.without_bbox_width(cnt_a_value)
        cnt_a_l.output("Cnt.a", f"5.14. Cnt.a : Min. and max. Cont width: {cnt_a_value} µm")
        cnt_a_l.forget()
    # ---------------------------------------------------------------------------- end of rule Cnt.a

    # ----------------------------------------------------------------------------------------------
    # Rule Cnt.b
    # Min. Cont space is 0.18 µm
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "Cnt.b"):
        logger.info("Executing rule Cnt.b")
        cnt_b_value = float(drc_rules["Cnt_b"])
        cnt_b_l = cont_sq.space(cnt_b_value, metric=davinci.euclidean)
        cnt_b_l.output("Cnt.b", f"5.14. Cnt.b : Min. Cont space: {cnt_b_value} µm")
        cnt_b_l.forget()
    # ---------------------------------------------------------------------------- end of rule Cnt.b

    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule Cnt.c
        # Min. Activ enclosure of Cont is 0.07 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Cnt.c"):
            logger.info("Executing rule Cnt.c")
            cnt_c_value = float(drc_rules["Cnt_c"])
            cnt_c_act_started = time.perf_counter()
            cnt_c_act = act_nsram.join(activ_mask) - digibnd_drw
            logger.info(
                f"[PERF] rule=Cnt.c phase=outer_derivation "
                f"seconds={time.perf_counter() - cnt_c_act_started:.3f} "
                f"paths={layer_count(cnt_c_act)}"
            )
            cnt_c_l = _timed_enclosed_by(
                logger, "Cnt.c", cont_nsvaricap, cnt_c_act, cnt_c_value
            )
            cnt_c_l.output(
                "Cnt.c", f"5.14. Cnt.c Min. Activ enclosure of Cont is {cnt_c_value} um"
            )
            cnt_c_l.forget()
            cnt_c_act.forget()
        # ------------------------------------------------------------------------ end of rule Cnt.c

        # ------------------------------------------------------------------------------------------
        # Rule Cnt.c.digibnd
        # Min. Activ enclosure of Cont (Inside DigiBnd) is 0.05 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Cnt.c.digibnd"):
            logger.info("Executing rule Cnt.c.digibnd")
            cnt_c_digibnd_value = float(drc_rules["Cnt_c_digibnd"])
            cnt_c_digibnd_act_started = time.perf_counter()
            cnt_c_digibnd_act = act_nsram.join(activ_mask) & digibnd_drw
            logger.info(
                f"[PERF] rule=Cnt.c.digibnd phase=outer_derivation "
                f"seconds={time.perf_counter() - cnt_c_digibnd_act_started:.3f} "
                f"paths={layer_count(cnt_c_digibnd_act)}"
            )
            cnt_c_l_digibnd = _timed_enclosed_by(
                logger,
                "Cnt.c.digibnd",
                cont_nsvaricap,
                cnt_c_digibnd_act,
                cnt_c_digibnd_value,
            )
            cnt_c_l_digibnd.output(
                "Cnt.c.digibnd",
                f"8.1.2. Cnt.c.digibnd Min. Activ enclosure of Cont (Inside DigiBnd) is {cnt_c_digibnd_value} um",
            )
            cnt_c_l_digibnd.forget()
            cnt_c_digibnd_act.forget()
        # ---------------------------------------------------------------- end of rule Cnt.c.digibnd

        # Release the layers kept for Cnt.c and Cnt.c.digibnd
        if act_nsram_owned:
            act_nsram.forget()

        # ------------------------------------------------------------------------------------------
        # Rule Cnt.c.SRAM
        # Min. Activ enclosure of Cont (Inside SRAM) is 0.006 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Cnt.c.SRAM"):
            logger.info("Executing rule Cnt.c.SRAM")
            cnt_c_sram_value = float(drc_rules["Cnt_c_sram"])
            cnt_c_l_sram = _timed_enclosed_by(
                logger, "Cnt.c.SRAM", cont_nsvaricap, act_sram, cnt_c_sram_value
            )
            cnt_c_l_sram.output(
                "Cnt.c.SRAM",
                f"8.3. Cnt.c.SRAM Min. Activ enclosure of Cont (Inside SRAM) is {cnt_c_sram_value} um",
            )
            cnt_c_l_sram.forget()
        # ------------------------------------------------------------------- end of rule Cnt.c.SRAM

        # Release the layers kept for Cnt.c, Cnt.c.digibnd and Cnt.c.SRAM
        if act_sram_owned:
            act_sram.forget()
        if cont_nsvaricap_owned:
            cont_nsvaricap.forget()

        # ------------------------------------------------------------------------------------------
        # Rule Cnt.d
        # Min. GatPoly enclosure of Cont is 0.07 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Cnt.d"):
            logger.info("Executing rule Cnt.d")
            cnt_d_value = float(drc_rules["Cnt_d"])
            cnt_d_l = _timed_enclosed_by(logger, "Cnt.d", cont_sq, gatpoly_drw, cnt_d_value)
            cnt_d_l.output(
                "Cnt.d", f"5.14. Cnt.d Min. GatPoly enclosure of Cont is {cnt_d_value} um"
            )
            cnt_d_l.forget()
        # ------------------------------------------------------------------------ end of rule Cnt.d

        # The SVaricap cut of Cnt.e, Cnt.g1 and Cnt.g2 is made only when the
        # layout draws an SVaricap: minus an empty layer is the same set,
        # without a pass over every contact on the layer. The test reads the
        # layer itself, not cont_nsvaricap_owned, because a rule group without
        # the Cnt.c rules never derives cont_nsvaricap.
        svaricap_drawn = svaricap is not None and bool(svaricap.size)

        # ------------------------------------------------------------------------------------------
        # Rule Cnt.e
        # Min. Cont on GatPoly space to Activ is 0.14 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Cnt.e"):
            logger.info("Executing rule Cnt.e")
            cnt_e_value = float(drc_rules["Cnt_e"])
            cnt_e_l1 = cont_sq & gatpoly_drw
            if svaricap_drawn:
                cnt_e_l1 = cnt_e_l1 - svaricap
            cnt_e_l = cnt_e_l1.separation(activ_drw, cnt_e_value, metric=davinci.euclidean)
            cnt_e_l.output(
                "Cnt.e",
                f"5.14. Cnt.e Min. Cont on GatPoly space to Activ is {cnt_e_value} um",
            )
            cnt_e_l1.forget()
            cnt_e_l.forget()
        # ------------------------------------------------------------------------ end of rule Cnt.e

        # ------------------------------------------------------------------------------------------
        # Rule Cnt.g1
        # Min. pSD space to Cont on nSD-Activ is 0.09 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Cnt.g1"):
            logger.info("Executing rule Cnt.g1")
            cnt_g1_value = float(drc_rules["Cnt_g1"])
            cnt_g1_l1 = cont_sq & nactiv
            if svaricap_drawn:
                cnt_g1_l1 = cnt_g1_l1 - svaricap
            cnt_g1_l = cnt_g1_l1.separation(psd_drw, cnt_g1_value, metric=davinci.euclidean)
            cnt_g1_l.output(
                "Cnt.g1",
                f"5.14. Cnt.g1 Min. pSD space to Cont on nSD-Activ is {cnt_g1_value} um",
            )
            cnt_g1_l1.forget()
            cnt_g1_l.forget()
        # ----------------------------------------------------------------------- end of rule Cnt.g1

        # ------------------------------------------------------------------------------------------
        # Rule Cnt.g2
        # Min. pSD overlap of Cont on pSD-Activ is 0.09 um
        # ------------------------------------------------------------------------------------------
        if rule_selected(rules, "Cnt.g2"):
            logger.info("Executing rule Cnt.g2")
            cnt_g2_value = float(drc_rules["Cnt_g2"])
            cnt_g2_l1 = cont_sq & pactiv
            if svaricap_drawn:
                cnt_g2_l1 = cnt_g2_l1 - svaricap
            cnt_g2_l = cnt_g2_l1.enclosed(
                psd_drw, cnt_g2_value, metric=davinci.euclidean
            )
            cnt_g2_l.output(
                "Cnt.g2",
                f"5.14. Cnt.g2 Min. pSD overlap of Cont on pSD-Activ is {cnt_g2_value} um",
            )
            cnt_g2_l1.forget()
            cnt_g2_l.forget()
        # ----------------------------------------------------------------------- end of rule Cnt.g2
