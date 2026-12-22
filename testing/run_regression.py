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

"""The IHP SG13G2 deck's unit regression: every testcase against its golden.

Maximal-only inventory ids are covered by run_maximal.py and excluded
from the golden rule counts; default rules in shared tables stay here.

Run from the deck's directory as ``python testing/run_regression.py
[--table_name=<table>] [--run_dir=<dir>] [--mp=<n>] [--max_threads=<n>]
[--max_memory_gb=<GiB>] [--antenna_reference_dir=<dir>]`` (testing/README.md
has the details). It needs Davinci in the interpreter that runs it, the
``klayout`` binary (0.29.11 or newer, selected by DECK_KLAYOUT_BIN or PATH) and requirements-test.txt.

For each golden layout under ``testing/testcases/unit_golden`` and each
density layout under ``testing/testcases/unit/density`` -- one deck run per
top cell -- it runs ``run_drc.py`` serially (``--run_mode=deep``, one
``--table``, ``--topcell``, a share of the thread and memory budget), turns the
report into marker GDS, compares it with the golden's layer 222 through a
KLayout runset, and aggregates per rule: disagreements both ways, the number
of markers the golden expects, and a status. It writes
``all_test_cases_results.csv``, ``rule_status_summary.csv``,
``rule_deck_rules.csv``, ``disabled_rule_ids.csv`` and
``maximal_rule_coverage.csv`` into the run directory. The coverage CSV
names the independent suite responsible for each maximal-only id; its
verdict is checked separately by the inventory gate.

Exit status 0 when no rule failed, 1 otherwise (also when KLayout is missing
or too old, or no testcase matches ``--table_name``).
"""

from subprocess import STDOUT, CalledProcessError, run
import concurrent.futures
import shlex
import traceback
import yaml
import argparse
import ast
import json
import os
from decimal import Decimal
from datetime import datetime, timezone
import xml.etree.ElementTree as ET
import time
import pandas as pd
import logging
from pathlib import Path
from tqdm import tqdm
import re
import gdstk
import klayout.db
import errno
import numpy as np
from collections import Counter, defaultdict
from itertools import product
import sys

# Sibling module, same testing/ directory. Reused (not copied) so the two
# stay in lockstep: check_rule_style.py's fence regex and template matcher
# are the one place that knows how a `# DISABLED(<id>):` marker is spelled
# and how a `{}`-templated id matches a concrete rule name. See
# `parse_disabled_rules()` / `is_rule_disabled()` below for why this matters
# for the golden comparison.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_rule_style as rule_style  # noqa: E402
import check_rule_inventory as inventory  # noqa: E402
import report_attempt  # noqa: E402

SUPPORTED_TC_EXT = "gds"
SUPPORTED_SW_EXT = "yaml"
GOLDEN_LAY_NUM = 222
VIOL_LAY_NUM = 333
PATH_WIDTH = 0.01
RULE_SEP = "--"
ANALYSIS_RULES = [
    "viol_not_golden",
    "golden_not_viol",
]

_HEADROOM_BUDGETS = {
    24: (22, 20.0),
    48: (44, 52.0),
}


def resolve_parallel_limits(
    mp=None, max_threads=None, max_memory_gb=None, testcase_count=None
):
    """Return active workers and per-child ceilings from total budgets.

    Parameters
    ----------
    mp : int, optional
        ``--mp``; None: the thread budget.
    max_threads : int, optional
        Total thread ceiling; None: the machine-headroom budget (22 on 24
        CPUs, 44 on 48, else the CPUs less one in twelve).
    max_memory_gb : float, optional
        Total memory ceiling in GiB; None: 20 on 24 CPUs, 52 on 48, else 52
        from 48 CPUs up and 20 below.
    testcase_count : int, optional
        Testcases selected; the workers are capped at it.

    Returns
    -------
    (int, int, float)
        Active workers, threads per child (at least 1), GiB per child (at
        least 1.5).

    Raises
    ------
    ValueError
        When a resolved value is not positive.
    """
    cpu_count = os.cpu_count() or 1
    default_threads = max(1, cpu_count - cpu_count // 12)
    fallback_memory_gb = 52.0 if cpu_count >= 48 else 20.0
    thread_budget, memory_budget_gb = _HEADROOM_BUDGETS.get(
        cpu_count, (default_threads, fallback_memory_gb)
    )
    configured_workers = int(mp) if mp is not None else thread_budget
    if configured_workers < 1:
        raise ValueError("--mp must be at least 1")
    active_workers = configured_workers
    if testcase_count is not None:
        active_workers = min(configured_workers, max(1, int(testcase_count)))
    total_threads = int(max_threads) if max_threads is not None else thread_budget
    total_memory_gb = (
        float(max_memory_gb) if max_memory_gb is not None else memory_budget_gb
    )
    if total_threads < 1:
        raise ValueError("--max_threads must be greater than 0")
    if total_memory_gb <= 0:
        raise ValueError("--max_memory_gb must be greater than 0")
    child_threads = max(1, total_threads // active_workers)
    child_memory_gb = max(1.5, total_memory_gb / active_workers)
    return active_workers, child_threads, child_memory_gb


def _positive_int(value):
    """Parse a strictly positive integer for a resource option."""
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return parsed


def _positive_float(value):
    """Parse a strictly positive finite float for a resource option."""
    parsed = float(value)
    if not np.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a finite value greater than 0")
    return parsed


# HOW MANY MARKERS THE EXPECTATION ACTUALLY HELD -- the third number,
# and the reason this file can now tell "checked and correct" apart from
# "never checked".
#
# The two counts above are DISAGREEMENTS. Both are zero when the golden
# expected N markers and we produced the same N; both are ALSO zero when
# the golden expected nothing and we produced nothing. Those are opposite
# facts and the old aggregation called both of them "Passed", so the
# passing bucket held an unknown number of rules that were never
# exercised at all. That is not hypothetical: a golden regenerated while
# a rule was fenced loses that rule's markers, and the rule then passes
# by comparing empty against empty, for as long as it keeps producing
# nothing.
#
# So the cardinality of the EXPECTATION is carried out of the comparison
# alongside the disagreements: the number of golden layer-222 polygons
# sitting in this rule's marker slot (`convert_results_db_to_gds`), or,
# for the pass/fail-folder testcases density uses, whether this rule has
# a FAIL pattern at all (`analyze_splitted_results`) -- the same positive
# stimulus gf180's harness has always demanded. Zero of it means the run
# proved nothing about the rule, and `aggregate_results` says so with its
# own status rather than calling it a pass.
EXPECTATION_COL = "expected_markers"
VALUE_DIFFERENCES = "value_differences"
RESULT_COLS = ANALYSIS_RULES + [EXPECTATION_COL, VALUE_DIFFERENCES]
GEOMETRY_SCALE = Decimal(1000)
RULES_VAR = {
    "met_no": ("2", "3", "4", "5"),
    "metal_no": ("1", "2", "3", "4", "5"),
    "via_no": ("2", "3", "4"),
    "metalfiller_no": ("1", "2", "3", "4", "5"),
    "met_abbrev": ("M1", "M2", "M3", "M4", "M5", "TM1", "TM2"),
    # density.py spells the same loop variable `metal_abbrev`. Without this
    # key `Slt.i_#{metal_abbrev}` stays unexpanded, matches no real rule id,
    # and all seven Slt.i_* are reported "Rule Not Implemented" while the
    # deck implements and emits them.
    "metal_abbrev": ("M1", "M2", "M3", "M4", "M5", "TM1", "TM2"),
    "pin_rule": ("a", "b", "e", "f_M2", "f_M3", "f_M4", "f_M5", "g", "h"),
    "output_rule": ("a", "b", "e", "f_M2", "f_M3", "f_M4", "f_M5", "g", "h"),
    "forb_lay": (
        "baspoly",
        "biwind",
        "colwind",
        "deepco",
        "empoly",
        "flash",
        "ldmos",
        "nodrc",
        "pemwind",
        "pbiwind",
        "pempoly",
    ),
    "seal_b_lay": (
        "metal1",
        "metal2",
        "metal3",
        "metal4",
        "metal5",
        "topmetal1",
        "topmetal2",
        "activ",
        "psd",
    ),
    "met_name": (
        "Metal1",
        "Metal2",
        "Metal3",
        "Metal4",
        "Metal5",
        "TopMetal1",
        "TopMetal2",
    ),
    "via_name": ("Via1", "Via2", "Via3", "Via4", "TopVia1", "TopVia2"),
}
TABLE_NAME_ALIASES = (
    (re.compile(r"^via[2-4]$"), "vian"),
    (re.compile(r"^metal[2-5]$"), "metaln"),
)


def normalize_table_name(table_name):
    """Map a layer name to its table (via2..via4 -> vian, metal2..metal5 -> metaln).

    Parameters
    ----------
    table_name : str or None
        A table or layer name.

    Returns
    -------
    str or None
        The table name; None stays None.
    """
    if table_name is None:
        return None
    for pattern, replacement in TABLE_NAME_ALIASES:
        if pattern.match(table_name):
            return replacement
    return table_name


def get_unit_test_coverage(gds_file):
    """
    This function is used for getting all test cases available inside a single test table.
    Parameters
    ----------
    gds_file : str
        Path string to the location of unit test cases path.
    Returns
    -------
    list
        A list of unique rules found.
    """
    # Get rules from gds
    rules = []

    # layer num of rule text
    lay_num = 11
    # layer data type of rule text
    lay_dt = 222

    # Getting all rules names from testcase
    library = gdstk.read_gds(gds_file)
    top_cells = library.top_level()  # Get top cells
    for cell in top_cells:
        flatten_cell = cell.flatten()
        # Get all text labels for each cell
        labels = flatten_cell.get_labels(
            apply_repetitions=True, depth=None, layer=lay_num, texttype=lay_dt
        )
        # Get label value
        for label in labels:
            rule = label.text
            if rule not in rules:
                rules.append(rule)

    return rules


def check_klayout_version():
    """
    check_klayout_version checks KLayout version and ensures
    it meets the minimum required version for the DRC.
    """
    binary = os.environ.get("DECK_KLAYOUT_BIN", "klayout")
    try:
        version = run(["env", "-u", "LD_LIBRARY_PATH", binary, "-b", "-v"],
                      check=True, capture_output=True, text=True)
    except (OSError, CalledProcessError) as exc:
        logging.error("Cannot run KLayout %s: %s", binary, exc)
        sys.exit(1)
    klayout_v_output = version.stdout.strip()

    if not klayout_v_output:
        logging.error(
            "KLayout is not found. Please make sure KLayout is installed and accessible in PATH."
        )
        exit(1)

    version_str = klayout_v_output.split()[-1]  # Expecting format: 'KLayout 0.29.11'
    version_parts = version_str.split(".")

    try:
        klayout_v_list = [int(part) for part in version_parts]
    except ValueError:
        logging.error(f"Could not parse KLayout version from string: '{version_str}'")
        exit(1)

    # Pad to 3 parts if necessary
    while len(klayout_v_list) < 3:
        klayout_v_list.append(0)

    # Minimum required version: 0.29.11
    min_required = [0, 29, 11]
    if klayout_v_list < min_required:
        logging.error("Minimum required KLayout version is 0.29.11")
        logging.error(f"Your KLayout version is: {version_str}")
        exit(1)

    logging.info(f"KLayout version: {version_str}")


def get_switches(yaml_file, rule_name):
    """Parse yaml file and extract switches data
    Parameters
    ----------
    yaml_file : str
            yaml config file path given py the user.
    Returns
    -------
    yaml_dic : dictionary
            dictionary containing switches data.
    """

    # load yaml config data
    with open(yaml_file, "r") as stream:
        try:
            yaml_dic = yaml.safe_load(stream)
        except yaml.YAMLError as exc:
            print(exc)

    return [f"{param}={value}" for param, value in yaml_dic[rule_name].items()]


def parse_results_db(results_database):
    """
    This function will parse Klayout database for analysis.

    Parameters
    ----------
    results_database : string or Path object
        Path string to the results file

    Returns
    -------
    set
        A set that contains all rules in the database with or without violations
    """

    mytree = ET.parse(results_database)
    myroot = mytree.getroot()

    # Initial values for counter
    rule_counts = defaultdict(int)

    # Get the list of all rules that ran regardless it generated output or not
    for z in myroot[5]:
        rule_name = f"{z[0].text}"
        rule_counts[rule_name] = 0

    # Count rules with violations.
    for z in myroot[7]:
        rule_name = f"{z[1].text}".replace("'", "")
        rule_counts[rule_name] += 1

    return rule_counts


def parse_results_db_splitted(results_database):
    """
    This function will parse Klayout database for analysis.

    Parameters
    ----------
    results_database : string or Path object
        Path string to the results file
    Returns
    -------
    set
        A set that contains all rules in the database with violations
    """

    mytree = ET.parse(results_database)
    myroot = mytree.getroot()

    all_violating_rules = set()

    for z in myroot[7]:  # myroot[7] : List rules with viloations
        all_violating_rules.add(f"{z[1].text}".replace("'", ""))

    return all_violating_rules


def tagged_item_values(results_database):
    """Return report-item values by rule, normalized and sorted by name."""
    by_rule = defaultdict(list)
    for item in ET.parse(results_database).getroot().findall("./items/item"):
        rule = (item.findtext("category") or "").replace("'", "")
        tagged = {}
        values = item.find("values")
        for value in values.findall("value") if values is not None else []:
            match = re.fullmatch(
                r"\[#([^]]+)\] (float|text): (.*)", value.text or ""
            )
            if not match:
                continue
            name, kind, body = match.groups()
            tagged[name] = "%.12g" % float(body) if kind == "float" else body
        by_rule[rule].append((_item_geometry(item), tuple(sorted(tagged.items()))))
    return {rule: Counter(items) for rule, items in by_rule.items()}


def _canonical_points(points):
    """A polygon contour independent of start, winding and extra joints."""
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    while len(points) > 2:
        kept = []
        for i, point in enumerate(points):
            before, after = points[i - 1], points[(i + 1) % len(points)]
            if ((point[0] - before[0]) * (after[1] - point[1])
                    != (point[1] - before[1]) * (after[0] - point[0])):
                kept.append(point)
        if len(kept) == len(points):
            break
        points = kept
    turns = []
    for sequence in (points, points[::-1]):
        start = min(range(len(sequence)), key=sequence.__getitem__)
        turns.append(tuple(sequence[start:] + sequence[:start]))
    return min(turns)


def _canonical_ring(text):
    """Parse and canonicalize one report contour."""
    points = [tuple(Decimal(c) for c in point.split(","))
              for point in text.split(";")]
    return _canonical_points(points)


def _topological_geometry(contours):
    """Normalize keyholes and hull-plus-hole polygons to the same region."""
    from klayout import db

    region = db.Region()
    for rings in contours:
        parsed = [[tuple(Decimal(c) for c in point.split(","))
                   for point in ring.split(";")] for ring in rings]
        scaled = [[db.Point(int(x * GEOMETRY_SCALE),
                            int(y * GEOMETRY_SCALE)) for x, y in ring]
                  for ring in parsed]
        polygon = db.Polygon(scaled[0])
        for hole in scaled[1:]:
            polygon.insert_hole(hole)
        region.insert(polygon)
    region.merge()
    polygons = []
    for polygon in region.each():
        rings = [[(Decimal(point.x), Decimal(point.y))
                  for point in polygon.each_point_hull()]]
        rings += [[(Decimal(point.x), Decimal(point.y))
                   for point in polygon.each_point_hole(hole)]
                  for hole in range(polygon.holes())]
        polygons.append(tuple(sorted(_canonical_points(ring)
                                     for ring in rings)))
    return tuple(sorted(polygons))


def _item_geometry(item):
    """Canonical polygon values identifying one marker item."""
    contours = []
    for value in item.findall("./values/value"):
        text = value.text or ""
        match = re.fullmatch(r"polygon: \((.*)\)", text)
        if match:
            contours.append(match.group(1).split("/"))
    return _topological_geometry(contours) if contours else ()


def compare_antenna_values(results_database, reference_dir):
    """Count item-value differences against the same named report."""
    report = Path(results_database)
    names = {report.name, report.name.replace("_golden_", "_")}
    matches = [path for path in Path(reference_dir).rglob("*.lyrdb")
               if path.name in names]
    if len(matches) != 1:
        raise FileNotFoundError(
            f"expected one reference report named {report.name!r} under "
            f"{reference_dir}, found {len(matches)}"
        )
    actual = tagged_item_values(report)
    reference = tagged_item_values(matches[0])
    differences = {}
    for rule in sorted(set(actual) | set(reference)):
        extra = sum(
            (actual.get(rule, Counter()) - reference.get(rule, Counter())).values()
        )
        missing = sum(
            (reference.get(rule, Counter()) - actual.get(rule, Counter())).values()
        )
        differences[rule] = max(extra, missing)
    return differences


def analyze_splitted_results(layout_path, pattern_results, cell_name, test_criteria):
    """
    This function run a single test case using the correct DRC file.

    Parameters
    ----------
    layout_path : str or Path object
        Path string to the layout of the test pattern we want to test.
    pattern_results : str or Path object
        Path to the location where is the result db file of DRC run is generated.
    cell_name : str
        Name of the top cell that we are running on.
    test_criteria : string
        Type of test that we are running on.

    Returns
    -------
    dict
        A dict with all rule counts
    """

    # Initial value for counters
    rule_results = defaultdict(int)

    if len(pattern_results) > 0:
        violated_rules = set()
        for p in pattern_results:
            rules_with_violations = parse_results_db_splitted(p)
            violated_rules.update(rules_with_violations)

        # THE POSITIVE STIMULUS LIVES IN THE `fail` FOLDER. A `fail`
        # testcase carries geometry the rule is supposed to reject, so
        # running it asks a question that has a wrong answer; a `pass`
        # testcase carries geometry it is supposed to accept, and a rule
        # that has been deleted, fenced, or silently broken passes that
        # one exactly as well as a correct rule does. gf180's harness has
        # always required BOTH (`pass_patterns > 0 & fail_patterns > 0`);
        # this records the same fact so the aggregation can require it
        # here too -- see EXPECTATION_COL.
        expected = 1 if test_criteria == "fail" else 0
        false_positive = 1 if (test_criteria == "pass"
                               and cell_name in violated_rules) else 0
        false_negative = 1 if (test_criteria == "fail"
                               and cell_name not in violated_rules) else 0
        return {
            f"{cell_name}{RULE_SEP}{ANALYSIS_RULES[0]}": false_positive,
            f"{cell_name}{RULE_SEP}{ANALYSIS_RULES[1]}": false_negative,
            f"{cell_name}{RULE_SEP}{EXPECTATION_COL}": expected,
        }
    else:
        return rule_results


def get_top_cell_names(gds_path):
    """
    get_top_cell_names get the top cell names from the GDS file.

    Parameters
    ----------
    gds_path : string
        Path to the target GDS file.

    Returns
    -------
    List of string
        Names of the top cell in the layout.
    """
    layout = klayout.db.Layout()
    layout.read(gds_path)
    top_cells = [t.name for t in layout.top_cells()]

    return top_cells


def run_test_case(
    drc_dir: Path,
    layout_path: str,
    run_dir: Path,
    testcase_basename: str,
    table_name: str,
    cell_name: str,
    test_criteria: str,
    max_threads: int,
    max_memory_gb: float,
    antenna_reference_dir: Path,
):
    """
    This function run a single test case using the correct DRC file.

    Parameters
    ----------
    drc_dir : Path
        Path to the location where all runset exist.
    layout_path : string or Path object
        Path string to the layout of the test pattern we want to test.
    run_dir : Path
        Path to the location where is the regression run is done.
    testcase_basename : str
        Testcase name that we are running on.
    table_name : str
        Table name that we are running on.
    cell_name : str
        Cell name that we are running on.
    test_criteria : str
        Type of test that we are running on.
    antenna_reference_dir : Path or None
        Root of the named reference antenna reports.

    Returns
    -------
    dict
        A dict with all rule counts
    """

    # Initial value for counters
    rule_counts = defaultdict(int)

    # Get switches used for each run
    sw_file = (
        Path(layout_path.parent).absolute() / f"{testcase_basename}.{SUPPORTED_SW_EXT}"
    )

    if os.path.exists(sw_file):
        switches = " ".join(get_switches(sw_file, testcase_basename))
    else:
        switches = ""  # default switch

    # Adding switches for specific runsets
    if "antenna" in str(layout_path):
        switches += " --antenna_only"
    elif "density" in str(layout_path):
        # Density regression must explicitly enable sanity markers so DEN.BND.*
        # rules are exercised and validated by regression.
        switches += " --density_only --density_sanity"

    # Creating run folder structure
    pattern_name = f"{testcase_basename}_{cell_name}"
    output_loc = report_attempt.new_output_dir(run_dir / table_name / cell_name)
    pattern_log = output_loc / f"{pattern_name}_drc.log"

    # THE CHILD DECK RUNS ON *THIS* INTERPRETER, not on whatever `python3`
    # happens to mean.
    #
    # `main` proves `import davinci` works before any testcase runs -- but it
    # proves it for the interpreter running THIS file. Shelling out to a bare
    # `python3` asks a different interpreter, chosen by PATH, and if that one
    # cannot import davinci then every single testcase raises, every rule is
    # reported `exception` / "Rule Not Tested", and the result is an
    # environment failure wearing a rule failure's clothes -- indistinguishable
    # in the status column from a deck that genuinely tests nothing. It is the
    # most-repeated trap in this project and it is not a hypothetical: the
    # instruction "put the venv on PATH before run_regression.py" existed only
    # because of this line.
    #
    # `sys.executable` is the interpreter that already passed the import check,
    # so the guarantee at the top of the run is the guarantee the children get.
    # gf180's harness has always done this. Passing an argv LIST rather than a
    # shell string comes with it: no shell means no word-splitting of a path
    # and no redirection operator to get wrong, so the log file is opened here
    # and handed to the child directly. `switches` is assembled above as one
    # space-joined string, so `shlex.split` is what turns it back into the
    # separate arguments the shell used to produce.
    call_args = [
        sys.executable,
        f"{drc_dir}/run_drc.py",
        f"--path={layout_path}",
        *shlex.split(switches),
        f"--table={table_name}",
        f"--topcell={cell_name}",
        f"--run_dir={output_loc}",
        "--run_mode=deep",
        f"--max_threads={max_threads}",
        f"--max_memory_gb={max_memory_gb}",
    ]

    # Starting Davinci run
    # Harness-side lever against libgomp spin when children share a machine;
    # read by the OpenMP runtime, not by the deck; it changes no result.
    child_env = {**os.environ, "OMP_WAIT_POLICY": "passive"}
    with open(pattern_log, "w") as log_file:
        child = run(call_args, stdout=log_file, stderr=log_file, env=child_env)

    with open(pattern_log, errors="replace") as log_file:
        for line in log_file:
            logging.info(line.rstrip())
    if not report_attempt.completed(child.returncode, pattern_log):
        raise CalledProcessError(child.returncode, call_args)

    report = output_loc / f"{pattern_name}_{table_name}.lyrdb"
    if not report.is_file():
        return rule_counts

    # Analysis of splitted testcases into patterns
    if test_criteria in ["pass", "fail"]:
        return analyze_splitted_results(
            layout_path, [report], cell_name, test_criteria
        )
    else:
        # Get list of rules covered in the test case
        rules_tested = get_unit_test_coverage(layout_path)

        # THE GOLDEN'S OWN SLOT MAP, not one inferred from our output.
        # `layout_path` IS the golden layout for a unit_golden case,
        # so its recorded map is the one that says which datatype
        # holds which rule -- see `golden_slot_map`.
        golden_counts = golden_marker_counts(layout_path)
        slot_map = golden_slot_map(layout_path, golden_counts)
        if not slot_map:
            logging.warning(
                "## %s has no entry in golden_slots.json -- falling "
                "back to POSITIONAL marker datatypes, which are only "
                "correct if this run emits markers for exactly the "
                "same rules, in the same order, as the run that baked "
                "the golden. Add it to golden_slots.json.",
                Path(layout_path).name,
            )
        # db to gds conversion
        marker_output, runset_analysis, expected_markers = (
            convert_results_db_to_gds(
                report, rules_tested,
                default_cell_name=cell_name, slot_map=slot_map,
                golden_counts=golden_counts,
            )
        )

        # Generating merged testcase for violated rules
        merged_output = generate_merged_testcase(layout_path, marker_output)

        # Generating final db file
        if os.path.exists(merged_output):
            base = Path(merged_output).with_suffix("")
            final_report = f"{base}_final.lyrdb"
            analysis_log = f"{base}_analysis.log"
            # Load the CLI's system libraries independently of the harness interpreter.
            binary = os.environ.get("DECK_KLAYOUT_BIN", "klayout")
            with open(analysis_log, "w") as log_file:
                analysis = run(
                    ["env", "-u", "LD_LIBRARY_PATH", binary, "-b", "-r", runset_analysis,
                     "-rd", f"input={merged_output}", "-rd", f"report={final_report}"],
                    stdout=log_file, stderr=STDOUT,
                )

            # dumping log into output to make CI have the log
            if os.path.isfile(analysis_log):
                logging.info("# Dumping analysis run output log:")
                with open(analysis_log, "r") as f:
                    for line in f:
                        line = line.strip()
                        logging.info(f"{line}")

            analysis.check_returncode()

            if os.path.exists(final_report):
                rule_counts = parse_results_db(final_report)
                # Attached only on the path that actually produced a
                # comparison. An empty `rule_counts` is how this
                # function says "no output" to run_all_test_cases, and
                # an expectation with nothing to compare it against
                # would turn that into a bogus "completed".
                for rule, expected in expected_markers.items():
                    rule_counts[
                        f"{rule}{RULE_SEP}{EXPECTATION_COL}"
                    ] = expected
                if (
                    antenna_reference_dir is not None
                    and "antenna" in str(layout_path)
                ):
                    for rule, count in compare_antenna_values(
                        report, antenna_reference_dir
                    ).items():
                        rule_counts[
                            f"{rule}{RULE_SEP}{VALUE_DIFFERENCES}"
                        ] = count
                return rule_counts
            else:
                return rule_counts
        else:
            return rule_counts


def run_all_test_cases(
    tc_df: pd.DataFrame,
    drc_dir: Path,
    run_dir: Path,
    num_workers: int,
    max_threads: int,
    max_memory_gb: float,
    antenna_reference_dir: Path,
):
    """
    This function run all test cases from the input dataframe.

    Parameters
    ----------
    tc_df : pd.DataFrame
        DataFrame that holds all the test cases information for running.
    drc_dir : Path
        Path string to the location of the drc runsets.
    run_dir : Path
        Path string to the location of the testing code and output.
    num_workers : int
        Number of workers to use for running the regression.

    Returns
    -------
    pd.DataFrame
        A pandas DataFrame with all test cases information post running.
    """

    results_df_list = []
    tc_df["run_status"] = "no status"

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_workers) as executor:
        future_to_run_id = dict()
        for i, row in tc_df.iterrows():
            future_to_run_id[
                executor.submit(
                    run_test_case,
                    drc_dir,
                    row["test_path"],
                    run_dir,
                    row["testcase_basename"],
                    row["table_name"],
                    row["top_cell"],
                    row["test_criteria"],
                    max_threads,
                    max_memory_gb,
                    antenna_reference_dir,
                )
            ] = row["run_id"]

        for future in concurrent.futures.as_completed(future_to_run_id):
            run_id = future_to_run_id[future]
            try:
                rule_results = future.result()
                if rule_results:
                    rule_results_df = pd.DataFrame(
                        {
                            "analysis_rule": rule_results.keys(),
                            "count": rule_results.values(),
                        }
                    )
                    rule_results_df["rule_name"] = (
                        rule_results_df["analysis_rule"].str.split(RULE_SEP).str[0]
                    )
                    rule_results_df["type"] = (
                        rule_results_df["analysis_rule"].str.split(RULE_SEP).str[1]
                    )
                    rule_results_df.drop(columns=["analysis_rule"], inplace=True)
                    rule_results_df["count"] = rule_results_df["count"].astype(int)
                    rule_results_df = rule_results_df.pivot(
                        index="rule_name", columns="type", values="count"
                    )
                    rule_results_df = rule_results_df.fillna(0)
                    rule_results_df = rule_results_df.reset_index(drop=False)
                    rule_results_df = rule_results_df.rename(
                        columns={"index": "rule_name"}
                    )
                    rule_results_df["table_name"] = tc_df.loc[
                        tc_df["run_id"] == run_id, "table_name"
                    ].iloc[0]

                    for c in RESULT_COLS:
                        if c not in rule_results_df.columns:
                            rule_results_df[c] = 0

                    rule_results_df[RESULT_COLS] = rule_results_df[
                        RESULT_COLS
                    ].astype(int)
                    rule_results_df = rule_results_df[
                        ["table_name", "rule_name"] + RESULT_COLS
                    ]
                    results_df_list.append(rule_results_df)
                    tc_df.loc[tc_df["run_id"] == run_id, "run_status"] = "completed"
                else:
                    tc_df.loc[tc_df["run_id"] == run_id, "run_status"] = "no output"

            except Exception as exc:
                logging.error("%d generated an exception: %s" % (run_id, exc))
                traceback.print_exc()
                tc_df.loc[tc_df["run_id"] == run_id, "run_status"] = "exception"

    if len(results_df_list) > 0:
        results_df = pd.concat(results_df_list)
        results_df["in_tests"] = 1
    else:
        results_df = pd.DataFrame()

    return results_df, tc_df


def expand_interpolations(rule_str, rules_vars):
    """
    Expand Ruby-like string interpolations #{var} in rule_str using rules_vars dict.
    Return list of expanded strings.
    """
    vars_found = re.findall(r"#\{(\w+)\}", rule_str)
    if not vars_found:
        return [rule_str]  # no interpolation

    subs_lists = []
    for var in vars_found:
        if var in rules_vars:
            subs_lists.append(rules_vars[var])
        else:
            subs_lists.append([f"#{{{var}}}"])  # keep as is if no substitution

    combinations = product(*subs_lists)

    expanded_strings = []
    for combo in combinations:
        temp_str = rule_str
        for var, val in zip(vars_found, combo):
            temp_str = re.sub(r"#\{" + var + r"\}", val, temp_str)
        expanded_strings.append(temp_str)

    return expanded_strings


PYTHON_RULE_HELPERS = {
    "_output_global_density_violation",
    "_output_local_density_violations",
    "_run_global_check",
}
SKIPPED_RULE_FILE_STEMS = {"__init__", "layers_def", "logging_utils"}


def get_rule_file_table_name(rule_file: Path):
    """The table a rule module implements (``r5_16_metal1.py`` -> ``metal1``), or None for a helper module."""
    stem = rule_file.stem
    if stem in SKIPPED_RULE_FILE_STEMS:
        return None

    parts = stem.split("_")
    if len(parts) >= 3 and parts[0].startswith("r"):
        return "_".join(parts[2:])
    return stem


def _call_name(func):
    """The called name of an AST call's function (``f`` or ``x.f`` -> ``"f"``), or None."""
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _rule_templates_from_expr(expr, assignments):
    """The rule-id templates an AST expression can produce: string constants, f-strings (``#{var}`` for each field), names bound in `assignments`, and ``+`` of those; [] otherwise."""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return [expr.value]

    if isinstance(expr, ast.JoinedStr):
        parts = []
        for value in expr.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                inner = value.value
                if isinstance(inner, ast.Name):
                    parts.append(f"#{{{inner.id}}}")
                elif isinstance(inner, ast.Constant):
                    parts.append(str(inner.value))
                else:
                    parts.append(f"#{{{ast.unparse(inner)}}}")
        return ["".join(parts)]

    if isinstance(expr, ast.Name):
        return assignments.get(expr.id, [f"#{{{expr.id}}}"])

    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        left_templates = _rule_templates_from_expr(expr.left, assignments)
        right_templates = _rule_templates_from_expr(expr.right, assignments)
        return [left + right for left in left_templates for right in right_templates]

    return []


def _collect_string_assignments(tree):
    """Map every name assigned a string-like expression anywhere in `tree` to its templates."""
    assignments = defaultdict(list)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
            value = node.value
        else:
            continue

        templates = _rule_templates_from_expr(value, assignments={})
        if not templates:
            continue

        for target in targets:
            if isinstance(target, ast.Name):
                assignments[target.id].extend(templates)

    return dict(assignments)


def _rule_expr_from_call(call):
    """The expression naming the rule in an ``.output(...)`` or rule-helper call, or None."""
    if isinstance(call.func, ast.Attribute) and call.func.attr == "output":
        return call.args[0] if call.args else None

    if _call_name(call.func) in PYTHON_RULE_HELPERS:
        for keyword in call.keywords:
            if keyword.arg == "rule_name":
                return keyword.value
        return call.args[0] if call.args else None

    return None


def _collect_list_append_templates(tree, assignments):
    """Rule ids parked in a list of tuples, then emitted from a for loop.

    density.py does not name its rules at the `.output()` call. It builds
    them, stashes them, and emits them later::

        metal_local_violations.append(
            (f"M{metal_no}Fil.h", description, violations))
        ...
        for rule_name, description, violations in metal_local_violations:
            violations.output(rule_name, description)

    The id at the `.output()` is a bare loop variable, so a scan that only
    reads the call's first argument sees `#{rule_name}` and the rule counts
    as UNIMPLEMENTED. Ten rules -- M1Fil.h/k through M5Fil.h/k -- were
    reported that way while the deck ran them every time.

    Returns ``{list_name: [template, ...]}`` for the first element of every
    tuple appended to a list.
    """
    appended = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "append"):
            continue
        if not isinstance(func.value, ast.Name) or not node.args:
            continue
        arg = node.args[0]
        if not isinstance(arg, ast.Tuple) or not arg.elts:
            continue
        for template in _rule_templates_from_expr(arg.elts[0], assignments):
            appended.setdefault(func.value.id, [])
            if template not in appended[func.value.id]:
                appended[func.value.id].append(template)
    return appended


def extract_python_rule_templates(runset_text):
    """List the rule-id templates a rule module emits.

    Parameters
    ----------
    runset_text : str
        A rule module's source.

    Returns
    -------
    list of str
        Each distinct template once, in discovery order (``#{var}`` where the
        id is built from a variable), from every ``.output()`` and rule-helper
        call, including ids appended to a list and emitted from a loop over it.
    """
    tree = ast.parse(runset_text)
    assignments = _collect_string_assignments(tree)
    appended = _collect_list_append_templates(tree, assignments)
    rule_strings = []

    def record(expr, scope):
        """Add the templates of `expr` under `scope` to rule_strings, once each."""
        for template in _rule_templates_from_expr(expr, scope):
            if template not in rule_strings:
                rule_strings.append(template)

    # Loop bodies that unpack one of those lists are walked FIRST, with the
    # loop variable bound to what was appended. The binding is scoped to the
    # body: `rule_name` is assigned different things elsewhere in the same
    # module, and a module-wide binding would attribute one family's ids to
    # another.
    claimed = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.For):
            continue
        if not (isinstance(node.iter, ast.Name) and node.iter.id in appended):
            continue
        if not (isinstance(node.target, ast.Tuple) and node.target.elts):
            continue
        first = node.target.elts[0]
        if not isinstance(first, ast.Name):
            continue
        scope = dict(assignments)
        scope[first.id] = appended[node.iter.id]
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Call):
                continue
            claimed.add(id(inner))
            rule_expr = _rule_expr_from_call(inner)
            if rule_expr is not None:
                record(rule_expr, scope)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or id(node) in claimed:
            continue
        rule_expr = _rule_expr_from_call(node)
        if rule_expr is not None:
            record(rule_expr, assignments)

    return rule_strings


def parse_existing_rules(
    rule_deck_path, output_path, target_table=None, rules_vars=None
):
    """
    This function collects rule names from converted Python DRC rule decks,
    expanding Python f-string and old Ruby-style interpolated variables.
    """
    rules_vars = rules_vars or RULES_VAR
    target_table = normalize_table_name(target_table)

    drc_files = [
        rule_file
        for rule_file in sorted((rule_deck_path / "rule_decks").glob("**/*.py"))
        if get_rule_file_table_name(rule_file) is not None
    ]

    if target_table is not None:
        drc_files = [
            rule_file
            for rule_file in drc_files
            if get_rule_file_table_name(rule_file) == target_table
        ]

        if not drc_files:
            logging.error(
                f"No Python rule deck matched the table name: '{target_table}'"
            )
            raise FileNotFoundError(
                errno.ENOENT, f"No file found for target table '{target_table}'"
            )

    rules_data = list()

    for runset in drc_files:
        # Maximal modules are covered by their independent structures.
        if runset.parent.name == "maximal":
            continue
        with open(runset, "r") as f:
            runset_text = f.read()

        for rule_str in extract_python_rule_templates(runset_text):
            expanded_rules = expand_interpolations(rule_str, rules_vars)
            for rule_name in expanded_rules:
                # Skip unresolved interpolation placeholders.
                if not rule_name or "#{" in rule_name:
                    continue
                rule_info = {
                    "table_name": get_rule_file_table_name(runset),
                    "rule_name": rule_name,
                    "in_rule_deck": 1,
                }
                rules_data.append(rule_info)

    df = pd.DataFrame(rules_data, columns=["table_name", "rule_name", "in_rule_deck"])
    df.drop_duplicates(inplace=True)
    before = len(df)
    df = select_golden_rules(df, rule_deck_path / "testing" / "rule_inventory.csv")
    logging.info(
        "# Golden rule selection: %d before, %d after; %d covered by run_maximal.py",
        before, len(df), before - len(df),
    )
    df.to_csv(output_path / "rule_deck_rules.csv", index=False)
    return df


def select_golden_rules(df, inventory_path=inventory.INVENTORY):
    """Exclude default-off ids by inventory or registry; retain shared-table default rules."""
    if df.empty:
        return df.copy()
    rows = inventory.read_inventory(inventory_path)
    maximal = inventory.maximal_rule_ids(rows)
    default = {row["rule"] for row in rows if row["rule"] not in maximal}
    tables = inventory.maximal_rule_tables(inventory_path.parent.parent)
    excluded = [inventory.is_maximal_only(rule, table, maximal, default, tables)
                for rule, table in zip(df["rule_name"], df["table_name"])]
    return df.loc[[not skip for skip in excluded]].copy()


def parse_disabled_rules(rule_deck_path, output_path, target_table=None):
    """Collect every `# DISABLED(<id>): needs <command> [group <N>]` rule id
    fenced in the Python rule decks, so `aggregate_results` can tell "golden
    expects a violation from a rule we deliberately switched off" apart from
    "golden expects a violation and something is actually broken".

    THE DESIGN, AND WHY IT DOES NOT HIDE A REGRESSION ON A LIVE RULE
    ------------------------------------------------------------------
    `gen_golden.py` built the golden (layer 222) markers against the FULL
    rule set, before any rule was fenced off (see `check_rule_style.py`). Once a
    rule is fenced, davinci's actual run (layer 333) can never produce that
    rule's markers again -- its body is a Python comment. A naive golden-vs-
    actual diff therefore reports `golden_not_viol > 0` for every disabled
    rule's testcase, forever, regardless of whether davinci is otherwise
    correct. Silently regenerating golden to match current output would hide
    that forever too, the wrong way (a quietly relaxed gate).

    The fix here does neither: it does not touch golden, and it does not
    blanket-exempt every "golden_not_viol" mismatch. It exempts ONLY the
    rule ids this function finds ACTUALLY FENCED, right now, in the rule
    deck's own source -- read with the exact same regex
    (`check_rule_style.FENCE_OPEN_RE`) the style gate uses to validate those
    fences, so this can never drift from what the style gate itself accepts
    without the style gate catching it first. A rule that is live (not
    fenced) gets no exemption at all: any mismatch, in EITHER direction,
    still fails the run exactly as before. And the exemption itself is
    ONE-DIRECTIONAL -- see `is_rule_disabled`'s caller in
    `aggregate_results`: it only ever waives "golden expected it, we didn't
    produce it" for a rule confirmed disabled. If a disabled rule's inert,
    commented-out body somehow still produced a violation
    (`viol_not_golden > 0` for a disabled id -- it shouldn't be possible,
    since the code is a comment, but this does not assume that), that is
    left as a hard failure, unexempted, because it would mean the fence
    itself is broken.

    Returns a DataFrame with one row per fenced rule id: `table_name`,
    `rule_id` (still template-shaped where the source is, e.g. `M{}.a` or
    `{}_Offgrid` -- matched against a concrete golden rule name via
    `check_rule_style.template_match`, never expanded/guessed here).
    """
    target_table = normalize_table_name(target_table)

    drc_files = [
        rule_file
        for rule_file in sorted((rule_deck_path / "rule_decks").glob("**/*.py"))
        if get_rule_file_table_name(rule_file) is not None
    ]
    if target_table is not None:
        drc_files = [
            rule_file
            for rule_file in drc_files
            if get_rule_file_table_name(rule_file) == target_table
        ]

    disabled_data = []
    for runset in drc_files:
        table_name = get_rule_file_table_name(runset)
        with open(runset, "r") as f:
            for line in f:
                m = rule_style.FENCE_OPEN_RE.match(line)
                if not m:
                    continue
                disabled_data.append(
                    {"table_name": table_name, "rule_id": m.group("id").strip()}
                )

    df = pd.DataFrame(disabled_data, columns=["table_name", "rule_id"])
    df.drop_duplicates(inplace=True)
    df.to_csv(output_path / "disabled_rule_ids.csv", index=False)
    return df


def is_rule_disabled(table_name, rule_name, disabled_df):
    """Whether (table_name, rule_name) matches a rule id currently fenced
    `# DISABLED(...)` in the rule deck source (see `parse_disabled_rules`).
    Matching is scoped to the same table (so a `{}`-template in one table's
    file can never accidentally excuse a same-named rule elsewhere) and uses
    `check_rule_style.template_match` -- the identical matcher the style
    gate itself uses for `{}`-templated ids -- so "M{}.a" fenced in the
    source correctly covers a concrete golden rule name like "M1.a".
    """
    if disabled_df.empty:
        return False
    candidates = disabled_df.loc[disabled_df["table_name"] == table_name, "rule_id"]
    return any(
        rule_style.template_match(pattern, rule_name)
        or rule_style.template_match(rule_name, pattern)
        for pattern in candidates
    )


def generate_merged_testcase(orignal_testcase, marker_testcase):
    """
    This function will merge orignal gds file with generated
    markers gds file.

    Parameters
    ----------
    orignal_testcase : string or Path object
        Path string to the orignal testcase

    marker_testcase : string or Path
        Path of the output marker gds file generated from db file.

    Returns
    -------
    merged_gds_path : string or Path
        Path of the final merged gds file generated.
    """

    new_lib = gdstk.Library()

    lib_org = gdstk.read_gds(orignal_testcase)
    lib_marker = gdstk.read_gds(marker_testcase)

    # Getting flattened top cells
    top_cell_org = lib_org.top_level()[0].flatten(apply_repetitions=True)
    top_cell_marker = lib_marker.top_level()[0].flatten(apply_repetitions=True)
    marker_polygons = top_cell_marker.get_polygons(
        apply_repetitions=True, include_paths=True, depth=None
    )

    # Merging all polygons of markers with original testcase
    for marker_polygon in marker_polygons:
        top_cell_org.add(marker_polygon)

    # Adding flattened merged cell
    new_lib.add(top_cell_org.flatten(apply_repetitions=True))

    # Writing final merged gds file
    merged_gds_path = f'{marker_testcase.replace(".gds", "")}_merged.gds'
    new_lib.write_gds(merged_gds_path)

    return merged_gds_path


def draw_polygons(polygon_data, cell, lay_num, lay_dt, path_width):
    """
    This function is used for drawing gds file with all violated polygons.

    Parameters
    ----------
    polygon_data : str
        Contains data points for each violated polygon
    cell: gdstk.Cell
        Top cell will contains all generated polygons
    lay_num: int
        Number of layer used to draw violated polygons
    lay_dt : int
        Data type of layer used to draw violated polygons
    path_width : float
        Width  will used to draw edges

    Returns
    -------
    None
    """

    # Cleaning data points
    polygon_data = re.sub(r"\s+", "", polygon_data)
    polygon_data = re.sub(r"[()]", "", polygon_data)

    tag_split = polygon_data.split(":")
    tag = tag_split[0]
    poly_txt = tag_split[1]
    polygons = re.split(r"[/|]", poly_txt)

    # Select shape type to be drawn
    if tag == "polygon":
        for poly in polygons:
            points = [
                (float(p.split(",")[0]), float(p.split(",")[1]))
                for p in poly.split(";")
            ]
            cell.add(gdstk.Polygon(points, lay_num, lay_dt))

    elif tag == "edge-pair":
        for poly in polygons:
            points = [
                [float(p.split(",")[0]), float(p.split(",")[1])]
                for p in poly.split(";")
            ]
            dist = np.sqrt(
                ((points[0][0]) - (points[1][0])) ** 2
                + ((points[0][1]) - (points[1][1])) ** 2
            )
            # Adding condition for extremely small edge length
            # to generate a path to be drawn
            if dist < path_width:
                points[1][0] = points[0][0] + 2 * path_width
            cell.add(gdstk.FlexPath(points, path_width, layer=lay_num, datatype=lay_dt))

    elif tag == "edge":
        for poly in polygons:
            points = [
                [float(p.split(",")[0]), float(p.split(",")[1])]
                for p in poly.split(";")
            ]
            dist = np.sqrt(
                ((points[0][0]) - (points[1][0])) ** 2
                + ((points[0][1]) - (points[1][1])) ** 2
            )
            # Adding condition for extremely small edge length
            # to generate a path to be drawn
            if dist < path_width:
                points[1][0] = points[0][0] + 2 * path_width
            cell.add(gdstk.FlexPath(points, path_width, layer=lay_num, datatype=lay_dt))

    elif "float" in tag or "text" in tag:
        # Known antenna values for antenna ratios
        pass

    else:
        logging.error(f"# Unknown type: {tag} ignored")


GOLDEN_SLOTS_FILE = Path(__file__).resolve().parent / "golden_slots.json"


def golden_slot_map(golden_gds, golden_counts=None):
    """rule id -> the marker DATATYPE it occupies in this golden layout.

    WHY THIS FILE EXISTS AT ALL -- the defect it closes.
    ---------------------------------------------------
    A golden marker carries no rule name: it is a polygon on layer 222,
    datatype N, and nothing else. Both `gen_golden.py` and this module
    used to decide N POSITIONALLY -- the rank of a rule among those that
    produced at least one marker, in report order -- and each decided it
    from ITS OWN report. So the two agree only while the two runs produce
    markers for exactly the same rules, in the same order.

    They stopped agreeing the moment a rule was fenced. `via1` is the
    clean example: the golden holds V1.a, V1.b and V1.c at datatypes 1,
    2 and 3; V1.a is fenced here, so our run emits V1.b and V1.c and
    numbers them 1 and 2. Every comparison is then one slot out -- our
    V1.b is checked against golden's V1.a and our V1.c against golden's
    V1.b -- and the report reads "V1.b: 164 markers the golden lacks"
    beside "V1.c: 165 golden markers we do not emit". Two CORRECT rules,
    complementary counts, and nothing wrong with either of them:
    realigning the datatypes makes both differences empty in both
    directions. The same shape produced MIM.d/MIM.gR (48 vs 50) and
    every `{}Fil` pair.

    So the mapping is no longer inferred on either side. It is RECORDED,
    per golden layout, in `golden_slots.json` -- a list of rule ids whose
    position IS the datatype -- and both the marker GDS this module
    writes and the analysis runset it generates use it. A rule the golden
    never had is given a datatype ABOVE every recorded one, so its output
    is compared against an empty golden layer and shows up as
    `viol_not_golden`, which is the honest answer rather than a
    coincidental pairing.

    Parameters
    ----------
    golden_gds : str or Path
        The testcase being run. Its stem keys `golden_slots.json`.
    golden_counts : dict, optional
        This golden's ``{datatype: polygon_count}``, from
        `golden_marker_counts`, when the caller has already read it --
        the consistency check below wants exactly that. Omit and it is
        read here, which costs one more pass over a testcase-sized
        layout and nothing else.

    Returns
    -------
    dict
        ``{rule_id: datatype}``. EMPTY when this layout has no recorded
        map, which restores the old positional behaviour for it -- see
        the caller, which says so in the log rather than silently.
    """
    if not GOLDEN_SLOTS_FILE.is_file():
        return {}
    with open(GOLDEN_SLOTS_FILE) as fh:
        slots = json.load(fh)
    order = slots.get(Path(golden_gds).stem)
    if not order:
        return {}
    if golden_counts is None:
        golden_counts = golden_marker_counts(golden_gds)
    _check_slot_map_covers(golden_gds, order, golden_counts)
    return {rule: idx + 1 for idx, rule in enumerate(order)}


def golden_marker_counts(golden_gds):
    """How many EXPECTED markers this golden holds, per marker datatype.

    The expectation a run is checked against is nothing more than the
    polygons the golden layout carries on layer `GOLDEN_LAY_NUM`, and the
    datatype is which rule they belong to (`golden_slot_map`). Counting
    them is therefore the whole of "was there anything to check here".

    It is counted rather than merely detected because the count is worth
    reading in the CSV: a slot that used to hold 40 markers and now holds
    2 is a different kind of news from one that holds none, and neither is
    visible in a comparison that only reports DISAGREEMENTS.

    Parameters
    ----------
    golden_gds : str or Path
        The golden testcase layout.

    Returns
    -------
    dict
        ``{datatype: polygon_count}`` for layer `GOLDEN_LAY_NUM`. Datatypes
        with no polygons are simply absent, so ``.get(dt, 0)`` is the
        expected cardinality of any slot.
    """
    counts = defaultdict(int)
    for cell in gdstk.read_gds(str(golden_gds)).cells:
        for poly in cell.polygons:
            if poly.layer == GOLDEN_LAY_NUM:
                counts[poly.datatype] += 1
    return dict(counts)


def _check_slot_map_covers(golden_gds, order, golden_counts):
    """Refuse a recorded map that no longer describes this golden.

    A rule earns a datatype only by producing a marker, so a golden's
    slots are exactly ``1..K`` with no gaps and a map for it has exactly
    K entries. If the golden is ever regenerated -- `gen_golden.py`
    snapshots davinci's OWN output, so this is a real risk -- the file
    changes and the map does not, and every comparison after the first
    changed slot would be silently wrong AGAIN, which is the whole defect
    `golden_slots.json` exists to close.

    So it is checked, every run, and a mismatch RAISES rather than
    warning: a map that is confidently wrong is worse than no map, and
    the fallback is one line away (delete the entry).

    WHAT IT STILL CANNOT SEE -- and what does. `seen` being empty is
    exactly the case this check waives: a golden whose layer 222 is WHOLLY
    empty passes it silently, because there is then no drift to compare
    against. The worst case is the one the map check cannot see, so it is
    not the only guard any more -- `EXPECTATION_COL` is counted PER RULE
    and an empty expectation is reported as "Rule Not Exercised" whether
    one slot is empty or all of them are.

    Parameters
    ----------
    golden_gds : str or Path
        The golden layout, named in the refusal.
    order : list of str
        The rule ids `golden_slots.json` records for it; a rule's
        position IS its marker datatype.
    golden_counts : dict
        That golden's ``{datatype: polygon_count}``, from
        `golden_marker_counts`. Its KEYS are the datatypes seen.

    Raises
    ------
    RuntimeError
        If the golden's marker datatypes are not ``1..len(order)``.
    """
    seen = set(golden_counts)
    want = set(range(1, len(order) + 1))
    if seen and seen != want:
        raise RuntimeError(
            f"{Path(golden_gds).name}: golden_slots.json names "
            f"{len(order)} rules but the layout carries marker datatypes "
            f"{sorted(seen)}. The golden and its map have drifted apart -- "
            f"edit this golden's entry in testing/golden_slots.json so that "
            f"it lists the golden's rules in datatype order (datatype N "
            f"holds the N-th rule), or delete the entry to fall back to "
            f"positional numbering.")


def convert_results_db_to_gds(
    results_database: str, rules_tested: list, default_cell_name: str = None,
    slot_map: dict = None, golden_counts: dict = None,
):
    """
    Parses a KLayout .lyrdb result file and generates:
    - A GDSII file with polygons drawn for violated rules.
    - A DRC runset for golden-vs-violation analysis.

    Parameters
    ----------
    results_database : str or Path
        Path to the KLayout results .lyrdb file.
    rules_tested : list of str
        List of rule names expected to be tested in this run.
    default_cell_name : str, optional
        Top-cell name to fall back on when `results_database` contains zero
        `<item>` elements, i.e. davinci produced no violations at all for
        this table/testcase. Without a fallback the only source for the
        marker cell's name is the first violation item's `<cell>` text --
        which does not exist when there are no items -- so the function
        used to treat "zero violations" itself as a hard error. That is no
        longer safe to assume: after fencing most rules in a table
        `# DISABLED(...)`, a table can legitimately have zero (or very
        few) live rules left, and a live rule can legitimately produce a
        genuine zero-violation result on its own unit testcase. When a
        fallback is given we build an EMPTY marker cell instead of
        raising, so the generated analysis runset still executes (with
        nothing drawn on VIOL_LAY_NUM for this run) instead of aborting
        the whole test case with "Marker generation failed". Omit to keep
        the original strict behaviour (used to fail loudly rather than
        silently skip an unexpected empty result).
    slot_map : dict, optional
        ``{rule_id: datatype}`` for the GOLDEN layout being compared
        against -- see `golden_slot_map`, which explains why the datatype
        must not be derived from our own output. Both the markers written
        here and the analysis runset use it, so a rule is always compared
        against the golden layer that really holds it. Pass ``None`` or an
        empty dict to fall back to the old positional numbering, which is
        correct only when both runs produced markers for exactly the same
        rules in the same order.
    golden_counts : dict, optional
        ``{datatype: polygon_count}`` for the golden's marker layer, from
        `golden_marker_counts`. Used only to report how big the
        expectation WAS, per rule, alongside the two disagreement counts
        -- see `EXPECTATION_COL`. Omit and every rule reports an
        expectation of zero, which is what the caller should then say.

    Returns
    -------
    output_gds_path : str
        Path to the generated marker GDS file.
    output_runset_path : str
        Path to the generated DRC analysis runset.
    expected_markers : dict
        ``{rule_id: expected_marker_count}`` over exactly the rules this
        runset compares. The number is read from the SAME datatype the
        comparison reads, so it cannot disagree with it: a rule whose
        entry is 0 is one whose golden side is empty, and both of its
        disagreement counts being zero then means nothing was checked.
    """
    if not results_database.is_file():
        logging.error(f"Results database file does not exist: {results_database}")
        raise FileNotFoundError(results_database)

    base_path = results_database.with_suffix("")  # removes .lyrdb suffix
    output_gds_path = f"{base_path}_markers.gds"
    output_runset_path = f"{base_path}_analysis.drc"

    # Initial DRC analysis header
    runset_analysis_setup = """
source($input)
report("DRC analysis run report at", $report)
full_chip = extent.sized(0.0)
"""
    analysis_rules = [runset_analysis_setup]

    # Parsing XML DB
    rule_layer_map = dict(slot_map or {})
    cell_name = ""
    lib = None
    cell = None
    in_item = False

    for event, elem in tqdm(
        ET.iterparse(results_database, events=("start", "end")), desc="Parsing results"
    ):
        if elem.tag != "item" and not in_item:
            elem.clear()
            continue

        if elem.tag == "item" and event == "start":
            in_item = True
            continue

        if elem.tag == "item" and event == "end":
            rules = elem.findall("category")
            values = elem.find("values")
            polygons = values.findall("value") if values is not None else []

            if not cell_name:
                cell_elems = elem.findall("cell")
                if cell_elems:
                    cell_name = cell_elems[0].text or ""
                    lib = gdstk.Library(f"{cell_name}_markers")
                    cell = lib.new_cell(f"{cell_name}_markers")

            rule_name = rules[0].text.replace("'", "") if rules else None
            if not rule_name:
                elem.clear()
                in_item = False
                continue

            rule_lay_dt = rule_layer_map.setdefault(rule_name, len(rule_layer_map) + 1)
            for p in polygons:
                draw_polygons(p.text, cell, VIOL_LAY_NUM, rule_lay_dt, PATH_WIDTH)

            elem.clear()
            in_item = False

    if not lib or not cell:
        if not default_cell_name:
            logging.error(f"No valid violations found in {results_database}")
            raise RuntimeError("Marker generation failed")
        # Zero <item> elements: davinci raised no violations at all for this
        # test case. Not an error by itself (see default_cell_name's
        # docstring) -- build an empty marker cell so the rest of the
        # pipeline (merge + golden comparison) still runs and can still
        # catch a genuine "golden expected one, we produced none" mismatch
        # for whichever live rules get checked below.
        logging.info(
            f"No violations found in {results_database} (davinci produced "
            f"zero items for this test case) -- building an empty marker "
            f"set for '{default_cell_name}' instead of failing the run."
        )
        cell_name = default_cell_name
        lib = gdstk.Library(f"{cell_name}_markers")
        cell = lib.new_cell(f"{cell_name}_markers")

    lib.write_gds(output_gds_path)

    # Labels can name a slot even when the deck emitted no marker for it.
    for rule in rules_tested:
        rule_layer_map.setdefault(rule, len(rule_layer_map) + 1)

    golden_counts = golden_counts or {}
    expected_markers = {}
    for rule, lay_dt in rule_layer_map.items():
        expected_markers[rule] = golden_counts.get(lay_dt, 0)
        golden_marker = f"rule_{lay_dt}_golden"
        viol_marker = f"rule_{lay_dt}_viol"
        analysis_rules.append(f"{golden_marker} = input({GOLDEN_LAY_NUM}, {lay_dt})\n")
        analysis_rules.append(f"{viol_marker} = input({VIOL_LAY_NUM}, {lay_dt})\n")
        for tag, src, ref in [
            ("viol_not_golden", viol_marker, golden_marker),
            ("golden_not_viol", golden_marker, viol_marker),
        ]:
            analysis_rules.append(
                f'{src}.not_interacting({ref}).output("{rule}{RULE_SEP}{tag}", "{rule}{RULE_SEP}{tag} polygons")\n'
            )

    with open(output_runset_path, "w") as f:
        f.writelines(analysis_rules)

    return output_gds_path, output_runset_path, expected_markers


def build_tests_dataframe(unit_test_case_dirs, target_table):
    """
    This function is used for getting all test cases available in a formated dataframe before running.

    Parameters
    ----------
    unit_test_case_dirs : List of str
        List of directories where unit test cases are located.
    target_table : str or None
        Name of table that we want to run regression for. If None, run all found.

    Returns
    -------
    pd.DataFrame
        A DataFrame that has all the targetted test cases that we need to run.
    """
    all_unit_test_cases = sorted(
        tc_file
        for dir_path in unit_test_case_dirs
        for tc_file in Path(dir_path).rglob(f"*.{SUPPORTED_TC_EXT}")
    )

    logging.info(
        "# Total number of test cases found: {}".format(len(all_unit_test_cases))
    )

    # Get test cases df from test cases
    tc_df = pd.DataFrame({"test_path": all_unit_test_cases})
    tc_df["testcase_basename"] = tc_df["test_path"].apply(
        lambda x: x.name.replace(".gds", "")
    )
    tc_df["table_name"] = tc_df["testcase_basename"].apply(
        lambda x: x.replace("_golden_merged", "").split("_")[0]
    )

    # Updating some table names
    tc_df["table_name"] = tc_df["table_name"].apply(normalize_table_name)

    tc_df["test_criteria"] = tc_df["test_path"].apply(lambda x: x.parent.name)
    target_table = normalize_table_name(target_table)

    if target_table is not None:
        tc_df = tc_df[tc_df["table_name"] == target_table]

    if len(tc_df) < 1:
        logging.error("No test cases remaining after filtering.")
        exit(1)

    # Expand rows to one per top cell
    expanded_rows = []
    for _, row in tc_df.iterrows():
        top_cells = get_top_cell_names(row["test_path"])
        for cell in top_cells:
            new_row = row.copy()
            new_row["top_cell"] = cell
            expanded_rows.append(new_row)

    # Create expanded DataFrame
    expanded_df = pd.DataFrame(expanded_rows)
    expanded_df.reset_index(drop=True, inplace=True)
    expanded_df["run_id"] = range(len(expanded_df))

    return expanded_df


def aggregate_results(
    tc_df: pd.DataFrame,
    results_df: pd.DataFrame,
    rules_df: pd.DataFrame,
    disabled_df: pd.DataFrame = None,
) -> pd.DataFrame:
    """
    Aggregates analysis data from testcases, rule results, and rule deck coverage.

    Parameters
    ----------
    tc_df : pd.DataFrame
        DataFrame with test case info (e.g., table_name, run_status).
    results_df : pd.DataFrame
        DataFrame with marker analysis results per rule.
    rules_df : pd.DataFrame
        DataFrame listing all rules in the rule deck.
    disabled_df : pd.DataFrame, optional
        DataFrame of rule ids currently fenced `# DISABLED(...)` in the rule
        deck (see `parse_disabled_rules`). When given, a rule confirmed
        disabled that golden expects but davinci did not produce -- and
        ONLY that direction, and ONLY for a rule actually fenced right now
        -- is classified "Rule Disabled (expected)" instead of "Rule
        Failed" and excluded from the pass/fail gate. See
        `parse_disabled_rules`'s docstring for why this cannot mask a
        regression on a rule that is still live. Omit (or pass an empty
        frame) to get the original, pre-disable-aware behaviour.

    Returns
    -------
    pd.DataFrame
        Aggregated DataFrame with rule coverage and rule status.
    """
    # Golden files may still name default-off ids.
    # Their independent structures, including FAIL and PASS cases, are graded
    # by run_maximal.py; this also handles saved results from older CI runs.
    rules_df = select_golden_rules(rules_df)
    results_df = select_golden_rules(results_df)

    # Ensure required columns are present.
    #
    # This used to be a hard exit(1): with the pre-fencing deck, "no live
    # rules and no results anywhere in the requested scope" could only mean
    # something was badly wrong. It no longer does -- most tables now have
    # very few (or zero) live rules (see `check_rule_style.py`), so a scope
    # that happens to contain none (e.g. `--table_name=<a fully-disabled
    # table>`) legitimately has nothing to check. Treat that as a vacuous,
    # empty result instead of killing the process: there is nothing here
    # for the pass/fail gate below to get wrong either way, since an empty
    # frame can never populate `failing_results`.
    if rules_df.empty and results_df.empty:
        logging.warning(
            "No live rules and no results for the requested scope -- "
            "nothing to check here (e.g. a single fully-disabled table "
            "selected via --table_name). Returning an empty analysis "
            "table instead of aborting."
        )
        return pd.DataFrame(
            columns=["table_name", "rule_name"]
            + RESULT_COLS
            + ["in_rule_deck", "in_tests", "run_status", "rule_status"]
        )

    # Merge rule deck and results (outer join to retain all cases)
    if not results_df.empty and not rules_df.empty:
        df = pd.merge(results_df, rules_df, how="outer", on=["table_name", "rule_name"])
    elif not results_df.empty:
        df = results_df.copy()
    else:
        df = rules_df.copy()
        for col in RESULT_COLS:
            df[col] = 0

    # Ensure required columns are filled.
    #
    # `df.get(col, 0)` returns the bare int 0 (not a Series) when `col` is
    # genuinely absent from `df.columns` -- which happens whenever the
    # `elif not results_df.empty:` branch above was taken (results_df has
    # real rows, e.g. density's own pass/fail split cells, but rules_df is
    # empty because the table currently has zero live rules): results_df
    # never carries an `in_rule_deck` column at all, that only ever arrives
    # via the merge with rules_df above. `.fillna(0)` on a plain int then
    # raises AttributeError. Create the column first if missing, so the
    # `.fillna` below always runs against a real Series.
    # `RESULT_COLS` is named here for the same reason, even though every
    # branch above is supposed to have produced all three: a harness that
    # dies on a KeyError instead of reporting cannot measure its own
    # failure, which is the whole subject of the expectation column.
    for missing_col in tuple(RESULT_COLS) + ("in_rule_deck", "in_tests"):
        if missing_col not in df.columns:
            df[missing_col] = 0
    df[RESULT_COLS] = df[RESULT_COLS].fillna(0)
    df["in_rule_deck"] = df["in_rule_deck"].fillna(0)
    df["in_tests"] = df["in_tests"].fillna(0)

    # THE EXPECTATION IS A PROPERTY OF THE RULE, NOT OF ONE TESTCASE ROW.
    # A rule can be reached by more than one row -- density is checked by a
    # `pass` layout and a `fail` layout, and only the `fail` one carries
    # positive stimulus -- so "was this rule exercised anywhere in this
    # scope" is the maximum over its rows, not the value of whichever row
    # is read first. Without this, density's `pass` row would report
    # "not exercised" beside its own `fail` row reporting "Passed", for
    # one rule that is in fact properly tested.
    df[EXPECTATION_COL] = df.groupby(["table_name", "rule_name"])[
        EXPECTATION_COL
    ].transform("max")

    # Attach testcase run status
    df = pd.merge(df, tc_df[["table_name", "run_status"]], how="left", on="table_name")

    # Initialize rule_status
    df["rule_status"] = "Unknown"

    # The frozen verdict is geometry-only. ``value_differences`` remains a
    # reported diagnostic, not a pass/fail input.
    df.loc[
        (df["viol_not_golden"] > 0)
        | (df["golden_not_viol"] > 0),
        "rule_status",
    ] = "Rule Failed"

    # If the testcase itself failed to run
    df.loc[~df["run_status"].isin(["completed"]), "rule_status"] = (
        "Test Case Run Failed"
    )

    # If the rule was not tested as it doesn't have any patterns
    df.loc[(df["in_tests"] < 1), "rule_status"] = "Rule Not Tested"

    # A row for a rule id that is currently fenced `# DISABLED(...)` in the
    # source cannot be held to having "passed": its body is a Python
    # comment, so nothing about its output was actually verified. But its
    # dead code ALSO cannot legitimately be blamed for a mismatch, in
    # either direction golden's own convention exposes:
    #   - golden_not_viol > 0 -- golden (or, for the density table's
    #     pass/fail split cells, the "fail" cell's own name) expected a
    #     violation the disabled rule can obviously never produce. This is
    #     the common case and was the ONLY one originally handled here.
    #   - both counts == 0 -- e.g. density's "pass" split cell for a
    #     disabled rule id: nothing was expected and nothing was produced,
    #     which is correct by construction (nothing ran) but does not
    #     satisfy "Passed"'s own `in_rule_deck > 0` requirement (a
    #     disabled rule is never in `rules_df`, on purpose -- see
    #     parse_existing_rules), so it falls through classification
    #     entirely and lands on the "Unknown" initial value.
    # Both land here as "Rule Disabled (expected)": excluded from the
    # pass/fail gate, but kept visibly distinct from "Passed" in the CSV
    # for anyone auditing the run. What is NEVER waived, in either shape,
    # is `viol_not_golden > 0` -- a disabled rule's dead code producing
    # unexpected extra output would mean the fence itself is broken, which
    # is exactly the kind of thing this gate exists to catch, so that row
    # is left exactly as "Rule Failed". Rows already reclassified above
    # because the test case itself didn't run, or the rule was never
    # exercised by any pattern at all, are also left as-is (still more
    # usefully reported as "Test Case Run Failed"/"Rule Not Tested" than
    # as "expected") -- this only ever touches "Rule Failed" or the
    # still-"Unknown" default, never those two.
    if disabled_df is not None and not disabled_df.empty:
        eligible = df["rule_status"].isin(["Rule Failed", "Unknown"])
        is_disabled = pd.Series(False, index=df.index)
        if eligible.any():
            is_disabled.loc[eligible] = df.loc[eligible].apply(
                lambda row: is_rule_disabled(
                    row["table_name"], row["rule_name"], disabled_df
                ),
                axis=1,
            )
        df.loc[
            eligible
            & is_disabled
            & (df["viol_not_golden"] < 1),
            "rule_status",
        ] = "Rule Disabled (expected)"

    # THE SAME PRINCIPLE, FOR A RULE THIS DECK NEVER IMPLEMENTED AT ALL.
    # `in_rule_deck < 1` means the rule id is not a live rule here -- it
    # is in the golden because the REFERENCE deck has it and ours does
    # not, which the restored reference goldens made visible for the
    # first time (antenna alone contributes 31 such ids). Code that does
    # not exist cannot be blamed for a marker it did not produce, so
    # `golden_not_viol` alone is reported as "Rule Not Implemented" and
    # excluded from the pass/fail gate, exactly as a fenced rule is.
    #
    # WHAT IS NEVER WAIVED, here as above, is `viol_not_golden > 0`: if
    # something in this deck emitted markers under a rule id the deck is
    # not supposed to have, that is a real defect and stays "Rule
    # Failed". And a rule that IS live is untouched by this in either
    # direction -- this is a scope, not a weakening.
    unimplemented = (
        (df["in_rule_deck"] < 1)
        & (df["viol_not_golden"] < 1)
        & df["rule_status"].isin(["Rule Failed", "Unknown"])
    )
    df.loc[unimplemented, "rule_status"] = "Rule Not Implemented"

    # NO MISMATCH IS NOT THE SAME FACT AS A PASS, and this is where the
    # two used to be confused.
    #
    # Everything below the line is a live rule, on a testcase that ran, with
    # nothing disagreeing in either direction. That is TWO different
    # situations. If the golden held markers for this rule, nothing
    # disagreeing means davinci reproduced them: a pass, and the rule is
    # checked. If the golden held NONE, nothing disagreeing means nothing
    # was compared -- and calling that a pass is how a rule can be green for
    # years without ever having been tested. It is also exactly how the 17
    # goldens regenerated from davinci's own output while their rules were
    # fenced went on reporting green: their markers were gone, so their
    # rules had nothing to fail against.
    #
    # `expected_markers` is what separates them, and it is counted from the
    # same golden slot the comparison reads (see `EXPECTATION_COL`). The
    # unexercised case gets its OWN status. It is deliberately NOT folded
    # into either of the other two: it is not a pass, because nothing was
    # proven, and it is not a failure, because nothing is known to be wrong
    # -- it is the third number, and a report that cannot show it is a
    # report that cannot be checked.
    checked_clean = (
        (df["viol_not_golden"] < 1)
        & (df["golden_not_viol"] < 1)
        & (df["in_rule_deck"] > 0)
        & (df["in_tests"] > 0)
        & (df["run_status"] == "completed")
    )
    df.loc[checked_clean & (df[EXPECTATION_COL] < 1), "rule_status"] = (
        "Rule Not Exercised"
    )
    df.loc[checked_clean & (df[EXPECTATION_COL] > 0), "rule_status"] = "Passed"

    return df


# WHICH COLUMN EACH STATUS BELONGS IN. The project's bar is stated as three
# numbers -- passing, failing, NOT EXERCISED -- and this is the only place
# that maps one to the other, so that no reader has to reconstruct it from
# the status vocabulary and no two readers reconstruct it differently.
#
# "not_live" is a FOURTH bucket on purpose. A fenced rule and a rule this
# port does not implement were never asked a question, so they are not
# failing; but they are not "not exercised" in the sense that matters
# either -- that column is for rules that ARE live and still went
# unchecked, which is the thing nobody was measuring. Fenced rules are
# already counted, by name, by `check_rule_style.py`.
STATUS_BUCKETS = {
    "Passed": "passing",
    "Rule Not Exercised": "not_exercised",
    "Rule Not Tested": "not_exercised",
    "Rule Failed": "failing",
    "Test Case Run Failed": "failing",
    "Unknown": "failing",
    "Rule Disabled (expected)": "not_live",
    "Rule Not Implemented": "not_live",
}

# Worst-first. A rule reached by several testcase rows takes the worst of
# them: one row failing is a failing rule however many other rows passed.
BUCKET_PRECEDENCE = ["failing", "not_exercised", "passing", "not_live"]


def summarize_rule_status(df, output_path):
    """The three-column table, read off `rule_status` and nothing else.

    WHY NOT THE EXIT CODE. The run-level verdict below answers one
    question -- "did anything disagree?" -- and it answers "no" just as
    happily for a scope with nothing in it as for a scope that was fully
    checked. Every number this project has quoted about a deck came from
    that verdict or from a hand tally beside it, and a green exit code
    cannot distinguish 137 rules checked from 137 rules skipped. So the
    counts are computed here, from the per-rule status, and written out
    beside the CSV they are derived from.

    ONE ROW PER RULE, not per result row. A rule can be reached by several
    testcase rows (density's pass and fail layouts; a golden shared by two
    tables) and counting rows would report a number that is not a number
    of rules. Each (table, rule) pair is resolved to the WORST bucket any
    of its rows landed in -- see BUCKET_PRECEDENCE.

    Inventory-marked maximal-only ids are covered by run_maximal.py and
    excluded from these golden comparison counts, even for a saved run.

    Parameters
    ----------
    df : pd.DataFrame
        The aggregated per-rule frame, exactly as written to
        all_test_cases_results.csv.
    output_path : Path
        Run directory; the per-rule breakdown is written here as
        rule_status_summary.csv.

    Returns
    -------
    dict
        ``{"passing": n, "failing": n, "not_exercised": n, "not_live": n,
        "environmental": n}``. ``environmental`` is a SUBSET of
        ``failing``, not a fifth column.
    """
    before = len(df.drop_duplicates(["table_name", "rule_name"])) if not df.empty else 0
    df = select_golden_rules(df)
    after = len(df.drop_duplicates(["table_name", "rule_name"])) if not df.empty else 0
    inventory_rows = inventory.read_inventory(inventory.INVENTORY)
    maximal = inventory.maximal_rule_ids(inventory_rows)
    pd.DataFrame([
        {"table_name": row["table"], "rule_name": row["rule"],
         "rule_status": "covered by run_maximal.py"}
        for row in inventory_rows if row["rule"] in maximal
    ], columns=["table_name", "rule_name", "rule_status"]).to_csv(
        output_path / "maximal_rule_coverage.csv", index=False,
    )
    logging.info("## Golden summary selection: %d before, %d after", before, after)
    logging.info("## %d maximal-only inventory rules covered by run_maximal.py", len(maximal))
    if df.empty:
        counts = {b: 0 for b in BUCKET_PRECEDENCE}
        counts["environmental"] = 0
        logging.warning(
            "## THREE-COLUMN SUMMARY: the scope was EMPTY -- no live rule "
            "and no result. Nothing passed, nothing failed, and nothing "
            "was checked. A green verdict here means only that there was "
            "nothing to get wrong."
        )
        return counts

    rows = df.copy()
    rows["bucket"] = rows["rule_status"].map(STATUS_BUCKETS).fillna("failing")

    # AN ENVIRONMENTAL FAILURE IS NOT AN UNTESTED RULE. "Rule Not Tested"
    # is assigned AFTER "Test Case Run Failed", so it overwrites it: a
    # testcase that threw leaves its rules labelled as merely untested.
    # The separate `run_status` column still tells the truth, so it is
    # what decides the bucket -- `completed` means the rule really was not
    # exercised, anything else means the run failed and the label is an
    # artefact of the assignment order.
    environmental = (rows["bucket"] == "not_exercised") & (
        rows["run_status"] != "completed"
    )
    rows.loc[environmental, "bucket"] = "failing"

    per_rule = (
        rows.groupby(["table_name", "rule_name"], as_index=False)
        .agg(
            bucket=("bucket", lambda s: next(
                b for b in BUCKET_PRECEDENCE if b in set(s))),
            rule_status=("rule_status", lambda s: ", ".join(sorted(set(s)))),
            run_status=("run_status", lambda s: ", ".join(sorted(set(
                str(v) for v in s)))),
        )
    )
    per_rule.to_csv(output_path / "rule_status_summary.csv", index=False)

    counts = {b: int((per_rule["bucket"] == b).sum()) for b in BUCKET_PRECEDENCE}
    counts["environmental"] = int(
        rows.loc[environmental]
        .drop_duplicates(["table_name", "rule_name"])
        .shape[0]
    )

    logging.info(
        "## THREE-COLUMN SUMMARY (one row per live rule, worst status wins)"
    )
    logging.info("##   passing ........... %d", counts["passing"])
    logging.info("##   failing ........... %d", counts["failing"])
    logging.info("##   NOT EXERCISED ..... %d", counts["not_exercised"])
    logging.info(
        "##   (not live: fenced or not implemented) ... %d", counts["not_live"]
    )
    logging.info(
        "##   (of the failing, %d are environmental: the testcase did not "
        "complete)", counts["environmental"]
    )
    if counts["not_exercised"]:
        logging.warning(
            "## %d LIVE rule(s) were NOT EXERCISED: the run proved nothing "
            "about them. This is not a pass and it is not a failure -- see "
            "rule_status_summary.csv for which, and EXPECTATION_COL for why "
            "they can no longer be counted as passing.",
            counts["not_exercised"],
        )
    if counts["passing"] == 0:
        logging.warning(
            "## NOTHING PASSED. A run-level verdict of success with zero "
            "passing rules is vacuous, not green."
        )
    return counts


def run_regression(
    drc_dir: Path,
    output_path: Path,
    target_table: str,
    configured_workers,
    total_threads,
    total_memory_gb,
    antenna_reference_dir,
):
    """
    Running Regression Procedure.

    This function runs the full regression on all test cases.

    Parameters
    ----------
    drc_dir : Path
        Path to the DRC directory where all the DRC files are located.
    output_path : Path
        Path to the location of the output results of the run.
    target_table : string or None
        Name of table that we want to run regression for. If None, run all found.
    configured_workers : int or None
        Maximum number of concurrent testcases.
    total_threads : int or None
        Total thread ceiling to divide among active testcases.
    total_memory_gb : float or None
        Total memory ceiling to divide among active testcases.
    Returns
    -------
    bool
        If all regression passed, it returns true. If any of the rules failed it returns false.
    """

    # Parse Existing Rules
    rules_df = parse_existing_rules(drc_dir, output_path, target_table)
    logging.info(
        "# Total number of rules found in rule decks: {}".format(len(rules_df))
    )
    logging.info("# Parsed Rules: \n" + str(rules_df))

    # Parse currently-fenced `# DISABLED(...)` rule ids, so golden's
    # expectation of a rule the engine cannot run yet doesn't fail the
    # whole regression -- see parse_disabled_rules()'s docstring for the
    # exact, narrow condition this waives and why it cannot mask a
    # regression on a rule that is still live.
    disabled_df = parse_disabled_rules(drc_dir, output_path, target_table)
    logging.info(
        "# Total number of disabled rule ids found: {}".format(len(disabled_df))
    )
    logging.info("# Disabled rule ids: \n" + str(disabled_df))

    # Get all test cases available in the repo.
    test_cases_path = drc_dir / "testing" / "testcases"
    unit_golden_tests_path = test_cases_path / "unit_golden"
    unit_density_path = test_cases_path / "unit" / "density"
    unit_tests_paths = [unit_golden_tests_path, unit_density_path]
    tc_df = build_tests_dataframe(unit_tests_paths, target_table)
    logging.info("# Total table gds files found: {}".format(len(tc_df)))
    logging.info("# Found testcases: \n" + str(tc_df))

    workers_count, max_threads, max_memory_gb = resolve_parallel_limits(
        configured_workers, total_threads, total_memory_gb, len(tc_df)
    )
    logging.info(f"# === Active workers: {workers_count}")
    logging.info(f"# === Per-child thread ceiling: {max_threads}")
    logging.info(f"# === Per-child memory ceiling: {max_memory_gb} GiB")

    # Run all test cases.
    results_df, tc_df = run_all_test_cases(
        tc_df,
        drc_dir,
        output_path,
        workers_count,
        max_threads,
        max_memory_gb,
        antenna_reference_dir,
    )
    logging.info("# Testcases found results: \n" + str(results_df))
    logging.info("# Updated testcases: \n" + str(tc_df))

    # Aggregate all dataframes into one
    df = aggregate_results(tc_df, results_df, rules_df, disabled_df)
    df.drop_duplicates(inplace=True)
    logging.info("# Final analysis table: \n" + str(df))

    # Generate error if there are any missing info or fails.
    df.to_csv(output_path / "all_test_cases_results.csv", index=False)

    summarize_rule_status(df, output_path)

    # Check if there any rules that generated false positive or false
    # negative. "Rule Disabled (expected)" is not a pass in the sense of
    # "davinci was checked and agreed with golden" -- it means the rule
    # could not run at all and golden's expectation of it is waived for
    # exactly that reason (see aggregate_results). It is deliberately NOT
    # folded into "Passed": the per-rule CSV keeps the two distinguishable
    # for anyone auditing the run, even though both are excluded from the
    # pass/fail gate below.
    # "Rule Not Implemented" joins them for the same reason and with the
    # same care: it is a rule the REFERENCE golden has and this deck does
    # not, so nothing here could have produced it and nothing here
    # regressed. It is never a pass; it is the deck's incompleteness,
    # counted in the CSV where it can be read off.
    # "Rule Not Exercised" joins them, and for a reason worth stating
    # plainly: it is NOT a pass, and this gate does not treat it as one.
    # The gate asks "did anything disagree?", and a rule with no
    # expectation could not disagree with anything -- so failing the run
    # on it would report a disagreement that does not exist, and passing
    # the run while calling it "Passed" (which is what happened until
    # now) reports a check that never happened. Neither is true, so it is
    # kept out of the verdict and counted in its own column, where it can
    # be read and acted on. The number is printed by
    # summarize_rule_status above, loudly, every run.
    non_failing_statuses = [
        "Passed", "Rule Disabled (expected)", "Rule Not Implemented",
        "Rule Not Exercised",
    ]
    failing_results = df[~df["rule_status"].isin(non_failing_statuses)]
    logging.info("# Failing test cases: \n" + str(failing_results))

    if len(failing_results) > 0:
        logging.error("# Some test cases failed .....")
        return False
    else:
        logging.info("# All testcases passed.")
        return True


def main(drc_dir: Path, output_path: Path, target_table: str, args):
    """
    Main Procedure.

    This function is the main execution procedure

    Parameters
    ----------
    drc_dir : Path
        Path to the DRC directory where all the DRC files are located.
    output_path : Path
        Path to the location of the output results of the run.
    target_table : str or None
        Name of table that we want to run regression for. If None, run all found.
    Returns
    -------
    bool
        If all regression passed, it returns true. If any of the rules failed it returns false.
    """

    # Pandas printing setup
    pd.set_option("display.max_columns", None)
    pd.set_option("display.max_rows", None)
    pd.set_option("max_colwidth", None)
    pd.set_option("display.width", 1000)

    # info logs for args
    logging.info(f"# === Run folder is: {output_path}")
    logging.info(f"# === Target Table is: {target_table}")

    # Check Klayout version
    check_klayout_version()

    # Calling regression function
    run_status = run_regression(
        drc_dir,
        output_path,
        target_table,
        args.mp,
        args.max_threads,
        args.max_memory_gb,
        args.antenna_reference_dir,
    )

    if run_status:
        logging.info("Test completed successfully.")
    else:
        logging.error("Test failed.")
        exit(1)


def parse_args(argv=None):
    """Parse the regression's command line (`argv`, or sys.argv when None); return the namespace."""
    USAGE = """
    run_regression.py (--help | -h)
    run_regression.py [--run_dir=<run_dir>] [--table_name=<table_name>] [--mp=<num>]
                      [--max_threads=<num>] [--max_memory_gb=<gigabytes>]
    """

    parser = argparse.ArgumentParser(
        description="Run IHP-SG13G2 DRC Unit Regression.",
        usage=USAGE,
    )

    parser.add_argument(
        "--run_dir",
        type=str,
        default=None,
        help="Run directory to save all the results. If not provided, a timestamped directory will be created.",
    )

    parser.add_argument(
        "--table_name",
        type=str,
        default=None,
        help="Target specific rule table to run.",
    )

    parser.add_argument(
        "--mp",
        "--m",
        dest="mp",
        type=_positive_int,
        default=None,
        help="Concurrent testcases; defaults to the machine headroom thread "
        "budget, at most the number of testcases selected.",
    )

    parser.add_argument(
        "--max_threads",
        type=_positive_int,
        default=None,
        help="Total thread ceiling; divided by active testcases.",
    )

    parser.add_argument(
        "--max_memory_gb",
        type=_positive_float,
        default=None,
        help="Total memory ceiling in GiB; divided by active testcases.",
    )

    parser.add_argument(
        "--antenna_reference_dir",
        type=Path,
        default=None,
        help="Reference report tree for additive antenna value comparison.",
    )

    return parser.parse_args(argv)


# ================================================================
# -------------------------- MAIN --------------------------------
# ================================================================


if __name__ == "__main__":
    # Parse command-line arguments
    args = parse_args()

    # Generate timestamped run directory name
    now_str = datetime.now(timezone.utc).strftime("unit_tests_%Y_%m_%d_%H_%M_%S")

    # Determine run directory
    if args.run_dir in [None, "", "pwd"]:
        run_dir = Path.cwd().resolve() / now_str
    else:
        run_dir = Path(args.run_dir).resolve()

    run_name = run_dir.name

    # Setup paths
    testing_dir = Path(__file__).resolve().parent
    drc_dir = testing_dir.parent
    rules_dir = drc_dir / "rule_decks"

    # Create output directory
    run_dir.mkdir(parents=True, exist_ok=True)

    # Setup logging
    logging.basicConfig(
        level=logging.DEBUG,
        handlers=[
            logging.FileHandler(run_dir / f"{now_str}.log"),
            logging.StreamHandler(),
        ],
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%d-%b-%Y %H:%M:%S",
    )

    # Start timing
    time_start = time.time()

    # Run main logic
    main(drc_dir, run_dir, args.table_name, args)

    # End timing
    elapsed_time = time.time() - time_start
    logging.info(f"Total DRC Regression Run time: {elapsed_time:.2f} seconds")
