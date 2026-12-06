"""ANOSIM, PERMDISP, Mantel, partial Mantel, SIMPER and IndVal beyond the declarative oracles.

The R oracles check statistics and exact p-values; these tests cover the seeded Monte Carlo path
(recomputed draw by draw from the documented PCG64 stream), strata, determinism and the plots.
"""

import warnings
from itertools import combinations

import numpy as np
import pytest
from scipy.stats import rankdata

import palaeokit as pk
from palaeokit._permute import TIE_TOLERANCE

A = [[12, 3, 0, 5, 1, 0], [9, 5, 1, 4, 0, 2], [14, 2, 0, 7, 2, 1], [3, 11, 4, 0, 6, 1], [2, 9, 6, 1, 5, 0],
     [4, 13, 3, 2, 8, 2], [1, 8, 5, 0, 4, 3], [0, 2, 10, 3, 1, 9], [1, 1, 12, 5, 0, 7], [2, 0, 9, 2, 2, 11]]
GROUPS = ["n", "n", "n", "m", "m", "m", "m", "s", "s", "s"]
STRATA = ["k1", "k1", "k2", "k1", "k2", "k2", "k1", "k2", "k1", "k2"]
COUNTS = pk.counts(A)
D = pk.distance(COUNTS, "bray_curtis")
ENV = pk.as_distance([[abs(a - b) for b in range(10)] for a in range(10)])


def draws(seed, n, k):
    rng = np.random.Generator(np.random.PCG64(seed))
    return [rng.permutation(n) for _ in range(k)]


def relabel(index, groups):
    out = [None] * len(groups)
    for slot, sample in enumerate(index):
        out[sample] = groups[slot]
    return out


def monte_carlo_p(observed, permuted):
    return (np.count_nonzero(np.asarray(permuted) >= observed - TIE_TOLERANCE) + 1) / (len(permuted) + 1)


def test_anosim_monte_carlo_draws_follow_the_documented_stream():
    r = pk.anosim(D, GROUPS, permutations=40, seed=11)
    assert not r.exact and r.permutations == 40
    iu = np.triu_indices(10, k=1)
    ranks = rankdata(D.values[iu])

    def statistic(labels):
        within = np.array([labels[i] == labels[j] for i, j in zip(*iu)])
        return (ranks[~within].mean() - ranks[within].mean()) / (len(ranks) / 2)

    expected = [statistic(relabel(index, GROUPS)) for index in draws(11, 10, 40)]
    assert r.statistic == pytest.approx(statistic(GROUPS), rel=1e-13)
    assert r.permuted.tolist() == pytest.approx(expected, rel=1e-12)
    assert r.p_value == monte_carlo_p(r.statistic, expected)
    assert pk.anosim(D, GROUPS, permutations=40, seed=11).p_value == r.p_value


def test_anosim_strata_permute_within_blocks_only():
    exact = pk.anosim(D, GROUPS, strata=STRATA, permutations=9999, seed=1)
    free = pk.anosim(D, GROUPS, permutations=9999, seed=1)
    assert exact.exact and free.exact and exact.statistic == free.statistic
    assert exact.permutation["space_size"] < free.permutation["space_size"]
    assert exact.permutation["scheme"] == "within_strata"


def test_permdisp_monte_carlo_permutes_within_group_residuals():
    r = pk.permdisp(D, GROUPS, permutations=30, seed=4)
    z = r.distances["distance"]
    positions = [np.flatnonzero(np.asarray(GROUPS) == g) for g in dict.fromkeys(GROUPS)]

    def f(values):
        grand = values.mean()
        between = sum(len(p) * (values[p].mean() - grand) ** 2 for p in positions)
        within = sum(((values[p] - values[p].mean()) ** 2).sum() for p in positions)
        return (between / (len(positions) - 1)) / (within / (len(values) - len(positions)))

    residuals = z.copy()
    for where in positions:
        residuals[where] -= z[where].mean()
    expected = [f(residuals[index]) for index in draws(4, 10, 30)]
    assert r.statistic == pytest.approx(f(z), rel=1e-12)
    assert r.permuted.tolist() == pytest.approx(expected, rel=1e-12)
    assert r.p_value == monte_carlo_p(r.statistic, expected)


def test_permdisp_median_two_sample_groups_and_truncation_are_reported():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        r = pk.permdisp(D, ["a", "a", "b", "b", "b", "c", "c", "c", "c", "c"], centre="median", permutations=99, seed=1)
    assert "two_sample_median" in [d.code for d in r.diagnostics]
    pair = r.distances["distance"][:2]
    assert pair[0] == pytest.approx(pair[1], rel=1e-12)
    assert r.retained_negative_axes == int(np.sum(r.eigenvalues < -r.threshold))


def test_mantel_monte_carlo_draws_follow_the_documented_stream():
    r = pk.mantel(D, ENV, permutations=25, seed=9)
    iu = np.triu_indices(10, k=1)
    y = ENV.values[iu]
    expected = [np.corrcoef(D.values[np.ix_(index, index)][iu], y)[0, 1] for index in draws(9, 10, 25)]
    assert r.statistic == pytest.approx(np.corrcoef(D.values[iu], y)[0, 1], rel=1e-12)
    assert r.permuted.tolist() == pytest.approx(expected, rel=1e-11)
    assert r.p_value == monte_carlo_p(r.statistic, expected)
    spearman = pk.mantel(D, ENV, method="spearman", permutations=25, seed=9)
    assert spearman.statistic == pytest.approx(np.corrcoef(rankdata(D.values[iu]), rankdata(y))[0, 1], rel=1e-12)


def test_mantel_strata_and_ordered_positions():
    small = pk.as_distance(D.values[:6, :6])
    env = pk.as_distance(ENV.values[:6, :6])
    blocked = pk.mantel(small, env, strata=["a", "a", "a", "b", "b", "b"], permutations=9999, seed=1)
    assert blocked.exact and blocked.permutation["space_size"] == 36
    ordered = pk.distance(pk.counts(A, positions=list(range(10))), "bray_curtis")
    with pytest.raises(pk.PalaeoError) as caught:
        pk.mantel(ENV, ordered, permutations=9, exchangeable="yes")
    assert caught.value.code == "ordered_design"
    assert pk.mantel(ordered, ENV, permutations=9, seed=1, exchangeable=True).permutation["scheme"] == "free"


@pytest.mark.parametrize("op", ["anosim", "permdisp", "indval"])
def test_group_permutation_tests_require_literal_bool_or_blocks(op):
    c = pk.counts(A, positions=range(10))
    x = c if op == "indval" else pk.distance(c, "bray_curtis")
    fn = getattr(pk, op)
    with pytest.raises(pk.PalaeoError) as caught:
        fn(x, GROUPS, permutations=3, exchangeable="true")
    assert caught.value.code == "ordered_design"
    assert fn(x, GROUPS, strata=STRATA, permutations=3, seed=7).permutation["scheme"] == "within_strata"


def test_partial_mantel_checks_the_conditioning_matrix_for_order():
    ordered = pk.distance(pk.counts(A, positions=range(10)), "jaccard")
    with pytest.raises(pk.PalaeoError) as caught:
        pk.partial_mantel(D, ENV, ordered, permutations=3)
    assert caught.value.code == "ordered_design"


def test_partial_mantel_matches_the_partial_correlation_and_monte_carlo_stream():
    z = pk.as_distance([[abs(a - b) ** 0.5 + (a * b) % 3 * (a != b) for b in range(10)] for a in range(10)])
    r = pk.partial_mantel(D, ENV, z, permutations=20, seed=3)
    iu = np.triu_indices(10, k=1)
    x, y, w = D.values[iu], ENV.values[iu], z.values[iu]

    def partial(xv):
        rxy, rxz, ryz = np.corrcoef(xv, y)[0, 1], np.corrcoef(xv, w)[0, 1], np.corrcoef(y, w)[0, 1]
        return (rxy - rxz * ryz) / np.sqrt((1 - rxz**2) * (1 - ryz**2))

    assert r.statistic == pytest.approx(partial(x), rel=1e-12)
    expected = [partial(D.values[np.ix_(index, index)][iu]) for index in draws(3, 10, 20)]
    assert r.permuted.tolist() == pytest.approx(expected, rel=1e-10)
    assert r.p_value == monte_carlo_p(r.statistic, expected)


def test_simper_contributions_sum_to_mean_between_group_bray_curtis():
    r = pk.simper(COUNTS, GROUPS)
    assert r.pairs == ("n|m", "n|s", "m|s")
    values = np.asarray(A, dtype=float)
    first, second = [0, 1, 2], [3, 4, 5, 6]
    bray = [np.abs(values[i] - values[j]).sum() / (values[i] + values[j]).sum() for i in first for j in second]
    assert r.overall["n|m"] == pytest.approx(np.mean(bray), rel=1e-13)
    table = r.contributions["n|m"]
    assert table["average"].sum() == pytest.approx(r.overall["n|m"], rel=1e-13)
    assert table["cumulative"][-1] == pytest.approx(1.0, rel=1e-13)
    assert np.all(np.diff(table["average"]) <= 0)


def test_indval_monte_carlo_and_holm():
    r = pk.indval(COUNTS, GROUPS, permutations=30, seed=2)
    values = np.asarray(A, dtype=float)
    order = list(dict.fromkeys(GROUPS))

    def maxima(labels):
        labels = np.asarray(labels)
        means = np.array([values[labels == g].mean(axis=0) for g in order])
        presence = np.array([(values[labels == g] > 0).mean(axis=0) for g in order])
        return (means / means.sum(axis=0) * presence).max(axis=0)

    observed = maxima(GROUPS)
    assert r.table["indval"].tolist() == pytest.approx(observed.tolist(), rel=1e-13)
    permuted = np.array([maxima(relabel(index, GROUPS)) for index in draws(2, 10, 30)])
    expected = [(np.count_nonzero(permuted[:, j] >= observed[j] - TIE_TOLERANCE) + 1) / 31 for j in range(6)]
    assert r.table["p_value"].tolist() == pytest.approx(expected, rel=1e-14)
    p = np.asarray(expected)
    ranked = np.argsort(p, kind="stable")
    holm = np.maximum.accumulate(np.minimum(1, (6 - np.arange(6)) * p[ranked]))
    assert r.table["p_holm"][ranked].tolist() == pytest.approx(holm.tolist(), rel=1e-14)
    assert "multiplicity" in [d.code for d in r.diagnostics]


def test_plots_smoke():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    results = [pk.anosim(D, GROUPS, permutations=50, seed=1), pk.mantel(D, ENV, permutations=50, seed=1),
               pk.partial_mantel(D, ENV, pk.as_distance(np.sqrt(ENV.values)), permutations=50, seed=1),
               pk.permdisp(D, GROUPS, permutations=50, seed=1), pk.simper(COUNTS, GROUPS)]
    for result in results:
        fig, ax = result.plot()
        assert ax.get_title(loc="left")
        plt.close(fig)
    fig, ax = pk.simper(COUNTS, GROUPS).plot(pair="m|s", top=3)
    assert len(ax.patches) == 3
    plt.close(fig)
