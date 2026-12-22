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

from rule_decks import process
from rule_decks.layers_def import (
    dfpad_drw,
    metal1_drw,
    metal2_drw,
    metal3_drw,
    metal4_drw,
    metal5_drw,
    topmetal1_drw,
    topmetal2_drw,
)


def run(
    *,
    CHIP,
    PRECHECK_DRC,
    RECOMMENDED,
    cu_pillarpad,
    drc_rules,
    logger,
    pad,
    sbumppad,
) -> None:
    # ==============================================================================================
    # 6.9 Pad
    # ==============================================================================================
    logger.info("Starting 6.9 Pad table")

    # ----------------------------------------------------------------------------------------------
    # Rule Pad.m
    # SBumpPad and CuPillarPad in same layout not allowed
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Pad.m")
    pad_m_l1 = CHIP.interacting(cu_pillarpad).interacting(sbumppad)
    pad_m_l = cu_pillarpad.join(sbumppad) & pad_m_l1
    pad_m_l.output(
        "Pad.m", "6.9. Pad.m : SBumpPad and CuPillarPad in same layout not allowed"
    )
    pad_m_l1.forget()
    pad_m_l.forget()
    # ---------------------------------------------------------------------------- end of rule Pad.m

    if not (PRECHECK_DRC):
        proc = process.current()
        if RECOMMENDED:
            # metal list with names, for Pad.fR_{}.
            metals = [
                [metal1_drw, "M1"],
                [metal2_drw, "M2"],
                [metal3_drw, "M3"],
                [metal4_drw, "M4"],
                [metal5_drw, "M5"],
                [topmetal1_drw, "TM1"],
                [topmetal2_drw, "TM2"],
            ]
            if proc.is_cmos5l:
                metals = [met for met in metals if met[1] not in ("M5", "TM2")]

            # --------------------------------------------------------------------------------------
            # Rule Pad.fR_{}
            # Min. recommended Metaln exit length is 7.00 um
            # --------------------------------------------------------------------------------------
            for metal_lay, met_abbrev in metals:
                logger.info(f"Executing rule Pad.fR_{met_abbrev}")
                pad_fr_value = float(drc_rules["Pad_fR"])
                # `merged()` is what the reference's `input()` HANDS BACK and
                # this port's `read_layer` does not: `interacting` is not
                # invariant under it, because a merged metal polygon is the
                # union of raw pieces and only the union reaches past dfpad.
                # Raw, every interacting piece is inside dfpad and the rule
                # reports nothing where the reference reports one marker per
                # metal; merged, every step matches it exactly (l1 2 shapes /
                # 83.3772 um2, out 1 / 7.6928 um2 on the pad testcase).
                pad_fr_l1 = metal_lay.merged().interacting(pad) - dfpad_drw
                pad_fr_l2 = pad_fr_l1.to_edges() & dfpad_drw
                pad_fr_l3 = pad_fr_l2.extended(inside=pad_fr_value)
                pad_fr_l = pad_fr_l3 - pad_fr_l1
                pad_fr_l.output(
                    f"Pad.fR_{met_abbrev}",
                    f"6.9. Pad.fR_{met_abbrev} : Min. recommended {met_abbrev} exit length is {pad_fr_value} um",
                )
                pad_fr_l1.forget()
                pad_fr_l2.forget()
                pad_fr_l3.forget()
                pad_fr_l.forget()
            # ---------------------------------------------------------------- end of rule Pad.fR_{}

        # ------------------------------------------------------------------------------------------
        # Rule Pad.i
        # dfpad without TopMetal2 (SG13CMOS5L: TopMetal1) not allowed
        # ------------------------------------------------------------------------------------------
        logger.info("Executing rule Pad.i")
        pad_i_l = dfpad_drw - (topmetal1_drw if proc.is_cmos5l else topmetal2_drw)
        pad_i_l.output(
            "Pad.i", f"6.9. Pad.i : dfpad without {proc.top_metal_text} not allowed"
        )
        # pad_i_l is a boolean-subtraction ("generation") result: it owns its
        # own arrays (USAGE.md S16), unlike a `with_*`/relation selection.
        # `.forget()` on it raises NotImplementedError; Python's own GC
        # reclaims it once it goes out of scope.
        # ------------------------------------------------------------------------ end of rule Pad.i
