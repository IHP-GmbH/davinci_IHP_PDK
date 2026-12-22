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
"""The process a run checks: SG13G2 (the default) or SG13CMOS5L.

SG13CMOS5L is the CMOS-only variant of SG13G2 with the metal stack
M1-M2-M3-M4-TopMetal1: no Metal5, TopMetal2, MIM, HBT, nBuLay or Schottky.
Both processes share the rule modules. A module that differs asks `current()`
for the stack, or for `is_cmos5l`, inside its ``run``.

The check scripts call `select` with their ``--process`` before any rule
runs, and forked table workers inherit the choice.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Process:
    """What the deck needs to know about one process."""

    # The --process value, also the prefix of the rule-value and report files.
    name: str
    # The name in log lines.
    label: str
    # The Metal1..Metaln count below TopVia1.
    metals: int
    # The layer the pads open to, and its name in rule texts.
    top_metal: str
    top_metal_text: str
    # Main tables with no rule in this process.
    tables_off: frozenset[str] = frozenset()
    # The layers with offgrid and angle checks; None for every listed layer.
    geometry_layers: frozenset[str] | None = None

    @property
    def is_cmos5l(self) -> bool:
        """Whether this is SG13CMOS5L."""
        return self.name == "sg13cmos5l"

    def default_json(self, rule_decks_dir: Path) -> Path:
        """The rule values shipped with the deck."""
        return Path(rule_decks_dir) / f"{self.name}_tech_default.json"

    def tech_json(self, rule_decks_dir: Path) -> Path:
        """The rule values of an enclosing IHP-Open-PDK tree (it may not exist)."""
        return (
            Path(rule_decks_dir)
            / f"../../../python/{self.name}_pycell_lib/{self.name}_tech_mod.json"
        )

    def geometry_scope(self, layers: dict) -> dict:
        """The entries of `layers` (name -> layer) with offgrid and angle checks."""
        if self.geometry_layers is None:
            return layers
        return {name: lay for name, lay in layers.items() if name in self.geometry_layers}


SG13G2 = Process(
    name="sg13g2",
    label="IHP-SG13G2",
    metals=5,
    top_metal="topmetal2_drw",
    top_metal_text="TopMetal2",
)

SG13CMOS5L = Process(
    name="sg13cmos5l",
    label="IHP-SG13CMOS5L",
    metals=4,
    top_metal="topmetal1_drw",
    top_metal_text="TopMetal1",
    tables_off=frozenset(
        {
            "copperpillar",
            "mim",
            "nbulay",
            "npnsubstratetie",
            "schottkydiode",
            "solderbump",
            "topmetal2",
            "topmetal2filler",
            "topvia2",
        }
    ),
    geometry_layers=frozenset(
        """
    activ_drw activ_filler activ_iopc activ_mask activ_nofill activ_noqrc activ_opc activ_pin
    antmetal1_drw cont_drw cont_opc
    gatpoly_drw gatpoly_filler gatpoly_iopc gatpoly_nofill gatpoly_noqrc gatpoly_opc
    gatpoly_pin
    lbe_drw
    metal1_diffprb metal1_drw metal1_filler metal1_iprobe metal1_mask metal1_nofill
    metal1_noqrc metal1_opc metal1_pin metal1_res metal1_slit
    metal2_diffprb metal2_drw metal2_filler metal2_iprobe metal2_mask metal2_nofill
    metal2_noqrc metal2_opc metal2_pin metal2_res metal2_slit
    metal3_diffprb metal3_drw metal3_filler metal3_iprobe metal3_mask metal3_nofill
    metal3_noqrc metal3_opc metal3_pin metal3_res metal3_slit
    metal4_diffprb metal4_drw metal4_filler metal4_iprobe metal4_mask metal4_nofill
    metal4_noqrc metal4_opc metal4_pin metal4_res metal4_slit
    nsd_block nsd_drw nwell_drw nwell_pin
    passiv_drw passiv_pdl passiv_pillar passiv_pin passiv_sbump polyres_drw polyres_pin
    prboundary_drw psd_drw pwell_block pwell_drw pwell_pin salblock_drw substrate_drw
    thickgateox_drw thinfilmres_drw
    topmetal1_diffprb topmetal1_drw topmetal1_filler topmetal1_iprobe topmetal1_mask
    topmetal1_nofill topmetal1_noqrc topmetal1_pin topmetal1_res topmetal1_slit
    topvia1_drw
    via1_drw via2_drw via3_drw
        """.split()
    ),
)

PROCESSES = {process.name: process for process in (SG13G2, SG13CMOS5L)}

_current = SG13G2


def select(name: str) -> Process:
    """Make `name` the process of this run and return it."""
    global _current
    _current = PROCESSES[name]
    return _current


def current() -> Process:
    """The process of this run."""
    return _current
