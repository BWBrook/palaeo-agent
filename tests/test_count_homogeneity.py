"""Count homogeneity: the ported fixed-margin Monte Carlo kernel against enumeration, R and its refusals."""

import hashlib
import itertools
import json
import math
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk
import palaeokit._homogeneity as module
from palaeokit._homogeneity import MAX_POOLED_TOTAL, _fisher, clopper_pearson, holm

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = json.loads((ROOT / "benchmarks/past/references/assemblages-r.json").read_text())
LLANVIRN = ROOT / REFERENCE["input"]["path"]
PAIR_TABLE = [[30, 5, 2, 0], [28, 9, 1, 3], [10, 20, 5, 1], [12, 18, 6, 2], [25, 6, 3, 0]]
PAIR_SAMPLES = ["S1", "S2", "S3", "S4", "S5"]


def table(rows, taxa=None):
    taxa = taxa or [f"t{i}" for i in range(len(next(iter(rows.values()))))]
    return pk.counts(list(rows.values()), samples=list(rows), taxa=taxa)


def run(x, pairs=(("a", "b"),), **options):
    settings = {"simulations": 999, "seed": 2026, **options}
    return pk.count_homogeneity(x, [list(p) for p in pairs] if not isinstance(pairs, str) else pairs, **settings)


def pair_table(rows=PAIR_TABLE):
    return pk.counts(rows, samples=PAIR_SAMPLES, taxa=["A", "B", "C", "D"])


def test_exact_weighted_enumeration_and_replay():
    data = table({"a": [2, 1, 0], "b": [0, 1, 2]})
    result = run(data, simulations=19999)
    pair = result.pairs[0]
    assert np.asarray(pair["expected_counts"]).tolist() == [[1, 1], [1, 1], [1, 1]]
    assert pair["pearson_chi_squared"] == 4
    assert pair["braycurtis_proportions"] == pytest.approx(2 / 3)
    denominator = math.comb(6, 3)
    tail = weight = 0
    for allocation in itertools.product(range(3), repeat=3):
        if sum(allocation) != 3:
            continue
        probability = math.prod(math.comb(2, x) for x in allocation) / denominator
        weight += probability
        if sum(2 * (x - 1) ** 2 for x in allocation) >= 4:
            tail += probability
    assert weight == pytest.approx(1) and tail == pytest.approx(0.6)
    mc = pair["monte_carlo"]
    # A fixed six-standard-error criterion, prespecified independently of the sampled interval.
    assert abs(mc["count_extreme"] / mc["simulations"] - tail) < 6 * math.sqrt(tail * (1 - tail) / mc["simulations"])
    again = run(data, simulations=19999)
    assert again.to_dict()["pairs"] == result.to_dict()["pairs"]
    assert result.randomization["algorithm"] == "patefield" and result.record.rng["seed"] == 2026


def test_fisher_holm_effect_and_zero_limits_known_values():
    result = run(table({"a": [1, 9], "b": [11, 3]}))
    tests = result.pairs[0]["taxon_tests"]
    for test in tests:
        assert test["p_value"] == pytest.approx(0.0027594561852200836)
        assert test["p_value_holm"] == pytest.approx(2 * 0.0027594561852200836)
    assert tests[0]["proportion_difference_b_minus_a"] == pytest.approx(11 / 14 - 1 / 10)
    assert holm([0.01, 0.04, 0.03, 0.002]) == pytest.approx([0.03, 0.06, 0.06, 0.008])
    zeros = run(table({"a": [0, 10, 0], "b": [10, 0, 0]})).zero_count_limits
    assert list(zeros[0]["taxon_ids"]) == ["t0"] and list(zeros[1]["taxon_ids"]) == ["t1"]
    assert zeros[0]["upper_limit"] == pytest.approx(0.2588655508930523)
    assert all(item["n"] == 10 and item["scope"] == "pointwise" for item in zeros)


def test_complete_family_shared_samples_pair_absent_and_elsewhere_taxa():
    data = table({"a": [3, 1, 0, 0], "b": [1, 3, 0, 0], "c": [1, 0, 3, 0], "d": [1, 2, 1, 9]})
    result = run(data, pairs=[["a", "b"], ["b", "c"]])
    assert result.to_dict()["multiplicity"] == {"omnibus": {"method": "holm", "size": 2},
                                                "taxon": {"method": "holm", "size": 5}, "joint_control": False}
    assert list(result.pairs[0]["taxa_absent_from_pair"]) == ["t2", "t3"]
    assert list(result.pairs[1]["taxa_absent_from_pair"]) == ["t3"]
    assert result.taxon_tests["p_value_holm"].tolist() == pytest.approx(holm(result.taxon_tests["p_value"].tolist()))
    assert [list(pair["monte_carlo"]["spawn_key"]) for pair in result.pairs] == [[0], [1]]
    assert [item["sample_id"] for item in result.zero_count_limits] == ["a", "b", "c"]
    assert list(result.zero_count_limits[0]["taxon_ids"]) == ["t2", "t3"]
    assert all(result.p_value > .05)
    assert len(result.taxon_tests) == 5  # Taxon testing is never gated by omnibus significance.


def test_pair_and_taxon_order_invariance_of_deterministic_outputs():
    rows = {"a": [2, 5, 0], "b": [1, 4, 7]}
    forward = run(table(rows)).pairs[0]
    reverse = run(table(rows), pairs=[["b", "a"]]).pairs[0]
    reorder = run(table({key: row[::-1] for key, row in rows.items()}, ["t2", "t1", "t0"])).pairs[0]
    for alternate in (reverse, reorder):
        for key in ("pearson_chi_squared", "braycurtis_proportions"):
            assert alternate[key] == pytest.approx(forward[key], rel=1e-14)
        assert {t["taxon_id"]: t["p_value"] for t in alternate["taxon_tests"]} == pytest.approx(
            {t["taxon_id"]: t["p_value"] for t in forward["taxon_tests"]})
    assert list(reverse["sample_totals"]) == list(forward["sample_totals"])[::-1]
    for left, right in zip(forward["taxon_tests"], reverse["taxon_tests"], strict=True):
        assert left["proportion_difference_b_minus_a"] == -right["proportion_difference_b_minus_a"]


def test_transposed_input_gives_identical_pairs():
    normal = run(table({"a": [1, 12], "b": [342, 360]}))
    transposed = pk.counts([[1, 342], [12, 360]], samples=["a", "b"], taxa=["t0", "t1"], orientation="taxa_by_samples")
    other = run(transposed)
    assert other.to_dict()["pairs"] == normal.to_dict()["pairs"]
    assert list(other.pairs[0]["sample_totals"]) == [13, 702]


@pytest.mark.parametrize("option,value,code", [
    ("simulations", 998, "invalid_option"), ("simulations", 100000, "invalid_option"), ("simulations", 999.0, "invalid_option"),
    ("simulations", True, "invalid_option"), ("seed", -1, "invalid_seed"), ("seed", 1.0, "invalid_seed"),
    ("confidence", False, "invalid_option"), ("confidence", 0.0, "invalid_option"), ("confidence", 1.0, "invalid_option"),
    ("confidence", math.inf, "invalid_option"), ("confidence", math.nan, "invalid_option"),
    ("pairs", [], "invalid_pairs"), ("pairs", [["a", "a"]], "invalid_pairs"), ("pairs", [["a", "b"], ["b", "a"]], "invalid_pairs"),
    ("pairs", [["a", "b"], ["a", "b"]], "invalid_pairs"), ("pairs", [["a", 1]], "invalid_pairs"),
    ("pairs", [["a", " "]], "invalid_pairs"), ("pairs", [["a", "b", "c"]], "invalid_pairs"), ("pairs", "neighbours", "invalid_pairs"),
])
def test_strict_invalid_settings(option, value, code):
    data = table({"a": [2, 1], "b": [1, 2]})
    with pytest.raises(pk.PalaeoError) as caught:
        if option == "pairs":
            pk.count_homogeneity(data, value, simulations=999, seed=1)
        else:
            pk.count_homogeneity(data, [["a", "b"]], **{"simulations": 999, "seed": 1, option: value})
    assert caught.value.code == code


@pytest.mark.parametrize("rows,pairs,code", [
    ({"a": [4, 0], "b": [2, 0]}, [["a", "b"]], "insufficient_pair_taxa"),
    ({"a": [1, 1], "b": [0, 0]}, [["a", "b"]], "empty_samples"),
    ({"a": [1, 1], "b": [1, 2], "c": [0, 0]}, [["a", "b"]], "empty_samples"),
    ({"a": [1, 1], "b": [1, 1]}, [["a", "z"]], "unknown_pair_sample"),
    ({"a": [MAX_POOLED_TOTAL, 1], "b": [1, 1]}, [["a", "b"]], "sampler_count_range"),
    ({"a": [1] * 4097, "b": [1] * 4097}, [["a", "b"]], "resource_limit"),
])
def test_pair_refusals_before_sampling(rows, pairs, code, monkeypatch):
    monkeypatch.setattr(module, "_count_extreme", lambda *a, **k: pytest.fail("Sampling attempted"))
    with pytest.raises(pk.PalaeoError) as caught:
        run(table(rows), pairs=pairs)
    assert caught.value.code == code


def test_proportions_and_count_range_are_refused_at_intake():
    with pytest.raises(pk.PalaeoError) as caught:
        run(pk.abundance([[0.5, 0.5], [0.2, 0.8]], samples=["a", "b"], basis="proportion"))
    assert caught.value.code == "requires_counts"
    with pytest.raises(pk.PalaeoError) as caught:
        table({"a": [2**53 - 1, 1], "b": [1, 1]})
    assert caught.value.code == "count_range"


def test_identical_samples_are_warned():
    with pytest.warns(pk.PalaeoWarning):
        result = run(table({"a": [2, 2], "b": [2, 2]}))
    assert "identical_samples" in [w.code for w in result.warnings]


def test_fisher_underflow_budget_is_checked_before_allocating_support(monkeypatch):
    from types import SimpleNamespace
    import scipy.stats
    monkeypatch.setattr(scipy.stats, "fisher_exact", lambda *args, **kwargs: SimpleNamespace(pvalue=0.0))
    monkeypatch.setattr(module.np, "arange", lambda *args, **kwargs: pytest.fail("Oversized support allocated"))
    with pytest.raises(pk.PalaeoError) as caught:
        _fisher(0, 10**9, 10**9, 10**9)
    assert caught.value.code == "resource_limit"
    assert caught.value.details["estimated_bytes"] > caught.value.details["limit_bytes"]


def test_mc_endpoint_intervals_and_never_zero_p_values():
    low = run(table({"a": [100, 0], "b": [0, 100]})).pairs[0]
    high = run(table({"a": [10, 10], "b": [10, 10]})).pairs[0]
    assert low["monte_carlo"]["count_extreme"] == 0 and low["p_value"] == 1 / 1000
    assert list(low["monte_carlo"]["tail_probability_interval"]) == pytest.approx([0, 1 - .025 ** (1 / 999)])
    assert high["monte_carlo"]["count_extreme"] == 999 and high["p_value"] == 1
    assert list(high["monte_carlo"]["tail_probability_interval"]) == pytest.approx([.025 ** (1 / 999), 1])
    assert clopper_pearson(49, 999)[0] < .05 < clopper_pearson(49, 999)[1]
    assert not low["monte_carlo"]["monte_carlo_unresolved"]


def test_tiny_confidence_has_a_conservative_representable_zero_limit():
    confidence = math.nextafter(0.0, 1.0)
    result = run(table({"a": [0, 10], "b": [10, 0]}), confidence=confidence)
    assert result.confidence == confidence and result.zero_count_limits[0]["upper_limit"] == confidence


def test_holm_envelope_matches_holm_of_interval_bounds():
    result = pk.count_homogeneity(pair_table(), "adjacent", extra_pairs=[["S1", "S5"]], simulations=999, seed=3)
    intervals = [p["monte_carlo"]["tail_probability_interval"] for p in result.pairs]
    lower, upper = holm([i[0] for i in intervals]), holm([i[1] for i in intervals])
    for pair, lo, hi in zip(result.pairs, lower, upper):
        mc = pair["monte_carlo"]
        assert list(mc["holm_envelope"]) == [lo, hi] and mc["holm_envelope_unresolved"] == (lo <= 0.05 <= hi) and lo <= hi
    assert result.omnibus["holm_lower"].tolist() == lower


def test_adjacent_pairs_equal_the_explicit_list():
    explicit = [["S1", "S2"], ["S2", "S3"], ["S3", "S4"], ["S4", "S5"], ["S1", "S5"]]
    short = pk.count_homogeneity(pair_table(), "adjacent", extra_pairs=[["S1", "S5"]], simulations=999, seed=3)
    full = pk.count_homogeneity(pair_table(), explicit, simulations=999, seed=3)
    assert short.to_dict()["pair_declaration"] == {"mode": "adjacent", "n_adjacent": 4, "n_extra": 1}
    assert full.to_dict()["pair_declaration"] == {"mode": "explicit", "n_adjacent": 0, "n_extra": 5}
    assert short.to_dict()["pairs"] == full.to_dict()["pairs"]


def test_adjacent_pairs_follow_retained_order_after_exclusion():
    rows = [row if i != 2 else [0, 0, 0, 0] for i, row in enumerate(PAIR_TABLE)]
    kept = pk.exclude(pair_table(rows), empty=True, reason="barren level")
    result = pk.count_homogeneity(kept, "adjacent", simulations=999, seed=3)
    assert [list(p["sample_ids"]) for p in result.pairs] == [["S1", "S2"], ["S2", "S4"], ["S4", "S5"]]


@pytest.mark.parametrize("extra", [[["S2", "S1"]], [["S3", "S4"]]])
def test_extra_pair_repeating_an_adjacent_pair_is_refused(extra):
    with pytest.raises(pk.PalaeoError) as caught:
        pk.count_homogeneity(pair_table(), "adjacent", extra_pairs=extra, simulations=999, seed=3)
    assert caught.value.code == "duplicate_pair"


def test_extra_pairs_require_adjacent_mode():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.count_homogeneity(pair_table(), [["S1", "S2"]], extra_pairs=[["S1", "S3"]], simulations=999, seed=3)
    assert caught.value.code == "invalid_pairs"


def _exact_log10_p(xa, na, xb, nb):
    """Exact two-sided Fisher p in integers (1e-7 relative tie tolerance), as log10."""
    total, column = na + nb, xa + xb
    denominator = math.comb(total, na)
    lo, hi = max(0, na - (total - column)), min(column, na)
    masses = {k: math.comb(column, k) * math.comb(total - column, na - k) for k in range(lo, hi + 1)}
    threshold = Fraction(masses[xa]) * (1 + Fraction(1, 10**7))
    return math.log10(sum(m for m in masses.values() if m <= threshold)) - math.log10(denominator)


@pytest.mark.parametrize("xa,na,xb,nb", [(0, 1226, 1110, 1714), (0, 1000, 990, 1000), (3, 900, 850, 1000)])
def test_underflowed_fisher_values_are_flagged_and_bracketed(xa, na, xb, nb):
    p, underflow, log10_p = _fisher(xa, na, xb, nb)
    exact = _exact_log10_p(xa, na, xb, nb)
    assert exact < -307.6 and p == 0.0 and underflow
    assert log10_p == pytest.approx(exact, abs=1e-9)


@pytest.mark.parametrize("xa,na,xb,nb", [(5, 500, 20, 500), (0, 100, 3, 100), (40, 532, 60, 540)])
def test_ordinary_fisher_values_carry_no_bounds(xa, na, xb, nb):
    p, underflow, log10_p = _fisher(xa, na, xb, nb)
    assert p > 0 and not underflow and log10_p is None
    assert math.log10(p) == pytest.approx(_exact_log10_p(xa, na, xb, nb), abs=1e-9)


# Committed independent R reference (stats::chisq.test, fisher.test, p.adjust, binom.test) ----------------------------

@pytest.fixture(scope="module")
def llanvirn():
    if not LLANVIRN.is_file():
        pytest.skip("llanvirn.dat not fetched")
    data = LLANVIRN.read_bytes()
    assert hashlib.sha256(data).hexdigest() == REFERENCE["input"]["sha256"]
    return pk.read_past(data, kind="counts", orientation="taxa_by_samples")


@pytest.fixture(scope="module")
def count_result(llanvirn):
    pairs = [list(p["sample_ids"]) for p in REFERENCE["count_homogeneity"]["pairs"]]
    return pk.count_homogeneity(llanvirn, pairs, simulations=REFERENCE["settings"]["simulations"], seed=20261107)


def check_pair(actual, expected):
    for key in ("sample_ids", "taxon_ids", "taxa_absent_from_pair"):
        assert list(actual[key]) == expected[key]
    assert np.asarray(actual["observed_counts"]).tolist() == expected["observed_counts"]
    assert actual["pearson_chi_squared"] == pytest.approx(expected["pearson_chi_squared"], rel=1e-12)
    np.testing.assert_allclose(np.asarray(actual["expected_counts"]), expected["expected_counts"], rtol=1e-12, atol=0)
    for taxon, ref in zip(actual["taxon_tests"], expected["taxon_tests"], strict=True):
        assert taxon["taxon_id"] == ref["taxon_id"]
        assert not ref["near_ties_added_by_R_tolerance"], "R/SciPy Fisher tolerance exception needs explicit review"
        for key in ("p_value", "p_value_holm"):
            assert taxon[key] == pytest.approx(ref[key], abs=1e-10)
    a, b = actual["monte_carlo"], expected["monte_carlo"]
    pooled = (a["count_extreme"] + b["count_extreme"]) / (a["simulations"] + b["simulations"])
    tolerance = 6 * math.sqrt(pooled * (1 - pooled) * (1 / a["simulations"] + 1 / b["simulations"])) + 2 / min(
        a["simulations"], b["simulations"])
    assert abs(a["count_extreme"] / a["simulations"] - b["count_extreme"] / b["simulations"]) <= tolerance


def test_llanvirn_pearson_fisher_and_global_taxon_holm_match_r(count_result):
    reference = REFERENCE["count_homogeneity"]
    for actual, expected in zip(count_result.pairs, reference["pairs"], strict=True):
        check_pair(actual, expected)
    assert count_result.multiplicity["omnibus"]["size"] == reference["omnibus_family_size"] == 9
    assert count_result.multiplicity["taxon"]["size"] == reference["taxon_family_size"] == 118
    assert holm([p["p_value"] for p in reference["pairs"]]) == pytest.approx([p["p_value_holm"] for p in reference["pairs"]],
                                                                            abs=1e-14)


def test_zero_count_limits_match_r_binom_test(count_result):
    for actual, expected in zip(count_result.zero_count_limits, REFERENCE["zero_count_limits"], strict=True):
        assert actual["sample_id"] == expected["sample_id"] and actual["n"] == expected["total"]
        assert list(actual["taxon_ids"]) == expected["taxon_ids"] and actual["confidence"] == expected["confidence"]
        assert actual["upper_limit"] == pytest.approx(expected["upper_limit"], rel=1e-12)


@pytest.mark.parametrize("case", REFERENCE["monte_carlo_interval_controls"])
def test_mc_interval_boundaries_match_r_binom_test(case):
    assert clopper_pearson(case["count_extreme"], case["simulations"]) == pytest.approx(case["interval"], abs=1e-12)


def test_fixed_margin_sampler_matches_exact_weighted_small_table():
    data = pk.counts([[2, 0], [1, 1], [0, 2], [0, 0]], samples=["a", "b"], taxa=["t1", "t2", "t3", "absent"],
                     orientation="taxa_by_samples")
    result = pk.count_homogeneity(data, [["a", "b"]], simulations=REFERENCE["settings"]["simulations"], seed=20261107)
    reference = REFERENCE["tiny_count_homogeneity"]
    check_pair(result.pairs[0], reference["pairs"][0])
    exact = reference["exact"]
    assert exact["probability_sum"] == pytest.approx(1) and exact["table_count"] == 7
    assert exact["conditional_tail_probability"] == pytest.approx(0.6)
    mc = result.pairs[0]["monte_carlo"]
    p = exact["conditional_tail_probability"]
    assert abs(mc["count_extreme"] / mc["simulations"] - p) <= 6 * math.sqrt(p * (1 - p) / mc["simulations"])
