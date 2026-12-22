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
"""Maximal rules of 5.6 Activ:filler; run inside the activfiller table."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import activ_filler
from rule_decks.maximal import checks


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run AFil.a, AFil.a1 and AFil.b into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.6 Activ:filler -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.6 Activ:filler maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule AFil.a
    # Max. Activ:filler width is 5.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule AFil.a")
    afil_a_value = float(drc_rules["AFil_a"])
    afil_a_l = checks.wider_than(activ_filler, afil_a_value)
    afil_a_l.output("AFil.a", f"5.6. AFil.a : Max. Activ:filler width: {afil_a_value} µm")
    # --------------------------------------------------------------------------- end of rule AFil.a

    # ----------------------------------------------------------------------------------------------
    # Rule AFil.a1
    # Min. Activ:filler width is 1.00 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule AFil.a1")
    afil_a1_value = float(drc_rules["AFil_a1"])
    afil_a1_l = activ_filler.width(afil_a1_value, metric=davinci.euclidean)
    afil_a1_l.output(
        "AFil.a1", f"5.6. AFil.a1 : Min. Activ:filler width: {afil_a1_value} µm"
    )
    afil_a1_l.forget()
    # -------------------------------------------------------------------------- end of rule AFil.a1

    # ----------------------------------------------------------------------------------------------
    # Rule AFil.b
    # Min. Activ:filler space is 0.42 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule AFil.b")
    afil_b_value = float(drc_rules["AFil_b"])
    afil_b_l = activ_filler.space(afil_b_value, metric=davinci.euclidean)
    afil_b_l.output("AFil.b", f"5.6. AFil.b : Min. Activ:filler space: {afil_b_value} µm")
    afil_b_l.forget()
    # --------------------------------------------------------------------------- end of rule AFil.b
