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
"""Tests of deprecated options and the minimum DRC scope, without the engine.

A deck option is deprecated in a minor release and removed only in the next
major one. ``--small_run_mib`` (1.2.0) is replaced by ``--small_run_points``:
the runner must still accept it (a command line that passes it is not refused
with exit status 2), warn with a DeprecationWarning naming the replacement,
once per process, and hand it to nothing else. The run's own exit status (0
clean, 1 violations) is then that of the same command without it.

``--precheck_drc`` remains an alias of ``--minimum_drc``, warning once per
process. Minimum runs disable the options outside the minimum rule set and
refuse antenna-only with exit status 2.

The tests call ``run_drc.parse_args`` itself, so they need neither Davinci
nor a layout (stdlib only):

    python testing/test_deprecated_options.py    # or: pytest testing/test_deprecated_options.py
"""
from __future__ import annotations

import contextlib
import io
import sys
import unittest
import warnings
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import run_drc  # noqa: E402


def parse(argv):
    """Parse `argv` with the runner, recording its warnings.

    Returns
    -------
    tuple
        (the parsed arguments, or the SystemExit code when argparse refused
        the command line; the DeprecationWarnings raised).
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                result = run_drc.parse_args(argv)
            except SystemExit as stop:
                result = stop.code
    return result, [w for w in caught if issubclass(w.category, DeprecationWarning)]


class SmallRunMib(unittest.TestCase):
    """--small_run_mib: accepted, ignored, warned about once per process."""

    def setUp(self):
        run_drc._small_run_mib_warned = False

    def test_accepted_and_warned(self):
        args, warned = parse(["--path=design.gds", "--table_jobs=4", "--small_run_mib=64"])
        self.assertNotIsInstance(args, int, "the command line was refused (exit status 2)")
        self.assertEqual(args.small_run_mib, 64.0)
        self.assertEqual(len(warned), 1)
        self.assertIn("--small_run_points", str(warned[0].message))

    def test_warned_once_per_process(self):
        parse(["--path=design.gds", "--small_run_mib=0"])
        _, warned = parse(["--path=design.gds", "--small_run_mib=0"])
        self.assertEqual(warned, [])

    def test_ignored(self):
        """It sets no small-run limit: --small_run_points stays at its default."""
        args, _ = parse(["--path=design.gds", "--table_jobs=4", "--small_run_mib=0"])
        self.assertIsNone(args.small_run_points)

    def test_absent_no_warning(self):
        args, warned = parse(["--path=design.gds", "--table_jobs=4"])
        self.assertIsNone(args.small_run_mib)
        self.assertEqual(warned, [])

    def test_bad_value_still_refused(self):
        """Its 1.2.0 value check stays: a negative value is a usage error (exit status 2)."""
        code, _ = parse(["--path=design.gds", "--small_run_mib=-1"])
        self.assertEqual(code, 2)


class MinimumDrc(unittest.TestCase):
    """Minimum scope, its short name and its deprecated alias."""

    def setUp(self):
        run_drc._small_run_mib_warned = False
        run_drc._precheck_drc_warned = False

    def args(self, *options):
        return parse(["--path=design.gds", "--topcell=TOP", *options])[0]

    def test_precheck_accepted_and_warned_once(self):
        args, warned = parse(["--path=design.gds", "--precheck_drc"])
        self.assertTrue(args.minimum_drc)
        self.assertEqual(len(warned), 1)
        self.assertIs(warned[0].category, DeprecationWarning)
        self.assertIn("--precheck_drc", str(warned[0].message))
        self.assertIn("--minimum_drc", str(warned[0].message))
        self.assertIn("next major release", str(warned[0].message))
        again, warned = parse(["--path=design.gds", "--precheck_drc"])
        self.assertTrue(again.minimum_drc)
        self.assertEqual(warned, [])

    def test_warning_overrides_filters(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("ignore", DeprecationWarning)
            run_drc.parse_args(["--path=design.gds", "--precheck_drc"])
        self.assertEqual(len(caught), 1)
        self.assertIs(caught[0].category, DeprecationWarning)

    def test_deprecated_options_warn_independently(self):
        for first, second in (
            ("--small_run_mib=0", "--precheck_drc"),
            ("--precheck_drc", "--small_run_mib=0"),
        ):
            with self.subTest(first=first):
                self.setUp()
                _, warned = parse(["--path=design.gds", first])
                self.assertEqual(len(warned), 1)
                _, warned = parse(["--path=design.gds", second])
                self.assertEqual(len(warned), 1)
        self.setUp()
        args, warned = parse([
            "--path=design.gds", "--precheck_drc", "--small_run_mib=0",
        ])
        self.assertTrue(args.minimum_drc)
        self.assertEqual(len(warned), 2)
        _, warned = parse([
            "--path=design.gds", "--precheck_drc", "--small_run_mib=0",
        ])
        self.assertEqual(warned, [])

    def test_short_alias_and_combined_names(self):
        args, warned = parse(["--path=design.gds", "--minimum_drc"])
        short, short_warned = parse(["--path=design.gds", "--min_drc"])
        self.assertTrue(args.minimum_drc)
        self.assertEqual(vars(args), vars(short))
        self.assertEqual(warned + short_warned, [])
        for options in (
            ("--precheck_drc", "--minimum_drc"),
            ("--min_drc", "--precheck_drc"),
        ):
            with self.subTest(options=options):
                self.assertTrue(self.args(*options).minimum_drc)

    def test_default_scope_and_internal_switch(self):
        for option in ("--minimum_drc", "--min_drc", "--precheck_drc"):
            with self.subTest(option=option):
                args = self.args(option)
                with self.assertLogs(level="INFO") as logged:
                    run_drc.apply_minimum_drc_scope(args)
                self.assertEqual(len(logged.records), 1)
                self.assertIn("running the minimum rule set only", logged.output[0])
                self.assertFalse(args.antenna)
                self.assertFalse(args.density_sanity)
                self.assertFalse(args.maximal)
                self.assertFalse(args.no_density)
                self.assertTrue(args.no_offgrid)
                self.assertTrue(args.no_angle)
                with mock.patch("run_drc.logging.info"):
                    switches = run_drc.generate_klayout_switches(args, "design.gds")
                self.assertEqual(switches["precheck_drc"], "true")
                self.assertEqual(switches["density"], "true")
                self.assertEqual(switches["density_sanity"], "false")
                self.assertEqual(switches["maximal"], "false")
                self.assertEqual(switches["no_offgrid"], "true")
                self.assertEqual(switches["no_angle"], "true")
                cli = run_drc.build_switches_string(switches)
                self.assertIn("--precheck_drc", cli)
                self.assertNotIn("--minimum_drc", cli)

    def test_conflicting_options_warn_and_are_scoped(self):
        args = self.args(
            "--minimum_drc", "--antenna", "--no_density", "--density_sanity",
            "--maximal", "--table=offgrid", "--table=angle",
        )
        with self.assertLogs(level="INFO") as logged:
            run_drc.apply_minimum_drc_scope(args)
        warning_messages = [
            record.getMessage() for record in logged.records
            if record.levelname == "WARNING"
        ]
        self.assertEqual(len(warning_messages), 5)
        for option in ("--antenna", "--density_sanity", "--maximal"):
            self.assertTrue(any(
                f"{option} is ignored with --minimum_drc" in message
                for message in warning_messages
            ), option)
        self.assertTrue(any(
            "--no_density" in message and "incomplete" in message
            for message in warning_messages
        ))
        self.assertTrue(any(
            "angle, offgrid" in message and "run no checks" in message
            for message in warning_messages
        ))
        self.assertTrue(args.no_density)
        self.assertTrue(args.no_offgrid)
        self.assertTrue(args.no_angle)
        self.assertFalse(args.antenna)
        self.assertFalse(args.density_sanity)
        self.assertFalse(args.maximal)
        with mock.patch("run_drc.logging.info"):
            switches = run_drc.generate_klayout_switches(args, "design.gds")
        self.assertEqual(switches["density"], "false")
        self.assertEqual(switches["no_offgrid"], "true")
        self.assertEqual(switches["no_angle"], "true")

    def test_geometry_table_warnings_individually(self):
        for table in ("offgrid", "angle"):
            with self.subTest(table=table):
                args = self.args("--minimum_drc", f"--table={table}")
                with self.assertLogs(level="WARNING") as logged:
                    run_drc.apply_minimum_drc_scope(args)
                self.assertEqual(len(logged.records), 1)
                self.assertIn(f"Table(s) {table}", logged.output[0])
                self.assertIn("not part of the minimum rule set", logged.output[0])
                self.assertIn("run no checks", logged.output[0])

    def test_antenna_only_refused_in_main(self):
        for option in ("--minimum_drc", "--min_drc", "--precheck_drc"):
            with self.subTest(option=option):
                args = self.args(option, "--antenna_only")
                with mock.patch("run_drc.check_davinci_installation") as engine_check:
                    with self.assertLogs(level="ERROR") as logged:
                        with self.assertRaises(SystemExit) as stopped:
                            run_drc.main(Path("unused"), args)
                self.assertEqual(stopped.exception.code, 2)
                self.assertIn("--antenna_only", logged.output[0])
                self.assertIn("--minimum_drc", logged.output[0])
                engine_check.assert_not_called()

    def test_main_applies_scope_before_switches(self):
        args = self.args("--minimum_drc", "--antenna", "--density_sanity", "--maximal")
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(Path, "exists", return_value=True))
            stack.enter_context(mock.patch("run_drc.check_davinci_installation"))
            stack.enter_context(mock.patch("run_drc.check_layout_path", return_value="design.gds"))
            run = stack.enter_context(mock.patch("run_drc.run_single_processor", return_value=0))
            stack.enter_context(self.assertLogs(level="INFO"))
            self.assertEqual(run_drc.main(Path("unused"), args), 0)
        switches = run.call_args.args[3]
        self.assertEqual(switches["precheck_drc"], "true")
        self.assertEqual(switches["density_sanity"], "false")
        self.assertEqual(switches["maximal"], "false")
        self.assertEqual(switches["no_offgrid"], "true")
        self.assertEqual(switches["no_angle"], "true")
        self.assertFalse(run.call_args.args[0].antenna)

    def test_without_minimum_nothing_changes(self):
        for options in (
            (),
            ("--antenna", "--antenna_only", "--no_density", "--density_sanity",
             "--maximal", "--table=offgrid", "--table=angle"),
            ("--no_feol", "--no_beol", "--no_offgrid", "--no_angle"),
        ):
            with self.subTest(options=options):
                args = self.args(*options)
                before = vars(args).copy()
                with mock.patch("run_drc.logging") as logger:
                    run_drc.apply_minimum_drc_scope(args)
                self.assertEqual(vars(args), before)
                self.assertEqual(logger.mock_calls, [])
                with mock.patch("run_drc.logging.info"):
                    switches = run_drc.generate_klayout_switches(args, "design.gds")
                self.assertEqual(switches["precheck_drc"], "false")


if __name__ == "__main__":
    unittest.main()
