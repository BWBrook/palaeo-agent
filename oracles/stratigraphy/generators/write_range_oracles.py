# Writes the hand-derived oracle files it names; run from the repository root: uv run python oracles/stratigraphy/generators/write_range_oracles.py
"""Hand-derived exact and edge oracle files for ranges, range_ci, range_through_diversity and turnover."""
import json, math
from fractions import Fraction as F
from pathlib import Path
OUT = Path("oracles/stratigraphy")

def dump(name, spec):
    (OUT / name).write_text(json.dumps(spec, indent=1) + "\n")

def single_c(alpha, h):
    return 1 - (1 + alpha) ** -(h - 1)

def joint_c(alpha, h):
    return 1 - 2 * (1 + alpha) ** -(h - 1) + (1 + 2 * alpha) ** -(h - 1)

def ci_case(cid, method, h, alpha, length, reason, rtol):
    conf = single_c(alpha, h) if method == "single_endpoint" else joint_c(alpha, h)
    return {"id": cid, "steps": [{"id": "r", "op": "range_ci", "args": {"horizons": h, "range_length": length,
                                                                         "confidence": float(conf), "method": method}}],
            "expect": [{"path": "r.alpha", "value": float(alpha), "rtol": rtol, "atol": 0, "reason": reason},
                       {"path": "r.extension", "value": float(alpha * length), "rtol": rtol, "atol": 0, "reason": reason}]}

c95 = 0.95
alpha_h2 = (3 * c95 + math.sqrt(c95 ** 2 + 8 * c95)) / (4 * (1 - c95))
assert abs(float(joint_c(F(alpha_h2), 2)) - c95) < 1e-14
rows = [[1, 0, 0, 0], [1, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, 0]]
depths = [10, 20, 30, 40]
h1 = 3  # taxon t1: horizons at 10, 20, 40; range 30
a1 = (1 - c95) ** (-1 / (h1 - 1)) - 1
dump("range_ci.exact.json", {
    "class": "exact", "operation": "range_ci",
    "source": {"kind": "closed form", "formula": "single endpoint: C = 1 - (1 + alpha)^-(H-1); total range: C = 1 - 2(1 + alpha)^-(H-1) + "
               "(1 + 2 alpha)^-(H-1) (PAST 5.4 manual, 'Range confidence intervals', citing Strauss & Sadler 1989 and Marshall 1990)",
               "note": "each case chooses a rational alpha and H, evaluates C exactly as a fraction, passes its binary64 rounding "
                       "as the confidence and expects alpha back; H = 2 total range uses the quadratic closed form "
                       "alpha = (3C + sqrt(C^2 + 8C)) / (4(1 - C)) derived from C(1 + alpha)(1 + 2 alpha) = 2 alpha^2"},
    "cases": [
        ci_case("single-H3-alpha-half", "single_endpoint", 3, F(1, 2), 10, "confidence is the binary64 rounding of 5/9", 1e-14),
        ci_case("single-H11-alpha-one", "single_endpoint", 11, F(1), 7, "confidence 1 - 2^-10 is exact in binary64", 1e-14),
        ci_case("single-H2-median", "single_endpoint", 2, F(1), 4, "limit identity: H = 2, C = 1/2 gives alpha = 1", 1e-15),
        ci_case("total-H3-alpha-half", "total_range", 3, F(1, 2), 10,
                "confidence is the binary64 rounding of 13/36; root found by Brent's method to a few ulp", 1e-12),
        ci_case("total-H11-alpha-one", "total_range", 11, F(1), 7,
                "confidence 1 - 2/1024 + 3^-10 rounded to binary64; root found by Brent's method", 1e-12),
        {"id": "total-H2-closed-form", "steps": [{"id": "r", "op": "range_ci", "args": {"horizons": 2, "range_length": 1.0,
                                                                                         "confidence": c95, "method": "total_range"}}],
         "expect": [{"path": "r.alpha", "value": alpha_h2, "rtol": 1e-12, "atol": 0,
                     "reason": "quadratic closed form in double precision versus Brent's root"}]},
        {"id": "from-ranges-single-endpoint",
         "steps": [{"id": "o", "op": "occurrences", "args": {"x": rows, "taxa": ["t1", "t2", "t3", "t4"], "positions": depths}},
                   {"id": "g", "op": "ranges", "args": {"x": "@o", "older": "larger"}},
                   {"id": "r", "op": "range_ci", "args": {"ranges": "@g", "confidence": c95, "method": "single_endpoint"}}],
         "expect": [{"path": "r.table.alpha", "value": [a1, None, None], "rtol": 1e-14, "atol": 0,
                     "reason": "(1 - 0.95)^(-1/2) - 1 for t1 (H = 3); t2 and t3 have one horizon, so no interval"},
                    {"path": "r.table.first_bound", "value": [40 + 30 * a1, None, None], "rtol": 1e-14, "atol": 0,
                     "reason": "first appearance at depth 40 extended deeper (older) by alpha * 30"},
                    {"path": "r.table.last_bound", "value": [10 - 30 * a1, None, None], "rtol": 1e-14, "atol": 0,
                     "reason": "last appearance at depth 10 extended shallower (younger) by alpha * 30"},
                    {"path": "r.diagnostics", "compare": "contains_code", "value": "single_horizon"}]},
    ]})

dump("ranges.exact.json", {
    "class": "exact", "operation": "ranges",
    "source": {"kind": "hand truth table", "note": "t1 at depths 10, 20, 40; t2 only at 20 (a single-level taxon); t3 only at 30; "
               "t4 absent. Older is deeper (older='larger'), or, read as forward bin numbers, older is smaller"},
    "cases": [
        {"id": "single-level-taxon-depths",
         "steps": [{"id": "o", "op": "occurrences", "args": {"x": rows, "taxa": ["t1", "t2", "t3", "t4"], "positions": depths}},
                   {"id": "r", "op": "ranges", "args": {"x": "@o", "older": "larger"}}],
         "expect": [{"path": "r.ranges.first_appearance", "value": [40, 20, 30], "rtol": 0, "atol": 0, "reason": "positions"},
                    {"path": "r.ranges.last_appearance", "value": [10, 20, 30], "rtol": 0, "atol": 0, "reason": "positions"},
                    {"path": "r.ranges.horizons", "value": [3, 1, 1], "rtol": 0, "atol": 0, "reason": "counts"},
                    {"path": "r.ranges.range_length", "value": [30, 0, 0], "rtol": 0, "atol": 0, "reason": "differences"},
                    {"path": "r.ranges.levels_spanned", "value": [4, 1, 1], "rtol": 0, "atol": 0, "reason": "counts"},
                    {"path": "r.diagnostics", "compare": "contains_code", "value": "absent_taxa"}]},
        {"id": "single-level-taxon-bins",
         "steps": [{"id": "o", "op": "occurrences", "args": {"x": rows, "taxa": ["t1", "t2", "t3", "t4"], "positions": [1, 2, 3, 4]}},
                   {"id": "r", "op": "ranges", "args": {"x": "@o", "older": "smaller"}}],
         "expect": [{"path": "r.ranges.first_appearance", "value": [1, 2, 3], "rtol": 0, "atol": 0, "reason": "positions"},
                    {"path": "r.ranges.last_appearance", "value": [4, 2, 3], "rtol": 0, "atol": 0, "reason": "positions"},
                    {"path": "r.ranges.first_sample", "compare": "exact", "value": ["1", "2", "3"]}]},
    ]})

def raises(cid, op, steps, code, args):
    return {"id": cid, "operation": op, "steps": steps + [{"id": "r", "op": op, "args": {"x": "@o", **args}}], "raises": code}

occ = lambda x, **kw: [{"id": "o", "op": "occurrences", "args": {"x": x, **kw}}]
ok = [[1, 0], [1, 1], [0, 1]]
edge = []
for op, extra in (("ranges", {"older": "larger"}), ("range_through_diversity", {"older": "larger"}),
                  ("turnover", {"older": "larger", "method": "foote"})):
    edge += [raises(f"{op}-missing-positions", op, occ(ok), "missing_positions", extra),
             raises(f"{op}-duplicated-positions", op, occ(ok, positions=[1, 2, 2]), "order_mismatch", extra),
             raises(f"{op}-nan", op, occ({"$array": [[1, 0], [1, "nan"], [0, 1]]}, positions=[1, 2, 3]), "invalid_occurrence", extra),
             raises(f"{op}-measurements", op, [{"id": "o", "op": "measurements", "args": {"x": [[1.5], [2.0], [0.1]], "positions": [1, 2, 3]}}],
                    "wrong_kind", extra),
             raises(f"{op}-unknown-direction", op, occ(ok, positions=[1, 2, 3]), "invalid_option", {**extra, "older": "up"})]
edge.append(raises("turnover-two-bins", "turnover", occ([[1, 0], [1, 1]], positions=[1, 2]), "insufficient_samples",
                   {"older": "smaller", "method": "three_timer"}))
for cid, args, code in (("one-horizon", {"horizons": 1, "range_length": 0.0}, "insufficient_horizons"),
                        ("confidence-one", {"horizons": 4, "range_length": 1.0, "confidence": 1.0}, "invalid_confidence"),
                        ("confidence-zero", {"horizons": 4, "range_length": 1.0, "confidence": 0.0}, "invalid_confidence"),
                        ("negative-range", {"horizons": 4, "range_length": -1.0}, "invalid_numeric"),
                        ("nan-range", {"horizons": 4, "range_length": {"$array": "nan"}}, "invalid_numeric")):
    edge.append({"id": f"range_ci-{cid}", "operation": "range_ci",
                 "steps": [{"id": "r", "op": "range_ci", "args": {**args, "method": "single_endpoint"}}], "raises": code})
dump("ranges.edge.json", {"class": "edge", "source": {"kind": "adversarial inputs with the refusal each must produce"}, "cases": edge})
