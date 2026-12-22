#!/usr/bin/env python3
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
"""Keep each harness child’s outputs separate from previous attempts."""

from pathlib import Path
import tempfile


def new_output_dir(preferred):
    """Keep the customary path on the first run and isolate retries or concurrent children."""
    try:
        preferred.mkdir(parents=True)
        return preferred
    except FileExistsError:
        return Path(tempfile.mkdtemp(prefix="attempt-", dir=preferred))


def completed(returncode, log_path):
    """Status 1 is a verdict only when this invocation reported violations."""
    if returncode != 1:
        return returncode == 0
    with log_path.open(errors="replace") as stream:
        return any("Violated rules are : " in line for line in stream)
