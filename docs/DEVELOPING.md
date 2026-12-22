# Working on the IHP SG13G2 deck

[Repository layout](#repository-layout) · [Adding a rule](#adding-a-rule) · [Checks](#checks)

## Repository layout

```text
run_drc.py                  the runner (davinci-drc-ihp runs the installed copy)
ihp_sg13g2.py               the deck entry point and table dispatcher
deck_version.py             the deck version and the Davinci releases it supports
drc_cli.py  pyproject.toml  the installable package and its command
rule_decks/
  feol/  beol/              front-end and back-end rule tables, one module per table
  forbidden/  geometry/  pin/   forbidden layers; grid and angle; pins
  maximal/                  the maximal rules (--maximal), one module per table, and their shared checks
  antenna.py  density.py    the antenna and density decks
  layers_def.py             every layer the rules use
  process.py                what SG13G2 and SG13CMOS5L differ in (--process)
  table_runner.py           serial and parallel table runs (--table_jobs)
  run_support.py            what the tables share in one check process
  perf_logging.py  logging_utils.py   the log lines
  sg13g2_tech_default.json  the default rule values
  sg13cmos5l_tech_default.json  the same for SG13CMOS5L
testing/                    the checks, the regression and its test layouts
docs/                       these pages and the pictures on the front page
```

## Adding a rule

Every rule in a table's module starts with a header and ends with a marker. Both reach column 100, so a reader sees
where the rule starts and stops. This is `M1.a` in `rule_decks/beol/r5_16_metal1.py`:

```python
    # ----------------------------------------------------------------------------------------------
    # Rule M1.a
    # Min. Metal1 width is 0.16 µm
    # ----------------------------------------------------------------------------------------------
    if rule_selected(rules, "M1.a"):
        logger.info("Executing rule M1.a")
        m1_a_value = float(drc_rules["M1_a"])
        m1_a_l = timed_width(
            logger=logger, rule_name="M1.a", layer=metal1_drw, value=m1_a_value
        )
        m1_a_l.output("M1.a", f"5.16. M1.a: Min. Metal1 width: {m1_a_value} μm.")
        m1_a_l.forget()
    # ----------------------------------------------------------------------------- end of rule M1.a
```

| part | what goes there |
|---|---|
| header | a full-width dash line, `# Rule <id>`, the rule's description, a closing dash line |
| body | `logger.info("Executing rule <id>")`, the commands, `.output("<id>", "<description>")` on the result |
| values | read from `drc_rules`; add the default to `rule_decks/sg13g2_tech_default.json` |
| marker | `end of rule <id>`, after the rule's last statement, at the header's indent |
| shared code | between the markers of two rules, under its own comment |
| switched off | only inside a `# DISABLED(<id>) ... # END DISABLED(<id>)` fence, with the header and marker outside it |

`testing/check_rule_style.py` checks all of this (its docstring is the full convention).
Add each new rule to `testing/rule_inventory.csv`. The inventory checker flags listed rules lacking implementations and prints unlisted deck IDs for review.

## Checks

Run the rule-style and inventory checks with Python alone. For the regression also install Davinci, the packages in `requirements-test.txt` and the KLayout CLI (minimum 0.29.11). The reference is KLayout 0.30.9, for both the executable and the Python package. CI runs only the style and inventory checks; run the regression by hand before a release.

```bash
python3 testing/check_rule_style.py       # every rule well-formed; counts the live ones
python3 testing/check_rule_inventory.py   # every rule the deck must implement, is
python3 testing/run_regression.py --mp=8  # two-way marker contact for goldens, separate density verdicts
```

The first two rows describe the current source tree. The remaining rows record the checks run on deck `a55e3ed` on 2026-11-23.

| check | result |
|---|---|
| `testing/check_rule_style.py` | 88 modules, 301 live rules, 0 disabled, 0 errors, 0 warnings |
| `testing/check_rule_inventory.py` | 864 inventory rules (633 non-maximal, 231 maximal), 315 live rule ids, missing 0 |
| `testing/run_regression.py` | **262 rule ids passing**, 0 failing, 0 not exercised |
| `testing/run_maximal.py` | 233 maximal rules `DONE`, 0 failing |
| `testing/check_runner.py` | passed, 0 findings |
| `testing/check_table_runner.py` | passed, 0 findings |

The Davinci checks in the table ran on deck `a55e3ed` with Davinci 1.3.1. The inventory check read that unit and maximal output and found zero failing and zero missing IDs. The runner check compared per-rule marker counts between combined and separate runs.

`check_rule_style.py` counts rule statements (a templated `M{}.j` is one); the regression counts rule ids (that
template gives one per metal). A rule passes when its markers and the golden's touch each other both ways, rule by
rule. What each check verifies, the result columns and what passing proves:
[testing/README.md](../testing/README.md).
