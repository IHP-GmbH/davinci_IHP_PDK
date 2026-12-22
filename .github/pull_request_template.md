## What this changes

<!-- One or two sentences: which rules, tables or runner options, and why. -->

## Checks

- [ ] `python3 testing/check_rule_style.py` passes (every rule has its header and end-of-rule marker)
- [ ] `python3 testing/check_rule_inventory.py` passes (a new rule is in `testing/rule_inventory.csv`)
- [ ] `python3 testing/run_regression.py` passes for the tables this touches
- [ ] `flake8` passes
- [ ] `CHANGELOG.md` has a line under **Unreleased**
- [ ] For a changed main rule, give its ID, upstream revision, layout and both commands and results. For a maximal rule, give its ID, manual section, structure, Davinci command, expected result and actual result.

How to run the checks: [docs/DEVELOPING.md](../docs/DEVELOPING.md#checks).
