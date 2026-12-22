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

"""The deck's version and the engine versions it supports -- the ONE place both are written.

``run_drc.py --version`` prints `version_line`, every run writes it to its log,
and `unsupported_engine` refuses an engine outside the supported range before
the layout is read.

The deck version is a PEP 440 version with SemVer meaning: MAJOR changes when
the runner's options, its exit status or a rule's meaning change incompatibly
(or the supported engine range moves to a new engine major), MINOR when rules,
tables or options are added, PATCH for fixes only. A release changes
``__version__`` here and adds its dated section to ``CHANGELOG.md``.

This module does not import the engine: the runner keeps ``import davinci``
out of its own process, so the engine's version is read from the package's
files (or, failing that, from its installed metadata).
"""

import importlib.metadata
import importlib.util
import re
from pathlib import Path
from typing import Optional, Tuple

DECK_NAME = "IHP SG13G2 DRC deck"
__version__ = "1.4.0"

# The engine releases this deck is tested with: ENGINE_MIN or newer, below
# ENGINE_BELOW. A development or pre-release build counts as the release it
# leads to: 1.4.0.dev1 and 1.4.0rc1 are inside the range. The engine's
# development builds made before its first release reported 2.0.0.devN; that
# numbering is retired, and such a build is refused.
ENGINE_MIN = "1.4.0"
ENGINE_BELOW = "2.0.0"

_VERSION_LINE = re.compile(r'^__version__ = "([^"]+)"$', re.M)
_RELEASE = re.compile(r"^(\d+(?:\.\d+)*)")


def release_tuple(version: str) -> Optional[Tuple[int, ...]]:
    """The release segment of a PEP 440 version as integers, padded to three.

    Parameters
    ----------
    version : str
        A version string such as ``1.0.0``, ``1.1.0rc1`` or ``1.1.0.dev0``.

    Returns
    -------
    tuple of int or None
        ``(major, minor, patch, ...)`` -- the pre-release, post-release and
        development parts are dropped; None when the string has no release
        segment.
    """
    match = _RELEASE.match(version.strip().lstrip("v"))
    if match is None:
        return None
    parts = tuple(int(p) for p in match.group(1).split("."))
    return parts + (0,) * (3 - len(parts))


def engine_version() -> Optional[str]:
    """The version of the Davinci engine this interpreter would import.

    Returns
    -------
    str or None
        Read without importing the engine: from the package's ``_version.py``
        (``__init__.py`` for a build without one) where ``import davinci``
        would find it -- so a source tree on ``PYTHONPATH`` answers for
        itself -- else from the installed metadata; None when neither says.
    """
    spec = importlib.util.find_spec("davinci")
    for folder in (spec.submodule_search_locations or []) if spec else []:
        for name in ("_version.py", "__init__.py"):
            path = Path(folder) / name
            match = _VERSION_LINE.search(path.read_text(encoding="utf-8")) if path.is_file() else None
            if match:
                return match.group(1)
    try:
        return importlib.metadata.version("davinci")
    except importlib.metadata.PackageNotFoundError:
        return None


def version_line() -> str:
    """One line naming the deck version, the engine found and the supported range.

    Returns
    -------
    str
        For example ``IHP SG13G2 DRC deck 1.4.0 -- Davinci 1.4.0 (supported: >=1.4.0, <2.0.0)``.
    """
    found = engine_version() or "not found"
    return (f"{DECK_NAME} {__version__} -- Davinci {found} "
            f"(supported: >={ENGINE_MIN}, <{ENGINE_BELOW})")


def unsupported_engine() -> Optional[str]:
    """Why the engine found cannot run this deck, or None when it can.

    Returns
    -------
    str or None
        A message naming the found and the supported versions when the
        engine's release is below ENGINE_MIN or at or above ENGINE_BELOW;
        None when it is in range, and None when no version can be read (the
        caller's own installation check reports a missing engine).
    """
    found = engine_version()
    release = release_tuple(found) if found else None
    if release is None:
        return None
    if release_tuple(ENGINE_MIN) <= release < release_tuple(ENGINE_BELOW):
        return None
    return (f"{DECK_NAME} {__version__} needs Davinci >={ENGINE_MIN}, <{ENGINE_BELOW}; "
            f"the detected Davinci version is {found}. Install a Davinci release in that range, "
            f"or use the release of this deck made for Davinci {found}.")
