# Writes the hand-derived oracle files it names; run from the repository root: uv run python oracles/stratigraphy/generators/write_coniss_oracles.py
import json, math
from pathlib import Path
OUT = Path("oracles/stratigraphy")
T = ["relative_abundance", "hellinger"]

def dump(name, spec):
    (OUT / name).write_text(json.dumps(spec, indent=1) + "\n")

dump("coniss.r.json", {
    "class": "r", "operation": "coniss",
    "source": {"generator": "references/r/coniss_reference.R", "reference": "references/r/coniss-reference.json", "R": "R version 4.6.1 (2026-06-24)",
               "packages": {"rioja": "1.0.7", "vegan": "2.7.6"},
               "note": "rioja::chclust(dist(X)^2, 'coniss'), its per-boundary C dispersion and bstick() on four public "
                       "tables (two-block 30x8 under both transforms, Dirichlet 40x12, an exact tie); frozen evidence from the 0.2 suite"},
    "pytest": ["tests/test_coniss.py::test_matches_rioja", "tests/test_coniss.py::test_reference_provenance_is_current"],
    "variants": {"transform": T}})

dump("coniss.exact.json", {
    "class": "exact", "operation": "coniss",
    "source": {"kind": "exact rational enumeration and hand derivation",
               "note": "tests/test_coniss.py recomputes every merge from Fraction centroids (an oracle sharing no code with the "
                       "kernel), checks coordinates and reported values against an independent bisection rounding of binary64, "
                       "and the cases below are derived by hand: for rows a, b the cost is n_a n_b/(n_a+n_b) |c_a - c_b|^2; "
                       "broken-stick expectation for rank r of m merges is (total/m) * sum_{j=r}^{m} 1/j"},
    "pytest": ["tests/test_coniss.py::test_exact_oracle_on_public_tables", "tests/test_coniss.py::test_ward_identity_on_two_block_table",
               "tests/test_coniss.py::test_reported_values_are_nearest_doubles_of_oracle",
               "tests/test_coniss.py::test_rounding_helper_matches_independent_bisection",
               "tests/test_coniss.py::test_root_ties_round_half_even", "tests/test_coniss.py::test_consecutive_prefix_retention"],
    "variants": {"transform": T},
    "cases": [
        *[{"id": f"three-sample-tie-{t}",
           "steps": [{"id": "c", "op": "counts", "args": {"x": [[1, 0], [0, 1], [1, 0]], "positions": [0, 1, 2]}},
                     {"id": "r", "op": "coniss", "args": {"x": "@c", "transform": t}}],
           "expect": [{"path": "r.merges.boundary", "compare": "exact", "value": [1, 2]},
                      {"path": "r.merges.cost", "value": [1.0, 1 / 3], "rtol": 0, "atol": 0,
                       "reason": "costs 1 and 1/3 are exact rationals reported as their nearest binary64 values"},
                      {"path": "r.broken_stick.expected", "value": [1.0, 1 / 3], "rtol": 0, "atol": 0,
                       "reason": "total 4/3 over m = 2 merges: (2/3)(1 + 1/2) = 1 and (2/3)(1/2) = 1/3"},
                      {"path": "r.selected_zones", "compare": "exact", "value": 1},
                      {"path": "r.retention.later_exceedances", "compare": "exact", "value": [2]},
                      {"path": "r.warnings", "compare": "contains_code", "value": "small_margin_merge"}]} for t in T],
        {"id": "two-block-relative_abundance",
         "steps": [{"id": "c", "op": "counts", "args": {"x": [[1, 3], [1, 3], [3, 1], [3, 1]], "positions": [5, 10, 15, 20]}},
                   {"id": "r", "op": "coniss", "args": {"x": "@c", "transform": "relative_abundance"}}],
         "expect": [{"path": "r.merges.boundary", "compare": "exact", "value": [1, 3, 2]},
                    {"path": "r.merges.cost", "value": [0, 0, 0.5], "rtol": 0, "atol": 0,
                     "reason": "rows (1/4, 3/4) and (3/4, 1/4): final cost (2*2/4)*(1/4 + 1/4) = 1/2, exact in binary64"},
                    {"path": "r.selected_zones", "compare": "exact", "value": 2},
                    {"path": "r.zones.first_position", "value": [5, 15], "rtol": 0, "atol": 0, "reason": "labels"},
                    {"path": "r.broken_stick.expected", "value": [11 / 36, 5 / 36, 1 / 18], "rtol": 2.3e-16, "atol": 0,
                     "reason": "(1/2)/3 * (11/6, 5/6, 1/3) = (11/36, 5/36, 1/18); one binary64 rounding of each exact rational"}]},
        {"id": "two-block-hellinger",
         "steps": [{"id": "c", "op": "counts", "args": {"x": [[1, 3], [1, 3], [3, 1], [3, 1]], "positions": [5, 10, 15, 20]}},
                   {"id": "r", "op": "coniss", "args": {"x": "@c", "transform": "hellinger"}}],
         "expect": [{"path": "r.merges.boundary", "compare": "exact", "value": [1, 3, 2]},
                    {"path": "r.merges.cost", "value": [0, 0, 2 - math.sqrt(3)], "rtol": 1e-15, "atol": 0,
                     "reason": "exact cost 2 |(1/2, sqrt3/2) - (sqrt3/2, 1/2)|^2 / 2 = 2 - sqrt(3); the kernel works on the "
                               "binary64 roundings of sqrt(3)/2, so agreement is to a few ulp"},
                    {"path": "r.selected_zones", "compare": "exact", "value": 2}]},
        {"id": "zero-dispersion",
         "steps": [{"id": "c", "op": "counts", "args": {"x": [[1, 9], [2, 18], [3, 27]], "positions": [1, 2, 3]}},
                   {"id": "r", "op": "coniss", "args": {"x": "@c", "transform": "relative_abundance"}}],
         "expect": [{"path": "r.total_dispersion", "value": 0, "rtol": 0, "atol": 0, "reason": "identical proportions"},
                    {"path": "r.selected_zones", "compare": "exact", "value": 1},
                    {"path": "r.warnings", "compare": "contains_code", "value": "zero_dispersion"}]},
    ]})

big = [[1]] * 2001
edge_cases = [
    ("nan", [{"id": "c", "op": "abundance", "args": {"x": {"$array": [[1, 2], [3, "nan"], [2, 2]]}, "basis": "quantity", "positions": [0, 1, 2]}}], "invalid_abundance"),
    ("inf", [{"id": "c", "op": "abundance", "args": {"x": {"$array": [[1, 2], [3, "inf"], [2, 2]]}, "basis": "quantity", "positions": [0, 1, 2]}}], "invalid_abundance"),
    ("duplicated-positions", [{"id": "c", "op": "counts", "args": {"x": [[1, 2], [3, 1], [2, 2]], "positions": [0, 10, 10]}}], "order_mismatch"),
    ("non-monotonic-positions", [{"id": "c", "op": "counts", "args": {"x": [[1, 2], [3, 1], [2, 2]], "positions": [0, 10, 5]}}], "order_mismatch"),
    ("missing-positions", [{"id": "c", "op": "counts", "args": {"x": [[1, 2], [3, 1], [2, 2]]}}], "missing_positions"),
    ("two-samples", [{"id": "c", "op": "counts", "args": {"x": [[1, 2], [3, 1]], "positions": [0, 1]}}], "insufficient_samples"),
    ("empty-sample", [{"id": "c", "op": "counts", "args": {"x": [[1, 2], [0, 0], [2, 2]], "positions": [0, 1, 2]}}], "empty_samples"),
    ("exact-arithmetic-limit", [{"id": "c", "op": "counts", "args": {"x": big}}], "resource_limit"),
    ("occurrences", [{"id": "c", "op": "occurrences", "args": {"x": [[1, 0], [0, 1], [1, 1]], "positions": [0, 1, 2]}}], "wrong_kind"),
    ("subnormal-costs", [{"id": "c", "op": "abundance", "args": {"x": [[1, 1e-200], [1, 2e-200], [1, 3e-200]], "basis": "quantity", "positions": [0, 1, 2]}}], "numerical_range"),
]
cases = []
for name, steps, code in edge_cases:
    transform = "relative_abundance" if name == "subnormal-costs" else "hellinger"
    cases.append({"id": name, "steps": steps + [{"id": "r", "op": "coniss", "args": {"x": "@c", "transform": transform}}], "raises": code})
cases.append({"id": "unknown-transform", "steps": [{"id": "c", "op": "counts", "args": {"x": [[1, 2], [3, 1], [2, 2]], "positions": [0, 1, 2]}},
                                                   {"id": "r", "op": "coniss", "args": {"x": "@c", "transform": "sqrt"}}], "raises": "invalid_option"})
dump("coniss.edge.json", {
    "class": "edge", "operation": "coniss",
    "source": {"kind": "adversarial inputs with the refusal each must produce",
               "note": "plus the ported refusal and tie tests listed under pytest"},
    "pytest": ["tests/test_coniss.py::test_numerical_range_refusals", "tests/test_coniss.py::test_resource_limit_before_computing",
               "tests/test_coniss.py::test_tied_merge_costs_break_to_the_lowest_index_and_warn",
               "tests/test_coniss.py::test_positions_must_be_strictly_monotonic_and_finite"],
    "cases": cases})
