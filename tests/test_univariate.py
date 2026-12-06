"""Two-sample and k-sample comparisons: behaviour beyond the oracle files, Monte Carlo paths, input routes and plots."""

import math
from itertools import combinations

import numpy as np
import pytest

import palaeokit as pk
from palaeokit._univariate import _u_distribution, adjust_p


def test_t_test_labels_assumptions_and_warns_on_clear_violations():
    rng = np.random.default_rng(1)
    skewed = np.round(rng.lognormal(0, 1.2, 40), 3)
    r = pk.t_test(skewed, rng.normal(2, 1, 40))
    assert r.test == "Welch two-sample t-test" and len(r.assumptions) == 3
    assert "non_normal" in [item.code for item in r.warnings]
    assert r.checks["normality"][0]["W"] < 0.9
    tiny = pk.t_test([1.0, 2.0], [2.5, 3.5, 3.0])
    assert tiny.checks["normality"][0]["W"] is None and "not computed" in tiny.checks["normality"][0]["note"]


def test_t_test_interval_and_p_value_are_dual():
    x, y = [5.1, 4.9, 5.6, 5.8, 6.0, 5.2], [6.5, 6.9, 7.1, 6.2, 7.4]
    r = pk.t_test(x, y, confidence=0.9)
    shifted = pk.t_test(np.asarray(x) - r.interval[1], y)
    assert shifted.p_value == pytest.approx(0.1, rel=1e-9)
    one = pk.t_test(x, y, alternative="less")
    assert one.p_value == pytest.approx(r.p_value / 2, rel=1e-12) and math.isinf(one.interval[0])


def test_permutation_exact_matches_independent_enumeration_with_ties():
    x, y = [1.0, 2.0, 2.0, 4.0], [2.0, 3.0, 5.0]
    pooled = x + y
    observed = np.mean(x) - np.mean(y)
    hits = 0
    for chosen in combinations(range(7), 4):
        rest = [pooled[i] for i in range(7) if i not in chosen]
        stat = np.mean([pooled[i] for i in chosen]) - np.mean(rest)
        hits += abs(stat) >= abs(observed) - 1e-9
    r = pk.permutation_test(x, y, seed=0)
    assert r.exact and r.permutations == 35 and r.p_value == hits / 35


def test_permutation_monte_carlo_is_seeded_and_uses_b_plus_one():
    rng = np.random.default_rng(9)
    x, y = rng.normal(0, 1, 14), rng.normal(0.8, 1, 13)
    mc = pk.permutation_test(x, y, permutations=1999, seed=4)
    again = pk.permutation_test(x, y, permutations=1999, seed=4)
    assert not mc.exact and mc.p_value == again.p_value and mc.record.rng["seed"] == 4
    count = round(mc.p_value * 2000) - 1
    assert mc.p_value == (count + 1) / 2000
    assert mc.distinct_splits == math.comb(27, 14)
    reference = pk.permutation_test(x, y, permutations=9999, seed=7)
    assert abs(mc.p_value - reference.p_value) < 4 * math.sqrt(reference.p_value * (1 - reference.p_value) / 1999) + 2 / 2000


def test_mann_whitney_exact_distribution_counts_rank_sets():
    for m, n in ((3, 4), (5, 2), (4, 4)):
        poly = _u_distribution(m, n)
        assert sum(poly) == math.comb(m + n, m)
        counts = [0] * (m * n + 1)
        for chosen in combinations(range(m + n), m):
            counts[sum(chosen) - m * (m - 1) // 2] += 1
        assert poly == counts


def test_mann_whitney_effect_sizes_and_symmetry():
    x, y = [1.2, 3.4, 2.2, 5.0], [2.0, 4.1, 6.3, 7.7, 3.9]
    forward, reverse = pk.mann_whitney(x, y), pk.mann_whitney(y, x)
    assert forward.statistic + reverse.statistic == len(x) * len(y)
    assert forward.p_value == pytest.approx(reverse.p_value)
    assert forward.rank_biserial == pytest.approx(-reverse.rank_biserial)


def test_holm_follows_p_adjust_monotone_step_down():
    p = np.array([0.130, 0.0049, 0.2249])
    assert adjust_p(p, "holm") == pytest.approx([0.26, 0.0147, 0.26], rel=1e-12)  # dunn.test reports 0.2249 last
    assert adjust_p(p, "bonferroni") == pytest.approx(np.minimum(1, 3 * p))
    assert list(adjust_p(p, "none")) == list(p)


def test_grouped_data_route_matches_sequences():
    values = [2.1, 2.5, 1.9, 3.2, 3.6, 3.0, 4.1, 4.4, 4.0]
    sites = ["a"] * 3 + ["b"] * 3 + ["c"] * 3
    table = pk.measurements({"len": values}, metadata={"site": sites})
    for op in (pk.kruskal_wallis, pk.anova):
        by_name, by_value = op("len", "site", data=table), op(values, sites)
        assert by_name.statistic == by_value.statistic and by_name.p_value == by_value.p_value
    one_column = pk.anova(table, "site")
    assert one_column.statistic == pk.anova(values, sites).statistic


def test_anova_tukey_and_eta_relations():
    rng = np.random.default_rng(3)
    values = np.concatenate([rng.normal(m, 1, k) for m, k in ((10, 6), (11, 8), (12.5, 7))])
    groups = ["a"] * 6 + ["b"] * 8 + ["c"] * 7
    r = pk.anova(values, groups)
    two = pk.anova(values[:14], groups[:14])
    welch_free = pk.t_test(values[6:14], values[:6], variance="student")
    assert two.statistic == pytest.approx(welch_free.statistic ** 2, rel=1e-12)
    assert two.p_value == pytest.approx(welch_free.p_value, rel=1e-10)
    assert r.eta_squared == pytest.approx(r.sums_of_squares["between"] / r.sums_of_squares["total"])
    assert all(lo < d < hi for lo, d, hi in zip(r.tukey["lower"], r.tukey["diff"], r.tukey["upper"]))


@pytest.mark.parametrize("name", ["t_test", "permutation_test", "mann_whitney", "kruskal_wallis", "anova"])
def test_group_plots(name):
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    values = [2.1, 2.5, 1.9, 3.2, 3.6, 3.0, 4.1, 4.4, 4.0]
    if name in ("kruskal_wallis", "anova"):
        result = getattr(pk, name)(values, ["a"] * 3 + ["b"] * 3 + ["c"] * 3)
    else:
        result = getattr(pk, name)(values[:4], values[4:])
    fig, ax = result.plot(kind="strip")
    assert len(ax.get_xticklabels()) == len(result.groups)
    plt.close(fig)
