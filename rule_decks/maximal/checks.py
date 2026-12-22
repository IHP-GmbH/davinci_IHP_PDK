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
"""Check shapes the maximal rules share, built from the engine's own commands.

Every function answers a layer that can be written with ``.output``; none of
them loops over geometry in Python. Values are microns.
"""

from __future__ import annotations

import math

import davinci


def wider_than(layer, max_width):
    """The shapes of `layer` whose width exceeds `max_width` (a "Max. width" rule).

    A shape is wider than w exactly when something of it survives an inward
    size by w/2: a shape exactly w wide shrinks to nothing, one 5 nm wider
    leaves a sliver. Width is the narrow dimension, so a long thin shape of
    legal width passes whatever its length.

    Parameters
    ----------
    layer : davinci.Layer
        A polygon layer (merged by the engine before sizing).
    max_width : float
        The largest allowed width, microns.

    Returns
    -------
    davinci.Layer
        The merged shapes of `layer` that touch a surviving core. Cost: one
        sizing of `layer` and one interaction.
    """
    core = layer.sized(-max_width / 2.0)
    return layer.interacting(core)


def area_below(layer, min_area):
    """The merged polygons below `min_area` (square microns), on the C++ route.

    The area-window spelling reads the route's merged region directly;
    `with_area` on a general layer invokes the tensor merged-row filter.
    """
    return layer.area(None, min_area)


def area_above(layer, max_area, dbu_area=1e-6):
    """The merged polygons of `layer` whose area exceeds `max_area` (square microns).

    The window's lower bound is `max_area` plus one database unit of area
    (`dbu_area`, 1e-6 um^2 at 1 nm), so a polygon of exactly `max_area` passes.
    """
    return layer.area(max_area + dbu_area, None)


def extension_shortfall(outer, inner, min_extension):
    """Where `outer` extends less than `min_extension` beyond `inner` (an "extension over" rule).

    The edges of `inner` that lie strictly inside `outer` are the edges
    `outer` must reach past: an Activ edge under SalBlock (Sal.c), the Activ
    side a gate crosses (Gat.c, an end cap). Each is extruded outward, away
    from `inner`, by `min_extension`; what of that band `outer` does not
    cover is the shortfall. An extension of exactly `min_extension` leaves
    nothing.

    Parameters
    ----------
    outer : davinci.Layer
        The layer that must extend (SalBlock, GatPoly).
    inner : davinci.Layer
        The layer extended over (Activ, GatPoly, Activ:filler).
    min_extension : float
        Microns.

    Returns
    -------
    davinci.Layer
        Polygons: the uncovered part of each band. Cost: the edges of
        `inner` inside `outer`, one band per edge, one boolean.
    """
    inner_edges = inner.to_edges().inside_part(outer)
    bands = inner_edges.extended_out(min_extension)
    return bands - outer


def edge_enclosure_shortfall(edges, outer, min_enclosure):
    """Where `outer` reaches less than `min_enclosure` past `edges` (an edge layer).

    Each edge is extruded outward -- away from the polygon it bounds -- by
    `min_enclosure`; what of that band `outer` does not cover is reported.
    For an enclosure rule that applies to some edges of a shape only (the
    Activ edges of P+Activ, not the pSD edge it ends at; the GatPoly sides
    of a gate). An enclosure of exactly `min_enclosure` leaves nothing.
    """
    return edges.extended_out(min_enclosure) - outer


def depth_shortfall(pieces, abut_edges, min_depth, grid):
    """The `pieces` that nowhere reach `min_depth` away from their abutting edges.

    For the abutted ties (pSD.e, pSD.f): the tie part of an Activ must be
    `min_depth` deep, measured across its abutting edge, at one position at
    least. A piece abutting along a vertical edge is measured in x, along a
    horizontal edge in y: it passes when an inward size of that axis alone
    leaves something, i.e. when it is `min_depth` deep somewhere.

    Parameters
    ----------
    pieces : davinci.Layer
        The tie parts (merged polygons).
    abut_edges : davinci.EdgeLayer
        The edges where the pieces abut the rest of their Activ.
    min_depth : float
        Microns.
    grid : float
        The drawing grid (microns): a depth of exactly `min_depth` must pass,
        so the size is half of `min_depth` less half a grid step.

    Returns
    -------
    davinci.Layer
        The pieces that fail. Cost: two one-axis sizings of `pieces`.
    """
    half = (min_depth - grid) / 2.0
    deep_in_x = pieces.sized(-half, 0.0)
    deep_in_y = pieces.sized(0.0, -half)
    shallow_x = pieces.interacting(abut_edges.with_angle(90.0)).not_interacting(deep_in_x)
    shallow_y = pieces.interacting(abut_edges.with_angle(0.0)).not_interacting(deep_in_y)
    return shallow_x.join(shallow_y)


def dense_array_members(cuts, min_space, min_count, grid, cut_width):
    """The cuts that sit in a dense array: closer than `min_space` in both directions.

    For an array "of more than N rows and more than N columns" whose cuts
    must keep `min_space` in one direction at least (Cnt.b1, V1.b1, Vn.b1
    and their notes). Sized in x only by just under half of `min_space`,
    the cuts of one row whose x space is below `min_space` merge into a row
    bar; sized in y only, a column's into a column bar. A cut on a row bar
    of at least `min_count` cuts and on a column bar of at least `min_count`
    cuts has neighbours closer than `min_space` both ways, in an array that
    many cuts wide and high. A space of exactly `min_space` in either
    direction does not merge, so such an array passes.

    Parameters
    ----------
    cuts : davinci.Layer
        The cut shapes (contacts or vias), one polygon each.
    min_space : float
        The array space, microns.
    min_count : int
        Rows and columns needed: one more than the rule's "more than N".
    grid : float
        The drawing grid, microns.
    cut_width : float
        The rule's cut width (Cnt.a, V1.a, Vn.a), microns. A bar holding
        `min_count` cuts at least this wide is at least `min_count` cut
        widths plus the two added halves long, so only bars that long are
        counted: on FMD_QNC_TTIHP0p3 that leaves 39,135 of 7.0 M row bars
        and the count drops from 38 s to 0.1 s. A narrower cut already
        breaks the cut-width rule of the main deck.

    Returns
    -------
    davinci.Layer
        The cuts in such arrays. Cost: two one-axis sizings of `cuts`, two
        length filters, and interactions over the bars that pass them; no
        pair of cuts is enumerated.
    """
    half = (min_space - grid) / 2.0
    min_bar_length = min_count * cut_width + 2.0 * half

    def long_bars(dx, dy):
        """The bars (cuts sized by `dx`, `dy`) holding at least `min_count` cuts."""
        bars = cuts.sized(dx, dy).with_bbox_max(min_bar_length, None)
        # One count is "at least that many" (both inclusive with two).
        return bars.interacting(cuts.interacting(bars), min_count)

    return cuts.interacting(long_bars(half, 0.0)).interacting(long_bars(0.0, half))


def cut_cover_violations(metal, cuts, min_enclosure):
    """`metal` encloses `cuts` by less than `min_enclosure`, or does not cover them.

    The part of each cut outside `metal` shrunk by `min_enclosure`: a cut
    enclosed by at least the value on every side lies inside the shrunk
    metal and leaves nothing; one whose edge is flush with the metal
    (enclosure 0, which a distance check does not report -- the edges
    coincide), closer than the value, or off the metal leaves the part
    that falls short. An enclosure of 0 asks for the cover alone.
    """
    if min_enclosure <= 0.0:
        return cuts - metal
    return cuts - metal.sized(-min_enclosure)


def uncovered_shapes(inner, outer):
    """Whole shapes of `inner` not covered by `outer`, using the C++ route.

    The uncovered portion finds the failures cheaply; select the original
    shapes so the markers match `not_inside`, including partially covered
    contacts. A boolean alone changes those exact-rule markers to fragments.
    """
    uncovered = inner - outer
    if uncovered.is_empty():
        return uncovered
    return inner.interacting(uncovered)


def endcap_enclosure_violations(metal, cuts, min_endcap):
    """The cuts whose `metal` endcap enclosure is below `min_endcap` on two adjacent sides or more.

    The rule notes (M1.c1, Mn.c1, V1.c1, Vn.c1): at a metal corner at least
    one side of a cut must be treated as an endcap, the other sides need
    only the plain enclosure. So a cut passes when ONE pair of opposite
    sides both reach `min_endcap`: short enclosures on one side, or on two
    opposite sides, leave the other pair whole; two adjacent sides (a
    corner), three or four leave neither. On a box cut, the left and right
    sides are its vertical edges and the top and bottom its horizontal ones:
    the x pair is broken when a vertical edge is short, the y pair when a
    horizontal one is. So one enclosure check with the projection metric
    (each side measured straight out over the cut's own span; a side flush
    with the metal edge is reported, at distance 0) gives the short sides,
    and a cut is reported when it has a short vertical AND a short
    horizontal side.

    The same check with the rectangle error filter, measured on an engine
    that did not answer that filter in C++, took minutes per layer and GiBs
    over whole metal layers on FMD_QNC_TTIHP0p3. Booleans
    over the 7.3 M contacts there (sizing each cut and subtracting the
    metal) took 61 s and 10 GiB where this check takes 2.6 s. Cost: one
    enclosure check, two edge filters, two interactions.
    """
    short_sides = cuts.enclosed(metal, min_endcap, metric=davinci.projection).first_edges()
    if short_sides.size == 0:
        # No short sides means no corner violation. Avoid merging every
        # cut just to select it against an empty edge layer.
        return short_sides.extended_out(min_endcap)
    return cuts.interacting(short_sides.with_angle(90.0)).interacting(
        short_sides.with_angle(0.0)
    )


# The octagon step used by the original maximal rules and main LU.b, microns.
GROW_STEP_UM = 0.5


def beyond_reach(targets, sources, distance):
    """The part of `targets` beyond the original stepped octagon growth of `sources`.

    Two octagon steps contain a square step of the same length. Replace
    those first two steps by one square step for a conservative cover,
    then keep the original octagon steps for the rest. The square step
    merges dense contact rows cheaply. Only targets outside this cover
    need the exact growth; only whole source polygons within a full-reach
    square of that residual can affect it. The final growth retains every
    original octagon step, including database-grid rounding.

    Both filters are geometric bounds, independent of design size or a
    legal minimum contact width. No target outside the original reach is
    discarded, and no source that can cover a residual point is dropped.
    The result is exactly targets minus the original growth, including
    diagonal corners; the square pass never grants extra coverage.
    """
    if targets.is_empty():
        return targets
    steps = max(1, math.ceil(distance / GROW_STEP_UM - 1e-9))
    per_step = distance / steps
    if steps < 2:
        cover = sources.sized(distance / 2.0)
    else:
        cover = sources.sized(per_step)
        for _ in range(steps - 2):
            cover = cover.sized(per_step, davinci.octagon_limit)
    residual = targets - cover
    if residual.is_empty():
        return residual
    nearby = sources.interacting(residual.sized(distance))
    grown = nearby
    for _ in range(steps):
        grown = grown.sized(per_step, davinci.octagon_limit)
    return residual - grown


def exact_space_violations(layer, others, space):
    """`others` closer to `layer` than `space`, or farther than it (a "Min. and max. space" rule).

    The minimum side is the separation check (its edge pairs as polygons);
    the maximum side is the shapes of `others` that do not reach `layer`
    grown by `space` -- a shape exactly `space` away touches the grown
    layer and passes.
    """
    too_close = layer.separation(others, space, metric=davinci.euclidean).polygons()
    too_far = others.not_interacting(layer.sized(space))
    return too_close.join(too_far)


def exempted(layer, region, rule_name):
    """`layer` without `region`: the exemption rule `rule_name` grants there.

    For the rules that exempt an area from another rule rather than forbid
    something (Slt.e: no slits required on pads); such a rule reports no
    marker of its own, and the rule it relaxes is checked on what is left.
    `rule_name` names the exemption so the code that applies it says which.
    """
    del rule_name  # names the exemption at the call site; nothing to compute
    if region.is_empty():
        return layer
    return layer - region


def outside_part(outer, inner):
    """The parts of the `inner` shapes that overlap `outer` but stick out of it.

    An enclosure check measures the distance between facing edges; a shape
    that crosses the enclosing layer's edge has a negative enclosure, which
    this reports as the protruding area.
    """
    return inner.overlapping(outer) - outer


def enclosure_violations(outer, inner, min_enclosure):
    """`outer` encloses the `inner` shapes it overlaps by less than `min_enclosure`.

    Parameters
    ----------
    outer, inner : davinci.Layer
        Polygon layers.
    min_enclosure : float
        Microns.

    Returns
    -------
    davinci.Layer
        Polygons: the enclosure check's edge pairs as polygons, joined with
        the parts of the overlapping `inner` shapes that lie outside `outer`.
    """
    too_close = outer.enclosing(inner, min_enclosure, metric=davinci.euclidean).polygons()
    return too_close.join(outside_part(outer, inner))
