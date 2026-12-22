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
"""The process selection (rule_decks/process.py) and what the runner makes of it.

Run with ``python testing/test_process.py``; the standard library is enough,
Davinci is not imported.
"""
from __future__ import annotations

import ast
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import run_drc  # noqa: E402
from rule_decks import process  # noqa: E402

RULES = ROOT / "rule_decks"


class ProcessTest(unittest.TestCase):
    def tearDown(self):
        process.select("sg13g2")

    def test_default_is_sg13g2(self):
        self.assertEqual(process.current().name, "sg13g2")
        self.assertEqual(run_drc.parse_args(["--path=x.gds"]).process, "sg13g2")

    def test_rule_values_of_the_process(self):
        for name, proc in process.PROCESSES.items():
            args = run_drc.parse_args(["--path=x.gds", f"--process={name}"])
            switches = run_drc.generate_klayout_switches(args, "x.gds")
            self.assertEqual(switches["process"], name)
            self.assertEqual(
                Path(switches["drc_json_default"]), proc.default_json(RULES).resolve()
            )

    def test_cmos5l_has_every_value_its_rules_read(self):
        """A value only SG13G2 has may be read only by a table or rule SG13CMOS5L skips."""
        values = {
            name: json.loads(proc.default_json(RULES).read_text(encoding="utf-8"))["drc_rules"]
            for name, proc in process.PROCESSES.items()
        }
        off = process.SG13CMOS5L.tables_off
        missing = set()
        for path in [RULES / "antenna.py", RULES / "density.py", *RULES.glob("*/r*.py")]:
            if path.stem.split("_")[-1] in off:
                continue
            keys = re.findall(r'drc_rules(?:\[|, )"(\w+)"', path.read_text(encoding="utf-8"))
            missing |= {key for key in keys if key not in values["sg13cmos5l"]}
        # density.py reads the TopMetal2 limits for SG13G2 alone.
        self.assertEqual(missing, {"TM2_c", "TM2_d"})

    def test_tables_off_exist_and_are_refused(self):
        tables = set(run_drc.get_list_of_tables(str(ROOT), run_drc._ALL_TABLES_SWITCHES))
        self.assertLessEqual(process.SG13CMOS5L.tables_off, tables)
        args = run_drc.parse_args(["--path=x.gds", "--process=sg13cmos5l", "--table=mim"])
        with self.assertLogs(level="ERROR"), self.assertRaises(SystemExit):
            run_drc.resolve_tables(args, ROOT)
        args.table = ["metal4"]
        self.assertEqual(run_drc.resolve_tables(args, ROOT), ["metaln"])

    def test_maximal_is_refused(self):
        with self.assertRaises(SystemExit) as stop:
            run_drc.parse_args(["--path=x.gds", "--process=sg13cmos5l", "--maximal"])
        self.assertEqual(stop.exception.code, 2)

    def test_geometry_layers_are_checked_layers(self):
        """Every SG13CMOS5L geometry layer is in the angle table, so none is dropped silently."""
        tree = ast.parse((RULES / "geometry" / "r3_2_angle.py").read_text(encoding="utf-8"))
        names = {
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        self.assertLessEqual(process.SG13CMOS5L.geometry_layers, names)


if __name__ == "__main__":
    unittest.main()
