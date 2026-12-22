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
    metal1_slit,
    metal2_slit,
    metal3_slit,
    metal4_slit,
    metal5_slit,
    mim_drw,
    topmetal1_slit,
    topmetal2_slit,
)


def run(
    *,
    PRECHECK_DRC,
    logger,
) -> None:
    # ==============================================================================================
    # 7.3 Metal Slits
    # ==============================================================================================
    logger.info("Starting 7.3 Metal Slits table")
    # Metal slits derivations
    # metal slits lists
    metals_slit_lays = [
        metal1_slit,
        metal2_slit,
        metal3_slit,
        metal4_slit,
        metal5_slit,
        topmetal1_slit,
        topmetal2_slit,
    ]
    metals_abbrev = ["M1", "M2", "M3", "M4", "M5", "TM1", "TM2"]
    if not (PRECHECK_DRC):
        # ------------------------------------------------------------------------------------------
        # Rule Slt.e1_{}
        # No slits required on MIM
        # ------------------------------------------------------------------------------------------
        for met_slit_lay, met_abbrev in zip(metals_slit_lays, metals_abbrev):
            if process.current().is_cmos5l and met_abbrev in ("M5", "TM2"):
                continue
            logger.info(f"Executing rule Slt.e1_{met_abbrev}")
            slt_e1_l = mim_drw & met_slit_lay
            slt_e1_l.output(
                f"Slt.e1_{met_abbrev}",
                f"7.3. Slt.e1_{met_abbrev} : No {met_abbrev}:slit required on MIM",
            )
            # slt_e1_l is a boolean/generation result: it owns its own arrays
            # (USAGE.md S16), so `.forget()` on it raises NotImplementedError;
            # Python's own GC reclaims it once it goes out of scope.
        # -------------------------------------------------------------------- end of rule Slt.e1_{}
