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

"""The IHP SG13G2 deck's command-line runner.

Run it as ``python3 run_drc.py --path=<layout> [options]`` (``--help`` lists
the options described in docs/USAGE.md). It validates the options and the
layout path, then starts ONE check process, ``ihp_sg13g2.py``, which reads the
layout once and runs the main deck and -- in the same process -- the antenna
and density decks the run asks for (``--antenna_only`` / ``--density_only``
run ``rule_decks/antenna.py`` / ``rule_decks/density.py`` alone). The check
process plans the run -- the deck's auto setup (``--auto``, always on;
``rule_decks/run_support.py``, `auto_setup`): Davinci decides the rule tables
run at once and their threads and memory, the engine's device setting is the
run's ``--device`` (``auto`` unless given), and a
``--table_jobs``, ``--max_threads`` or ``--max_memory_gb`` given is named in
the log's ``[PLAN]`` line, not used. With more than one table at once it runs
its tables in forked workers (``rule_decks/table_runner.py``) and leaves a
list of part reports, which this runner expands. When the run wrote several
reports, they are merged into ``<layout>_<topcell>_full.lyrdb`` -- or, when
they are all parts of the main deck's report, into that report's own name;
the verdict is read from the report.

This module does not import davinci (only ``importlib.util.find_spec`` checks
that it is installed); the check process does.

Exit status: 0 the report holds no violation; 1 it holds violations (and,
today, some errors found before anything is checked: see `main`); 2 the run
is not a verdict (something asked for was not checked, or the run failed);
128 + N when stopped by signal N.
"""

import argparse
import importlib.util
import math
import os
from pathlib import Path
import platform
import xml.etree.ElementTree as ET
import logging
import re
from datetime import datetime, timezone
import time
import signal
import subprocess
from typing import Dict, List, Set, Union, Tuple
import sys
import uuid
import warnings

import deck_version
from rule_decks import process
from rule_decks import table_runner


def get_rules_with_violations(results_database: Union[str, Path]) -> Set[str]:
    """
    Parse a Davinci/KLayout RDB file and return a set of rule names
    that have reported violations.

    PARSE THE XML; DO NOT SCAN THE BYTES. The report writer compresses
    repeated markup into XML ENTITIES declared in the file's own DOCTYPE:

        <!DOCTYPE report-database [
          <!ENTITY e2 "<category>'Gat.a'</category><cell>gatpoly</cell>"> ]>
        ...
        <item>&e2;<values><value>...</value></values></item>

    so a violated rule's name NEED NOT APPEAR LITERALLY anywhere in the
    file. A byte scan for "<category>" therefore finds nothing for any rule
    whose items were compressed -- which is every edge-pair-valued rule,
    i.e. most space, notch and enclosure checks -- and the run is reported
    as PASSED with the violations sitting in the report it just wrote.

    Measured 2026-09-15 on the IHP unit testcases: 6 of 14 FEOL tables
    passed that way, `gatpoly` among them with 32 violations across 6
    rules. The exit code follows the same branch, so a scripted caller got
    0 on a violating layout.

    `iterparse` expands the entities and streams, so this stays cheap on a
    large report.

    Parameters
    ----------
    results_database : str or Path
        Path to the RDB (.lyrdb) file to read.

    Returns
    -------
    set of str
        Rule names with at least one reported item.
    """

    results_database = Path(results_database)
    if not results_database.is_file():
        logging.error(f"Results database not found: {results_database}")
        raise FileNotFoundError(f"No such file: {results_database}")

    violating_rules = set()
    try:
        for _event, elem in ET.iterparse(results_database, events=("end",)):
            if elem.tag != "item":
                continue
            # BY TAG, never by index. An <item> carries <category>, <cell>
            # and <values>; reading child [1] returns the CELL NAME and
            # reports it as though it were the violated rule.
            name = elem.findtext("category")
            if name:
                violating_rules.add(name.replace("'", "").strip())
            elem.clear()
    except ET.ParseError as exc:
        logging.error(f"Failed to parse results database: {results_database}")
        raise exc

    return violating_rules


def _get_cell_key(cell: ET.Element) -> str:
    """Return a unique key for a <cell> element as name|variant."""
    name_elem = cell.find("name")
    cell_variant = cell.find("variant")
    if name_elem is None or not name_elem.text:
        return ""
    if cell_variant is not None and cell_variant.text:
        return f"{name_elem.text.strip()}|{cell_variant.text.strip()}"
    return f"{name_elem.text.strip()}|"


def _merge_categories(base_categories: ET.Element, new_root: ET.Element):
    """Append every <category> of report `new_root` to `base_categories` (in place)."""
    categories = new_root.find("categories")
    if categories is not None:
        for category in categories.findall("category"):
            base_categories.append(category)


def _merge_cells(base_cells: ET.Element, new_root: ET.Element, existing_keys: set):
    """Append the <cell> entries of `new_root` whose name|variant key is new; record their keys."""
    cells = new_root.find("cells")
    if cells is not None:
        for cell in cells.findall("cell"):
            key = _get_cell_key(cell)
            if key and key not in existing_keys:
                base_cells.append(cell)
                existing_keys.add(key)


def _merge_items(base_items: ET.Element, new_root: ET.Element):
    """Append every <item> (marker) of report `new_root` to `base_items`, in order."""
    items = new_root.find("items")
    if items is not None:
        for item in items.findall("item"):
            base_items.append(item)


def _group_cells_by_base(
    base_cells: ET.Element,
) -> Dict[str, List[Tuple[ET.Element, str]]]:
    """Group the report's <cell> elements by cell name: name -> [(cell, variant or "")]."""
    grouped = {}
    for cell in base_cells.findall("cell"):
        name_elem = cell.find("name")
        variant_elem = cell.find("variant")
        if name_elem is None or not name_elem.text:
            continue
        base_name = name_elem.text.strip()
        variant = (
            variant_elem.text.strip()
            if (variant_elem is not None and variant_elem.text)
            else ""
        )
        grouped.setdefault(base_name, []).append((cell, variant))
    return grouped


def _rename_plain_variants(base_cells: ET.Element, base_items: ET.Element) -> None:
    """Rename plain variants to :org if other variants exist."""
    grouped = _group_cells_by_base(base_cells)
    rename_map = {}

    for base_name, variants in grouped.items():
        unique_variants = set(v for _, v in variants)
        if "" in unique_variants and len(unique_variants) > 1:
            for cell, variant in variants:
                if variant == "":
                    name_elem = cell.find("name")
                    if name_elem is not None and name_elem.text:
                        old = name_elem.text.strip()
                        new = f"{old}:org"
                        rename_map[old] = new
                        name_elem.text = new

    for ref in base_cells.findall(".//ref"):
        parent_elem = ref.find("parent")
        if parent_elem is not None and parent_elem.text:
            pname = parent_elem.text.strip()
            if pname in rename_map:
                parent_elem.text = rename_map[pname]

    for item in base_items.findall("item"):
        cell_elem = item.find("cell")
        if cell_elem is not None and cell_elem.text:
            cname = cell_elem.text.strip()
            if cname in rename_map:
                cell_elem.text = rename_map[cname]


def merge_klayout_drc_reports(input_files: List[str], output_file: str):
    """
    Merge several report databases (.lyrdb) into one, in the order given.

    The first file is the base; the categories, the cells not yet present
    and the items of every later file are appended to it, so rules and
    markers keep the order of the files. A plain cell name that also occurs
    with a variant is renamed ``<name>:org``.

    Parameters
    ----------
    input_files : list of str
        The reports, in deck order (main deck parts, then antenna, then
        density).
    output_file : str
        Where the merged report is written.

    Raises
    ------
    ValueError
        When the first file lacks <categories>, <cells> or <items>.
    xml.etree.ElementTree.ParseError
        When the first file does not parse (how a later file that does not
        parse is handled: see the body).
    """
    base_tree = ET.parse(input_files[0])
    base_root = base_tree.getroot()

    base_categories = base_root.find("categories")
    base_cells = base_root.find("cells")
    base_items = base_root.find("items")

    if base_categories is None or base_cells is None or base_items is None:
        raise ValueError(
            f"Base file '{input_files[0]}' is missing required elements, failed in merging result database."
        )

    existing_keys = {_get_cell_key(c) for c in base_cells.findall("cell")}
    for file_path in input_files[1:]:
        # A part that does not parse is NOT skipped: its violations would be
        # missing from the merged report and the verdict could say PASS for
        # rules that were never reported. The error reaches the caller.
        tree = ET.parse(file_path)
        root = tree.getroot()
        _merge_categories(base_categories, root)
        _merge_cells(base_cells, root, existing_keys)
        _merge_items(base_items, root)

    _rename_plain_variants(base_cells, base_items)
    base_tree.write(output_file, encoding="utf-8", xml_declaration=True)


def check_drc_results(
    results_db_files: List[Union[str, Path]],
    run_dir: Path,
    layout_path: str,
    switches: dict,
    merged_report: Union[str, Path, None] = None,
):
    """
    Read the run's verdict from its report(s) and log it.

    Several reports are first merged into ``<layout>_<topcell>_full.lyrdb``
    (`merge_klayout_drc_reports`) and the separate ones removed; the verdict
    is then read from the one report (`get_rules_with_violations`).

    Parameters
    ----------
    results_db_files : list of str or Path
        The run's reports in deck order (as `run_check` returns them).
    run_dir : Path
        The run directory; the merged report is written there.
    layout_path : str
        The layout; its stem names the merged report.
    switches : dict
        The run's switches; ``switches["topcell"]`` names the merged report.
    merged_report : str or Path, optional
        Where several reports are merged instead: the main deck's own report
        when they are its parts and no other deck ran.

    Returns
    -------
    int
        The run's exit status: 0 when the report holds no violation, 1 when
        it holds at least one (the violated rules are logged), or 2 when
        reading or merging reports fails.

    Notes
    -----
    With no report at all the process exits with status 1 here, the status
    that otherwise means "violations found".
    """

    if len(results_db_files) < 1:
        logging.error(
            "❌ Davinci did not generate any result database (.lyrdb). Please check the logs."
        )
        exit(1)

    results_db_files = [Path(f) for f in results_db_files]

    if len(results_db_files) > 1:
        layout_name = Path(layout_path).stem
        topcell = switches["topcell"]
        if merged_report is None:
            merged_report = run_dir / f"{layout_name}_{topcell}_full.lyrdb"
        merged_report = Path(merged_report)
        try:
            merge_klayout_drc_reports(
                [str(f) for f in results_db_files], str(merged_report)
            )
        except (ET.ParseError, OSError, ValueError) as exc:
            # The parts are KEPT: they are the only evidence of what the run
            # found, and a verdict over the ones that parsed would be a PASS
            # for whatever the broken one held.
            logging.error(
                f"❌ The report parts could not be merged ({exc}); the run is not "
                f"a verdict. The parts are kept: {[str(f) for f in results_db_files]}"
            )
            return 2

        for result_db in results_db_files:
            if result_db != merged_report and result_db.exists():
                os.remove(result_db)

        report_path = merged_report
    else:
        report_path = results_db_files[0]

    try:
        violating_rules = get_rules_with_violations(report_path)
    except (ET.ParseError, OSError, ValueError) as exc:
        logging.error("Cannot read report %s: %s", report_path, exc)
        return 2

    if violating_rules:
        logging.error(
            "=================================================================================="
        )
        logging.error(
            "❌ --- Davinci DRC Check Failed: Violations were detected in the layout. --- ❌"
        )
        logging.error(
            "=================================================================================="
        )
        logging.error(f"Violated rules are : {str(violating_rules)}\n")
        return 1

    logging.info(
        "====================================================================================="
    )
    logging.info(
        "✅ --- Davinci DRC Check Passed: No DRC violations detected in the layout. --- ✅"
    )
    logging.info(
        "====================================================================================="
    )
    return 0


# Stands for the top cell in a report or log name when the runner does not
# know it yet; the check process replaces it (rule_decks/run_support.py, which
# defines the same token -- this runner never imports the deck or davinci).
TOPCELL_TOKEN = "{topcell}"


# TABLE NAMES ARE FAMILY NAMES. The rule modules are one per FAMILY --
# `metaln` covers metal2..metal5, `vian` covers via2..via4, `metalnfiller`
# their fillers -- and the entrypoint gates each module on that family
# name. A caller who types the LAYER name, `--table=metal4`, is not wrong,
# so it resolves to the family here, exactly as testing/run_regression.py
# resolves it for the goldens. Until 2026-09-16 the layer name reached the
# entrypoint unchanged, matched no gate, and the run printed "DRC Check
# Passed" over an EMPTY report: a table that runs nothing looked clean.
TABLE_NAME_ALIASES = (
    (re.compile(r"^metal[2-5]$"), "metaln"),
    (re.compile(r"^via[2-4]$"), "vian"),
    (re.compile(r"^metal[2-5]filler$"), "metalnfiller"),
)

# The switches that make get_list_of_tables enumerate EVERY table, for
# validating a name against the whole deck rather than the enabled part.
_ALL_TABLES_SWITCHES = {
    "no_feol": "false", "no_beol": "false", "no_forbidden": "false",
    "no_offgrid": "false", "no_angle": "false", "no_pin": "false",
}


def normalize_table_name(table_name: str) -> str:
    """Resolve a layer-style table name to the family that implements it.

    Parameters
    ----------
    table_name : str
        A ``--table`` value.

    Returns
    -------
    str
        ``metaln`` for metal2..metal5, ``vian`` for via2..via4,
        ``metalnfiller`` for metal2filler..metal5filler; any other name
        unchanged.
    """
    for pattern, replacement in TABLE_NAME_ALIASES:
        if pattern.match(table_name):
            return replacement
    return table_name


# The two runsets that are not rule tables. The regression harness names
# them as `--table=density --density_only` / `--table=antenna
# --antenna_only`; the switch is what runs them, the name only labels the
# run. Without its switch the name would reach the entrypoint, match no
# gate, and pass over an empty report -- the hole this refuses.
SWITCH_TABLES = {"density": "density_only", "antenna": "antenna_only"}

# The tables that hold ONLY maximal rules (rule_decks/maximal/): rule groups
# of the SG13G2 layout rules with no table in the main deck. They run with
# --maximal and are refused without it, like the switch tables above: named
# alone they would run nothing. The maximal rules of the other groups run
# inside the main deck's own tables.
MAXIMAL_TABLES = (
    "nbulayblock", "nsdblock", "extblock", "salblock",
    "rsil", "rppd", "rhigh", "nmosi",
)


def resolve_tables(args, drc_dir) -> List[str]:
    """
    Map every --table through the aliases and REFUSE a name no table has.

    An unknown table is an error, not an empty run. `density` and
    `antenna` are accepted only beside their own switch.

    Parameters
    ----------
    args : argparse.Namespace
        The parsed options; ``args.table`` (list of str) is read, and
        ``args.density_only`` / ``args.antenna_only``.
    drc_dir : Path
        The deck's directory (its ``rule_decks/`` tree names the tables).

    Returns
    -------
    list of str
        The resolved table names, each once, in the order given.

    Notes
    -----
    Exits the process with status 1 on an unknown name, on ``density`` /
    ``antenna`` without its switch, or on a maximal-only table
    (`MAXIMAL_TABLES`) without ``--maximal``, before the layout is read.
    """
    valid = (set(get_list_of_tables(str(drc_dir), _ALL_TABLES_SWITCHES))
             | {"main"} | set(MAXIMAL_TABLES))
    valid -= process.PROCESSES[args.process].tables_off
    resolved, unknown, unswitched = [], [], []
    for name in args.table:
        got = normalize_table_name(name)
        if got in MAXIMAL_TABLES and not getattr(args, "maximal", False):
            logging.error(
                f"--table={got} holds only maximal rules: it runs with --maximal."
            )
            sys.exit(1)
        if got in SWITCH_TABLES:
            if not getattr(args, SWITCH_TABLES[got], False):
                unswitched.append(got)
            elif got not in resolved:
                resolved.append(got)
        elif got not in valid:
            unknown.append(name)
        elif got not in resolved:
            resolved.append(got)
    if unswitched:
        logging.error(
            f"--table={'/'.join(unswitched)} runs nothing by itself: "
            + " ".join(f"{t} needs --{SWITCH_TABLES[t]}." for t in unswitched)
        )
        sys.exit(1)
    if unknown:
        logging.error(
            f"Unknown DRC table(s): {', '.join(unknown)}. "
            f"Valid tables: {', '.join(sorted(valid | set(SWITCH_TABLES)))} "
            "(density and antenna together with --density_only / --antenna_only)."
        )
        sys.exit(1)
    return resolved


def get_list_of_tables(drc_dir: str, switches: dict):
    """
    List the rule tables of the deck tree that the switches enable.

    A table is a module ``rule_decks/<domain>/r<a>_<b>_<name>.py``; its name
    is what follows the second underscore (``r5_16_metal1.py`` -> ``metal1``).

    Parameters
    ----------
    drc_dir : str
        The deck's directory.
    switches : dict
        ``"true"`` / ``"false"`` strings under ``no_feol``, ``no_beol``,
        ``no_forbidden``, ``no_pin`` (required) and ``no_offgrid``,
        ``no_angle`` (optional).

    Returns
    -------
    list of str
        The table names, domain by domain (feol, beol, forbidden, geometry,
        pin), each domain in file-system order.
    """
    tables = []

    def add_tables(path: Path, out_tables: List[str]):
        """Append the table name of every rule module under `path` the switches allow."""
        for rule_file in path.glob("*.py"):
            if rule_file.stem in {
                "__init__",
                "layers_def",
                "density",
                "antenna",
            }:
                continue
            parts = rule_file.stem.split("_")
            if len(parts) >= 3:
                name = "_".join(parts[2:])
            else:
                name = rule_file.stem

            if name == "offgrid" and switches.get("no_offgrid", "false") == "true":
                continue
            if name == "angle" and switches.get("no_angle", "false") == "true":
                continue

            out_tables.append(name)

    if switches["no_feol"] == "false":
        add_tables(Path(drc_dir) / "rule_decks" / "feol", tables)

    if switches["no_beol"] == "false":
        add_tables(Path(drc_dir) / "rule_decks" / "beol", tables)

    if switches["no_forbidden"] == "false":
        add_tables(Path(drc_dir) / "rule_decks" / "forbidden", tables)

    if (switches["no_offgrid"] == "false") or (
        switches.get("no_angle", "false") == "false"
    ):
        add_tables(Path(drc_dir) / "rule_decks" / "geometry", tables)

    if switches["no_pin"] == "false":
        add_tables(Path(drc_dir) / "rule_decks" / "pin", tables)

    return tables


def get_run_top_cell_name(args, layout_path: str):
    """
    Return the top cell named by --topcell, or None to let the check settle it.

    There is no probe any more. The check process reads the layout anyway, and
    that read settles the top cell (the cell nothing references; a layout with
    several tops is refused there, asking for --topcell); it reports the name
    back to this runner (see run_check). A separate probe process cost a whole
    interpreter, `import davinci` and a read -- 2.0-2.7 s per run -- and
    importing davinci in this runner instead would keep a second native
    runtime resident (~100 MB) for the whole run.

    Parameters
    ----------
    args : argparse.Namespace
        The parsed options (``args.topcell`` is read).
    layout_path : str
        The layout (unused; kept for the callers).

    Returns
    -------
    str or None
        The ``--topcell`` value, or None.
    """
    return args.topcell or None


def apply_minimum_drc_scope(args):
    """Limit a minimum run's options in place; refuse antenna-only with status 2.

    The internal precheck_drc switch gates the remaining non-minimum rules
    inside the main and density decks.
    """
    if not args.minimum_drc:
        return

    if args.antenna_only:
        logging.error(
            "--antenna_only cannot be combined with --minimum_drc: "
            "antenna rules are not part of the minimum rule set."
        )
        sys.exit(2)

    if args.antenna:
        logging.warning(
            "--antenna is ignored with --minimum_drc: "
            "antenna rules are not part of the minimum rule set."
        )
    if args.no_density:
        logging.warning(
            "--no_density skips the density rules of the minimum rule set, "
            "so this minimum DRC run is incomplete."
        )
    if args.density_sanity:
        logging.warning(
            "--density_sanity is ignored with --minimum_drc: "
            "density sanity markers are not part of the minimum rule set."
        )
    geometry_tables = sorted({"offgrid", "angle"} & set(args.table or []))
    if geometry_tables:
        logging.warning(
            f"Table(s) {', '.join(geometry_tables)} are not part of the minimum "
            "rule set and run no checks with --minimum_drc."
        )
    if args.maximal:
        logging.warning(
            "--maximal is ignored with --minimum_drc: "
            "maximal rules are not part of the minimum rule set."
        )

    args.antenna = False
    args.density_sanity = False
    args.maximal = False
    args.no_offgrid = True
    args.no_angle = True
    logging.info(
        "Minimum DRC: running the minimum rule set only "
        "(maximal, offgrid, angle, antenna and density sanity checks disabled)."
    )


def generate_klayout_switches(arguments, layout_path: str) -> dict:
    """
    Turn the parsed options into the switches the check process receives.

    Chooses the rule-value file: ``--drc_json`` when given (what happens when
    it is not a file: see the body); else ``<process>_tech_mod.json`` of an
    enclosing IHP-Open-PDK tree, when there is one; else
    ``rule_decks/<process>_tech_default.json``, which is also always passed as
    ``drc_json_default`` (the check process takes a value the chosen file
    lacks from it). With ``--table``, the offgrid and angle tables are
    switched off unless named.

    Parameters
    ----------
    arguments : argparse.Namespace
        The parsed options.
    layout_path : str
        The validated layout path.

    Returns
    -------
    dict
        Switch name -> value: booleans as ``"true"`` / ``"false"`` strings,
        the ceilings, the rule-value files, ``topcell`` (None when not
        given) and ``input``.

    Raises
    ------
    FileNotFoundError
        When no rule-value file is found at all.
    """
    switches = {}

    switches["max_threads"] = arguments.max_threads
    switches["max_memory_gb"] = arguments.max_memory_gb
    # --device reaches the check process as a switch and, as DAVINCI_DEVICE,
    # every process this one starts (the engine reads it when its settings
    # start); the deck's auto setup sets the engine's device from it.
    switches["device"] = arguments.device
    if arguments.device is not None:
        os.environ["DAVINCI_DEVICE"] = arguments.device

    switches["process"] = arguments.process
    proc = process.PROCESSES[arguments.process]
    rule_decks_dir = Path(__file__).resolve().parent / "rule_decks"
    tech_rule_path = proc.tech_json(rule_decks_dir).resolve()
    default_rule_path = proc.default_json(rule_decks_dir).resolve()
    switches["drc_json_default"] = str(default_rule_path)

    if arguments.drc_json:
        user_path = Path(arguments.drc_json).resolve()
        logging.info(f"User-provided DRC rules JSON: {user_path}")
        # A rule file that was ASKED FOR and is not there is an error, never
        # a silent fall-back to the default values: a mistyped name would
        # otherwise check the defaults and could pass a layout the asked-for
        # values fail.
        if not user_path.is_file():
            logging.error(f"--drc_json: no such file: {user_path}")
            exit(2)
        candidate_paths = [user_path]
    else:
        candidate_paths = [tech_rule_path, default_rule_path]

    for path in candidate_paths:
        if path.is_file():
            logging.info(f"Using DRC JSON file: {path}")
            switches["drc_json"] = str(path)
            break
    else:
        logging.error("No valid DRC JSON file found in any expected location.")
        raise FileNotFoundError("DRC JSON not found in user or fallback paths.")

    switches["run_mode"] = arguments.run_mode if arguments.run_mode else "deep"
    switches["precheck_drc"] = "true" if arguments.minimum_drc else "false"
    switches["no_feol"] = "true" if arguments.no_feol else "false"
    switches["no_beol"] = "true" if arguments.no_beol else "false"
    switches["no_offgrid"] = "true" if arguments.no_offgrid else "false"
    switches["no_angle"] = "true" if arguments.no_angle else "false"
    switches["density_sanity"] = "true" if arguments.density_sanity else "false"
    switches["density"] = "false" if arguments.no_density else "true"
    switches["no_forbidden"] = "false"
    switches["no_pin"] = "false"
    switches["no_recommended"] = "true" if arguments.no_recommended else "false"
    switches["maximal"] = "true" if getattr(arguments, "maximal", False) else "false"

    selected_tables = set(arguments.table or [])
    if selected_tables:
        if "offgrid" not in selected_tables:
            switches["no_offgrid"] = "true"
        if "angle" not in selected_tables:
            switches["no_angle"] = "true"

    switches["topcell"] = get_run_top_cell_name(arguments, layout_path)
    switches["input"] = layout_path

    return switches


def check_davinci_installation():
    """
    Check that Davinci is importable and a supported release, without importing it.

    Notes
    -----
    Exits the process with status 1 when ``davinci`` cannot be found, and
    with status 2 when its version is outside the range ``deck_version``
    supports.
    """
    if importlib.util.find_spec("davinci") is None:
        logging.error(
            "Davinci is not found. Please make sure it is installed or in PYTHONPATH."
        )
        exit(1)

    refusal = deck_version.unsupported_engine()
    if refusal is not None:
        logging.error(refusal)
        exit(2)

    logging.info("Davinci is successfully loaded.")


def check_layout_path(layout_path: str) -> str:
    """
    Validate that the layout file exists and is in a supported format.

    Parameters
    ----------
    layout_path : str
        The ``--path`` value.

    Returns
    -------
    str
        The absolute path.

    Notes
    -----
    Exits the process with status 1 when the path is not a file, or does
    not end in ``.gds``, ``.gds.gz``, ``.gds2``, ``.gds2.gz`` or ``.oas``
    (any case).
    """

    path = Path(layout_path)

    if not path.is_file():
        logging.error(
            f"Layout file path '{layout_path}' does not exist or is not a file."
        )
        sys.exit(1)

    if not layout_path.lower().endswith((".gds", ".gds.gz", ".gds2", ".gds2.gz", ".oas")):
        logging.error(
            f"Layout '{layout_path}' is not in GDSII (.gds, .gds.gz, .gds2, .gds2.gz) "
            f"or OASIS (.oas) format. Please use a supported format."
        )
        sys.exit(1)

    return str(path.resolve())


# Switches the decks expose as presence flags (e.g. `--no_feol`): emitted only when
# enabled, omitted otherwise. Everything else is passed as `--key value`.
BOOLEAN_SWITCHES = frozenset(
    {
        "precheck_drc",
        "no_feol",
        "no_beol",
        "no_offgrid",
        "no_angle",
        "density_sanity",
        "density",
        "no_forbidden",
        "no_pin",
        "no_recommended",
        "maximal",
    }
)


def build_switches_string(sws: dict) -> List[str]:
    """
    Build the check process's command-line arguments from the switches.

    Parameters
    ----------
    sws : dict
        Switch name -> value. A name in BOOLEAN_SWITCHES becomes a bare
        flag when its value is true-ish ("true", "1", "yes", "on") and is
        omitted otherwise; a None value is omitted; anything else becomes
        ``--name value``.

    Returns
    -------
    list of str
        The arguments, in the dictionary's order.
    """
    cli_args: List[str] = []
    for key, value in sws.items():
        if value is None:
            continue
        if key in BOOLEAN_SWITCHES:
            if str(value).strip().lower() in {"true", "1", "yes", "on"}:
                cli_args.append(f"--{key}")
            continue
        cli_args.extend([f"--{key}", str(value)])
    return cli_args


def run_check(
    drc_file: str,
    drc_tables: List[str],
    layout_path: str,
    run_dir: Path,
    sws: dict,
    followups: Tuple[str, ...] = (),
) -> List[str]:
    """
    Run ONE check process: the deck in `drc_file`, then -- in the same
    process, on the same layout -- the decks named in `followups`
    ("antenna", "density"; only with ihp_sg13g2.py).

    Every deck writes its own report and log, named as before:
    `<layout>_<topcell>_<tables>.lyrdb` / `.log`. When --topcell was not
    given, the names are passed with TOPCELL_TOKEN and the check process,
    whose read settles the top cell, writes the name into a pipe this runner
    hands it (`--topcell_fd`); `sws["topcell"]` is set from it, for the
    merged report's name.

    Returns the report paths, the main deck's first, in run order.

    Every run gets an id, which the check process writes into a part list
    (--table_jobs above 1); only a list carrying this run's id is merged.
    Before the check process starts, what an earlier run left under these
    report names is removed (when the names are known here; the check process
    does the same once it knows them). When the check process fails, the
    reports it wrote are removed and this runner exits with status 2 (1 means
    "violations found"); when this runner is stopped (SIGTERM, Ctrl-C), it
    stops the check process first.

    Parameters
    ----------
    drc_file : str or Path
        The check script: ``ihp_sg13g2.py``, or ``rule_decks/antenna.py`` /
        ``rule_decks/density.py`` run alone.
    drc_tables : list of str
        The tables to run (``["main"]`` for the whole deck); they name the
        report.
    layout_path : str
        The validated layout path.
    run_dir : Path
        Where the reports and logs go.
    sws : dict
        The run's switches (`generate_klayout_switches`); ``sws["topcell"]``
        is set to the settled top cell.
    followups : tuple of str
        "antenna" and/or "density": decks the check process runs after the
        main deck, on the same layout.

    Returns
    -------
    list of str
        The report paths in run order, the main deck's (or its parts, see
        `expand_part_lists`) first.

    Notes
    -----
    Exits the process with status 2 when the check process fails, and with
    status 1 when it ends without reporting the top cell.
    """
    layout_name = Path(layout_path).stem
    run_id = uuid.uuid4().hex
    topcell = sws.get("topcell")
    name_top = topcell or TOPCELL_TOKEN

    def run_files(tag):
        """The (report, log) paths of the deck `tag` in this run."""
        stem = f"{layout_name}_{name_top}_{tag}"
        return run_dir / f"{stem}.lyrdb", run_dir / f"{stem}.log"

    label = process.PROCESSES[sws["process"]].label
    report_path, log_path = run_files("_".join(drc_tables))
    shown_top = topcell or "(settled by the read)"
    logging.info(
        f"Running {label} {' '.join(drc_tables)} checks on design {layout_path}, topcell: {shown_top}"
    )
    for name in followups:
        logging.info(
            f"Running {label} {name} checks in the same process, on the same layout."
        )

    new_sws = sws.copy()
    new_sws.update(
        {
            "report": str(report_path),
            "log": str(log_path),
            "run_mode": sws["run_mode"],
            "python_version": f"Davinci/Python {platform.python_version()}",
        }
    )
    report_paths = [report_path]
    for name in followups:
        followup_report, followup_log = run_files(name)
        new_sws[f"{name}_report"] = str(followup_report)
        new_sws[f"{name}_log"] = str(followup_log)
        report_paths.append(followup_report)

    if Path(drc_file).name == "ihp_sg13g2.py":
        new_sws["tables"] = " ".join(drc_tables)
        new_sws["run_id"] = run_id

    if topcell is not None:
        table_runner.discard_stale_run(str(p) for p in report_paths)

    pass_fds = ()
    if topcell is None:
        read_fd, write_fd = os.pipe()
        new_sws["topcell_fd"] = str(write_fd)
        pass_fds = (write_fd,)

    run_cmd = [sys.executable, str(drc_file), *build_switches_string(new_sws)]
    status, interrupted = None, None
    try:
        child = subprocess.Popen(
            run_cmd, cwd=str(Path(__file__).resolve().parent), pass_fds=pass_fds
        )
        try:
            status = child.wait()
        except BaseException as stop:  # SIGTERM (see __main__) or Ctrl-C
            interrupted = stop
            stop_check_process(child)
    finally:
        if pass_fds:
            # This end closed, the read below ends when the child's end does.
            os.close(write_fd)
            with os.fdopen(read_fd, encoding="utf-8") as pipe:
                topcell = pipe.read().strip() or topcell

    if status != 0:
        if topcell is not None:
            # This run's reports, and a merged report an earlier run left
            # under the name this run would have written.
            table_runner.discard_stale_run([
                *(str(p).replace(TOPCELL_TOKEN, topcell) for p in report_paths),
                str(run_dir / f"{layout_name}_{topcell}_full.lyrdb"),
            ])
        if interrupted is not None:
            raise interrupted
        logging.error(
            f"The check process failed (exit status {status}); the reports it wrote "
            f"were removed. Its log: {str(log_path).replace(TOPCELL_TOKEN, topcell or '*')}"
        )
        exit(2)
    if topcell is None:
        logging.error("The check process did not report the layout's top cell.")
        exit(1)
    sws["topcell"] = topcell
    return expand_part_lists(
        [str(p).replace(TOPCELL_TOKEN, topcell) for p in report_paths], run_id
    )


def stop_check_process(child: subprocess.Popen):
    """
    Stop a running check process and wait for it: SIGTERM, then SIGKILL after 60 s.

    On SIGTERM the check process stops its table workers and removes what
    they wrote; it must not outlive this runner, or it could finish alone and
    leave a part list in the run directory.

    Parameters
    ----------
    child : subprocess.Popen
        The running check process.
    """
    child.terminate()
    try:
        child.wait(timeout=60)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def expand_part_lists(report_paths: List[str], run_id: str) -> List[str]:
    """
    Replace a report written in parts by its parts, in their listed order.

    With --table_jobs above 1 the check process runs its tables in separate
    workers, each writing a part report, and lists them in deck order in
    `<report>.parts` instead of writing `<report>`. The parts take the
    report's place in the list, so the merge sees the rules in the same order
    as a serial run's report. The list file is removed once read.

    A list is merged only when its first line names THIS run (`run_id`); a
    list of another run -- killed, or whose check process outlived its runner
    -- is removed with the parts it names, and this run's own report is kept.
    A list of this run that names a missing part fails the run (status 2).

    Parameters
    ----------
    report_paths : list of str
        The run's report paths, in run order.
    run_id : str
        This run's id (`run_check`).

    Returns
    -------
    list of str
        The report paths with each listed report replaced by its parts.
    """
    expanded = []
    for path in report_paths:
        listing = Path(f"{path}.parts")
        if not listing.is_file():
            expanded.append(path)
            continue
        lines = listing.read_text(encoding="utf-8").splitlines()
        parts = [line for line in lines[1:] if line]
        if not lines or lines[0] != table_runner.PART_LIST_HEADER + run_id:
            logging.warning(f"Ignored and removed a part list of another run: {listing}")
            table_runner.discard_outputs([listing, *parts])
            expanded.append(path)
            continue
        missing = [part for part in parts if not Path(part).is_file()]
        if missing:
            logging.error(f"The run's part list names missing part reports: {missing}")
            exit(2)
        expanded.extend(parts)
        listing.unlink()
    return expanded


def run_single_processor(
    args,
    rule_deck_full_path: Path,
    layout_path: str,
    switches: Dict,
    run_dir: Path,
) -> int:
    """
    Run the DRC checks in ONE check process.

    A full run (no --table) runs the main deck and, in the same process on
    the same layout, the antenna deck (--antenna) and the density deck
    (unless --no_density): one `import davinci`, one read, one exit. Before
    2026-10-20 each was its own process, which imported and read again
    (the density process alone cost 2-10 s more than its checks).

    With ``--table`` only the named tables run (no antenna or density
    deck); ``--antenna_only`` and ``--density_only`` run that deck alone
    (``--antenna_only`` first, when both are given) and ignore ``--table``.

    Parameters
    ----------
    args : argparse.Namespace
        The parsed options, ``args.table`` already resolved.
    rule_deck_full_path : Path
        The deck's directory.
    layout_path : str
        The validated layout path.
    switches : dict
        The run's switches (`generate_klayout_switches`).
    run_dir : Path
        Where the reports and logs go.

    Returns
    -------
    int
        The exit status from `check_drc_results`.
    """
    def run_alone(name: str) -> int:
        """Run the antenna or density deck alone; return its verdict."""
        drc_path = rule_deck_full_path / "rule_decks" / f"{name}.py"
        result_dbs = run_check(drc_path, [name], layout_path, run_dir, switches)
        logging.info(f"Completed running {name.capitalize()} checks.")
        return check_drc_results(result_dbs, run_dir, layout_path, switches)

    if args.antenna_only:
        return run_alone("antenna")

    if args.density_only:
        return run_alone("density")

    tables = args.table if args.table else ["main"]
    if "main" not in tables:
        switches["no_feol"] = "true"
        switches["no_beol"] = "true"
        switches["no_forbidden"] = "true"
        switches["no_pin"] = "true"
    # The check process plans the tables at once (the deck's auto setup); a
    # --table_jobs given reaches it only to be named in its [PLAN] line.
    if args.table_jobs is not None:
        switches["table_jobs"] = args.table_jobs
    if args.small_run_points is not None:
        switches["small_run_points"] = args.small_run_points
    followups: Tuple[str, ...] = ()
    if not args.table:
        followups = tuple(
            name
            for name, wanted in (("antenna", args.antenna), ("density", not args.no_density))
            if wanted
        )
    result_dbs = run_check(
        rule_deck_full_path / "ihp_sg13g2.py",
        tables,
        layout_path,
        run_dir,
        switches,
        followups=followups,
    )
    for name in followups:
        logging.info(f"Completed running {name.capitalize()} checks.")

    merged_report = None
    if not followups and len(result_dbs) > 1:
        # Only the main deck ran, and its report came in parts (its tables ran
        # at once): the parts are merged under the main deck's own report name,
        # the one a serial run writes, not as a run of several decks.
        merged_report = run_dir / (
            f"{Path(layout_path).stem}_{switches['topcell']}_{'_'.join(tables)}.lyrdb"
        )
    return check_drc_results(
        result_dbs, run_dir, layout_path, switches, merged_report=merged_report
    )


def main(run_dir: Path, args):
    """
    Validate the options and the layout, run the checks, return the exit status.

    Parameters
    ----------
    run_dir : Path
        The run directory (created by the caller).
    args : argparse.Namespace
        The parsed options (`parse_args`).

    Returns
    -------
    int
        0 when the report holds no violation, 1 when it holds some.

    Notes
    -----
    Several errors found before anything is checked exit the process with
    status 1 today, the status that otherwise means "violations found": a
    ``--path`` that does not exist or has an unsupported extension, an
    unknown ``--table`` (`resolve_tables`), and Davinci not importable. A
    failed check process exits with status 2 (`run_check`).
    """

    apply_minimum_drc_scope(args)

    if not Path(args.path).exists():
        logging.error(
            f"The input GDS file path '{args.path}' does not exist. Please recheck."
        )
        exit(1)

    rule_deck_full_path = Path(__file__).resolve().parent

    # BEFORE the layout is read: a bad table name costs nothing to refuse.
    args.table = resolve_tables(args, rule_deck_full_path)
    args.max_threads, args.max_memory_gb = resolve_child_limits(
        args.max_threads, args.max_memory_gb
    )

    check_davinci_installation()

    layout_path = check_layout_path(args.path)
    switches = generate_klayout_switches(args, layout_path)

    return run_single_processor(
        args, rule_deck_full_path, layout_path, switches, run_dir
    )


def _positive_int(value):
    """Parse a strictly positive integer for a resource option."""
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return parsed


def _positive_float(value):
    """Parse a strictly positive finite float for a resource option."""
    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a finite value greater than 0")
    return parsed


def _non_negative_int(value):
    """Parse an integer of 0 or more."""
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return parsed


def _non_negative_float(value):
    """Parse a finite value of 0 or more (the deprecated --small_run_mib keeps its 1.2.0 check)."""
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("must be a finite value of 0 or more")
    return parsed


# DEPRECATED OPTIONS. A deck option is deprecated in a minor release and removed
# only in the next major one. --small_run_mib (1.2.0: a shared setup of at most
# this many MiB ran its tables in one process) is replaced by --small_run_points
# and is accepted but ignored until then. --precheck_drc is a deprecated alias
# of --minimum_drc until the next major release.
_small_run_mib_warned = False
_precheck_drc_warned = False


def _warn_deprecated_options(args):
    """Warn once per process for each deprecated option, naming its replacement.

    Parameters
    ----------
    args : argparse.Namespace
        The parsed command line.

    Returns
    -------
    None
        Emits a DeprecationWarning for ``--small_run_mib`` (ignored) and
        ``--precheck_drc`` (an alias of ``--minimum_drc``), once for each.
    """
    global _small_run_mib_warned, _precheck_drc_warned
    # Shown whatever the interpreter's warning filters say: a DeprecationWarning
    # raised outside __main__ is hidden by default, and this one must reach the user.
    with warnings.catch_warnings():
        warnings.simplefilter("always", DeprecationWarning)
        if args.small_run_mib is not None and not _small_run_mib_warned:
            _small_run_mib_warned = True
            warnings.warn(
                "--small_run_mib is deprecated and ignored (the small-run decision now "
                "counts the design's placed points); use --small_run_points. It will be "
                "removed in the next major release of this deck.",
                DeprecationWarning,
                stacklevel=3,
            )
        if args.precheck_drc and not _precheck_drc_warned:
            _precheck_drc_warned = True
            warnings.warn(
                "--precheck_drc is deprecated; use --minimum_drc. It will be "
                "removed in the next major release of this deck.",
                DeprecationWarning,
                stacklevel=3,
            )


def resolve_child_limits(max_threads=None, max_memory_gb=None):
    """Apply the resource floors to the ceilings handed to the check process.

    Parameters
    ----------
    max_threads : int or None
        ``--max_threads``; None leaves the engine's own choice.
    max_memory_gb : float or None
        ``--max_memory_gb`` in GiB; None leaves the engine's own choice.

    Returns
    -------
    (int or None, float or None)
        At least 1 thread and at least 1.5 GiB; None stays None.
    """
    child_threads = None if max_threads is None else max(1, int(max_threads))
    child_memory_gb = (
        None if max_memory_gb is None else max(1.5, float(max_memory_gb))
    )
    return child_threads, child_memory_gb


def parse_args(argv=None):
    """Parse the runner's command line.

    Parameters
    ----------
    argv : list of str, optional
        The arguments; None reads ``sys.argv``.

    Returns
    -------
    argparse.Namespace
        The options. An option argparse refuses exits the process with
        status 2.
    """
    USAGE = """
    run_drc.py (--help | -h)
    run_drc.py --version
    run_drc.py --path=<file_path>
            [--table=<table_name>]... [--run_dir=<run_dir_path>]
            [--topcell=<topcell_name>] [--run_mode=<mode>] [--drc_json=<json_path>]
            [--minimum_drc | --min_drc] [--no_feol] [--no_beol] [--density_sanity] [--no_density]
            [--auto] [--device=<auto|gpu|cpu>] [--max_threads=<threads>] [--max_memory_gb=<gigabytes>]
            [--table_jobs=<tables>] [--small_run_points=<points>] [--density_only] [--antenna]
            [--antenna_only] [--no_offgrid] [--no_angle] [--no_recommended]
            [--maximal] [--process=<sg13g2|sg13cmos5l>]
    """

    parser = argparse.ArgumentParser(
        description="Run IHP SG13G2 or SG13CMOS5L OpenSource DRC checks",
        usage=USAGE,
        epilog="Exit status 0 means a completed clean run. For status 1, check this "
        "invocation's log for a violations verdict or an input/setup error. Use a "
        "fresh output directory. A failed check or incompatible option can exit 2. "
        "Status 128 + N means stopped by signal N (143 for SIGTERM, 130 for Ctrl-C).",
    )

    parser.add_argument(
        "--version",
        action="version",
        version=deck_version.version_line(),
        help="Print the deck version, the Davinci version found and the "
        "Davinci versions this deck supports, then exit.",
    )

    parser.add_argument(
        "--path",
        type=str,
        required=True,
        help="The input layout: .gds, .gds.gz, .gds2, .gds2.gz or .oas.",
    )

    parser.add_argument(
        "--process",
        choices=sorted(process.PROCESSES),
        default=process.SG13G2.name,
        help="The process to check: sg13g2, or sg13cmos5l with the metal stack "
        "Metal1-Metal4 and TopMetal1. [default: sg13g2]",
    )

    parser.add_argument(
        "--table",
        action="append",
        default=[],
        help="DRC table name(s) to execute (e.g., activ, metal1; a layer name "
        "such as metal3 runs its family's table). This option can be used "
        "multiple times. Only the named tables run: no density or antenna deck.",
    )

    parser.add_argument(
        "--run_dir",
        type=str,
        default=None,
        help="Dir to store all run results. If not specified, a timestamped dir under the current path will be used.",
    )

    parser.add_argument(
        "--topcell", type=str, help="Top cell to check; needed only when the "
        "layout has more than one top cell."
    )

    parser.add_argument(
        "--auto",
        action="store_true",
        help="The deck's auto setup, always on (this switch only names it): "
        "Davinci plans the run from this machine (davinci.machine.plan_run) "
        "-- the rule tables run at once in workers forked after one read of "
        "the layout (Linux), the threads they share, the memory budget their "
        "admission keeps the measured peaks under (never an out-of-memory "
        "stop), the devices -- and sets the engine's device setting from "
        "--device (auto unless given). --table_jobs, --max_threads and "
        "--max_memory_gb are accepted but do not change the plan; the run "
        "log's [PLAN] line names each one given.",
    )

    parser.add_argument(
        "--device",
        choices=("auto", "gpu", "cpu"),
        default=None,
        help="The engine's device setting for this run and every process it "
        "starts: auto (the default) takes the GPU where the machine's "
        "measurements say it pays and the CPU elsewhere, gpu asks for the "
        "GPU, cpu keeps the host. The [PLAN] line names it (device=...). "
        "The answers are the same on every device.",
    )

    parser.add_argument(
        "--max_threads",
        "--thr",
        "--density_thr",
        dest="max_threads",
        type=_positive_int,
        default=None,
        help="Accepted; the deck's auto setup (--auto) plans the threads "
        "and names this value in the [PLAN] line. --thr and --density_thr "
        "are aliases. Used only by a Davinci without the planner.",
    )

    parser.add_argument(
        "--max_memory_gb",
        type=_positive_float,
        default=None,
        help="Accepted; the deck's auto setup (--auto) plans the memory from "
        "what this process may use, and names this value in the [PLAN] line. "
        "Used only by a Davinci without the planner.",
    )

    parser.add_argument(
        "--table_jobs",
        type=_positive_int,
        default=None,
        help="Accepted; the deck's auto setup (--auto) plans the rule tables "
        "run at once -- as many as the CPUs this process may use, while the "
        "measured memory holds them -- and names this value in the [PLAN] "
        "line. The report is the same as a serial run's. Used only by a "
        "Davinci without the planner (1 when not given there: one table "
        "after another).",
    )

    parser.add_argument(
        "--small_run_points",
        type=_non_negative_int,
        default=None,
        help="With tables run at once: a design of at most this many "
        "placed points (every cell's points, as the reader's probe counts "
        "them at open, times the copies the top cell places) runs its tables "
        "in one process, one after another, instead of forking workers -- "
        "the same report; 0 always forks. [default: the deck's "
        "SMALL_RUN_PLACED_POINTS, measured]",
    )

    parser.add_argument(
        "--small_run_mib",
        type=_non_negative_float,
        default=None,
        help="Deprecated and ignored; use --small_run_points.",
    )

    parser.add_argument(
        "--run_mode",
        type=str,
        choices=["deep", "flat"],
        default="deep",
        help="Davinci execution mode, handed to the engine's own setting "
        "(davinci.settings.mode), which refuses a mode it does not have: "
        "the engine runs deep only, and flat stops the run with exit "
        "status 2. [default: deep]",
    )

    parser.add_argument(
        "--drc_json",
        type=str,
        help="Path to a JSON file of rule values (its drc_rules object); a "
        "value it lacks is taken from rule_decks/<process>_tech_default.json.",
    )

    parser.add_argument(
        "--minimum_drc",
        "--min_drc",
        dest="minimum_drc",
        action="store_true",
        help="Run only the SG13 minimum layout rule set required for foundry prechecks. "
        "Implies --no_offgrid and --no_angle; maximal, antenna and density sanity "
        "checks are not run.",
    )
    parser.add_argument(
        "--precheck_drc",
        action="store_true",
        help="Deprecated alias of --minimum_drc, to be removed in the next major "
        "release of this deck.",
    )
    parser.add_argument(
        "--no_feol", action="store_true", help="Disable all FEOL-related DRC checks."
    )
    parser.add_argument(
        "--no_beol", action="store_true", help="Disable all BEOL-related DRC checks."
    )
    parser.add_argument(
        "--no_density", action="store_true", help="Disable density rule "
        "checks (on in a full run; a --table run has none)."
    )
    parser.add_argument(
        "--density_sanity",
        action="store_true",
        help="Enable optional density boundary sanity markers (default: disabled).",
    )
    parser.add_argument(
        "--density_only", action="store_true", help="Run only density rules."
    )
    parser.add_argument(
        "--antenna", action="store_true", help="Add the antenna deck to a "
        "full run (it runs nothing beside --table)."
    )
    parser.add_argument(
        "--antenna_only", action="store_true", help="Run only antenna rules."
    )
    parser.add_argument(
        "--no_offgrid",
        action="store_true",
        help="Disable offgrid rule checks.",
    )
    parser.add_argument(
        "--no_angle",
        action="store_true",
        help="Disable angle rule checks.",
    )
    parser.add_argument(
        "--no_recommended", action="store_true", help="Disable recommended rule checks."
    )
    parser.add_argument(
        "--maximal",
        action="store_true",
        help="Also run the maximal rules: the SG13G2 layout rules this deck "
        "implements beyond the main rule set, checked with test structures "
        "built from the rule wording. Off by default; their tables are "
        f"{', '.join(MAXIMAL_TABLES)} and their rules also run inside the "
        "main tables of their rule group.",
    )

    args = parser.parse_args(argv)
    if args.maximal and process.PROCESSES[args.process].is_cmos5l:
        parser.error("--maximal holds SG13G2 rules only; run it without --process=sg13cmos5l")
    if args.precheck_drc:
        args.minimum_drc = True
    _warn_deprecated_options(args)
    return args


# ================================================================
# -------------------------- MAIN --------------------------------
# ================================================================


if __name__ == "__main__":
    args = parse_args()

    now_str = datetime.now(timezone.utc).strftime("drc_run_%Y_%m_%d_%H_%M_%S")

    if args.run_dir in ["pwd", "", None]:
        run_dir = Path.cwd().resolve() / now_str
    else:
        run_dir = Path(args.run_dir).resolve()

    os.makedirs(run_dir, exist_ok=True)

    logging.basicConfig(
        level=logging.DEBUG,
        handlers=[
            logging.FileHandler(run_dir / f"{now_str}.log"),
            logging.StreamHandler(),
        ],
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%d-%b-%Y %H:%M:%S",
    )

    # SIGTERM unwinds through run_check, which stops the check process first.
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(128 + signum))

    logging.info(deck_version.version_line())
    time_start = time.time()
    result = main(run_dir, args)
    elapsed_time = time.time() - time_start
    logging.info(
        f"Total DRC Run time: {elapsed_time:.2f} seconds (including execution, analysis, and reporting)"
    )
    sys.exit(result)
