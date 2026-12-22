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
"""Maximal rules of 5.11 nSD:block; the nsdblock table (maximal rules only)."""

from __future__ import annotations

import davinci

from rule_decks.layers_def import cont_drw, nsd_block, psd_drw, trans_drw


def run(
    *,
    drc_rules,
    logger,
) -> None:
    """Run nSDB.a, nSDB.b, nSDB.c and nSDB.e into the declared report.

    Parameters
    ----------
    drc_rules : dict
        Rule name -> value (microns).
    logger : logging.Logger
        The deck's logger.
    """
    # ==============================================================================================
    # 5.11 nSD:block -- maximal rules
    # ==============================================================================================
    logger.info("Starting 5.11 nSD:block maximal rules")

    # ----------------------------------------------------------------------------------------------
    # Rule nSDB.a
    # Min. nSD:block width is 0.31 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nSDB.a")
    nsdb_a_value = float(drc_rules["nSDB_a"])
    nsdb_a_l = nsd_block.width(nsdb_a_value, metric=davinci.euclidean)
    nsdb_a_l.output("nSDB.a", f"5.11. nSDB.a : Min. nSD:block width: {nsdb_a_value} µm")
    nsdb_a_l.forget()
    # --------------------------------------------------------------------------- end of rule nSDB.a

    # ----------------------------------------------------------------------------------------------
    # Rule nSDB.b
    # Min. nSD:block space or notch is 0.31 µm
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nSDB.b")
    nsdb_b_value = float(drc_rules["nSDB_b"])
    nsdb_b_l = nsd_block.space(nsdb_b_value, metric=davinci.euclidean)
    nsdb_b_l.output(
        "nSDB.b", f"5.11. nSDB.b : Min. nSD:block space or notch: {nsdb_b_value} µm"
    )
    nsdb_b_l.forget()
    # --------------------------------------------------------------------------- end of rule nSDB.b

    # ----------------------------------------------------------------------------------------------
    # Rule nSDB.c
    # Min. nSD:block space to pSD is 0.31 µm. nSDB.d allows nSD:block and pSD to overlap, so a
    # block that overlaps or abuts pSD is not a space violation.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nSDB.c")
    nsdb_c_value = float(drc_rules["nSDB_c"])
    nsdb_c_l = nsd_block.separation(
        psd_drw,
        nsdb_c_value,
        davinci.without_touching_edges,
        metric=davinci.euclidean,
    )
    nsdb_c_l.output(
        "nSDB.c", f"5.11. nSDB.c : Min. nSD:block space to pSD: {nsdb_c_value} µm"
    )
    nsdb_c_l.forget()
    # --------------------------------------------------------------------------- end of rule nSDB.c

    # ----------------------------------------------------------------------------------------------
    # Rule nSDB.e
    # Min. nSD:block space to Cont is 0.00 µm (Note 1: nSD:block and Cont do not overlap). The
    # overlap is the violation; touching is allowed. 6.1.3: the rule does not apply in the
    # bipolar devices, so overlaps inside TRANS are not reported.
    # ----------------------------------------------------------------------------------------------
    logger.info("Executing rule nSDB.e")
    nsdb_e_value = float(drc_rules["nSDB_e"])
    nsdb_e_l = (nsd_block & cont_drw) - trans_drw
    nsdb_e_l.output(
        "nSDB.e",
        f"5.11. nSDB.e : Min. nSD:block space to Cont (nSD:block and Cont do not overlap): {nsdb_e_value} µm",
    )
    # --------------------------------------------------------------------------- end of rule nSDB.e
