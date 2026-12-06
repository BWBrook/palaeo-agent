"""Alpha suite, accumulation, SQS and beta diversity: identities, refusals, determinism and plots.

Numerical agreement with R and exact enumeration lives in oracles/diversity/; these tests cover what
that format cannot: identities between operations, seeded determinism and Monte Carlo convergence.
"""

import itertools
import math
import warnings

import numpy as np
import pytest

import palaeokit as pk


def test_chao1_small_sample_switch_is_explicit():
    row = [1, 1, 1, 2]
    assert float(pk.chao1(row)) == pytest.approx(5.2)
    uncorrected = pk.chao1(row, small_sample=False)
    assert float(uncorrected) == 5.5 and uncorrected.small_sample is False
    with pytest.raises(pk.PalaeoError) as caught:
        pk.chao1(row, small_sample="False")
    assert caught.value.code == "invalid_option"

X = [[12, 0, 3, 7, 0, 1, 2, 1], [4, 9, 0, 0, 2, 5, 1, 1], [0, 1, 15, 2, 6, 0, 0, 3], [8, 8, 8, 0, 0, 3, 0, 0],
     [1, 0, 0, 20, 4, 2, 1, 1]]


@pytest.fixture(autouse=True)
def quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", pk.PalaeoWarning)
        yield


@pytest.fixture
def c():
    return pk.counts(X, samples=[f"s{i}" for i in range(len(X))])


def test_hill_numbers_reproduce_richness_shannon_and_simpson(c):
    profile = pk.hill(c, q=(0, 1, 2, math.inf)).profile
    np.testing.assert_array_equal(profile["q0"], pk.richness(c).values)
    np.testing.assert_allclose(profile["q1"], np.exp(pk.shannon(c).values), rtol=1e-14)
    np.testing.assert_allclose(profile["q2"], pk.simpson(c, form="inverse").values, rtol=1e-14)
    np.testing.assert_allclose(profile["q_inf"], 1 / pk.berger_parker(c).values, rtol=1e-14)
    assert np.all(np.diff(pk.hill(c, q=(0, 0.5, 1, 2, 3)).profile.values, axis=1) <= 1e-12)


def test_diversity_columns_equal_single_operations(c):
    table = pk.diversity(c, ("richness", "shannon", "gini_simpson", "dominance", "inverse_simpson", "berger_parker",
                             "hill_1", "hill_2", "fisher_alpha", "chao1", "chao1_classic", "ace")).table
    np.testing.assert_array_equal(table["shannon"], pk.shannon(c).values)
    np.testing.assert_array_equal(table["gini_simpson"], pk.simpson(c).values)
    np.testing.assert_array_equal(table["inverse_simpson"], pk.simpson(c, form="inverse").values)
    np.testing.assert_array_equal(table["chao1_classic"], pk.chao1(c, form="classic").values)
    np.testing.assert_array_equal(table["ace"], pk.ace(c).values)
    np.testing.assert_array_equal(table["fisher_alpha"], pk.fisher_alpha(c).values)
    np.testing.assert_array_equal(table["total"], c.totals)


def test_bootstrap_intervals_are_seeded_and_bracket_ordinary_indices(c):
    first = pk.diversity(c, ("shannon", "gini_simpson", "chao1"), ci=0.9, n_boot=199, seed=5)
    again = pk.diversity(c, ("shannon", "gini_simpson", "chao1"), ci=0.9, n_boot=199, seed=5)
    other = pk.diversity(c, ("shannon", "gini_simpson", "chao1"), ci=0.9, n_boot=199, seed=6)
    np.testing.assert_array_equal(first.table.values, again.table.values)
    assert not np.array_equal(first.table.values, other.table.values)
    assert first.record.rng["seed"] == 5 and first.seed == 5
    t = first.table
    assert np.all(t["shannon_lower"] <= t["shannon_upper"]) and np.all(t["shannon_lower"] <= t["shannon"] + 1e-12)
    drawn = pk.diversity(c, ("shannon",), ci=0.95, n_boot=99)
    assert drawn.record.rng["seed_drawn"] and isinstance(drawn.record.rng["seed"], int)
    assert "bootstrap_percentile" in [d.code for d in first.diagnostics]


def test_count_only_methods_refuse_proportions_with_the_reason():
    proportions = pk.abundance([[0.5, 0.25, 0.25]], basis="proportion")
    for call in (pk.fisher_alpha, pk.chao1, pk.ace, pk.rarefy, pk.coverage):
        with pytest.raises(pk.PalaeoError) as caught:
            call(proportions)
        assert caught.value.code == "requires_counts" and "proportion" in str(caught.value)
    with pytest.raises(pk.PalaeoError) as caught:
        pk.diversity(proportions, ("shannon",), ci=0.95)
    assert caught.value.code == "requires_counts"
    assert float(pk.berger_parker(proportions)) == 0.5 and float(pk.hill(proportions, q=0)) == 3


def test_single_sample_and_one_taxon_inputs():
    one = pk.counts([[4, 0, 0]])
    assert float(pk.shannon(one)) == 0 and float(pk.chao1(one)) == 1 and float(pk.ace(one)) == 1
    assert float(pk.fisher_alpha(one)) > 0 and float(pk.hill(one, q=2)) == 1
    assert float(pk.coverage(one)) == 1 and float(pk.rarefy(one)) == 1


def _exact_mean(present, k):
    values = [present[list(subset)].any(axis=0).sum() for subset in itertools.combinations(range(len(present)), k)]
    return float(np.mean(values))


def test_accumulation_random_orders_converge_to_the_enumerated_mao_tau_mean():
    """Random-order means and the exact SD over all site subsets, by enumeration."""
    present = np.asarray([[1, 1, 0, 0, 0, 1], [1, 0, 1, 0, 0, 0], [1, 0, 1, 1, 0, 1], [1, 0, 0, 0, 0, 0], [1, 1, 1, 0, 1, 0],
                          [1, 0, 0, 0, 1, 0]])
    exact = np.asarray([_exact_mean(present, k) for k in range(1, 7)])
    random = pk.accumulation(pk.occurrences(present.tolist()), method="random", permutations=4000, seed=12)
    se = random.sd / math.sqrt(4000)
    assert np.all(np.abs(random.richness - exact) <= 6 * se + 1e-12)
    exact_result = pk.accumulation(pk.occurrences(present.tolist()))
    np.testing.assert_allclose(exact_result.richness, exact, rtol=1e-14)
    exact_sd = [np.std([present[list(s)].any(axis=0).sum() for s in itertools.combinations(range(6), k)]) for k in range(1, 7)]
    np.testing.assert_allclose(exact_result.sd_exact, exact_sd, rtol=1e-12, atol=1e-12)
    again = pk.accumulation(pk.occurrences(present.tolist()), method="random", permutations=4000, seed=12)
    np.testing.assert_array_equal(random.richness, again.richness)


def test_sqs_is_seeded_monotone_in_quorum_and_bounded_by_richness():
    c = pk.counts([[20, 10, 5, 2, 2, 1, 1], [6, 4, 3, 3, 2, 1, 0]], samples=["a", "b"])
    first = pk.sqs(c, [0.3, 0.5, 0.7, 0.9], trials=500, seed=3)
    again = pk.sqs(c, [0.3, 0.5, 0.7, 0.9], trials=500, seed=3)
    np.testing.assert_array_equal(first.curve["richness"], again.curve["richness"])
    for sample in ("a", "b"):
        values = [r["richness"] for r in first.curve.rows() if r["sample"] == sample]
        assert values == sorted(values) and values[-1] <= first.samples.row(sample)["observed_richness"]
    over = pk.sqs(c, [0.3, 0.5, 0.7, 0.9], approximation="over", trials=500, seed=3)
    difference = over.curve["richness"] - first.curve["richness"]
    assert np.all((difference >= 0) & (difference <= 1))  # same draws: 'over' adds the crossing taxon, at most one


def test_sqs_failed_quorum_is_nan_with_a_warning_not_a_refusal():
    result = pk.sqs(pk.counts([[3, 1, 1, 1], [9, 4, 2, 1]], samples=["thin", "rich"]), 0.6, trials=100, seed=1)
    assert math.isnan(result.values[0]) and math.isfinite(result.values[1])
    assert "quorum_not_reached" in [w.code for w in result.warnings]


def test_beta_diversity_matrix_feeds_ordination_and_global_whittaker_bounds(c):
    result = pk.beta_diversity(c, index="lennon_sim")
    assert isinstance(result.pairwise, pk.Distance) and result.pairwise.metric == "beta_lennon_sim"
    assert pk.pcoa(result.pairwise, dimensions=2).scores.values.shape == (5, 2)
    identical = pk.beta_diversity(pk.occurrences([[1, 1, 0], [1, 1, 0]]))
    assert identical.global_whittaker == 0 and identical.pairwise.values.max() == 0
    disjoint = pk.beta_diversity(pk.occurrences([[1, 0, 0], [0, 1, 0], [0, 0, 1]]))
    assert disjoint.global_whittaker == 2


def test_plots_draw_on_new_and_supplied_axes(c):
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    results = [pk.rarefy(c, sizes=[5, 10, 15]), pk.rarefy(c, sizes="curve", points=8), pk.accumulation(c),
               pk.accumulation(c, method="random", permutations=20, seed=1), pk.sqs(c, 0.5, trials=50, seed=1),
               pk.sqs(c, [0.3, 0.6], trials=50, seed=1), pk.hill(c, q=(0, 1, 2, math.inf)), pk.beta_diversity(c)]
    for result in results:
        fig, ax = result.plot()
        assert ax.has_data() or ax.images
        plt.close(fig)
    fig, supplied = plt.subplots()
    out_fig, out_ax = results[0].plot(ax=supplied)
    assert out_ax is supplied and out_fig is fig
    plt.close(fig)
