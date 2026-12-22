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

"""The deck's log format: every line carries the process's resident memory.

Imported by the deck scripts (``ihp_sg13g2.py``, ``rule_decks/antenna.py``,
``rule_decks/density.py``); not run on its own. Reads ``/proc/self/statm``,
so it needs Linux.
"""

from __future__ import annotations

import logging
import os

_PAGE_SIZE_KB = os.sysconf("SC_PAGE_SIZE") // 1024


class MemoryFormatter(logging.Formatter):
    """Format deck logs with the process's current resident memory."""

    def format(self, record: logging.LogRecord) -> str:
        """Stamp `record` with ``memory_kb`` (once) and format it.

        Parameters
        ----------
        record : logging.LogRecord
            The record to format.

        Returns
        -------
        str
            The formatted line.
        """
        if not hasattr(record, "memory_kb"):
            record.memory_kb = _current_memory_kb()
        return super().format(record)


def _current_memory_kb() -> int:
    """This process's resident memory in KiB, from /proc/self/statm."""
    with open("/proc/self/statm", encoding="ascii") as statm:
        resident_pages = int(statm.read().split()[1])
    return resident_pages * _PAGE_SIZE_KB


def memory_formatter() -> logging.Formatter:
    """The deck's log formatter.

    Returns
    -------
    logging.Formatter
        A `MemoryFormatter` writing ``<date time zone>: Memory Usage
        (<resident>K) : <message>``.
    """
    return MemoryFormatter(
        "%(asctime)s: Memory Usage (%(memory_kb)dK) : %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S %z",
    )
