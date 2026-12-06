"""Individual rarefaction and coverage: the ported kernel against enumeration, exact fractions, R and PAST 5.4."""

import decimal
import hashlib
import json
import math
from fractions import Fraction
from itertools import combinations
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = json.loads((ROOT / "benchmarks/past/references/assemblages-r.json").read_text())
PAST = json.loads((ROOT / "benchmarks/past/references/rarefaction-past.json").read_text())
LLANVIRN = ROOT / REFERENCE["input"]["path"]


def analyse(rows, sizes="minimum_total", samples=None, taxa=None):
    samples = samples or [f"s{i}" for i in range(len(rows))]
    taxa = taxa or [f"t{i}" for i in range(len(rows[0]))]
    return pk.rarefy(pk.counts(rows, samples=samples, taxa=taxa), sizes=sizes)


def by_sample(result):
    """{sample: {"sample": per-sample row, "estimates": [estimate rows]}} from the result tables."""
    out = {}
    for row in result.samples.rows():
        out[row["sample"]] = {"sample": row, "estimates": []}
    for row in result.estimates.rows():
        out[row["sample"]]["estimates"].append(row)
    return out


def enumerated(counts, m):
    population = [taxon for taxon, count in enumerate(counts) for _ in range(count)]
    richness = [len({population[index] for index in draw}) for draw in combinations(range(len(population)), m)]
    mean = Fraction(sum(richness), len(richness))
    variance = sum((value - mean) ** 2 for value in richness) / len(richness)
    return float(mean), float(variance)


def exact_coverage(counts, m):
    n = sum(counts)
    return float(1 - sum(Fraction(x, n) * Fraction(math.comb(n - x, m), math.comb(n - 1, m))
                         for x in counts if x and n - x >= m))


@pytest.fixture(scope="module")
def llanvirn():
    if not LLANVIRN.is_file():
        pytest.skip("llanvirn.dat not fetched")
    data = LLANVIRN.read_bytes()
    assert hashlib.sha256(data).hexdigest() == REFERENCE["input"]["sha256"]
    return pk.read_past(data, kind="counts", orientation="taxa_by_samples")


def test_enumerated_conditional_moments_and_exact_rational_coverage():
    for counts in ([3, 2, 1, 1], [4, 3, 2], [1, 1], [2, 2], [2, 1], [1, 0, 3]):
        total = sum(counts)
        result = by_sample(analyse([counts], sizes=list(range(1, total + 1))))["s0"]
        for estimate in result["estimates"]:
            expected, variance = enumerated(counts, estimate["size"])
            assert estimate["expected_richness"] == pytest.approx(expected, rel=1e-12, abs=1e-14)
            assert estimate["variance"] == pytest.approx(variance, rel=1e-12, abs=1e-14)
            assert estimate["conditional_sd"] == pytest.approx(math.sqrt(variance), abs=1e-14)
            if estimate["size"] < total:
                assert estimate["coverage"] == pytest.approx(exact_coverage(counts, estimate["size"]), abs=1e-14)


def test_single_specimen_and_one_taxon():
    single = analyse([[1]])
    row = single.samples.rows()[0]
    assert math.isnan(row["full_coverage"]) and math.isnan(single.estimates["coverage"][0])
    assert single.value == 1 and single.estimates["variance"][0] == 0
    assert "coverage_unavailable_single_specimen" in [d.code for d in single.diagnostics]
    one_taxon = by_sample(analyse([[10, 0]], sizes=[1, 4, 10]))["s0"]
    assert one_taxon["sample"]["full_coverage"] == 1 and one_taxon["sample"]["coverage_boundary"]
    assert all(row["expected_richness"] == 1 and row["variance"] == 0 and row["coverage"] == 1 for row in one_taxon["estimates"])


def test_all_singletons_and_f2_zero_boundaries():
    singletons = by_sample(analyse([[1, 1, 1, 1]], sizes=[1, 2, 4]))["s0"]
    assert singletons["sample"]["full_coverage"] == pytest.approx(2 / 11)
    assert not singletons["sample"]["coverage_boundary"]
    for estimate in singletons["estimates"]:
        assert estimate["expected_richness"] == estimate["size"] and estimate["variance"] == 0
        if estimate["size"] < 4:
            assert estimate["coverage"] == 0
    assert analyse([[5, 1]]).samples["coverage_boundary"][0]
    assert analyse([[5, 1]]).samples["full_coverage"][0] == 1
    assert analyse([[5, 1, 1]]).samples["full_coverage"][0] == pytest.approx(11 / 14)
    assert analyse([[3, 2, 1, 1]]).samples["full_coverage"][0] == pytest.approx(37 / 49)


@pytest.mark.parametrize("n", [3, 7, 19])
def test_all_singleton_interpolated_coverage_is_exactly_zero(n):
    assert np.all(analyse([[1] * n], sizes=[1, n - 1]).estimates["coverage"] == 0)


@pytest.mark.parametrize("n", [10**9, 2**53 - 1])
def test_extreme_imbalance_retains_tiny_variance(n):
    estimate = analyse([[n - 1, 1]], sizes=[2]).estimates.rows()[0]
    assert estimate["expected_richness"] == 1 + 2 / n
    assert estimate["variance"] == pytest.approx((2 / n) * (1 - 2 / n), rel=2e-15, abs=0)
    assert estimate["coverage"] == 1 - 1 / n


def test_near_limit_multi_taxon_moments_against_exact_fractions():
    row = [2**53 - 5, 2, 2]
    n = sum(row)
    for estimate in analyse([row], sizes=[2, 3, 9]).estimates.rows():
        m = estimate["size"]
        denominator = math.comb(n, m)
        q = [Fraction(math.comb(n - x, m), denominator) if n - x >= m else Fraction(0) for x in row]
        expected = sum(1 - value for value in q)
        covariance = sum((Fraction(math.comb(n - row[i] - row[j], m), denominator) if n - row[i] - row[j] >= m else Fraction(0))
                         - q[i] * q[j] for i in range(len(row)) for j in range(i))
        variance = sum(value * (1 - value) for value in q) + 2 * covariance
        assert estimate["expected_richness"] == float(expected)
        assert estimate["variance"] == pytest.approx(float(variance), rel=2e-15, abs=0)


def test_large_balanced_counts_are_refused_before_long_products():
    with pytest.raises(pk.PalaeoError) as caught:
        analyse([[10**9, 10**9]], sizes=[10**9])
    assert caught.value.code == "resource_limit"
    assert caught.value.details["product_factors"] > caught.value.details["limit"]


def test_resource_budget_is_for_whole_operation(monkeypatch):
    import palaeokit._rarefaction as module
    monkeypatch.setattr(module, "MAX_PAIR_TERMS", 3)
    assert len(analyse([[3, 2, 1]], sizes=[2]).samples) == 1
    with pytest.raises(pk.PalaeoError) as caught:
        analyse([[3, 2, 1], [3, 2, 1]], sizes=[2])
    assert caught.value.code == "resource_limit"


def test_taxon_and_sample_order_invariance():
    matrix = [[3, 2, 2, 1], [1, 4, 1, 2], [2, 2, 2, 2]]
    labels = ["z", "a", "y", "b"]
    first = analyse(matrix, sizes=[4, 1, 3], samples=["a", "b", "c"], taxa=labels)
    index = [2, 0, 3, 1]
    second = analyse([[matrix[i][j] for j in index] for i in [2, 0, 1]], sizes=[4, 1, 3], samples=["c", "a", "b"],
                     taxa=[labels[j] for j in index])
    assert list(first.sizes) == [1, 3, 4]
    assert by_sample(first) == by_sample(second)


def test_identical_samples_and_repeated_blocks_are_warned_not_dropped():
    with pytest.warns(pk.PalaeoWarning):
        result = analyse([[3, 2, 0], [2, 1, 0], [1, 3, 0]] * 2, sizes=[2])
    assert len(result.samples) == 6
    assert {warning.code for warning in result.warnings} == {"identical_samples", "repeated_block"}


@pytest.mark.parametrize("sizes", [[], [1, 1], [True], ["2"], [2.0], [1.5], [0], [-1], "2"])
def test_strict_sizes(sizes):
    with pytest.raises(pk.PalaeoError) as caught:
        analyse([[2, 1]], sizes=sizes)
    assert caught.value.code == "invalid_sizes"


def test_size_above_a_sample_total_is_refused_with_sample_and_total():
    with pytest.raises(pk.PalaeoError) as caught:
        analyse([[2, 1], [1, 1]], sizes=[3])
    assert caught.value.code == "size_exceeds_total"
    assert caught.value.details == {"sample_id": "s1", "total": 2, "size": 3}


def test_proportions_and_empty_samples_are_refused():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.rarefy(pk.abundance([[0.5, 0.5]], basis="proportion"))
    assert caught.value.code == "requires_counts" and "Use the original specimen counts" in caught.value.hint
    with pytest.raises(pk.PalaeoError) as caught:
        analyse([[0, 0], [2, 1]])
    assert caught.value.code == "empty_samples"


def test_curve_mode_grids_each_sample_to_its_own_total():
    result = pk.rarefy(pk.counts([[5, 3, 1, 1], [2, 1, 0, 0]], samples=["s0", "s1"]), sizes="curve", points=4)
    sizes = {name: [int(s) for s, n in zip(result.estimates["size"], result.estimates.index) if n == name] for name in ("s0", "s1")}
    assert sizes == {"s0": [1, 4, 7, 10], "s1": [1, 2, 3]} and result.sizes is None
    curve = [r["expected_richness"] for r in result.estimates.rows() if r["sample"] == "s0"]
    assert curve == sorted(curve) and curve[-1] == 4


def test_results_do_not_depend_on_the_ambient_decimal_context():
    expected = by_sample(analyse([[4, 2, 1], [1, 1, 5]], sizes=[2, 3]))
    with decimal.localcontext() as context:
        context.prec, context.rounding = 5, decimal.ROUND_FLOOR
        context.traps[decimal.Inexact] = True
        assert by_sample(analyse([[4, 2, 1], [1, 1, 5]], sizes=[2, 3])) == expected


def test_coverage_operation_equals_the_kernel_full_coverage():
    rows = [[3, 2, 1, 1], [5, 1, 0, 0], [1, 1, 1, 1], [7, 0, 0, 0]]
    coverage = pk.coverage(pk.counts(rows))
    np.testing.assert_array_equal(coverage.values, analyse(rows, sizes=[1]).samples["full_coverage"])
    assert coverage.boundary.tolist() == [False, True, False, True]
    assert math.isnan(pk.coverage([[1, 0]]).value)


# Committed independent references (vegan, pinned iNEXT source, PAST 5.4) ---------------------------------------------

def check_reference_sample(actual, expected):
    for key in ("total", "observed_richness", "f1", "f2"):
        assert actual["sample"][key] == expected[key]
    if expected["full_coverage"] is None:
        assert math.isnan(actual["sample"]["full_coverage"])
    else:
        assert actual["sample"]["full_coverage"] == pytest.approx(expected["full_coverage"], rel=1e-10, abs=1e-12)
    by_size = {item["size"]: item for item in expected["estimates"]}
    for estimate in actual["estimates"]:
        ref = by_size[estimate["size"]]
        for key in ("expected_richness", "variance", "coverage"):
            if ref[key] is None:
                assert math.isnan(estimate[key])
            else:
                assert estimate[key] == pytest.approx(ref[key], rel=1e-10, abs=1e-12)
        deterministic = (estimate["size"] in (1, expected["total"]) or expected["observed_richness"] == 1
                         or expected["f1"] == expected["total"])
        if deterministic:
            assert estimate["variance"] == estimate["conditional_sd"] == 0
        else:
            assert estimate["conditional_sd"] == pytest.approx(ref["sd"], rel=1e-10, abs=1e-12)


def test_reference_provenance():
    script = ROOT / REFERENCE["generator"]
    assert hashlib.sha256(script.read_bytes()).hexdigest() == REFERENCE["generator_sha256"]
    assert REFERENCE["coverage_reference"]["function_name"] == "Chat.Ind"


def test_llanvirn_minimum_total_matches_vegan_and_inext(llanvirn):
    result = pk.rarefy(llanvirn)
    assert list(result.sizes) == [13]
    actual = by_sample(result)
    for expected in REFERENCE["rarefaction"]["llanvirn"]:
        check_reference_sample(actual[expected["sample_id"]], expected)


@pytest.mark.parametrize("case", REFERENCE["rarefaction"]["fixtures"] + REFERENCE["rarefaction"]["llanvirn"],
                         ids=lambda case: case["sample_id"])
def test_rarefaction_boundaries_and_curves_match_r(case):
    result = analyse([case["counts"]], sizes=[e["size"] for e in case["estimates"]], samples=[case["sample_id"]])
    check_reference_sample(by_sample(result)[case["sample_id"]], case)


def test_coverage_matches_inext_reference():
    cases = REFERENCE["rarefaction"]["fixtures"] + REFERENCE["rarefaction"]["llanvirn"]
    for case in cases:
        value = float(pk.coverage(pk.counts([case["counts"]])))
        if case["full_coverage"] is None:
            assert math.isnan(value) and case["raw_inext_full_coverage"] == 1
        else:
            assert value == pytest.approx(case["full_coverage"], rel=1e-10, abs=1e-12)


def test_fresh_past_export_matches_expectations_and_conditional_sd(llanvirn):
    assert hashlib.sha256(LLANVIRN.read_bytes()).hexdigest() == PAST["input"]["sha256"]
    result = pk.rarefy(llanvirn, sizes=list(range(1, 14)))
    estimates = {(row["sample"], row["size"]): row for row in result.estimates.rows()}
    for row in PAST["comparisons"]:
        actual = estimates[row["sample_id"], row["size"]][row["quantity"]]
        assert actual == pytest.approx(row["past"], rel=0, abs=row["tolerance"])
