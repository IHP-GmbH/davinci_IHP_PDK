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
"""The maximal rules: SG13G2 layout rules beyond the main rule set.

Each module holds the maximal rules of one rule group of the SG13G2 Layout
Rules (Rev. 0.4), named ``m<section>_<table>.py`` after the section. They
run only with ``run_drc.py --maximal``: inside the main table of their group
(``ihp_sg13g2._run_maximal``), or in a table of their own when the group has
no main table. The rules are written from the rule wording and checked with
test structures built from that same wording; there is no KLayout
comparison for them.
"""
