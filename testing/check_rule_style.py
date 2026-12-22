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
"""Rule-deck style gate.

flake8 says whether the deck is valid Python. This says whether it is a
RULE DECK: that every rule names itself the same way in all three places
it is named, that no rule is defined twice, and that every rule switched
off carries a marker saying which engine command switched it off.

It is deliberately narrow. Only conventions that the decks actually hold
to today are ERRORS; a convention the decks follow most but not all of
the time is a WARNING, printed with its count, never silently dropped.
Conventions that cannot be stated precisely enough to check are listed in
NOT ENFORCED below rather than approximated -- an approximate gate that
fires on correct code teaches people to ignore it.

    python testing/check_rule_style.py                 # errors fail
    python testing/check_rule_style.py --strict        # warnings fail too
    python testing/check_rule_style.py --max-warnings N  # and no more than N

`--max-warnings` is the RATCHET the CI uses: the gate is set to exactly
the number of warnings the deck carries, so the count can fall and
cannot rise. Lower it when you fix some. Raising it is a decision
someone has to write down, not a way past a red light. No warning is
defined today, so the ratchet stands at 0.

WHAT IS ENFORCED (an error; the run fails)

  E-FENCE-OPEN     `# DISABLED(<id>): ...` with no `# END DISABLED(<id>)`
  E-FENCE-CLOSE    `# END DISABLED(<id>)` with no opener, or a mismatched id
  E-FENCE-LIVE     a line inside a fence that is not a comment
  E-FENCE-REASON   a fence marker naming no command, or no campaign group.
                   `needs a decision: <question> -- <text>` is the one
                   other accepted form, for a fence held by an open
                   question rather than by a missing command
  E-FENCE-ID       the fenced `logger.info("Executing rule X")` disagrees
                   with the id on the fence
  E-DEP-OPEN       a `# DISABLED-DEP:` marker with no `# END DISABLED-DEP`
  E-DEP-CLOSE      an `# END DISABLED-DEP` that closes nothing
  E-DEP-LIVE       a line inside a dependency marker that is not a comment
  E-DEP-EMPTY      a dependency marker fencing nothing
  E-RULE-ID        `logger.info("Executing rule X")` and the `.output("Y",...)`
                   that closes the block disagree
  E-RULE-HEADER    a live rule block with no rule header above it: walking
                   up from `Executing rule X`, the nearest header must come
                   before any `end of rule` marker, name X, and be the full
                   banner -- a full-width dash line, `# Rule <id>`, the
                   description lines, a closing full-width dash line
  E-RULE-END       no `end of rule <id>` marker after the block before the
                   next rule header, at the header's indent, or the block
                   closes first; the marker must name the header's id
  E-DUPLICATE      two live blocks execute the same rule id
  E-RUN-KWARGS     a rule module's `run` takes a positional parameter
  E-STAR-IMPORT    `from ... import *` anywhere in rule_decks

WHAT IS WARNED (printed, and fails only under --strict)

  nothing today. The machinery stays for the next convention that the
  decks follow most but not all of the time.

THE RULE BANNER (what E-RULE-HEADER and E-RULE-END read)

  Every rule starts with a header and ends with a marker, both ending at
  column 100 whatever the indent, so a reader sees where a rule starts and
  where it stops:

    # ----------------------------------------------------------------- (to 100)
    # Rule M4.a
    # Min. Metal4 width is 0.20 um
    # ----------------------------------------------------------------- (to 100)
    logger.info("Executing rule M4.a")
    ...
    # ------------------------------------------------- end of rule M4.a (to 100)

  A rule block opens with `logger.info("Executing rule X")`, or with the
  short `logger.info("Executing X")` (X one token) that the antenna
  table's per-layer loops log; `Executing rules A and B` labels a group,
  not a rule. The header stands above the rule's first statement: the
  `Executing` line, the `if rule_selected(...)` guard around it, the loop
  that runs it per layer, or the derivations only that rule reads. The
  marker follows the rule's last statement, at the header's indent. A
  parameterised rule may name its family (`Slt.a` for `Slt.a_{}`,
  `Pin.{}`); a header naming another rule is a `comment_id` waiver. Code
  that belongs to no single rule sits between the markers, under its own
  comment. A fenced `DISABLED(<id>)` rule keeps its header and marker
  OUTSIDE the fence.

NOT ENFORCED, and why

  * Per-rule variable naming (`m11_l1`, `m1_a_l`, `afil_c_l`). The two
    PDK families use different schemes and neither is followed
    throughout; there is no predicate that accepts both and rejects a
    genuine mistake.
  * `.output()` descriptions repeating the rule id. True for most rules
    and false for a whole family of them (GF180's geom.py emits
    `comp_OFFGRID` described as `OFFGRID : ...`), so it cannot be an
    error, and as a warning it would be 200 lines of noise.
  * Table banners (`# ===` / title / `# ===`). They are written to the
    same width as the rule headers, but a module may hold one table, a
    helper, or none, and nothing in the syntax says which, so a missing
    table banner cannot be told from a module that needs none.
  * "Layers come from rule_decks.layers_def". Real, but rule modules also
    legitimately import from rule_decks.perf_logging, .logging_utils and
    .geometry.layer_scope, and nothing in the syntax says which names are
    layers.

Waivers live in `testing/rule_style_waivers.json` beside this file. Each
one names the rule and says why, and the file is checked for waivers that
no longer apply -- a waiver that has stopped being needed is itself an
error, so the list cannot rot.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
WAIVERS = HERE / "rule_style_waivers.json"

# A rule opens with `Executing rule <id>`, or with the short `Executing <id>` (one
# token) that the antenna table's per-layer loops log; `Executing rules A and B`
# labels a group of rules, not a rule.
EXEC_RE = re.compile(r"^Executing rule (.+)$|^Executing (?!rules?\b)(\S+)$")
# The rule banner: header and end marker both end at column BANNER_WIDTH.
BANNER_WIDTH = 100
DASH_LINE_RE = re.compile(r"^(?P<ind>\s*)# -+$")
HEADER_ID_RE = re.compile(r"^(?P<ind>\s*)# Rule (?P<id>\S.*?)\s*$")
END_MARK_RE = re.compile(r"^(?P<ind>\s*)# -+ end of rule (?P<id>\S.*?)\s*$")
FENCE_OPEN_RE = re.compile(r"^(\s*)#\s*DISABLED\((?P<id>[^)]+)\):\s*(?P<why>.*)$")
FENCE_CLOSE_RE = re.compile(r"^(\s*)#\s*END DISABLED\((?P<id>[^)]+)\)\s*$")
DEP_RE = re.compile(r"^(\s*)#\s*DISABLED-DEP:\s*(?P<why>.+)$")
DEP_END_RE = re.compile(r"^(\s*)#\s*END DISABLED-DEP\s*$")
NEEDS_RE = re.compile(r"\bneeds\s+(?P<list>.+?)\s+--")
# A fence whose blocker is NOT a missing command. The campaign assumed
# every fence waits on one, and while that was true the grammar above was
# the whole story. It stopped being true once the command set landed: a
# rule can still be unrunnable because a question about what it MEANS has
# no answer yet, and saying so is more useful than naming a command that
# is present. Spelled `needs a decision: <the question> -- ...` so it is
# as greppable as a command name and cannot be written by accident. Only
# the marker's FIRST line is read here, and these reasons routinely wrap,
# so the phrase alone is the signal -- no closing `--` is required.
DECISION_RE = re.compile(r"\bneeds\s+a\s+decision:")
CMD_RE = re.compile(r"(?P<cmd>[A-Za-z_][\w\[\]]*)\s*\[group\s*(?P<group>\d+|\?)\]")
FENCED_EXEC_RE = re.compile(r'^\s*#\s*logger\.info\(\s*f?["\']Executing (?:rule )?(?!rules?\b)([^"\']+)')


# --------------------------------------------------------------------------
# the same rule-block reader the decks are written to


def _const_str(node):
    """The text of a string constant or f-string node (``{}`` per field), or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out = []
        for v in node.values:
            out.append(v.value if isinstance(v, ast.Constant)
                       and isinstance(v.value, str) else "{}")
        return "".join(out)
    return None


def _exec_rule_id(stmt):
    """The rule id of a ``logger.info/debug("Executing rule ...")`` statement, or None."""
    if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
        return None
    call = stmt.value
    f = call.func
    if not isinstance(f, ast.Attribute) or f.attr not in ("info", "debug"):
        return None
    if not isinstance(f.value, ast.Name) or f.value.id != "logger":
        return None
    if not call.args:
        return None
    s = _const_str(call.args[0])
    if s is None:
        return None
    m = EXEC_RE.match(s.strip())
    return (m.group(1) or m.group(2)).strip() if m else None


def _output_ids(node):
    """The literal rule ids of every ``.output(...)`` call under `node`, in walk order."""
    ids = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and n.func.attr == "output" and n.args:
            s = _const_str(n.args[0])
            if s is not None:
                ids.append(s)
    return ids


def _suites(tree):
    """Every statement list (body, else, finally) in `tree`, outermost first."""
    out = []

    def walk(node):
        """Collect the statement lists of `node` and recurse into their statements."""
        for name in ("body", "orelse", "finalbody"):
            body = getattr(node, name, None)
            if isinstance(body, list) and body and isinstance(body[0], ast.stmt):
                out.append(body)
                for st in body:
                    walk(st)
        for h in getattr(node, "handlers", []) or []:
            out.append(h.body)
            for st in h.body:
                walk(st)

    walk(tree)
    return out


def rule_blocks(tree):
    """Every live rule block: (id, first line, ids it emits)."""
    found = []
    for body in _suites(tree):
        starts = [i for i, st in enumerate(body) if _exec_rule_id(st)]
        for n, i in enumerate(starts):
            rule = _exec_rule_id(body[i])
            limit = starts[n + 1] if n + 1 < len(starts) else len(body)
            emitted = []
            for j in range(i, limit):
                emitted += _output_ids(body[j])
            found.append((rule, body[i].lineno, emitted))
    return found


# --------------------------------------------------------------------------


def template_match(pattern: str, other: str) -> bool:
    """Whether `other` is the same rule id as the template `pattern`.

    A parameterised rule is logged with Python's own placeholder --
    `M{}.a` -- while the comment above it keeps the upstream spelling of
    the same rule, `Mn.a`. They name one rule, so `{}` matches anything.
    """
    if pattern.lower() == other.lower():
        return True
    if "{}" not in pattern:
        return False
    rx = "".join(".*" if part == "{}" else re.escape(part)
                 for part in re.split(r"(\{\})", pattern))
    return re.fullmatch(rx, other, re.I) is not None


def header_names(rule, header_id):
    """Whether a `# Rule <header_id>` header names the executed `rule`.

    The same id, the same id up to a ``{}`` placeholder, or the family of
    a parameterised rule (`Slt.a` heading the loop that runs `Slt.a_{}`).
    """
    if template_match(rule, header_id) or template_match(header_id, rule):
        return True
    return rule.lower().startswith(header_id.lower() + "_")


def _header_at(lines, i):
    """The `# Rule <id>` match when 0-based line `i` is a header's id line, else None.

    An id line is one directly under a dash line of the same indent.
    """
    m = HEADER_ID_RE.match(lines[i])
    if not m or i == 0:
        return None
    d = DASH_LINE_RE.match(lines[i - 1])
    if not d or d.group("ind") != m.group("ind"):
        return None
    return m


def _full_width(line):
    """Whether a banner line ends exactly at column BANNER_WIDTH."""
    return len(line.rstrip()) == BANNER_WIDTH


def check_banner(rel, lines, rule, line, rep, waivers):
    """E-RULE-HEADER and E-RULE-END for the rule block starting at 1-based `line`.

    Parameters
    ----------
    rel : str
        The module, as reported.
    lines : list of str
        Its source lines.
    rule : str
        The id the block executes.
    line : int
        The block's `Executing rule` line.
    rep : Report
        Findings are recorded here; a `comment_id` waiver used is marked.
    waivers : dict
        The style waivers (rule_style_waivers.json).
    """
    # the header: the nearest one above, with no end marker in between
    exec_indent = len(lines[line - 1]) - len(lines[line - 1].lstrip())
    at, head = None, None
    for i in range(line - 2, -1, -1):
        if END_MARK_RE.match(lines[i]):
            break
        m = _header_at(lines, i)
        if m and len(m.group("ind")) <= exec_indent:
            at, head = i, m
            break
    if head is None:
        rep.error("E-RULE-HEADER", rel, line,
                  f"rule {rule!r} has no `# Rule {rule}` header above it")
        return
    hid, indent = head.group("id"), head.group("ind")
    if not header_names(rule, hid):
        key = f"{rel}:{rule}"
        if key in waivers.get("comment_id", {}):
            rep.used_waivers.add(("comment_id", key))
        else:
            rep.error("E-RULE-HEADER", rel, at + 1,
                      f"header names {hid!r}, block executes {rule!r}")
    close = at + 1
    while close < len(lines) and lines[close].lstrip().startswith("#") \
            and not DASH_LINE_RE.match(lines[close]):
        close += 1
    if not (_full_width(lines[at - 1]) and close < len(lines)
            and DASH_LINE_RE.match(lines[close])
            and DASH_LINE_RE.match(lines[close]).group("ind") == indent
            and _full_width(lines[close])):
        rep.error("E-RULE-HEADER", rel, at + 1,
                  f"header of {hid!r} is not a full-width banner (dash lines "
                  f"to column {BANNER_WIDTH} above and below it)")
    # the end marker: after the block, before the next header, at the header's indent
    for j in range(line, len(lines)):
        text = lines[j]
        end = END_MARK_RE.match(text)
        if end:
            if end.group("ind") != indent or end.group("id") != hid \
                    or not _full_width(text):
                rep.error("E-RULE-END", rel, j + 1,
                          f"`end of rule {end.group('id')}` does not close "
                          f"the header of {hid!r} (same id, same indent, "
                          f"to column {BANNER_WIDTH})")
            return
        if _header_at(lines, j):
            rep.error("E-RULE-END", rel, line,
                      f"rule {hid!r} has no `end of rule {hid}` marker before "
                      f"the next rule header (line {j + 1})")
            return
        stripped = text.lstrip()
        if stripped and not stripped.startswith("#") \
                and len(text) - len(stripped) < len(indent):
            rep.error("E-RULE-END", rel, line,
                      f"rule {hid!r} has no `end of rule {hid}` marker before "
                      f"its block closes (line {j + 1})")
            return
    rep.error("E-RULE-END", rel, line,
              f"rule {hid!r} has no `end of rule {hid}` marker")


class Report:
    """The gate's findings: errors, warnings, and the waivers that were used."""

    def __init__(self):
        """Start with no finding."""
        self.errors = []
        self.warnings = []
        self.used_waivers = set()

    def error(self, code, path, line, msg):
        """Record an error (`code`, file, line, message); errors fail the gate."""
        self.errors.append((code, path, line, msg))

    def warn(self, code, path, line, msg):
        """Record a warning; it fails the gate only under --strict or --max-warnings."""
        self.warnings.append((code, path, line, msg))


def check_fences(path: Path, lines, rep: Report):
    """The DISABLED fences: paired, comment-only, and reasoned."""
    stack = []
    for n, line in enumerate(lines, 1):
        m = FENCE_OPEN_RE.match(line)
        if m:
            rid = m.group("id").strip()
            why = m.group("why")
            needs = NEEDS_RE.search(why)
            cmds = CMD_RE.findall(needs.group("list")) if needs else []
            if DECISION_RE.search(why):
                pass                      # blocked by an open question
            elif not cmds:
                rep.error("E-FENCE-REASON", path, n,
                          f"fence for {rid!r} names no blocking command "
                          f"with a campaign group: {why!r}")
            elif any(g == "?" for _, g in cmds):
                rep.error("E-FENCE-REASON", path, n,
                          f"fence for {rid!r} has a command with no group")
            stack.append((rid, n, m.group(1), []))
            continue
        m = FENCE_CLOSE_RE.match(line)
        if m:
            rid = m.group("id").strip()
            if not stack:
                rep.error("E-FENCE-CLOSE", path, n,
                          f"`END DISABLED({rid})` closes nothing")
                continue
            open_id, open_n, indent, body = stack.pop()
            if open_id != rid:
                rep.error("E-FENCE-CLOSE", path, n,
                          f"fence opened at line {open_n} as {open_id!r} "
                          f"is closed as {rid!r}")
            inner = [FENCED_EXEC_RE.match(b) for b in body]
            inner = [i.group(1) for i in inner if i]
            if inner and not template_match(open_id, inner[0]) \
                    and not template_match(inner[0], open_id):
                rep.error("E-FENCE-ID", path, open_n,
                          f"fence says {open_id!r}, the rule inside says "
                          f"{inner[0]!r}")
            continue
        if stack:
            stack[-1][3].append(line)
            if line.strip() and not line.strip().startswith("#"):
                rep.error("E-FENCE-LIVE", path, n,
                          f"live code inside the {stack[-1][0]!r} fence: "
                          f"{line.strip()[:60]!r}")
    for rid, n, _, _ in stack:
        rep.error("E-FENCE-OPEN", path, n,
                  f"fence for {rid!r} is never closed")

    # The dependency markers pair the same way the rule fences do, so
    # what one covers is written down rather than inferred from "the
    # comments below it" -- which is ambiguous the moment the next line
    # is itself a comment, and the next line very often is.
    open_at = None
    body = 0
    for n, line in enumerate(lines, 1):
        if DEP_RE.match(line):
            if open_at is not None:
                rep.error("E-DEP-OPEN", path, open_at,
                          "DISABLED-DEP marker is never closed")
            open_at, body = n, 0
            continue
        if DEP_END_RE.match(line):
            if open_at is None:
                rep.error("E-DEP-CLOSE", path, n,
                          "`END DISABLED-DEP` closes nothing")
            elif body == 0:
                rep.error("E-DEP-EMPTY", path, open_at,
                          "DISABLED-DEP marker fences nothing")
            open_at = None
            continue
        if open_at is not None:
            if line.strip() and not line.strip().startswith("#"):
                rep.error("E-DEP-LIVE", path, n,
                          f"live code inside a DISABLED-DEP marker: "
                          f"{line.strip()[:60]!r}")
            elif line.strip():
                body += 1
    if open_at is not None:
        rep.error("E-DEP-OPEN", path, open_at,
                  "DISABLED-DEP marker is never closed")


def check_module(path: Path, rel: str, rep: Report, waivers, seen):
    """Check one rule module's fences and rule blocks.

    Parameters
    ----------
    path : Path
        The module.
    rel : str
        Its path as reported.
    rep : Report
        Receives the findings.
    waivers : dict
        The style waivers (rule_style_waivers.json).
    seen : dict
        Rule ids met so far across modules, for duplicate detection.
    """
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines()
    check_fences(rel, lines, rep)
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as exc:                       # flake8 says this too
        rep.error("E-SYNTAX", rel, exc.lineno or 1, str(exc))
        return

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name == "*"
                                                    for a in node.names):
            rep.error("E-STAR-IMPORT", rel, node.lineno,
                      f"`from {node.module} import *` hides what a rule uses")
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == "run":
            bad = [a.arg for a in node.args.posonlyargs + node.args.args]
            if bad:
                rep.error("E-RUN-KWARGS", rel, node.lineno,
                          f"run() takes positional parameter(s) {bad}; every "
                          f"deck's run is keyword-only")

    for rule, line, emitted in rule_blocks(tree):
        seen[rule].append((rel, line))
        if emitted and not any(template_match(rule, e) for e in emitted):
            key = f"{rel}:{rule}"
            if key in waivers.get("rule_id", {}):
                rep.used_waivers.add(("rule_id", key))
            else:
                rep.error("E-RULE-ID", rel, line,
                          f"block executes {rule!r} but emits {emitted!r}")
        check_banner(rel, lines, rule, line, rep, waivers)


def main(argv=None):
    """Run the gate over `argv`'s paths (default rule_decks/); print the findings; return the exit status."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", default=None,
                    help="files or directories (default: rule_decks/)")
    ap.add_argument("--strict", action="store_true",
                    help="warnings fail the run as well")
    ap.add_argument("--max-warnings", type=int, default=None, metavar="N",
                    help="fail if more than N warnings (the CI ratchet)")
    args = ap.parse_args(argv)

    waivers = json.loads(WAIVERS.read_text()) if WAIVERS.exists() else {}
    targets = [Path(p) for p in args.paths] if args.paths \
        else [REPO / "rule_decks"]
    files = []
    for t in targets:
        files += sorted(t.rglob("*.py")) if t.is_dir() else [t]
    files = [f for f in files if "__pycache__" not in f.parts]

    rep = Report()
    seen = defaultdict(list)
    for f in files:
        try:
            rel = str(f.resolve().relative_to(REPO))
        except ValueError:
            rel = str(f)
        check_module(f, rel, rep, waivers, seen)

    for rule, at in sorted(seen.items()):
        if len(at) > 1 and rule in waivers.get("duplicate", {}):
            rep.used_waivers.add(("duplicate", rule))
        elif len(at) > 1:
            where = ", ".join(f"{p}:{n}" for p, n in at)
            rep.error("E-DUPLICATE", at[0][0], at[0][1],
                      f"rule {rule!r} is executed by {len(at)} blocks: {where}")

    for kind, entries in waivers.items():
        if kind.startswith("_"):          # `_README` and friends are prose
            continue
        for key in entries:
            if (kind, key) not in rep.used_waivers:
                rep.error("E-STALE-WAIVER", str(WAIVERS.name), 0,
                          f"{kind} waiver {key!r} is no longer needed -- "
                          f"delete it")

    for code, path, line, msg in sorted(rep.warnings):
        print(f"{path}:{line}: {code} {msg}")
    for code, path, line, msg in sorted(rep.errors):
        print(f"{path}:{line}: {code} {msg}", file=sys.stderr)

    fenced = sum(1 for f in files
                 for ln in f.read_text(encoding="utf-8").splitlines()
                 if FENCE_OPEN_RE.match(ln))
    print(f"\n{len(files)} modules, {len(seen)} live rules, {fenced} disabled; "
          f"{len(rep.errors)} error(s), {len(rep.warnings)} warning(s)")
    if rep.errors:
        return 1
    if rep.warnings and args.strict:
        print("--strict: warnings are failures", file=sys.stderr)
        return 1
    if args.max_warnings is not None and len(rep.warnings) > args.max_warnings:
        print(f"{len(rep.warnings)} warnings, and the ratchet is set to "
              f"{args.max_warnings}. Fix the new one, or raise the number in "
              f"the workflow with a written reason -- do not raise it to get "
              f"green.", file=sys.stderr)
        return 1
    if args.max_warnings is not None and len(rep.warnings) < args.max_warnings:
        print(f"the ratchet is set to {args.max_warnings} and there are now "
              f"{len(rep.warnings)}; lower it in the workflow.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
