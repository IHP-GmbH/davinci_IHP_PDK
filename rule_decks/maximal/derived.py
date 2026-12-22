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
"""The derived layers of the SG13G2 layer configuration (section 4.2) the maximal rules read.

Each function builds its layer from the drawn layers when it is called, and
the caller forgets it after its last rule: nothing is cached here, so a
maximal module holds only what its own rules read, and a default run (no
``--maximal``) never builds any of it. The definitions are the rule
document's own (section 4.2):

    PWell          NOT (NWell OR PWell:block) OR PWell:drawing
    nSD            NOT (pSD OR nSD:block) OR nSD:drawing
    nBuLay         (((NWell >= 3.0 um) sized by 1.0 um/side) OR nBuLay:drawing)
                   AND NOT nBuLay:block
    NWell tie      (Activ AND nSD) inside NWell
    Substrate tie  (Activ AND pSD) inside PWell
    N+Activ        Activ AND nSD
    P+Activ        Activ AND pSD
    Gate           Activ AND GatPoly
    NFET           GatPoly over (Activ AND NOT pSD)
    PFET           GatPoly over ((Activ AND pSD) inside NWell)

and the poly resistors' device recognition (6.2-6.4): Rsil = RES + GatPoly,
Rppd = SalBlock + GatPoly + pSD, Rhigh = SalBlock + GatPoly + pSD + nSD.

PWell and nSD are complements of drawn layers, so they are never built as
die-sized regions: "X in PWell" and "X AND nSD" are formed from X by
subtraction, which touches only the shapes of X that meet the subtracted
layers. Cost: one boolean per call over the operands that interact.
"""

from __future__ import annotations

from rule_decks.layers_def import (
    activ_drw,
    gatpoly_drw,
    nbulay_block,
    nbulay_drw,
    nsd_block,
    nsd_drw,
    nwell_drw,
    psd_drw,
    pwell_block,
    pwell_drw,
    res_drw,
    salblock_drw,
)

# The generated nBuLay: the NWell parts at least 3.0 um wide, sized by
# 1.0 um per side into the NWell. As the main deck builds it
# (ihp_sg13g2.py, nBulay derivations): an opening by 1.495 um keeps the
# parts 2.99 um and wider (3.0 um on the 5 nm grid), and the net inward size
# is 1.0 um.
NBULAY_OPEN_UM = 1.495
NBULAY_INWARD_UM = 1.0


def in_pwell(layer):
    """The part of `layer` that lies in PWell.

    Parameters
    ----------
    layer : davinci.Layer
        A polygon layer.

    Returns
    -------
    davinci.Layer
        `layer` minus NWell and PWell:block, joined with `layer` AND
        PWell:drawing (PWell = NOT (NWell OR PWell:block) OR PWell:drawing).
    """
    outside_wells = (layer - nwell_drw) - pwell_block
    if pwell_drw.is_empty():
        return outside_wells
    return outside_wells.join(layer & pwell_drw)


def n_plus(layer):
    """`layer` AND nSD, with nSD = NOT (pSD OR nSD:block) OR nSD:drawing.

    Parameters
    ----------
    layer : davinci.Layer
        A polygon layer (Activ for N+Activ).

    Returns
    -------
    davinci.Layer
        `layer` minus pSD and nSD:block, joined with `layer` AND nSD:drawing.
    """
    unblocked = (layer - psd_drw) - nsd_block
    if nsd_drw.is_empty():
        return unblocked
    return unblocked.join(layer & nsd_drw)


def n_activ():
    """N+Activ = Activ AND nSD."""
    return n_plus(activ_drw)


def p_activ():
    """P+Activ = Activ AND pSD."""
    return activ_drw & psd_drw


def nwell_tie(nplus_activ):
    """NWell tie = (Activ AND nSD) inside NWell; `nplus_activ` is N+Activ."""
    return nplus_activ & nwell_drw


def substrate_tie(pplus_activ):
    """Substrate tie = (Activ AND pSD) inside PWell; `pplus_activ` is P+Activ."""
    return in_pwell(pplus_activ)


def gate():
    """Gate = Activ AND GatPoly."""
    return gatpoly_drw & activ_drw


def nfet_gate():
    """The NFET gates: GatPoly over (Activ AND NOT pSD)."""
    return gatpoly_drw & (activ_drw - psd_drw)


def pfet_gate(pplus_activ):
    """The PFET gates: GatPoly over ((Activ AND pSD) inside NWell); `pplus_activ` is P+Activ."""
    return gatpoly_drw & (pplus_activ & nwell_drw)


def rsil_poly():
    """The GatPoly of the Rsil resistors (6.2: Rsil = RES + GatPoly, the salicided n+ resistor).

    The GatPoly shapes RES touches; a GatPoly under SalBlock is an Rppd or
    Rhigh body instead (6.3, 6.4) and is left out.
    """
    return gatpoly_drw.interacting(res_drw).not_interacting(salblock_drw)


def rppd_body():
    """The Rppd bodies (6.3: Rppd = SalBlock + GatPoly + pSD), where no nSD:drawing makes it Rhigh."""
    body = (gatpoly_drw & salblock_drw) & psd_drw
    if nsd_drw.is_empty():
        return body
    return body - nsd_drw


def rhigh_body():
    """The Rhigh bodies (6.4: Rhigh = SalBlock + GatPoly + pSD + nSD, nSD drawn)."""
    return ((gatpoly_drw & salblock_drw) & psd_drw) & nsd_drw


def nbulay_drawn_or_generated():
    """The drawn nBuLay joined with the one generated from NWell, before nBuLay:block is removed."""
    generated = nwell_drw.sized(-NBULAY_OPEN_UM).sized(NBULAY_OPEN_UM - NBULAY_INWARD_UM)
    return generated.join(nbulay_drw)


def nbulay(drawn_or_generated=None):
    """nBuLay as section 4.2 defines it: drawn or generated, AND NOT nBuLay:block.

    Parameters
    ----------
    drawn_or_generated : davinci.Layer, optional
        `nbulay_drawn_or_generated()` when the caller already holds it.
    """
    if drawn_or_generated is None:
        drawn_or_generated = nbulay_drawn_or_generated()
    return drawn_or_generated - nbulay_block


def schottky_contbar(contbar):
    """The Schottky bars recognized by 6.7: enclosed by all four device layers."""
    device_area = ((salblock_drw & nsd_block) & pwell_block) & nbulay()
    return contbar.inside(device_area)
