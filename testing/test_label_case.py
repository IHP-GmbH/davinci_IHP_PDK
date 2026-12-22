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
"""Device labels match in any letter case; every deck pattern uses the helper.

Run with ``python testing/test_label_case.py``; only the standard library
and the deck's run support are needed, without importing Davinci.
"""
from __future__ import annotations

import ast
import fnmatch
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rule_decks.run_support import case_insensitive_glob  # noqa: E402


EXPECTED = {
    "SVaricap": "[Ss][Vv][Aa][Rr][Ii][Cc][Aa][Pp]",
    "schottky_nw1": "[Ss][Cc][Hh][Oo][Tt][Tt][Kk][Yy]_[Nn][Ww]1",
    "npn13G2": "[Nn][Pp][Nn]13[Gg]2",
    "npn13G2L": "[Nn][Pp][Nn]13[Gg]2[Ll]",
    "npn13G2V": "[Nn][Pp][Nn]13[Gg]2[Vv]",
    "isolbox": "[Ii][Ss][Oo][Ll][Bb][Oo][Xx]",
}


def pattern_failures(source, filename):
    """Return file:line diagnostics for label patterns that bypass the helper.

    A variable is accepted only when its sole binding in its lexical scope
    is an earlier assignment of the helper's result. Rebinding or shadowing
    cannot make an unchecked pattern pass. Output modes alone have no pattern.
    """
    tree = ast.parse(source, filename=filename)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    scopes = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)

    def scope(node):
        node = parents.get(node)
        while node is not None and not isinstance(node, scopes):
            node = parents.get(node)
        return node

    def helper_call(node):
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "case_insensitive_glob"
        )

    bindings = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bindings.setdefault((scope(node), node.id), []).append(node)
        elif isinstance(node, ast.arg):
            bindings.setdefault((scope(node), node.arg), []).append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bindings.setdefault((scope(node), node.name), []).append(node)
        elif isinstance(node, ast.alias):
            name = node.asname or node.name.split(".")[0]
            bindings.setdefault((scope(node), name), []).append(node)

    def converted(node):
        if helper_call(node):
            return True
        if not isinstance(node, ast.Name):
            return False
        owner = scope(node)
        while owner is not None:
            stores = bindings.get((owner, node.id))
            if stores:
                if len(stores) != 1:
                    return False
                store = stores[0]
                assignment = parents[store]
                return (
                    isinstance(assignment, (ast.Assign, ast.AnnAssign))
                    and (store.lineno, store.col_offset) < (node.lineno, node.col_offset)
                    and helper_call(assignment.value)
                )
            owner = scope(owner)
        return False

    failures = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"texts", "texts_not"}
            and node.args
        ):
            continue
        pattern = node.args[0]
        mode_only = (
            isinstance(pattern, ast.Attribute)
            and isinstance(pattern.value, ast.Name)
            and pattern.value.id == "davinci"
            and pattern.attr in {"as_boxes", "as_dots"}
        )
        if not mode_only and not converted(pattern):
            failures.append(
                f"{filename}:{node.lineno}: .{node.func.attr}() pattern must use "
                "case_insensitive_glob"
            )
    return failures


class LabelCase(unittest.TestCase):
    """The six reference labels retain exact, case-insensitive glob matching."""

    def test_expansion(self):
        for label, expected in EXPECTED.items():
            with self.subTest(label=label):
                self.assertEqual(case_insensitive_glob(label), expected)

    def test_matching(self):
        for label in EXPECTED:
            pattern = case_insensitive_glob(label)
            mixed = "".join(ch.lower() if i % 2 else ch.upper() for i, ch in enumerate(label))
            for candidate in (label, label.lower(), label.upper(), mixed):
                with self.subTest(label=label, candidate=candidate):
                    self.assertTrue(fnmatch.fnmatchcase(candidate, pattern))
            others = set(EXPECTED) - {label}
            for candidate in (label + "extra", "prefix" + label, "different", *sorted(others)):
                with self.subTest(label=label, rejected=candidate):
                    self.assertFalse(fnmatch.fnmatchcase(candidate, pattern))

    def test_wildcards_and_literal_bracket(self):
        pattern = case_insensitive_glob("npn*G?")
        self.assertTrue(fnmatch.fnmatchcase("NPN13g2", pattern))
        self.assertFalse(fnmatch.fnmatchcase("NPN13g22", pattern))
        self.assertEqual(case_insensitive_glob("[a]"), "[[][Aa]]")
        self.assertTrue(fnmatch.fnmatchcase("[A]", case_insensitive_glob("[a]")))

    def test_deck_patterns(self):
        paths = [ROOT / "ihp_sg13g2.py", *sorted((ROOT / "rule_decks").rglob("*.py"))]
        failures = []
        for path in paths:
            failures.extend(pattern_failures(path.read_text(encoding="utf-8"), str(path)))
        self.assertEqual(failures, [], "\n" + "\n".join(failures))


class PatternScan(unittest.TestCase):
    """The static gate rejects both literal and variable patterns at file:line."""

    def test_rejects_unconverted_patterns(self):
        for method in ("texts", "texts_not"):
            for pattern in ('"npn13G2"', "device_name"):
                with self.subTest(method=method, pattern=pattern):
                    failures = pattern_failures(f"labels.{method}({pattern})", "sample.py")
                    self.assertEqual(len(failures), 1)
                    self.assertTrue(failures[0].startswith("sample.py:1:"))

    def test_accepts_helper_and_no_pattern(self):
        source = '''\
pattern = case_insensitive_glob("npn13G2")
labels.texts(pattern, davinci.as_boxes)
labels.texts_not(case_insensitive_glob(device_name))
labels.texts()
labels.texts_not()
labels.texts(davinci.as_boxes)
same_line = case_insensitive_glob("isolbox"); labels.texts(same_line)
'''
        self.assertEqual(pattern_failures(source, "sample.py"), [])

    def test_rebinding_and_shadowing(self):
        sources = (
            '''\
pattern = case_insensitive_glob("npn13G2")
pattern = "npn13G2"
labels.texts(pattern)
''',
            '''\
pattern = case_insensitive_glob("npn13G2")
def select(pattern):
    return labels.texts(pattern)
''',
        )
        for source in sources:
            with self.subTest(source=source):
                failures = pattern_failures(source, "sample.py")
                self.assertEqual(len(failures), 1)
                self.assertTrue(failures[0].startswith("sample.py:3:"))


if __name__ == "__main__":
    unittest.main()
