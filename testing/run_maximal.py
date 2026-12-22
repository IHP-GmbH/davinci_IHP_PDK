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

"""Check the maximal rules (--maximal, off by default) on their test structures.

The structures in testcases/maximal/ were drawn from the rule wording of the SG13G2 layout rules
(Rev. 0.4) alone, one GDS per section group, and each GDS has a CSV of expectations written before
any rule code was seen. For every GDS this runs the deck twice -- with --maximal and without -- and
checks, by where the markers lie (never by how many there are):

1. every FAIL row: a marker of its rule interacts with the row's box;
2. every PASS row: no marker of its rule interacts with the structure;
3. no maximal-rule marker lies on a structure that expects neither a FAIL nor a tolerated (MAY)
   marker of that rule (UNEXPECTED), and none lies outside every structure (OUTSIDE);
4. without --maximal, no maximal rule id appears in the report at all (OFF_LEAK).

A rule is DONE when all of its rows hold and it has no UNEXPECTED, OUTSIDE or OFF_LEAK marker.

usage: run_maximal.py [--run_dir=<dir>] [--gds=<name>]... [--jobs=<n>] [--max_threads=<n>]
                      [--table_jobs=<n>] [--max_memory_gb=<gib>]
                      [--grade_only] [--no_off]
"""

from __future__ import annotations

import argparse
import csv
import glob
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __package__:
    from . import report_attempt
else:
    import report_attempt

TESTING = Path(__file__).resolve().parent
DECK = TESTING.parent
CASES = TESTING / "testcases" / "maximal"
EPS = 1e-6  # um; a marker touching a box counts as interacting with it


# ---------------------------------------------------------------------------------------------
# expectations
# ---------------------------------------------------------------------------------------------


def read_rule_list() -> list[str]:
    """The maximal rule ids, in the order of testcases/maximal/maximal_rules.csv."""
    with open(CASES / "maximal_rules.csv") as fh:
        return [row["rule"] for row in csv.DictReader(r for r in fh if not r.startswith("#"))]


def read_expectations(csv_path: Path) -> tuple[dict, list]:
    """Read one expectation file. Returns ({structure: extent box}, [rows]); a row is a dict with
    structure, rule, expect (FAIL / PASS / MAY), box (x0, y0, x1, y1) and note."""
    extents, rows = {}, []
    with open(csv_path) as fh:
        for row in csv.DictReader(r for r in fh if not r.startswith("#")):
            box = tuple(float(row[k]) for k in ("x0", "y0", "x1", "y1"))
            if row["expect"] == "EXTENT":
                extents[row["structure"]] = box
            else:
                rows.append({"structure": row["structure"], "rule": row["rule"], "expect": row["expect"],
                             "box": box, "note": row["note"]})
    return extents, rows


# ---------------------------------------------------------------------------------------------
# report reading: markers in top-cell coordinates
# ---------------------------------------------------------------------------------------------

_NUM_PAIR = re.compile(r"(-?[0-9.]+(?:[eE][-+]?[0-9]+)?),(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)")
_ROT = {"r0": (1, 0, 0, 1), "r90": (0, -1, 1, 0), "r180": (-1, 0, 0, -1), "r270": (0, 1, -1, 0),
        "m0": (1, 0, 0, -1), "m45": (0, 1, 1, 0), "m90": (-1, 0, 0, 1), "m135": (0, -1, -1, 0)}


def _parse_trans(text: str):
    """'r90 *1 x,y' -> (a, b, c, d, mag, dx, dy): p' = mag * M p + (dx, dy), M = [[a, b], [c, d]]."""
    parts = text.split()
    rot = _ROT.get(parts[0], (1, 0, 0, 1)) if parts else (1, 0, 0, 1)
    mag = float(parts[1][1:]) if len(parts) > 1 and parts[1].startswith("*") else 1.0
    m = _NUM_PAIR.search(text)
    dx, dy = (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)
    return (*rot, mag, dx, dy)


def _apply(t, pts):
    a, b, c, d, mag, dx, dy = t
    return [(mag * (a * x + b * y) + dx, mag * (c * x + d * y) + dy) for x, y in pts]


def _strip(name: str) -> str:
    name = (name or "").strip()
    return name[1:-1] if len(name) > 1 and name[0] == name[-1] == "'" else name


def read_markers(report: Path) -> tuple[set, list]:
    """Return (the category names the report declares, [(rule, kind, points)]) with every marker in the
    report's top-cell coordinates. kind: 'area' (a polygon / box / edge pair, the region it spans) or
    'line' (an edge or a point)."""
    root = ET.parse(report).getroot()
    categories = set()
    cats = root.find("categories")

    def walk(node, prefix):
        for cat in node.findall("category"):
            name = _strip(cat.findtext("name"))
            full = f"{prefix}.{name}" if prefix else name
            categories.add(full)
            sub = cat.find("categories")
            if sub is not None:
                walk(sub, full)
    if cats is not None:
        walk(cats, "")
    top = _strip(root.findtext("top-cell"))
    refs = {}
    cells = root.find("cells")
    if cells is not None:
        for cell in cells.findall("cell"):
            name = _strip(cell.findtext("name"))
            r = cell.find("references/ref")
            if r is not None:
                refs[name] = (_strip(r.findtext("parent")), _parse_trans(r.findtext("trans") or ""))

    def to_top(cell, pts):
        seen = 0
        while cell != top and cell in refs and seen < 64:
            parent, t = refs[cell]
            pts = _apply(t, pts)
            cell, seen = parent, seen + 1
        return pts

    markers = []
    items = root.find("items")
    for item in (items.findall("item") if items is not None else []):
        rule = _strip(item.findtext("category"))
        cell = _strip(item.findtext("cell"))
        for value in item.findall("values/value"):
            text = value.text or ""
            kind_name, _, body = text.partition(":")
            kind_name = kind_name.strip()
            if kind_name == "polygon":
                body = body.split("/")[0]           # the hull; a hole cannot move a marker off a box
            pts = [(float(x), float(y)) for x, y in _NUM_PAIR.findall(body)]
            if not pts:
                continue
            if kind_name == "box" and len(pts) == 2:
                (x0, y0), (x1, y1) = pts
                pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            kind = "area" if kind_name in ("polygon", "box", "edge-pair") else "line"
            if kind_name == "edge-pair":
                pts = _hull(pts)
            markers.append((rule, kind, to_top(cell, pts)))
    return categories, markers


def _hull(pts):
    """Convex hull (monotone chain) of a few points; collinear input returns its two ends."""
    pts = sorted(set(pts))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


# ---------------------------------------------------------------------------------------------
# interaction of a marker with a box (touching counts)
# ---------------------------------------------------------------------------------------------


def _seg_hits_box(p, q, box):
    """Does segment p-q touch the closed box? (Liang-Barsky clipping with a tolerance.)"""
    x0, y0, x1, y1 = box[0] - EPS, box[1] - EPS, box[2] + EPS, box[3] + EPS
    t0, t1 = 0.0, 1.0
    dx, dy = q[0] - p[0], q[1] - p[1]
    for pk, qk in ((-dx, p[0] - x0), (dx, x1 - p[0]), (-dy, p[1] - y0), (dy, y1 - p[1])):
        if abs(pk) < 1e-15:
            if qk < 0:
                return False
        else:
            t = qk / pk
            if pk < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def _point_in_poly(x, y, pts):
    inside = False
    n = len(pts)
    for i in range(n):
        (xa, ya), (xb, yb) = pts[i], pts[(i + 1) % n]
        if (ya > y) != (yb > y) and x < xa + (y - ya) * (xb - xa) / (yb - ya):
            inside = not inside
    return inside


def interacts(kind, pts, box) -> bool:
    """True when the marker (its outline, or for an area marker also its inside) touches the box."""
    n = len(pts)
    if n == 1:
        return _seg_hits_box(pts[0], pts[0], box)
    for i in range(n if n > 2 else 1):
        if _seg_hits_box(pts[i], pts[(i + 1) % n], box):
            return True
    if kind == "area" and n > 2:
        return _point_in_poly((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, pts)
    return False


# ---------------------------------------------------------------------------------------------
# grading
# ---------------------------------------------------------------------------------------------


def grade(gds_name: str, on_report: Path, off_report: Path | None, maximal: set) -> list[dict]:
    """Grade one GDS. Returns result rows: gds, structure, rule, expect, result, detail."""
    extents, rows = read_expectations(CASES / f"{gds_name}.csv")
    out = []
    cats_on, markers = read_markers(on_report)
    mx = [m for m in markers if m[0] in maximal]
    allowed = {(r["structure"], r["rule"]) for r in rows if r["expect"] in ("FAIL", "MAY")}
    for r in rows:
        if r["expect"] == "MAY":
            continue
        hits = [m for m in mx if m[0] == r["rule"]]
        if r["expect"] == "FAIL":
            ok = any(interacts(k, p, r["box"]) for _, k, p in hits)
            res = "caught" if ok else "MISSED"
            detail = "" if ok else ("no marker of this rule in the report" if r["rule"] not in cats_on
                                    else "no marker of this rule on the box")
        else:
            ext = extents[r["structure"]]
            bad = [p for _, k, p in hits if interacts(k, p, ext)]
            res = "clean" if not bad else "FALSE_POSITIVE"
            detail = "" if not bad else f"{len(bad)} marker(s), first near {_where(bad[0])}"
        out.append({"gds": gds_name, "structure": r["structure"], "rule": r["rule"], "expect": r["expect"],
                    "result": res, "detail": detail})
    passed = {(r["structure"], r["rule"]) for r in rows if r["expect"] == "PASS"}
    seen = set()
    for rule, kind, pts in mx:
        on = [s for s, ext in extents.items() if interacts(kind, pts, ext)]
        if not on:
            out.append({"gds": gds_name, "structure": "-", "rule": rule, "expect": "-", "result": "OUTSIDE",
                        "detail": f"marker near {_where(pts)}"})
            continue
        for s in on:
            if (s, rule) in allowed or (s, rule) in passed or (s, rule) in seen:
                continue
            seen.add((s, rule))
            out.append({"gds": gds_name, "structure": s, "rule": rule, "expect": "-", "result": "UNEXPECTED",
                        "detail": f"marker near {_where(pts)}"})
    if off_report is not None:
        cats_off, markers_off = read_markers(off_report)
        leaked = sorted((cats_off & maximal) | {m[0] for m in markers_off if m[0] in maximal})
        for rule in leaked:
            out.append({"gds": gds_name, "structure": "-", "rule": rule, "expect": "-", "result": "OFF_LEAK",
                        "detail": "maximal rule id in the report of a run without --maximal"})
    return out


def _where(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return f"({min(xs):.3f},{min(ys):.3f})-({max(xs):.3f},{max(ys):.3f})"


# ---------------------------------------------------------------------------------------------
# running the deck
# ---------------------------------------------------------------------------------------------


def find_report(run_dir: Path) -> Path | None:
    full = sorted(run_dir.glob("*_full.lyrdb"))
    if len(full) == 1:
        return full[0]
    parts = sorted(run_dir.glob("*.lyrdb"))
    return parts[0] if len(parts) == 1 else None


def run_deck(gds: Path, run_dir: Path, maximal: bool, max_threads: int | None,
             table_jobs: int = 1, max_memory_gb: float | None = None) -> tuple[int, float, Path | None]:
    attempt = report_attempt.new_output_dir(run_dir)
    cmd = [sys.executable, str(DECK / "run_drc.py"), f"--path={gds}", f"--run_dir={attempt}",
           f"--topcell={gds.stem}"]
    if maximal:
        cmd.append("--maximal")
    if max_threads:
        cmd.append(f"--max_threads={max_threads}")
    cmd.append(f"--table_jobs={table_jobs}")
    if max_memory_gb is not None:
        cmd.append(f"--max_memory_gb={max_memory_gb}")
    start = time.time()
    log_path = attempt / "run_drc_console.log"
    with log_path.open("w") as log:
        rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(DECK))
    report = find_report(attempt) if report_attempt.completed(rc, log_path) else None
    # Explicit regrading can read this attempt, or a legacy folder without an index.
    index = attempt / ".report.tmp"
    index.write_text(str(report.relative_to(run_dir)) if report else "")
    index.replace(run_dir / "current_report")
    return rc, time.time() - start, report


def saved_report(run_dir: Path) -> Path | None:
    index = run_dir / "current_report"
    if not index.is_file():
        return find_report(run_dir)
    relative = index.read_text()
    report = run_dir / relative
    return report if relative and report.is_file() else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run_dir", default=None, help="where the runs go (default: maximal_<date>_<time> here)")
    ap.add_argument("--gds", action="append", default=[],
                    help="one test GDS by name (maximal_5_1_5_4_wells or 5_1_5_4_wells); repeatable; default all")
    ap.add_argument("--jobs", type=int, default=4, help="deck runs at once (default 4)")
    ap.add_argument("--max_threads", type=int, default=None, help="--max_threads for each deck run")
    ap.add_argument("--table_jobs", type=int, default=1, help="table workers for each deck run")
    ap.add_argument("--max_memory_gb", type=float, default=None, help="memory ceiling for each deck run")
    ap.add_argument("--grade_only", action="store_true", help="grade the reports already in --run_dir")
    ap.add_argument("--no_off", action="store_true", help="skip the runs without --maximal (check 4)")
    args = ap.parse_args(argv)

    run_dir = Path(args.run_dir or TESTING / time.strftime("maximal_%Y_%m_%d_%H_%M_%S")).resolve()
    names = sorted(Path(p).stem for p in glob.glob(str(CASES / "maximal_*.gds")))
    if args.gds:
        want = {g if g.startswith("maximal_") else f"maximal_{g}" for g in args.gds}
        unknown = want - set(names)
        if unknown:
            print(f"unknown test GDS: {', '.join(sorted(unknown))}", file=sys.stderr)
            return 2
        names = [n for n in names if n in want]
    maximal = set(read_rule_list())

    modes = [("on", True)] + ([] if args.no_off else [("off", False)])
    reports = {}
    if not args.grade_only:
        jobs = [(n, tag, flag) for n in names for tag, flag in modes]
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futures = {
                pool.submit(run_deck, CASES / f"{n}.gds", run_dir / n / tag, flag,
                            args.max_threads, args.table_jobs, args.max_memory_gb): (n, tag)
                for n, tag, flag in jobs
            }
            for fut, (n, tag) in futures.items():
                rc, secs, report = fut.result()
                reports[n, tag] = report
                print(f"{n} [{tag}]: exit {rc}, {secs:.1f} s")
    else:
        reports = {(n, tag): saved_report(run_dir / n / tag) for n in names for tag, _ in modes}

    results = []
    for n in names:
        on = reports[n, "on"]
        off = reports.get((n, "off"))
        if on is None or (not args.no_off and off is None):
            results.append({"gds": n, "structure": "-", "rule": "-", "expect": "-", "result": "NO_REPORT",
                            "detail": f"no single report in {run_dir / n}"})
            continue
        results.extend(grade(n, on, off, maximal))

    with open(run_dir / "maximal_results.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["gds", "structure", "rule", "expect", "result", "detail"])
        w.writeheader()
        w.writerows(results)

    bad = {"MISSED", "FALSE_POSITIVE", "UNEXPECTED", "OUTSIDE", "OFF_LEAK", "NO_REPORT"}
    graded = {r["rule"] for r in results if r["expect"] in ("FAIL", "PASS")}
    failing = {r["rule"] for r in results if r["result"] in bad}
    summary = []
    for rule in read_rule_list():
        if rule not in graded:
            status = "NOT_TESTED" if not any(r["result"] in bad and r["rule"] == rule for r in results) else "FAILING"
        else:
            status = "FAILING" if rule in failing else "DONE"
        summary.append({"rule": rule, "status": status})
    with open(run_dir / "maximal_rule_status.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["rule", "status"])
        w.writeheader()
        w.writerows(summary)

    for r in results:
        if r["result"] in bad:
            print(f"{r['result']:15s} {r['rule']:16s} {r['structure']:40s} {r['gds']} {r['detail']}")
    counts = {}
    for s in summary:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    print(f"rules: {len(summary)}; " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"results: {run_dir / 'maximal_results.csv'}, {run_dir / 'maximal_rule_status.csv'}")
    any_bad = any(r["result"] in bad for r in results)
    return 1 if any_bad or counts.get("NOT_TESTED") else 0


if __name__ == "__main__":
    sys.exit(main())
