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
"""Rule-inventory gate: every rule the DRM lists is live in this deck.

A deck can report `0 disabled, 0 failing` and be called green while
SIMPLY NOT HAVING A RULE AT ALL -- nothing counts a rule that was never
written. This gate closes that hole. It fails when any of these is true:

  E-DISABLED   a rule is switched off (a `# DISABLED(<id>)` fence)
  E-FAILING    a rule failed the regression -- read from a regression
               run's `rule_status_summary.csv`, or the maximal suite's
               `maximal_rule_status.csv` and `maximal_results.csv`
  E-MISSING    a rule in `testing/rule_inventory.csv` has no live block
               in `rule_decks/` -- THE CHECK THAT DID NOT EXIST BEFORE
  E-MAXIMAL    the default-off inventory and generated-structure rule list disagree

    python testing/check_rule_inventory.py
    python testing/check_rule_inventory.py --regression <golden_run_dir> --maximal <maximal_run_dir>

It is STATIC and stdlib-only: it reads the deck's source and the
committed inventory, and runs in a second beside check_rule_style.py.
It never runs a DRC regression -- a full deck run is the DRC workflow's
job, and that workflow already exits non-zero on a failing rule. Give
this gate that run's directory with `--regression` and it will name the
failing rules too. A regression verdict requires --maximal as well: every
maximal-only rule must be DONE, with all committed FAIL rows caught and
PASS rows clean and no stray-marker failures. Without either results
option, E-FAILING is reported as "not checked
here, see the DRC workflow" and does not fail the run.

THE INVENTORY. `testing/rule_inventory.csv` is the reviewed list of the
rules this deck is supposed to implement, parsed ONCE from the document
that defines the deck (the design rule manual, or the upstream KLayout
deck) and committed. CI reads the file; it never re-parses the source.
Its `rule` column is what is matched here. Remake it with the parser
that produced it when the source document changes, and review the diff.
The maximal rules -- the SG13G2 layout rules this deck implements beyond
the main rule set, run only with `run_drc.py --maximal` -- are listed too,
in tables named `maximal_<table>` with a note starting "maximal", taken
from the rule document (SG13G2 Layout Rules Rev. 0.4) with its page.

WHAT COUNTS AS IMPLEMENTED. A rule id is live if a live (unfenced)
statement in `rule_decks/` names it: `logger.info("Executing rule X")`,
`<layer>.output("X", ...)`, or a `rule_name="X"` keyword. Fenced code is
commented out, so the parse never sees it and a disabled rule is missing
as well as disabled. A deck id matches an inventory id when

  * they are equal (case-insensitively), or
  * the deck id is the inventory id plus a per-layer suffix
    (`Pad.fR_M4` or `Pad.fR_{}` implements `Pad.fR`; `Slt.h2_M5_TV1`
    implements `Slt.h2`), or
  * the deck id is an f-string template and the inventory id fits it,
    each `{}` standing for one identifier (`M{}.j` fits `M4.j`;
    `{}_Offgrid` fits `activ_drw_Offgrid`).

KNOWN LIMIT. A templated id claims every inventory id it fits. The gate
cannot see that a port's loop table dropped one layer of the twenty the
upstream loops over -- for that, read the loop. A template with no
literal text at all (`{}`, density.py's shared call site) claims
nothing; the ids it stands for are read off the `rule_name=` keywords
that feed it.

There is NO waiver list. A missing rule is a missing rule; the fix is to
implement it, and until then the gate is red and names it.
"""
from __future__ import annotations

import argparse
import ast
import csv
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
import check_rule_style as style  # noqa: E402  (the same reader the decks are written to)

INVENTORY = HERE / "rule_inventory.csv"
SUMMARY_NAME = "rule_status_summary.csv"
FAILING_BUCKET = "failing"


def maximal_rule_ids(inventory):
    """Return maximal-only ids, retaining any id also listed as a default rule."""
    maximal, default = set(), set()
    for row in inventory:
        target = maximal if row.get("note", "").startswith("maximal") else default
        target.add(row["rule"].strip())
    return maximal - default


def maximal_rule_tables(deck=REPO):
    """Read maximal module names from the entrypoint's default-off call registry."""
    tree = ast.parse((deck / "ihp_sg13g2.py").read_text(encoding="utf-8"))
    return {node.args[0].value for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "_run_maximal" and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)}


def is_maximal_only(rule, table, maximal, default, tables):
    """Identify default-off ids, including old template expansions, preserving default rules."""
    return (rule in maximal or table in tables) and not any(covers(rule, rid) for rid in default)


# --------------------------------------------------------------------------
# what the deck implements


def _kwarg_rule_names(tree):
    """Every `rule_name=<string>` keyword in the module (templated ok)."""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg in ("rule_name", "rule"):
                s = style._const_str(kw.value)
                if s:
                    out.append((s.strip(), node.lineno))
    return out


def live_rule_ids(files):
    """{deck id: [(file, line), ...]} from every live statement."""
    ids = {}

    def add(rid, rel, line):
        """Record deck id `rid` at (file, line) when it is not blank."""
        if rid and rid.strip():
            ids.setdefault(rid.strip(), []).append((rel, line))

    for f in files:
        rel = str(f.relative_to(REPO))
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        except SyntaxError as exc:                # flake8 reports this too
            print(f"{rel}:{exc.lineno}: E-SYNTAX {exc}", file=sys.stderr)
            continue
        for rule, line, emitted in style.rule_blocks(tree):
            add(rule, rel, line)
            for e in emitted:
                add(e, rel, line)
        for s, line in _kwarg_rule_names(tree):
            add(s, rel, line)
        for node in ast.walk(tree):               # .output() outside any block
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "output" and node.args:
                add(style._const_str(node.args[0]), rel, node.lineno)
    return ids


_PLACEHOLDER = "[a-z0-9_]+"


def covers(deck_id: str, inv_id: str) -> bool:
    """Whether the deck id implements the inventory id (see the docstring)."""
    d, r = deck_id.lower(), inv_id.lower()
    if "{}" not in d:
        return d == r or d.startswith(r + "_")
    if not d.replace("{}", "").strip("_"):        # placeholders and nothing else
        return False
    rx = "".join(_PLACEHOLDER if part == "{}" else re.escape(part)
                 for part in re.split(r"(\{\})", d))
    if re.fullmatch(rx, r):
        return True
    head = d.split("{}", 1)[0]                    # `slt.h2_m5_{}` implements slt.h2
    return head.startswith(r + "_")


# --------------------------------------------------------------------------
# the three checks


def read_inventory(path: Path):
    """Read the committed inventory CSV into a list of row dicts; exit when it is missing."""
    if not path.exists():
        raise SystemExit(f"{path}: no inventory -- the gate has nothing to check "
                         f"against, which is the state it exists to prevent")
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows or "rule" not in rows[0]:
        raise SystemExit(f"{path}: needs a `rule` column and at least one row")
    seen = {}
    for r in rows:
        rid = r["rule"].strip()
        if not rid:
            raise SystemExit(f"{path}: a row with an empty rule id")
        if rid in seen:
            raise SystemExit(f"{path}: rule {rid!r} is listed twice")
        seen[rid] = r
    return rows


def check_maximal_cases(inventory, errors):
    """Keep the default-off inventory and generated-structure rule list in agreement."""
    maximal = maximal_rule_ids(inventory)
    cases = HERE / "testcases" / "maximal" / "maximal_rules.csv"
    with cases.open(newline="", encoding="utf-8") as fh:
        tested = {row["rule"] for row in csv.DictReader(line for line in fh if not line.startswith("#"))}
    for rule in sorted(maximal ^ tested):
        where = "inventory" if rule in maximal else "structure list"
        errors.append(("E-MAXIMAL", str(cases.relative_to(REPO)), 0,
                       f"{rule} appears only in the maximal {where}"))


def check_disabled(files, errors):
    """Count the fences, and hand back the ids they hold.

    The ids matter beyond the count: fenced code is commented out, so the
    live-id parse cannot see it and a fenced rule lands in the MISSING set
    too. That is deliberate -- a rule switched off is not being checked --
    but it makes the missing TALLY read as though the deck never had the
    rule. Returning the ids lets the summary say which of the two it is.
    """
    n = 0
    ids = []
    for f in files:
        rel = str(f.relative_to(REPO))
        for ln, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            m = style.FENCE_OPEN_RE.match(line)
            if m:
                n += 1
                ids.append(m.group("id").strip())
                errors.append(("E-DISABLED", rel, ln,
                               f"rule {m.group('id').strip()!r} is switched off: "
                               f"{m.group('why').strip()}"))
    return n, ids


def check_failing(where: Path | None, errors, inventory=None):
    """Read a regression run's summary; None means "not checked here"."""
    if where is None:
        return None
    path = where / SUMMARY_NAME if where.is_dir() else where
    if not path.exists():
        raise SystemExit(f"{path}: no {SUMMARY_NAME} -- was the regression run "
                         f"with --run_dir pointing here? A missing result is "
                         f"not a passing one.")
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise SystemExit(f"{path}: the summary is empty -- nothing was checked, "
                         f"which is not a pass")
    n = 0
    maximal = maximal_rule_ids(inventory or [])
    default = {row["rule"] for row in inventory or [] if row["rule"] not in maximal}
    tables = maximal_rule_tables() if maximal else set()
    for r in rows:
        # Older summaries included default-off rules with no golden testcase.
        # Their verdict comes from the mandatory maximal results check below.
        if is_maximal_only(r.get("rule_name", "").strip(), r.get("table_name", ""),
                           maximal, default, tables):
            continue
        if r.get("bucket", "").strip() == FAILING_BUCKET:
            n += 1
            errors.append(("E-FAILING", str(path.name), 0,
                           f"{r.get('table_name', '?')}/{r.get('rule_name', '?')}: "
                           f"{r.get('rule_status', '')} ({r.get('run_status', '')})"))
    return n


def check_maximal_results(where, inventory, errors):
    """Require DONE and every committed FAIL/PASS expectation in maximal results."""
    maximal = maximal_rule_ids(inventory)
    summary_path = where / "maximal_rule_status.csv" if where.is_dir() else where
    results_path = summary_path.with_name("maximal_results.csv")
    tables = {}
    for path, columns in ((summary_path, {"rule", "status"}),
                          (results_path, {"gds", "structure", "rule", "expect", "result"})):
        if not path.is_file():
            raise SystemExit(f"{path}: missing maximal results -- a missing result is not a pass")
        with path.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if not columns <= set(reader.fieldnames or []):
                raise SystemExit(f"{path}: needs columns {', '.join(sorted(columns))}")
            tables[path] = list(reader)

    statuses = {}
    for row in tables[summary_path]:
        statuses.setdefault(row["rule"], []).append(row["status"])
    expected = {rule: Counter() for rule in maximal}
    for path in sorted((HERE / "testcases" / "maximal").glob("maximal_*.csv")):
        with path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(line for line in fh if not line.startswith("#")):
                rule = row.get("rule")
                if rule in maximal and row.get("expect") in ("FAIL", "PASS"):
                    expected[rule][(path.stem, row["structure"], row["expect"])] += 1

    actual = {rule: Counter() for rule in maximal}
    bad = set()
    for row in tables[results_path]:
        rule = row["rule"]
        valid = {"FAIL": "caught", "PASS": "clean"}.get(row["expect"])
        if rule in maximal:
            actual[rule][(row["gds"], row["structure"], row["expect"])] += 1
            if valid is None or row["result"] != valid:
                bad.add(rule)
        elif valid is None or row["result"] != valid:
            errors.append(("E-FAILING", results_path.name, 0,
                           f"{rule}: {row['result']} in {row['gds']}"))
    failing = 0
    for rule in sorted(maximal):
        if (statuses.get(rule) != ["DONE"] or rule in bad
                or not expected[rule] or actual[rule] != expected[rule]):
            failing += 1
            errors.append(("E-FAILING", summary_path.name, 0,
                           f"{rule}: requires one DONE status and all FAIL rows caught / "
                           "PASS rows clean, with no missing, extra or failing rows"))
    print(f"maximal results: {len(maximal) - failing} DONE, {failing} failing")
    return failing


def check_missing(inventory, live, errors):
    """Find the inventory rules no live deck id implements.

    Parameters
    ----------
    inventory : list of dict
        The inventory rows (`read_inventory`).
    live : dict
        Live deck ids -> their (file, line) places (`live_rule_ids`).
    errors : list
        Receives one E-MISSING finding per missing rule, or per upstream
        template whose every expansion is missing.

    Returns
    -------
    (list of dict, list of str)
        The missing rows, and the deck ids no inventory rule claims.
    """
    deck_ids = list(live)
    missing = []
    claimed = set()
    groups = {}                                   # one line per upstream template
    for n, row in enumerate(inventory, 2):       # line 1 is the header
        rid = row["rule"].strip()
        hits = [d for d in deck_ids if covers(d, rid)]
        if hits:
            claimed.update(hits)
            continue
        missing.append(row)
        src = row.get("source_id", "").strip()
        key = (row.get("table", "?"), src if "#{" in src else rid)
        groups.setdefault(key, (n, row, []))[2].append(rid)
    inv = str(INVENTORY.relative_to(REPO))
    for (table, key), (n, row, rids) in groups.items():
        note = row.get("note", "").strip()
        desc = row.get("description", "").strip()
        if len(rids) == 1:
            what = f"{table}/{rids[0]} is in the inventory and not in the deck"
        else:
            # an upstream loop expands to many ids; the deck's answer to a
            # loop is one templated block, so its absence is ONE finding
            # that still counts every rule it stands for
            shown = ", ".join(rids[:3]) + (", ..." if len(rids) > 3 else "")
            what = (f"{table}/{key} stands for {len(rids)} rules "
                    f"({shown}) and none is in the deck")
        errors.append(("E-MISSING", inv, n,
                       f"{what}: {desc}" + (f"  [{note}]" if note else "")))
    extras = sorted(d for d in deck_ids if d not in claimed)
    return missing, extras


def main(argv=None):
    """Run the inventory gate; print the findings; return the exit status (0 green, 1 red)."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inventory", type=Path, default=INVENTORY,
                    help=f"the committed inventory (default: {INVENTORY.name})")
    ap.add_argument("--regression", type=Path, default=None, metavar="RUN_DIR",
                    help=f"a run_regression.py run directory (or its "
                         f"{SUMMARY_NAME}); failing rules in it fail this gate")
    ap.add_argument("--quiet-extras", action="store_true",
                    help="do not list deck ids the inventory does not know")
    ap.add_argument("--maximal", type=Path, default=None, metavar="RUN_DIR",
                    help="a run_maximal.py run directory (or maximal_rule_status.csv); "
                         "required with --regression when the inventory has maximal rules")
    ap.add_argument("--run-only", action="store_true",
                    help="fail on FAILING rules only, deferring DISABLED and "
                         "MISSING to style.yml: asks whether THIS RUN's rules "
                         "passed. The DRC workflow no longer uses it -- it "
                         "runs the full gate (2026-10-19)")
    args = ap.parse_args(argv)

    files = sorted(p for p in (REPO / "rule_decks").rglob("*.py")
                   if "__pycache__" not in p.parts)
    inventory = read_inventory(args.inventory)
    maximal = maximal_rule_ids(inventory)
    if args.regression is not None and maximal and args.maximal is None:
        ap.error("--regression requires --maximal results for the maximal-only rules")
    live = live_rule_ids(files)

    errors = []
    if args.inventory == INVENTORY:
        check_maximal_cases(inventory, errors)
    disabled, disabled_ids = check_disabled(files, errors)
    failing = check_failing(args.regression, errors, inventory)
    if args.maximal is not None:
        maximal_failing = check_maximal_results(args.maximal, inventory, errors)
        failing = (failing or 0) + maximal_failing
    missing, extras = check_missing(inventory, live, errors)

    if extras and not args.quiet_extras:
        print(f"{len(extras)} deck id(s) the inventory does not list "
              f"(information, never a failure):")
        for e in extras:
            where = ", ".join(f"{p}:{n}" for p, n in dict.fromkeys(live[e]))
            print(f"  {e}  ({where})")
    # THE SPLIT, and it was paid for. A deck run answers ONE question: did
    # the rules this deck HAS pass? Whether a rule is FENCED, or MISSING from
    # the DRM's list, is static -- `style.yml` asks both on every push and
    # needs no deck run to do it. Folding them in here turned the DRC check
    # red for every deck at once, and that cost the engine its only
    # signal for "did my change break a deck": the answer became `failure`
    # whatever the rules did. It hid a real fix on the day it landed -- IHP's
    # deck went to 245 passing / 0 failing and the check still said failure,
    # on one fenced rule expanded to 193 ids.
    # The findings are still COUNTED and PRINTED; they just do not fail here.
    # SINCE 2026-10-19 the DRC workflow runs WITHOUT this flag: nothing ran
    # style.yml then, so the static half was checked nowhere, and every deck
    # is clean on it now. The flag stays for a by-hand run that wants the
    # run's own verdict alone.
    if args.run_only:
        static = [e for e in errors if e[0] in ("E-MISSING", "E-DISABLED")]
        errors = [e for e in errors if e[0] not in ("E-MISSING", "E-DISABLED")]
        if static:
            print(f"{len(static)} static finding(s) NOT checked here "
                  f"(--run-only); style.yml fails on them", file=sys.stderr)
    for code, path, line, msg in errors:
        print(f"{path}:{line}: {code} {msg}", file=sys.stderr)

    failing_txt = ("not checked here -- testing/run_regression.py checks them "
                   "and fails on one" if failing is None else str(failing))
    # A FENCED rule is in the deck; it is just switched off. It counts as
    # missing (it is not being checked) but saying so without saying which
    # reads as "the deck never had it" -- and one fenced templated rule can
    # stand for hundreds of inventory ids, which makes the bare number alarming
    # and wrong in spirit. Split it out; do not change what counts.
    fenced_missing = sum(1 for row in missing
                         if any(covers(d, row["rule"].strip())
                                for d in disabled_ids))
    missing_txt = str(len(missing))
    if fenced_missing:
        missing_txt += (f" ({fenced_missing} of them implemented but FENCED, "
                        f"{len(missing) - fenced_missing} genuinely absent)")
    print(f"\n{len(inventory)} inventory rules, {len(live)} live deck ids in "
          f"{len(files)} modules; disabled {disabled}, failing {failing_txt}, "
          f"missing {missing_txt}")
    # The maximal rules (rule_decks/maximal/) are inventory rules like the
    # others -- each must be live -- but a run checks them only with
    # --maximal; their rows carry a note starting "maximal".
    maximal = sum(1 for row in inventory if row.get("note", "").startswith("maximal"))
    if maximal:
        print(f"of them {maximal} maximal rules, off by default (run_drc.py --maximal)")
        print(f"{len(inventory) - maximal} default rules")
    if errors:
        print(f"{len(errors)} finding(s): the gate is RED", file=sys.stderr)
        return 1
    print("the gate is green")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
