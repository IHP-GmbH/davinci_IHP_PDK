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
"""Tests of check_rule_style.py's rule banner checks (E-RULE-HEADER, E-RULE-END).

Each case is a small rule module written to a temporary directory and
checked with the gate's own per-module check, so what is tested is the
code CI runs. Stdlib only, like the gate:

    python testing/test_check_rule_style.py      # or: pytest testing/test_check_rule_style.py
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_rule_style as style  # noqa: E402

WIDTH = style.BANNER_WIDTH


def dashes(indent):
    """A full-width dash line at `indent` spaces."""
    pad = " " * indent
    return f"{pad}# {'-' * (WIDTH - indent - 2)}"


def header(rule, indent=4, desc="Min. width is 0.10 um"):
    """The header lines of `rule` at `indent` spaces."""
    pad = " " * indent
    return [dashes(indent), f"{pad}# Rule {rule}", f"{pad}# {desc}", dashes(indent)]


def end(rule, indent=4):
    """The end marker line of `rule` at `indent` spaces."""
    pad = " " * indent
    tail = f" end of rule {rule}"
    return f"{pad}# {'-' * (WIDTH - indent - 2 - len(tail))}{tail}"


def module(*parts):
    """A module's text from lines and lists of lines."""
    lines = []
    for part in parts:
        lines += part if isinstance(part, list) else [part]
    return "\n".join(lines) + "\n"


def check(source, waivers=None):
    """Run the per-module check on `source` and return the gate's Report.

    Parameters
    ----------
    source : str
        A rule module's text.
    waivers : dict, optional
        The style waivers to apply (default: none).

    Returns
    -------
    check_rule_style.Report
        The errors and warnings found, with ``rule.py`` as the path.
    """
    rep = style.Report()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "rule.py"
        path.write_text(source, encoding="utf-8")
        style.check_module(path, "rule.py", rep, waivers or {}, defaultdict(list))
    return rep


def codes(rep):
    """The (code, line) of every warning and error in `rep`, sorted."""
    return sorted((code, line) for code, _, line, _ in rep.warnings + rep.errors)


def line_of(source, text, nth=1):
    """The 1-based line of the `nth` line of `source` containing `text`."""
    hits = [n for n, line in enumerate(source.splitlines(), 1) if text in line]
    return hits[nth - 1]


class RuleBanner(unittest.TestCase):
    """Rules that carry their header and end marker pass."""

    def test_flat_rule(self):
        """A header above `Executing rule`, the marker after the rule's last statement."""
        src = module(
            "def run(*, logger):",
            header("A.1"),
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
            end("A.1"),
            "",
            header("A.2"),
            '    logger.info("Executing rule A.2")',
            '    x.output("A.2", "A.2 min space")',
            end("A.2"),
        )
        self.assertEqual(codes(check(src)), [])

    def test_guarded_rule(self):
        """A rule inside its `if rule_selected(...)` guard: the banner stands around the guard."""
        src = module(
            "def run(*, rules, logger):",
            header("A.1"),
            '    if rule_selected(rules, "A.1"):',
            '        logger.info("Executing rule A.1")',
            '        x.output("A.1", "A.1 min width")',
            end("A.1"),
        )
        self.assertEqual(codes(check(src)), [])

    def test_nested_rule_keeps_its_indent(self):
        """A rule inside `if not PRECHECK_DRC:` has its banner at its own indent."""
        src = module(
            "def run(*, logger, PRECHECK_DRC):",
            "    if not PRECHECK_DRC:",
            header("A.1", indent=8),
            '        logger.info("Executing rule A.1")',
            '        x.output("A.1", "A.1 min width")',
            end("A.1", indent=8),
        )
        self.assertEqual(codes(check(src)), [])

    def test_family_header_over_a_loop(self):
        """`Rule Slt.a` heads the value and the loop that runs `Slt.a_<metal>`."""
        src = module(
            "def run(*, logger, drc_rules):",
            header("Slt.a"),
            '    value = float(drc_rules["Slt_a"])',
            "    for lay, name in pairs:",
            '        logger.info(f"Executing rule Slt.a_{name}")',
            '        lay.output(f"Slt.a_{name}", "Slt.a min width")',
            end("Slt.a"),
        )
        self.assertEqual(codes(check(src)), [])

    def test_shared_code_between_rules(self):
        """Code between one rule's marker and the next header belongs to neither."""
        src = module(
            "def run(*, logger):",
            header("A.1"),
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
            end("A.1"),
            "",
            "    # Derivations shared by A.2 and A.3",
            "    wide = x.sized(1)",
            "",
            header("A.2"),
            '    logger.info("Executing rule A.2")',
            '    wide.output("A.2", "A.2")',
            end("A.2"),
        )
        self.assertEqual(codes(check(src)), [])

    def test_fenced_rule_banner_outside_the_fence(self):
        """A DISABLED fence sits inside its rule's banner; the fence checks still pass."""
        src = module(
            "def run(*, logger):",
            header("A.1"),
            "    # DISABLED(A.1): needs space [group 7] -- waits on the command",
            '    # logger.info("Executing rule A.1")',
            '    # x.output("A.1", "A.1 min space")',
            "    # END DISABLED(A.1)",
            end("A.1"),
            "",
            header("A.2"),
            '    logger.info("Executing rule A.2")',
            '    x.output("A.2", "A.2")',
            end("A.2"),
        )
        self.assertEqual(codes(check(src)), [])

    def test_waived_header_naming_another_rule(self):
        """A `comment_id` waiver accepts a header that names the rule's upstream id."""
        src = module(
            "def run(*, logger):",
            header("NW.MV.WARN"),
            '    logger.info("Executing rule NW.6")',
            '    x.output("NW.MV.WARN", "warn")',
            end("NW.MV.WARN"),
        )
        waivers = {"comment_id": {"rule.py:NW.6": "upstream logs this block as NW.6"},
                   "rule_id": {"rule.py:NW.6": "and emits it as NW.MV.WARN"}}
        rep = check(src, waivers)
        self.assertEqual(codes(rep), [])
        self.assertIn(("comment_id", "rule.py:NW.6"), rep.used_waivers)


class ShortLogForm(unittest.TestCase):
    """`Executing <id>` (one token) opens a rule too; `Executing rules A and B` does not."""

    def test_two_rules_in_one_loop(self):
        """Two rules logged per layer in one loop, each in its own banner inside the loop."""
        src = module(
            "def run(*, logger):",
            '    logger.info("Executing rules A.b and A.e")',
            "    for name in names:",
            header("A.b_{}", indent=8),
            '        logger.info(f"Executing A.b_{name}")',
            '        x.output(f"A.b_{name}", "A.b")',
            end("A.b_{}", indent=8),
            "",
            header("A.e_{}", indent=8),
            '        logger.info(f"Executing A.e_{name}")',
            '        x.output(f"A.e_{name}", "A.e")',
            end("A.e_{}", indent=8),
        )
        self.assertEqual(codes(check(src)), [])

    def test_short_form_without_banner(self):
        """The short form is held to the banner like the long one."""
        src = module(
            "def run(*, logger):",
            "    for name in names:",
            '        logger.info(f"Executing A.b_{name}")',
            '        x.output(f"A.b_{name}", "A.b")',
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-HEADER", line_of(src, "Executing A.b_"))])


class MissingOrWrongHeader(unittest.TestCase):
    """E-RULE-HEADER."""

    def test_no_header(self):
        """A rule with no header at all."""
        src = module(
            "def run(*, logger):",
            "    y = 1",
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-HEADER", line_of(src, "Executing rule A.1"))])

    def test_one_line_comment_is_not_a_header(self):
        """The old `# Rule A.1: <description>` line alone is not a banner."""
        src = module(
            "def run(*, logger):",
            "    # Rule A.1: min width is 0.1",
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-HEADER", line_of(src, "Executing rule A.1"))])

    def test_header_naming_another_rule(self):
        """A header naming another rule is reported at the header's id line."""
        src = module(
            "def run(*, logger):",
            header("A.2"),
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
            end("A.2"),
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-HEADER", line_of(src, "# Rule A.2"))])

    def test_narrow_header(self):
        """Dash lines short of column 100 are not the banner."""
        src = module(
            "def run(*, logger):",
            "    # " + "-" * 40,
            "    # Rule A.1",
            "    # Min. width",
            "    # " + "-" * 40,
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
            end("A.1"),
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-HEADER", line_of(src, "# Rule A.1"))])

    def test_header_is_not_borrowed_across_an_end_marker(self):
        """The walk up stops at the previous rule's end: A.2 cannot use A.1's header."""
        src = module(
            "def run(*, logger):",
            header("A.1"),
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
            end("A.1"),
            '    logger.info("Executing rule A.2")',
            '    x.output("A.2", "A.2")',
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-HEADER", line_of(src, "Executing rule A.2"))])


class MissingOrWrongEnd(unittest.TestCase):
    """E-RULE-END."""

    def test_next_header_before_the_end(self):
        """A rule running into the next rule's header."""
        src = module(
            "def run(*, logger):",
            header("A.1"),
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
            "",
            header("A.2"),
            '    logger.info("Executing rule A.2")',
            '    x.output("A.2", "A.2")',
            end("A.2"),
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-END", line_of(src, "Executing rule A.1"))])

    def test_end_of_file_without_marker(self):
        """The last rule of a module still needs its marker."""
        src = module(
            "def run(*, logger):",
            header("A.1"),
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-END", line_of(src, "Executing rule A.1"))])

    def test_block_closes_before_the_marker(self):
        """A nested rule whose block ends with no marker inside it."""
        src = module(
            "def run(*, logger, PRECHECK_DRC):",
            "    if not PRECHECK_DRC:",
            header("A.1", indent=8),
            '        logger.info("Executing rule A.1")',
            '        x.output("A.1", "A.1 min width")',
            "    y = 2",
            end("A.1"),
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-END", line_of(src, "Executing rule A.1"))])

    def test_marker_naming_another_rule(self):
        """The marker must name the header's id."""
        src = module(
            "def run(*, logger):",
            header("A.1"),
            '    logger.info("Executing rule A.1")',
            '    x.output("A.1", "A.1 min width")',
            end("A.2"),
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-END", line_of(src, "end of rule A.2"))])

    def test_marker_at_another_indent(self):
        """The marker stands at the header's indent."""
        src = module(
            "def run(*, logger):",
            header("A.1"),
            "    if True:",
            '        logger.info("Executing rule A.1")',
            '        x.output("A.1", "A.1 min width")',
            end("A.1", indent=8),
        )
        self.assertEqual(codes(check(src)),
                         [("E-RULE-END", line_of(src, "end of rule A.1"))])


if __name__ == "__main__":
    unittest.main()
