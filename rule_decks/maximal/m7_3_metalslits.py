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
"""Maximal rules of 7.3 Metal Slits; run inside the metalslits table.

Metal = Metal(n=1-5) + TopMetal1 + TopMetal2; each metal's rules carry its
name in the id (Slt.a.M1 ... Slt.a.TM2). The slit rules are not checked
inside IND (6.12), so IND is taken out of every operand. The metal a slit
cuts is the drawn metal minus its slits. Slt.e (no slits required on pads),
Slt.e1 (on MIM) and Slt.e2 (inside IND) exempt those areas from Slt.c and
report nothing of their own (Slt.e1 is the main deck's).
"""

from __future__ import annotations

import davinci

from rule_decks.layers_def import (
    cont_drw,
    dfpad_drw,
    ind_drw,
    metal1_drw,
    metal1_slit,
    metal2_drw,
    metal2_slit,
    metal3_drw,
    metal3_slit,
    metal4_drw,
    metal4_slit,
    metal5_drw,
    metal5_slit,
    mim_drw,
    topmetal1_drw,
    topmetal1_slit,
    topmetal2_drw,
    topmetal2_slit,
    topvia1_drw,
    topvia2_drw,
    via1_drw,
    via2_drw,
    via3_drw,
    via4_drw,
)
from rule_decks.maximal import checks

# (id suffix, drawn metal, its slit layer)
_METALS = (
    ("M1", metal1_drw, metal1_slit),
    ("M2", metal2_drw, metal2_slit),
    ("M3", metal3_drw, metal3_slit),
    ("M4", metal4_drw, metal4_slit),
    ("M5", metal5_drw, metal5_slit),
    ("TM1", topmetal1_drw, topmetal1_slit),
    ("TM2", topmetal2_drw, topmetal2_slit),
)
# Slt.h2: Metal(n):slit and the vias Via(n-1) and Via(n) below and above it.
# There is no Via5: for Metal5 the via above is not named, so Via4 alone.
_SLT_H2 = (
    ("M2", metal2_slit, (via1_drw, via2_drw)),
    ("M3", metal3_slit, (via2_drw, via3_drw)),
    ("M4", metal4_slit, (via3_drw, via4_drw)),
    ("M5", metal5_slit, (via4_drw,)),
)


def _outside_ind(layer):
    """`layer` without IND, where the slit rules are not checked (6.12)."""
    return checks.exempted(layer, ind_drw, rule_name="Slt.e2")


def _joined(layers):
    """The layers of `layers` as one layer."""
    joined = layers[0]
    for layer in layers[1:]:
        joined = joined.join(layer)
    return joined


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run the 7.3 slit rules of every metal into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 7.3 Metal Slits -- maximal rules
    # ==============================================================================================
    logger.info("Starting 7.3 Metal Slits maximal rules")
    slt_a_value = float(drc_rules["Slt_a"])
    slt_b_value = float(drc_rules["Slt_b"])
    slt_c_value = float(drc_rules["Slt_c"])
    slt_f_value = float(drc_rules["Slt_f"])
    for met_abbrev, metal_drawn, metal_slit in _METALS:
        slit = _outside_ind(metal_slit)
        metal = _outside_ind(metal_drawn)

        # ------------------------------------------------------------------------------------------
        # Rule Slt.a.{}
        # Min. Metal:slit width is 2.80 µm ({} is the metal: M1 ... M5, TM1, TM2)
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule Slt.a.{met_abbrev}")
        slt_a_l = slit.width(slt_a_value, metric=davinci.euclidean)
        slt_a_l.output(
            f"Slt.a.{met_abbrev}",
            f"7.3. Slt.a.{met_abbrev} : Min. {met_abbrev}:slit width: {slt_a_value} µm",
        )
        slt_a_l.forget()
        # --------------------------------------------------------------------- end of rule Slt.a.{}

        # ------------------------------------------------------------------------------------------
        # Rule Slt.b.{}
        # Max. Metal:slit width is 20.00 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule Slt.b.{met_abbrev}")
        slt_b_l = checks.wider_than(slit, slt_b_value)
        slt_b_l.output(
            f"Slt.b.{met_abbrev}",
            f"7.3. Slt.b.{met_abbrev} : Max. {met_abbrev}:slit width: {slt_b_value} µm",
        )
        # --------------------------------------------------------------------- end of rule Slt.b.{}

        # ------------------------------------------------------------------------------------------
        # Rule Slt.c.{}
        # Max. Metal width without requiring a slit is 30.00 µm: the metal left by its slits,
        # outside pads (Slt.e), MIM (Slt.e1) and IND (Slt.e2), is at most 30 µm wide.
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule Slt.c.{met_abbrev}")
        slitted = metal - slit if not slit.is_empty() else metal
        slitted = checks.exempted(slitted, dfpad_drw, rule_name=f"Slt.e.{met_abbrev}")
        slitted = checks.exempted(slitted, mim_drw, rule_name=f"Slt.e1_{met_abbrev}")
        slt_c_l = checks.wider_than(slitted, slt_c_value)
        slt_c_l.output(
            f"Slt.c.{met_abbrev}",
            f"7.3. Slt.c.{met_abbrev} : Max. {met_abbrev} width without requiring a slit: {slt_c_value} µm",
        )
        # --------------------------------------------------------------------- end of rule Slt.c.{}

        # ------------------------------------------------------------------------------------------
        # Rule Slt.f.{}
        # Min. Metal enclosure of Metal:slit is 1.00 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule Slt.f.{met_abbrev}")
        slt_f_l = checks.cut_cover_violations(metal, slit, slt_f_value)
        slt_f_l.output(
            f"Slt.f.{met_abbrev}",
            f"7.3. Slt.f.{met_abbrev} : Min. {met_abbrev} enclosure of {met_abbrev}:slit: {slt_f_value} µm",
        )
        # --------------------------------------------------------------------- end of rule Slt.f.{}

    slt_g_value = float(drc_rules["Slt_g"])
    for met_abbrev, metal_slit in (("M5", metal5_slit), ("TM1", topmetal1_slit)):

        # ------------------------------------------------------------------------------------------
        # Rule Slt.g.{}
        # Min. Metal5:slit and TopMetal1:slit space to MIM is 0.60 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule Slt.g.{met_abbrev}")
        slt_g_l = _outside_ind(metal_slit).separation(
            mim_drw, slt_g_value, metric=davinci.euclidean
        )
        slt_g_l.output(
            f"Slt.g.{met_abbrev}",
            f"7.3. Slt.g.{met_abbrev} : Min. {met_abbrev}:slit space to MIM: {slt_g_value} µm",
        )
        slt_g_l.forget()
        # --------------------------------------------------------------------- end of rule Slt.g.{}

    # ----------------------------------------------------------------------------------------------
    # Rule Slt.h1
    # Min. Metal1:slit space to Cont and Via1 is 0.30 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Slt.h1")
    slt_h1_value = float(drc_rules["Slt_h1"])
    slt_h1_l = _outside_ind(metal1_slit).separation(
        cont_drw.join(via1_drw), slt_h1_value, metric=davinci.euclidean
    )
    slt_h1_l.output(
        "Slt.h1", f"7.3. Slt.h1 : Min. Metal1:slit space to Cont and Via1: {slt_h1_value} µm"
    )
    slt_h1_l.forget()
    # --------------------------------------------------------------------------- end of rule Slt.h1

    slt_h2_value = float(drc_rules["Slt_h2"])
    for met_abbrev, metal_slit, vias in _SLT_H2:

        # ------------------------------------------------------------------------------------------
        # Rule Slt.h2.{}
        # Min. Metal(n):slit space to Via(n-1) and Via(n) is 0.30 µm
        # ------------------------------------------------------------------------------------------
        logger.info(f"Executing rule Slt.h2.{met_abbrev}")
        slt_h2_l = _outside_ind(metal_slit).separation(
            _joined(vias), slt_h2_value, metric=davinci.euclidean
        )
        slt_h2_l.output(
            f"Slt.h2.{met_abbrev}",
            f"7.3. Slt.h2.{met_abbrev} : Min. {met_abbrev}:slit space to the vias below and above it: {slt_h2_value} µm",
        )
        slt_h2_l.forget()
        # -------------------------------------------------------------------- end of rule Slt.h2.{}

    # ----------------------------------------------------------------------------------------------
    # Rule Slt.h3
    # Min. TopMetal1:slit space to TopVia1 and TopVia2 is 1.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Slt.h3")
    slt_h3_value = float(drc_rules["Slt_h3"])
    slt_h3_l = _outside_ind(topmetal1_slit).separation(
        topvia1_drw.join(topvia2_drw), slt_h3_value, metric=davinci.euclidean
    )
    slt_h3_l.output(
        "Slt.h3",
        f"7.3. Slt.h3 : Min. TopMetal1:slit space to TopVia1 and TopVia2: {slt_h3_value} µm",
    )
    slt_h3_l.forget()
    # --------------------------------------------------------------------------- end of rule Slt.h3

    # ----------------------------------------------------------------------------------------------
    # Rule Slt.h4
    # Min. TopMetal2:slit space to TopVia2 is 1.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule Slt.h4")
    slt_h4_value = float(drc_rules["Slt_h4"])
    slt_h4_l = _outside_ind(topmetal2_slit).separation(
        topvia2_drw, slt_h4_value, metric=davinci.euclidean
    )
    slt_h4_l.output(
        "Slt.h4", f"7.3. Slt.h4 : Min. TopMetal2:slit space to TopVia2: {slt_h4_value} µm"
    )
    slt_h4_l.forget()
    # --------------------------------------------------------------------------- end of rule Slt.h4
