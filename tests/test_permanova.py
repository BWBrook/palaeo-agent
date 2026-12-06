"""PERMANOVA kernel: analytic, exact-rational and enumeration checks, refusals, strata and the PAST capture.

Ported from the 0.2 suite's test_permanova.py. Retired with the old specification layer: Pydantic spec
validation (design, permutation_scheme, value_type declarations), validate_permanova and saved-result
tamper validation. Their scientific checks that survive the new API are kept below.
"""

import hashlib
import importlib.util
import json
import warnings
from fractions import Fraction
from itertools import combinations, permutations
from math import comb
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import binom

import palaeokit as pk
from palaeokit._permute import TIE_TOLERANCE, monte_carlo_fields

ROOT = Path(__file__).resolve().parents[1]
MATRIX = [[8, 1, 0], [7, 2, 1], [9, 1, 1], [1, 8, 2], [2, 7, 1], [1, 9, 0]]
GROUPS = ["A", "A", "A", "B", "B", "B"]


def calculate(matrix, groups, *, permutations=999, seed=42, distance="bray_curtis", **options):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        d = pk.distance(pk.counts(matrix, samples=[f"s{i}" for i in range(len(matrix))]), distance)
        return pk.permanova(d, groups, permutations=permutations, seed=seed, **options)


def fraction_reference(matrix, groups, index):
    n = len(matrix)
    squared = [[Fraction(0) for _ in range(n)] for _ in range(n)]
    for i, j in combinations(range(n), 2):
        a, b = matrix[i], matrix[j]
        d = Fraction(sum(abs(x - y) for x, y in zip(a, b)), sum(a) + sum(b))
        squared[i][j] = squared[j][i] = d * d
    total = sum(squared[i][j] for i, j in combinations(range(n), 2)) / n
    within = Fraction(0)
    for group in dict.fromkeys(groups):
        selected = [index[i] for i, label in enumerate(groups) if label == group]
        within += sum(squared[i][j] for i, j in combinations(selected, 2)) / len(selected)
    number_groups = len(set(groups))
    return float(((total - within) / (number_groups - 1)) / (within / (n - number_groups)))


def assignments(groups, schedule):
    out = []
    for index in schedule:
        assignment = [None] * len(groups)
        for position, original in enumerate(index):
            assignment[original] = groups[position]
        out.append(tuple(assignment))
    return out


def test_analytical_equidistant_balanced_and_unequal_groups():
    for groups in (["A", "A", "B", "B"], ["A", "A", "B", "B", "B"]):
        n = len(groups)
        result = calculate(np.eye(n, dtype=int).tolist(), groups)
        assert result.pseudo_f == pytest.approx(1)
        assert result.r_squared == pytest.approx(1 / (n - 1))
        assert result.p_value == 1
        assert (result.df_between, result.df_within) == (1, n - 2)
        assert result.permutations == (6 if n == 4 else 10) and result.exact
        assert result.dispersion["group_mean_distances"]["A"] == pytest.approx(.5)
        expected_b = np.sqrt((groups.count("B") - 1) / (2 * groups.count("B")))
        assert result.dispersion["group_mean_distances"]["B"] == pytest.approx(expected_b)


def test_zero_f_and_infinite_permutations_are_preserved():
    result = calculate([[1, 0], [0, 1], [1, 0], [0, 1]], ["A", "A", "B", "B"])
    assert result.pseudo_f == result.r_squared == 0
    assert result.p_value == 1
    record = result.permutation
    assert record["infinite_count"] == 2
    assert int(np.isinf(result.permuted).sum()) == 2
    assert record["statuses"].count("positive_infinity") == 2
    assert record["count_extreme"] == 6
    assert record["tie_tolerance"] == TIE_TOLERANCE


def test_small_true_variation_is_not_refused_by_absolute_floor():
    result = calculate([[2**52 + increment] for increment in range(4)], ["A", "A", "B", "B"])
    assert result.ss_total > 0
    assert result.pseudo_f == pytest.approx(8)
    assert result.p_value == pytest.approx(Fraction(1, 3))
    assert result.dispersion["distances"].tolist() == [0, 0, 0, 0]
    assert len(result.dispersion["discarded_eigenvalues"]) == 4


def test_monte_carlo_indices_mean_reordered_distance_fixed_groups():
    result = calculate(MATRIX, GROUPS, permutations=7, seed=719)
    repeat = calculate(MATRIX, GROUPS, permutations=7, seed=719)
    assert np.array_equal(repeat.permutation["indices"], result.permutation["indices"])
    assert repeat.p_value == result.p_value
    record = result.permutation
    expected_rng = np.random.Generator(np.random.PCG64(719))
    expected_indices = [expected_rng.permutation(6).tolist() for _ in range(7)]
    assert record["mode"] == "monte_carlo" and not result.exact
    assert record["indices"].tolist() == expected_indices
    observed = fraction_reference(MATRIX, GROUPS, list(range(6)))
    expected = [fraction_reference(MATRIX, GROUPS, index) for index in expected_indices]
    assert result.pseudo_f == pytest.approx(observed, rel=1e-12)
    assert result.permuted.tolist() == pytest.approx(expected, rel=1e-12)
    extreme = sum(value >= observed - TIE_TOLERANCE for value in expected)
    assert record["count_extreme"] == extreme
    assert result.p_value == (extreme + 1) / 8
    assert record["denominator"] == 8
    assert result.record.rng["seed"] == 719


def test_exact_allocations_unique_and_observed_once_for_interleaved_groups():
    groups = ["A", "B", "A", "B", "A", "B"]
    result = calculate(MATRIX, groups, permutations=19)
    schedules = result.permutation["indices"].tolist()
    allocations = assignments(groups, schedules)
    assert len(schedules) == len(set(allocations)) == 20
    assert allocations.count(tuple(groups)) == 1
    assert schedules.count(list(range(6))) == 1
    assert result.permutation["denominator"] == 20
    expected = [fraction_reference(MATRIX, groups, index) for index in schedules]
    assert result.permuted.tolist() == pytest.approx(expected)
    assert result.p_value == sum(value >= result.pseudo_f - TIE_TOLERANCE for value in expected) / 20


def test_metadata_columns_orientation_and_no_pcoa_cutoff(monkeypatch):
    ids = [f"s{i}" for i in range(6)]
    taxa = [f"t{i}" for i in range(3)]
    body = ". " + " ".join(ids) + "\n" + "".join(
        f"{taxon} " + " ".join(str(MATRIX[i][j]) for i in range(6)) + "\n" for j, taxon in enumerate(taxa))
    order = [5, 1, 3, 0, 4, 2]
    metadata = [{"sample_id": ids[i], "site": GROUPS[i]} for i in order]
    import palaeokit._ordination as ordination
    monkeypatch.setattr(ordination, "selected_subspace_info", lambda *a: pytest.fail("PERMANOVA must not select PCoA axes"))
    table = pk.read_past(body.encode(), kind="counts", orientation="taxa_by_samples", metadata=metadata)
    result = pk.permanova(pk.distance(table, "bray_curtis"), "site", permutations=999, seed=42)
    assert result.samples == tuple(ids)
    assert result.groups == tuple(GROUPS)
    assert result.pseudo_f == pytest.approx(calculate(MATRIX, GROUPS).pseudo_f, rel=1e-15)


@pytest.mark.parametrize("matrix,groups,code", [
    ([[1], [2], [3], [4]], ["A", "A", "A", "A"], "insufficient_groups"),
    ([[1], [2], [3], [4]], ["A", "B", "B", "B"], "small_groups"),
    ([[1], [2], [3], [4]], ["A", "A", "", "B"], "missing_group_label"),
    ([[1], [1], [1], [1]], ["A", "A", "B", "B"], "zero_total_variation"),
    ([[1, 0], [1, 0], [0, 1], [0, 1]], ["A", "A", "B", "B"], "undefined_observed_statistic"),
    ([[1], [2], [0], [4]], ["A", "A", "B", "B"], "empty_samples"),
    ([[1], [2], [.5], [4]], ["A", "A", "B", "B"], "invalid_count"),
    ([[1], [2], [3], [4]], ["A", "A", "B"], "matrix_alignment"),
])
def test_invalid_inputs_and_undefined_statistics_refuse(matrix, groups, code):
    with pytest.raises(pk.PalaeoError) as caught:
        calculate(matrix, groups)
    assert caught.value.code == code


@pytest.mark.parametrize("options,code", [
    ({"permutations": 0}, "invalid_permutations"), ({"permutations": True}, "invalid_permutations"),
    ({"seed": -1}, "invalid_seed"), ({"seed": True}, "invalid_seed"),
    ({"permutations": 10_000_001}, "resource_limit"),
])
def test_invalid_permutation_settings_refuse(options, code):
    with pytest.raises(pk.PalaeoError) as caught:
        calculate(MATRIX, GROUPS, **{"permutations": 999, "seed": 42, **options})
    assert caught.value.code == code


def test_counts_and_misaligned_metadata_refuse():
    counts = pk.counts(MATRIX, samples=[f"s{i}" for i in range(6)])
    with pytest.raises(pk.PalaeoError) as caught:
        pk.permanova(counts, GROUPS, seed=1)
    assert caught.value.code == "wrong_kind"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.join_metadata(counts, {"sample_id": ["s0", "s1", "s2", "s3", "s4", "other"], "site": GROUPS})
    assert caught.value.code == "metadata_alignment"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.permanova(pk.distance(counts, "bray_curtis"), "absent", seed=1)
    assert caught.value.code == "missing_group_column"


def test_permutation_budget_guard_precedes_any_computation(monkeypatch):
    monkeypatch.setattr(np.linalg, "eigh", lambda *a: pytest.fail("eigendecomposition occurred"))
    d = pk.distance(pk.counts(MATRIX), "bray_curtis")
    saved = pk.limits()["permutations"]
    try:
        pk.limits(permutations=5)
        with pytest.raises(pk.PalaeoError) as caught:
            pk.permanova(d, GROUPS, permutations=999, seed=42)
    finally:
        pk.limits(permutations=saved)
    assert caught.value.code == "resource_limit"


def test_non_euclidean_dispersion_records_signed_geometry():
    path = ROOT / "benchmarks/past/legacy-data/llanvirn.dat"
    table = pk.read_past(path, kind="counts", orientation="taxa_by_samples")
    groups = ["A" if i < 5 else "B" for i in range(len(table.samples))]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = pk.permanova(pk.distance(table, "bray_curtis"), groups, permutations=7, seed=42)
    dispersion = result.dispersion
    assert dispersion["retained_negative_axes"] > 0
    assert any(value < -dispersion["threshold"] for value in dispersion["eigenvalues"])
    assert len(dispersion["distances"]) == 10
    assert dispersion["type"] == "centroid"
    assert "negative_eigenvalues" in [item.code for item in result.warnings]


def test_negative_semimetric_between_group_variation_is_not_clamped():
    matrix = [[3, 3, 3, 0], [2, 3, 0, 3], [2, 1, 2, 1], [0, 1, 2, 3], [2, 2, 3, 0], [3, 3, 1, 0]]
    result = calculate(matrix, GROUPS)
    assert result.ss_between < 0 and result.pseudo_f < 0 and result.r_squared < 0
    assert result.pseudo_f == pytest.approx(fraction_reference(matrix, GROUPS, list(range(6))))


NEGATIVE_SQUARE = [[1, 1, 2, 0], [3, 3, 2, 1], [2, 0, 2, 0], [2, 1, 0, 1], [3, 0, 0, 2], [3, 1, 0, 1]]


def test_negative_signed_centroid_square_is_reported_and_truncated():
    result = calculate(NEGATIVE_SQUARE, GROUPS)
    dispersion = result.dispersion
    assert dispersion["squared_distances"][5] < 0
    assert dispersion["distances"][5] == 0
    assert dispersion["negative_squared_count"] == 1
    assert dispersion["truncated_sample_ids"] == ("s5",)
    assert "negative_squared_dispersion" in [item.code for item in result.warnings]


def test_truncated_centroid_distances_match_vegan_betadisper():
    # vegan 2.7.6: betadisper(vegdist(x, "bray"), g, type="centroid", bias.adjust=FALSE), whose
    # Re(sqrt(as.complex(dist.pos - dist.neg))) also truncates the negative signed square to zero.
    vegan = [0.17414202188725808, 0.24249077332535579, 0.17414202188725797,
             0.15162584807747195, 0.17946728058645497, 0.0]
    dispersion = calculate(NEGATIVE_SQUARE, GROUPS).dispersion
    assert dispersion["distances"].tolist() == pytest.approx(vegan, rel=1e-12, abs=1e-15)
    assert dict(dispersion["group_mean_distances"]) == pytest.approx({"A": 0.19692493903329061, "B": 0.11036437622130897},
                                                                    rel=1e-12)


HIGH_F_COUNTS = [[1999988, 17999992], [2000008, 17999972], [9999979, 10000001], [10000001, 9999979],
                 [17999970, 2000010], [17999994, 1999986]]
HIGH_F_GROUPS = ["A", "A", "B", "B", "C", "C"]
HIGH_F_ORDERS = [tuple(index for block in order for index in (2 * block, 2 * block + 1))
                 for order in permutations(range(3))] + [(0, 2, 4, 1, 3, 5), (5, 0, 3, 2, 1, 4)]


@pytest.mark.parametrize("order", HIGH_F_ORDERS)
def test_high_f_exact_ties_are_invariant_to_group_block_and_sample_order(order):
    matrix = [HIGH_F_COUNTS[index] for index in order]
    groups = [HIGH_F_GROUPS[index] for index in order]
    result = calculate(matrix, groups, permutations=89)
    assert result.pseudo_f == pytest.approx(float(Fraction(191999616000192, 365)), rel=1e-14)
    assert result.exact and result.permutations == result.permutation["space_size"] == 90
    assert result.permutation["count_extreme"] == 6
    assert result.p_value == float(Fraction(1, 15))


@pytest.mark.parametrize("b,draws", [(0, 999), (999, 999), (49, 999), (687, 9999), (3, 99)])
def test_interval_meets_the_clopper_pearson_defining_tails(b, draws):
    fields = monte_carlo_fields("monte_carlo", b, draws)
    lower, upper = fields["tail_probability_interval"]
    assert fields["interval_status"] == "clopper_pearson_draw_exceedances"
    assert lower == 0.0 if b == 0 else binom.sf(b - 1, draws, lower) == pytest.approx(0.025, rel=1e-9)
    assert upper == 1.0 if b == draws else binom.cdf(b, draws, upper) == pytest.approx(0.025, rel=1e-9)
    assert fields["monte_carlo_unresolved"] == (lower <= 0.05 <= upper)


def test_reported_application_interval_and_threshold_flags():
    assert monte_carlo_fields("monte_carlo", 687, 9999)["tail_probability_interval"] == pytest.approx(
        [0.0638249554, 0.0738417566], abs=1e-10)
    assert monte_carlo_fields("monte_carlo", 49, 999)["monte_carlo_unresolved"] is True
    assert monte_carlo_fields("monte_carlo", 10, 999)["monte_carlo_unresolved"] is False
    assert monte_carlo_fields("monte_carlo", 200, 999)["monte_carlo_unresolved"] is False
    fields = monte_carlo_fields("exact", 3, 20)
    assert fields["tail_probability_interval"] is None and fields["monte_carlo_unresolved"] is None
    assert fields["interval_status"] == "not_applicable_exact_enumeration"


# Strata ---------------------------------------------------------------------------------------------------------

STRATA_MATRIX = [[9, 2, 1], [8, 1, 3], [2, 9, 1], [3, 7, 2], [6, 3, 5], [7, 1, 6], [1, 6, 7], [2, 5, 9], [3, 4, 8]]
STRATA_GROUPS = ["A", "A", "B", "B", "A", "A", "B", "B", "B"]
STRATA = ["s1", "s1", "s1", "s1", "s2", "s2", "s2", "s2", "s2"]


def test_strata_leave_the_statistic_unchanged_and_enumerate_within_blocks():
    free = calculate(STRATA_MATRIX, STRATA_GROUPS, permutations=9999)
    blocked = calculate(STRATA_MATRIX, STRATA_GROUPS, permutations=9999, strata=STRATA)
    assert blocked.pseudo_f == free.pseudo_f and blocked.ss_within == free.ss_within
    assert free.permutation["space_size"] == comb(9, 4)
    assert blocked.permutation["space_size"] == comb(4, 2) * comb(5, 2) == 60
    assert blocked.exact and blocked.permutation["scheme"] == "within_strata"
    schedule = blocked.permutation["indices"]
    allocations = assignments(STRATA_GROUPS, schedule.tolist())
    assert len(set(allocations)) == 60 and allocations.count(tuple(STRATA_GROUPS)) == 1
    assert all(STRATA[original] == STRATA[slot] for index in schedule for slot, original in enumerate(index))
    expected = [fraction_reference(STRATA_MATRIX, STRATA_GROUPS, index) for index in schedule.tolist()]
    assert blocked.p_value == sum(value >= blocked.pseudo_f - TIE_TOLERANCE for value in expected) / 60
    assert blocked.p_value != free.p_value


def test_monte_carlo_strata_draws_stay_within_blocks_and_reproduce():
    a = calculate(STRATA_MATRIX, STRATA_GROUPS, permutations=50, strata=STRATA, seed=5)
    b = calculate(STRATA_MATRIX, STRATA_GROUPS, permutations=50, strata=STRATA, seed=5)
    assert not a.exact and a.permutations == 50
    assert np.array_equal(a.permutation["indices"], b.permutation["indices"]) and a.p_value == b.p_value
    assert all(STRATA[original] == STRATA[slot] for index in a.permutation["indices"] for slot, original in enumerate(index))


def test_strata_with_single_group_blocks():
    mixed = ["x", "x", "m", "m", "m", "m", "z", "z", "z"]
    result = calculate(STRATA_MATRIX, STRATA_GROUPS, strata=mixed)
    assert [item.details["strata"] for item in result.diagnostics if item.code == "single_group_strata"] == [["x", "z"]]
    assert result.exact and result.permutation["space_size"] == comb(4, 2)
    with pytest.raises(pk.PalaeoError) as caught:
        calculate(STRATA_MATRIX, STRATA_GROUPS, strata=["x", "x", "y", "y", "x", "x", "z", "z", "z"])
    assert caught.value.code == "no_alternative_allocation"


def test_ordered_positions_require_a_design():
    counts = pk.counts(MATRIX, positions=[1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    d = pk.distance(counts, "bray_curtis")
    for flag in (False, "true"):
        with pytest.raises(pk.PalaeoError) as caught:
            pk.permanova(d, GROUPS, permutations=99, exchangeable=flag)
        assert caught.value.code == "ordered_design"
    quiet = pk.permanova(d, GROUPS, permutations=99, seed=1, exchangeable=True)
    assert quiet.permutation["scheme"] == "free"
    blocked = pk.permanova(d, GROUPS, permutations=99, seed=1, strata=["a", "a", "b", "b", "a", "b"])
    assert "within_strata_exchangeability" in [item.code for item in blocked.diagnostics]


# PAST 5.4 capture -----------------------------------------------------------------------------------------------

def _capture_module():
    spec = importlib.util.spec_from_file_location("compare_past_captures", ROOT / "scripts/compare_past_captures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_past_capture_sums_of_squares_and_pseudo_f():
    """Port of scripts/compare_past_permanova.py: PAST 5.4 one-way PERMANOVA, Bray-Curtis, 999 permutations."""
    capture = ROOT / "references/past/captures/sprint2-permanova"
    manifest = json.loads((capture / "capture.json").read_text())
    assert manifest["settings"]["similarity_index"] == "Bray-Curtis" and manifest["settings"]["transform"] == "none"
    for item in manifest["outputs"]:
        data = (ROOT / item["path"]).read_bytes()
        assert len(data) == item["bytes"] and hashlib.sha256(data).hexdigest() == item["sha256"]
    source = json.loads((capture / "input-source.json").read_text())
    path = ROOT / source["source"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    metadata = [dict(zip(("sample_id", "group"), line.split(","))) for line in (capture / "metadata.csv").read_text().split()[1:]]
    table = pk.read_past(path, kind="counts", orientation="taxa_by_samples", metadata=metadata)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = pk.permanova(pk.distance(table, "bray_curtis"), "group", permutations=999, seed=20261031)
    fields = dict(line.split("\t", 1) for line in (capture / "raw/permanova.txt").read_text().splitlines() if "\t" in line)
    assert fields["Permutation N:"] == "999"
    labels = ["Total sum of squares:", "Within-group sum of squares:", "F:"]
    check = _capture_module().compare_values([[result.ss_total], [result.ss_within], [result.pseudo_f]],
                                             [[fields[label]] for label in labels], labels, ["value"], 4)
    assert check["status"] == "matched", check
    # PAST's p (0.024) is from its own random schedule; palaeokit enumerates all 252 allocations.
    assert result.exact and result.permutation["denominator"] == 252
    assert result.p_value == pytest.approx(4 / 252, abs=1e-15)


def test_null_distribution_plot_smoke():
    import matplotlib
    matplotlib.use("Agg")
    result = calculate(MATRIX, GROUPS, permutations=99)
    fig, ax = result.plot()
    assert ax.get_xlabel()
    import matplotlib.pyplot as plt
    plt.close(fig)
