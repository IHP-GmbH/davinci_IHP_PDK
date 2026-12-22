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

"""``davinci-drc-ihp``: this deck's ``run_drc.py`` as an installed command.

An installed deck (``pip install .``) lives in the package folder
``davinci_drc_ihp``, and this entry point runs that folder's ``run_drc.py``
as a script, with the same interpreter and the caller's working directory,
so every option, relative path and exit status is exactly that of
``python3 run_drc.py`` in a checkout.
"""

import os
import sys


def main():
    """Replace this process with ``<python> <package>/run_drc.py <args>``.

    Returns
    -------
    None
        Does not return: ``os.execv`` replaces the process, and the exit
        status is the runner's. A completed clean run exits 0. For status 1,
        check the current log for a violations verdict or an input/setup
        error. A failed check or incompatible option can exit 2.
    """
    runner = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_drc.py")
    os.execv(sys.executable, [sys.executable, runner] + sys.argv[1:])
