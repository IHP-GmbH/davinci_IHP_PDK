# IHP SG13G2 test layouts

Small layouts, one per rule table, each drawing shapes that break a rule beside shapes that do not.

```text
testcases/
  unit/                  41 test layouts: one per table, one per layer for metaln (metal2 to
                         metal5) and vian (via2 to via4), and antenna.gds for the antenna deck
    density/             the density layouts: pass/density_pass.gds, fail/density_fail.gds
  unit_golden/           41 goldens, one per unit layout: <name>_golden.gds holds the test
                         geometry plus the markers each rule must give, on layer 222
  maximal/               the maximal rules (--maximal): 18 GDS, one per section group of the
                         layout rules or imported structure set, each with maximal_<group>.csv,
                         its expected results;
                         maximal_rules.csv lists the rule ids. Checked by testing/run_maximal.py
```

The regression (`testing/run_regression.py`) runs the deck over each **golden** (the test geometry is
in it) and over the two density layouts. These 43 input files launch 118 checks, one per top cell. The two density files account for 77 checks. For the goldens,
the harness compares this run’s markers with layer 222, one datatype per rule as listed in `testing/golden_slots.json`. None of these layouts
places one cell inside another. The layouts under `unit/` are what `gen_golden.py` reads, and
`testing/check_runner.py` runs `unit/metalslits.gds`.

The expected markers are committed snapshots. The v.0.4.0 port adopted ten upstream goldens, kept ContBar’s local datatype ordering and retained the locally re-baked NWell golden. For independent evidence consult the separately recorded per-rule comparisons against KLayout. Fixture provenance and grading are described in [../README.md](../README.md).
