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
    activ_drw,
    activ_pin,
    gatpoly_drw,
    gatpoly_pin,
    metal1_drw,
    metal1_pin,
    metal2_drw,
    metal2_pin,
    metal3_drw,
    metal3_pin,
    metal4_drw,
    metal4_pin,
    metal5_drw,
    metal5_pin,
    topmetal1_drw,
    topmetal1_pin,
    topmetal2_drw,
    topmetal2_pin,
)


def run(
    *,
    logger,
) -> None:
    # ==============================================================================================
    # 7.4. PIN
    # ==============================================================================================
    logger.info("Starting 7.4. PIN table")
    # Lists for pinLay and ruleNames
    pin_lay = [
        activ_pin,
        gatpoly_pin,
        metal1_pin,
        metal2_pin,
        metal3_pin,
        metal4_pin,
        metal5_pin,
        topmetal1_pin,
        topmetal2_pin,
    ]
    drw_lay = [
        activ_drw,
        gatpoly_drw,
        metal1_drw,
        metal2_drw,
        metal3_drw,
        metal4_drw,
        metal5_drw,
        topmetal1_drw,
        topmetal2_drw,
    ]
    rule_names = ["a", "b", "e", "f_M2", "f_M3", "f_M4", "f_M5", "g", "h"]
    layer_names = [
        "activ",
        "gatpoly",
        "metal1",
        "metal2",
        "metal3",
        "metal4",
        "metal5",
        "topmetal1",
        "topmetal2",
    ]

    # ----------------------------------------------------------------------------------------------
    # Rule Pin.{}
    # Min. <layer> enclosure of <layer>:pin = 0 um
    # ----------------------------------------------------------------------------------------------
    for index, lay_pin in enumerate(pin_lay):
        lay_drw = drw_lay[index]
        pin_rule = rule_names[index]
        layer_name = layer_names[index]
        if process.current().is_cmos5l and layer_name in ("metal5", "topmetal2"):
            continue
        logger.info(f"Executing rule Pin.{pin_rule}")
        # Only the drawing polygons that touch a pin can cover part of one,
        # so the subtraction takes those alone: the same pin area is left
        # uncovered, and a few pins no longer cost a boolean against every
        # shape of the drawing layer.
        pin_l1 = lay_pin - lay_drw.interacting(lay_pin)
        pin_l1.output(
            f"Pin.{pin_rule}",
            f"Pin.{pin_rule} : 7.4. Pin.{pin_rule}: Min. {layer_name} enclosure of {layer_name}:pin = 0um",
        )
        # pin_l1 is a boolean/generation result: it owns its own arrays
        # (USAGE.md S16), so `.forget()` on it raises NotImplementedError;
        # Python's own GC reclaims it once it goes out of scope.
    # --------------------------------------------------------------------------- end of rule Pin.{}
