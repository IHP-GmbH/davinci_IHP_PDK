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
"""Exercise report selection and golden comparisons with synthetic inputs."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gdstk
import klayout.db as db

import run_maximal
import run_regression as regression


class RegressionReports(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.layout = self.root / "fixture.gds"
        lib = gdstk.Library()
        top = lib.new_cell("TOP")
        top.add(gdstk.Label("M1.a", (0, 0), layer=11, texttype=222),
                gdstk.rectangle((0, 0), (1, 1), layer=222, datatype=1))
        lib.write_gds(self.layout)

    def test_labelled_disjoint_markers_are_compared_both_ways(self):
        report = self.root / "unit.lyrdb"
        report.write_text("<report-database><items><item><category>M1.a</category><cell>TOP</cell>"
                          "<values><value>polygon: (2,2;3,2;3,3;2,3)</value></values></item>"
                          "</items></report-database>")
        labels = regression.get_unit_test_coverage(self.layout)
        self.assertEqual(labels, ["M1.a"])
        markers, runset, expected = regression.convert_results_db_to_gds(
            report, labels, slot_map={"M1.a": 1}, golden_counts=regression.golden_marker_counts(self.layout))
        self.assertEqual(expected, {"M1.a": 1})
        # Both disjoint polygons must reach their respective disagreement outputs.
        emitted = gdstk.read_gds(markers).top_level()[0].polygons[0]
        self.assertEqual((emitted.layer, emitted.datatype), (333, 1))
        self.assertEqual(emitted.bounding_box(), ((2.0, 2.0), (3.0, 3.0)))
        script = Path(runset).read_text()
        self.assertIn("rule_1_golden = input(222, 1)", script)
        self.assertIn("rule_1_viol = input(333, 1)", script)
        self.assertIn('rule_1_golden.not_interacting(rule_1_viol).output("M1.a--golden_not_viol"', script)
        self.assertIn('rule_1_viol.not_interacting(rule_1_golden).output("M1.a--viol_not_golden"', script)

        merged = regression.generate_merged_testcase(self.layout, markers)
        layout = db.Layout()
        layout.read(merged)
        top = layout.top_cell()
        golden = db.Region(top.begin_shapes_rec(layout.layer(222, 1)))
        actual = db.Region(top.begin_shapes_rec(layout.layer(333, 1)))
        self.assertEqual(golden.not_interacting(actual).count(), 1)
        self.assertEqual(actual.not_interacting(golden).count(), 1)

        # CI also executes this generated comparison with the verified reference CLI.
        binary = os.environ.get("DECK_KLAYOUT_BIN")
        if binary:
            result = self.root / "mismatch.lyrdb"
            subprocess.run(["env", "-u", "LD_LIBRARY_PATH", binary, "-b", "-r", runset,
                            "-rd", f"input={merged}", "-rd", f"report={result}"], check=True)
            counts = regression.parse_results_db(result)
            self.assertEqual(counts["M1.a--golden_not_viol"], 1)
            self.assertEqual(counts["M1.a--viol_not_golden"], 1)

    def run_density(self, status, write_report, verdict):
        def child(argv, **kwargs):
            dest = Path(next(arg.split("=", 1)[1] for arg in argv if arg.startswith("--run_dir=")))
            if write_report:
                (dest / "fixture_TOP_density.lyrdb").write_text(
                    "<report-database><description/><original-file/><generator/><top-cell/>"
                    "<tags/><categories/><cells/><items><item><cell>TOP</cell><category>TOP</category>"
                    "</item></items></report-database>")
            if verdict:
                print("Violated rules are : {'TOP'}", file=kwargs["stdout"])
            return subprocess.CompletedProcess(argv, status)

        with mock.patch.object(regression, "run", side_effect=child):
            return regression.run_test_case(self.root, self.layout, self.root, "fixture",
                                            "density", "TOP", "fail", 1, 1.5, None)

    def test_maximal_regrade_uses_the_last_completed_attempt(self):
        output = self.root / "on"
        report = output / "fixture_TOP_full.lyrdb"

        def successful(argv, stdout, **kwargs):
            report.touch()
            print("Violated rules are : {'TOP'}", file=stdout)
            return 1

        with mock.patch.object(subprocess, "call", side_effect=successful):
            self.assertEqual(run_maximal.run_deck(self.layout, output, True, 1)[2], report)
        self.assertEqual(run_maximal.saved_report(output), report)
        with mock.patch.object(subprocess, "call", return_value=2):
            self.assertIsNone(run_maximal.run_deck(self.layout, output, True, 1)[2])
        self.assertTrue(report.is_file())
        self.assertIsNone(run_maximal.saved_report(output))
        # Reports saved by releases before the attempt index remain readable.
        (output / "current_report").unlink()
        self.assertEqual(run_maximal.saved_report(output), report)

    def test_failed_child_after_completed_comparison(self):
        counts = self.run_density(1, write_report=True, verdict=True)
        self.assertEqual(counts["TOP--expected_markers"], 1)
        self.assertEqual(counts["TOP--golden_not_viol"], 0)
        for status, partial in [(1, False), (1, True), (2, True)]:
            with self.subTest(status=status, partial=partial), self.assertRaises(subprocess.CalledProcessError):
                self.run_density(status, write_report=partial, verdict=False)
        self.assertFalse(self.run_density(0, write_report=False, verdict=False))

    def _density(self, name, shapes):
        """Run the density deck alone on a one-cell layout of ``shapes`` (layer, datatype, box in um)."""
        deck = Path(__file__).resolve().parents[1]
        layout = self.root / f"{name}.gds"
        lib = gdstk.Library()
        top = lib.new_cell("TOP")
        for layer, datatype, (x0, y0, x1, y1) in shapes:
            top.add(gdstk.rectangle((x0, y0), (x1, y1), layer=layer, datatype=datatype))
        lib.write_gds(str(layout))
        run_dir = self.root / f"{name}_run"
        done = subprocess.run(
            [sys.executable, str(deck / "run_drc.py"), f"--path={layout}", "--topcell=TOP",
             "--density_only", f"--run_dir={run_dir}"],
            cwd=deck, capture_output=True, text=True, timeout=600)
        reports = list(run_dir.glob("*.lyrdb"))
        categories = re.findall(r"<item>.*?<category>'?([^<']*)'?</category>", "".join(r.read_text() for r in reports), re.S)
        logs = "".join(path.read_text() for path in run_dir.glob("*.log"))
        return done, reports, sorted(categories), logs

    def test_density_chip_is_the_layout_extent(self):
        # THE CHIP IS THE LAYOUT'S EXTENT, the reference's top-cell box over every layer: a layout with no
        # prBoundary, no EdgeSeal.boundary and no shape on a density layer (only Cont, 6/0) still has a chip,
        # and every minimum-density rule fails on it. KLayout 0.30.9 (the reference deck, deep mode) on this
        # same layout reports exactly these nine, one marker each, and exits with "violations found" (1).
        done, reports, categories, _ = self._density(
            "no_density_layers", [(6, 0, (0, 0, 0.16, 0.16))])
        self.assertEqual(done.returncode, 1, done.stdout[-2000:] + done.stderr[-2000:])
        self.assertTrue(reports)
        self.assertEqual(categories, ["AFil.g", "GFil.g", "M1.j", "M2.j", "M3.j", "M4.j", "M5.j", "TM1.c", "TM2.c"])

    def test_density_without_a_chip_area_reports_nothing(self):
        # A layout with no shape at all has an empty extent and a zero chip area: the density run reports
        # no markers and ends with a verdict (exit 0), not a failed run (exit 2).
        done, reports, categories, logs = self._density("empty_top", [])
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        self.assertTrue(reports)
        self.assertEqual(categories, [])
        self.assertIn("nothing to measure", logs)


if __name__ == "__main__":
    unittest.main()
