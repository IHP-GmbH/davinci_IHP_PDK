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

"""The deck's ``[PERF]`` log lines, and the switch that adds layer counts to them.

Imported by the rule modules and the deck scripts; not run on its own. Times
and marker counts are always logged. A layer's row count is logged only when
the environment variable ``DAVINCI_DECK_PERF_SIZES`` is ``1`` / ``true`` /
``yes`` / ``on`` (`perf_sizes_enabled`), because counting a layer can build a
merge no rule needs (`layer_count`); otherwise the field shows ``-``. The
reports are the same either way.
"""

from __future__ import annotations

import os
import time

import davinci

# The switch that turns layer counts on in the deck's log lines.
PERF_SIZES_ENV = "DAVINCI_DECK_PERF_SIZES"

# What a count field shows while the switch is off. The key stays in the
# line, so a parser of these lines finds the same fields either way.
COUNT_OFF = "-"

_ON_VALUES = frozenset({"1", "true", "yes", "on"})


def perf_sizes_enabled() -> bool:
    """Whether the deck's log lines may count a layer's rows.

    Returns
    -------
    bool
        True when the environment variable ``DAVINCI_DECK_PERF_SIZES`` is
        ``1`` / ``true`` / ``yes`` / ``on`` (any case); False otherwise,
        which is the default.

    Notes
    -----
    Read on every call (one dictionary lookup), so a forked table worker
    sees the value its parent had, and a test can set it per run.
    """
    return os.environ.get(PERF_SIZES_ENV, "").strip().lower() in _ON_VALUES


def layer_count(layer):
    """A layer's row count for a log line, only when counts are switched on.

    Parameters
    ----------
    layer : davinci.Layer
        Any layer a rule uses or derives.

    Returns
    -------
    int or str
        ``int(layer.size)`` when :func:`perf_sizes_enabled`; otherwise the
        string ``"-"``, without touching the layer.

    Notes
    -----
    A layer's size is its merged row count, so asking for it can build a
    merge or a flat projection that nothing else in the run needs: on one
    large design the Metal1 connection layer's count alone took a 58 s merge
    and 13.5 GB, where the rule that uses that layer needs neither. A
    diagnostic must never cost a run that, so every count in the deck's log
    lines goes through here and is off by default.
    """
    if not perf_sizes_enabled():
        return COUNT_OFF
    return int(layer.size)


def timed_width(*, logger, rule_name, layer, value):
    """Run a width check on ``layer`` and log its time and marker count.

    The ``source_paths`` field is the layer's row count only when
    :func:`perf_sizes_enabled`, ``-`` otherwise. Returns the violations.
    """
    source_paths = layer_count(layer)
    started = time.perf_counter()
    violations = layer.width(value, metric=davinci.euclidean)
    logger.info(
        f"[PERF] rule={rule_name} phase=width "
        f"seconds={time.perf_counter() - started:.3f} "
        f"source_paths={source_paths} markers={len(violations)}"
    )
    return violations


def timed_space(*, logger, rule_name, layer, value):
    """Run a space check on ``layer`` and log its time and marker count.

    The ``source_paths`` field is the layer's row count only when
    :func:`perf_sizes_enabled`, ``-`` otherwise. Returns the violations.
    """
    source_paths = layer_count(layer)
    started = time.perf_counter()
    violations = layer.space(value, metric=davinci.euclidean)
    logger.info(
        f"[PERF] rule={rule_name} phase=space "
        f"seconds={time.perf_counter() - started:.3f} "
        f"source_paths={source_paths} markers={len(violations)}"
    )
    return violations


def openings_nest(layer):
    """Whether two square openings of ``layer`` can be chained exactly.

    For a layer whose every edge is axis-parallel, wherever it is placed,
    ``sized(-d)`` and ``sized(d)`` are the erosion and dilation by the square
    of half side ``d``. An opening by a square of half side D keeps the
    union of the D-squares that fit in the layer; each of them is a union of
    d-squares for any d <= D, so it also fits in the layer's d-opening, and
    the D-opening of the d-opening is the D-opening of the layer itself.
    With a sloped edge, or a cell placed at another angle or magnified,
    sizing is not a square's erosion and the identity is not claimed.

    Parameters
    ----------
    layer : davinci.Layer
        A drawn polygon layer.

    Returns
    -------
    bool
        True when every placement of the layout is an unmagnified multiple
        of 90 degrees and no edge of ``layer`` is sloped. The edge test is
        the one the engine answers on a hierarchical layer (its polygon
        shape-class selectors refuse a large hierarchical layer); an engine
        that refuses it anyway answers False, so the identity is never
        claimed untested.
    """
    from ihp_sg13g2 import layout

    if len(layout.variant_matrix["nvid"]):
        return False
    try:
        return layer.to_edges().without_angle("ortho").hier_count() == 0
    except NotImplementedError:
        return False


def timed_wide_line_separation(
    *,
    logger,
    rule_name,
    layer,
    half_width,
    separation,
    projection_length,
    narrower_wide=None,
):
    """Derive the wide part of ``layer`` and check its separation from ``layer``.

    The wide part is the opening ``layer.sized(-half_width).sized(half_width)``.
    ``narrower_wide`` is optional: the wide part of the same ``layer`` for a
    SMALLER half width, which the caller passes only when
    :func:`openings_nest` holds for ``layer``; the opening then starts from it
    (fewer, simpler shapes) and gives the same set.

    Logs the derivation and the check with their times and the marker
    count; the row-count fields (``source_paths``, ``wide_paths``,
    ``subject_paths``, ``partner_paths``) are counts only when
    :func:`perf_sizes_enabled`, ``-`` otherwise. Returns the wide layer and
    the violations.
    """
    source_paths = layer_count(layer)
    opened = layer if narrower_wide is None else narrower_wide
    derivation_started = time.perf_counter()
    wide_layer = opened.sized(-half_width).sized(half_width)
    derivation_seconds = time.perf_counter() - derivation_started
    wide_paths = layer_count(wide_layer)
    logger.info(
        f"[PERF] rule={rule_name} phase=wide_derivation "
        f"seconds={derivation_seconds:.3f} source_paths={source_paths} "
        f"wide_paths={wide_paths} half_width={half_width} "
        f"from={'layer' if narrower_wide is None else 'narrower_wide'}"
    )

    separation_started = time.perf_counter()
    violations = layer.separation(
        wide_layer,
        separation,
        projection_limits=davinci.projection_limits(projection_length + 0.001, None),
    )
    logger.info(
        f"[PERF] rule={rule_name} phase=separation "
        f"seconds={time.perf_counter() - separation_started:.3f} "
        f"subject_paths={source_paths} partner_paths={wide_paths} "
        f"projection_min={projection_length + 0.001} "
        f"markers={len(violations)}"
    )
    return wide_layer, violations
