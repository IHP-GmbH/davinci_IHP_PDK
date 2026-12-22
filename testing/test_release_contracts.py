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
"""Package and runner checks with no build, install or engine execution."""

import contextlib
import importlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import tomllib
except ImportError:  # Python 3.10
    from pip._vendor import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import deck_version  # noqa: E402
import run_drc  # noqa: E402


class ReleaseContracts(unittest.TestCase):
    def test_rule_packages_are_in_the_manifest(self):
        with (ROOT / "pyproject.toml").open("rb") as stream:
            config = tomllib.load(stream)["tool"]["setuptools"]
        root = "davinci_drc_ihp"
        self.assertEqual(config["package-dir"][root], ".")
        self.assertIn(root + ".rule_decks.maximal", config["packages"])
        for init in (ROOT / "rule_decks").rglob("__init__.py"):
            package = ".".join((root, *init.parent.relative_to(ROOT).parts))
            self.assertIn(package, config["packages"])

    def test_unreadable_single_report_is_a_failed_check(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "one.lyrdb"
            for contents, diagnostic in [(None, "No such file"), ("<broken>", "no element found")]:
                if contents:
                    path.write_text(contents)
                with self.assertLogs(level="ERROR") as logs:
                    status = run_drc.check_drc_results([path], path.parent, "chip.gds", {})
                self.assertEqual(status, 2)
                self.assertIn(str(path), logs.output[-1])
                self.assertIn(diagnostic, logs.output[-1])

    def test_version_and_help_match_runner_statuses(self):
        with mock.patch.object(deck_version, "engine_version", return_value="1.4.0"):
            output = io.StringIO()
            with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as stop:
                run_drc.parse_args(["--version"])
            self.assertEqual(stop.exception.code, 0)
            self.assertEqual(output.getvalue().strip(), f"IHP SG13G2 DRC deck {deck_version.__version__} "
                             "-- Davinci 1.4.0 (supported: >=1.4.0, <2.0.0)")
        with mock.patch.object(deck_version, "engine_version", return_value="2.0.0"):
            self.assertIn("needs Davinci", deck_version.unsupported_engine())
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit):
            run_drc.parse_args(["--help"])
        self.assertIn("input/setup error", output.getvalue())

    def test_dotted_layout_suffixes(self):
        with tempfile.TemporaryDirectory() as temp:
            for name in ("chip.gds", "chip.gds.gz", "chip.GDS2", "chip.GDS2.GZ", "chip.oas",
                         "notgds2", "notgds2.gz"):
                path = Path(temp) / name
                path.touch()
                with self.subTest(name=name):
                    if name.startswith("not"):
                        with self.assertLogs(level="ERROR"), self.assertRaises(SystemExit) as stop:
                            run_drc.check_layout_path(str(path))
                        self.assertEqual(stop.exception.code, 1)
                    else:
                        self.assertEqual(run_drc.check_layout_path(str(path)), str(path))

    def test_contbar_report_describes_its_area_check(self):
        layers = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"davinci": mock.Mock(), "rule_decks.layers_def": layers}):
            table = importlib.import_module("rule_decks.feol.r5_15_contbar")
            bar = mock.MagicMock()
            table.run(PRECHECK_DRC=False, contbar=bar, logger=mock.Mock(), npn13g2=layers,
                      schottky_nbl1_or_schottky_nw1=layers,
                      drc_rules={"CntB_a": 0.25, "CntB_a1": 0.5, "CntB_b1": 1,
                                 "CntB_b1_l": 1, "CntB_h1": 1})
            bar.with_area.assert_called_once_with(None, 0.125)
            bar.with_area.return_value.output.assert_called_once_with(
                "CntB.a1", "5.15. CntB.a1: ContBar area below 0.125 µm² (width 0.25 µm, length 0.5 µm).")


if __name__ == "__main__":
    unittest.main()
