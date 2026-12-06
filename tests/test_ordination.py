"""Invariants, refusals and plots for PCA, PCoA, NMDS, CA, CCA, RDA and LDA (oracle values live in oracles/ordination/)."""

import warnings

import numpy as np
import pytest

import palaeokit as pk
from palaeokit._errors import LIMITS

RNG = np.random.default_rng(20261205)
COUNTS = pk.counts(RNG.poisson(5, size=(12, 7)), samples=[f"s{i}" for i in range(12)],
                   metadata={"zone": ["a"] * 6 + ["b"] * 6})
ENV = pk.measurements({"temp": RNG.normal(10, 2, 12), "depth": RNG.uniform(1, 9, 12)}, samples=COUNTS.samples)


@pytest.fixture(autouse=True)
def quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def test_pca_algebra_and_n_less_than_p():
    x = RNG.normal(size=(4, 9))
    r = pk.pca(pk.measurements(x), matrix="covariance")
    centred = x - x.mean(axis=0)
    assert r.rank == 3 and r.scores.values.shape == (4, 3) and len(r.eigenvalues) == 3
    np.testing.assert_allclose(r.scores.values, centred @ r.loadings.values, atol=1e-12)
    np.testing.assert_allclose(np.var(r.scores.values, axis=0, ddof=1), r.eigenvalues, rtol=1e-10)
    np.testing.assert_allclose(r.eigenvalues.sum(), np.var(x, axis=0, ddof=1).sum(), rtol=1e-12)
    y = RNG.normal(size=(6, 2))
    deficient = pk.pca(pk.measurements(np.column_stack([y, y.sum(axis=1)])), matrix="covariance")
    assert deficient.rank == 2 and any(item.code == "rank_deficient" for item in deficient.diagnostics)
    assert np.all(np.abs(r.loadings.values).max(axis=0) == r.loadings.values.max(axis=0))


def test_pca_counts_need_a_reason_and_constant_drop_is_recorded():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.pca(COUNTS, matrix="covariance")
    assert caught.value.code == "raw_counts" and "hellinger" in caught.value.hint
    r = pk.pca(COUNTS, matrix="covariance", counts_reason="teaching example")
    assert any(item.code == "raw_counts_analysed" for item in r.diagnostics)
    m = pk.measurements({"a": [1.0, 2.0, 4.0], "b": [3.0, 1.0, 2.0], "k": [0.0, 0.0, 0.0]})
    dropped = pk.pca(m, matrix="correlation", constant="drop")
    assert dropped.dropped_columns == ("k",) and [w.code for w in dropped.warnings] == ["constant_columns_dropped"]


def test_quadratic_guards_refuse_before_allocating():
    d = pk.distance(COUNTS, "bray_curtis")
    saved = dict(LIMITS)
    pk.limits(matrix_bytes=2_000)
    try:
        for call in (lambda: pk.pcoa(d), lambda: pk.nmds(d, seed=1), lambda: pk.hclust(d, "average")):
            with pytest.raises(pk.PalaeoError) as caught:
                call()
            assert caught.value.code == "resource_limit"
    finally:
        LIMITS.update(saved)


def test_nmds_determinism_shepard_and_relabelling():
    d = pk.distance(COUNTS, "bray_curtis")
    a, b = pk.nmds(d, starts=3, seed=5), pk.nmds(d, starts=3, seed=5)
    np.testing.assert_array_equal(a.scores.values, b.scores.values)
    assert a.record.rng["seed"] == 5 and len(a.stress_by_start) == 3
    n = len(d.samples)
    shepard = a.shepard
    assert len(shepard) == n * (n - 1) // 2
    assert np.all(np.diff(shepard["dissimilarity"]) >= 0) and np.all(np.diff(shepard["disparity"]) >= -1e-12)
    order = RNG.permutation(n)
    shuffled = pk.as_distance(d.values[np.ix_(order, order)], samples=[d.samples[i] for i in order])
    # The stress of the same configuration does not depend on sample order.
    evaluated = pk.nmds(shuffled, starts=1, max_iter=0, init=a.scores.values[order])
    assert evaluated.stress == pytest.approx(a.stress, rel=1e-10)
    assert any(item.code == "stress_evaluated_only" for item in evaluated.diagnostics)
    short = pk.nmds(d, starts=1, max_iter=1, seed=1)
    assert not short.converged and any(w.code == "not_converged" for w in short.warnings)


def test_ca_transition_formula_and_centring():
    r = pk.ca(COUNTS, dimensions=3, scaling="species")
    P = COUNTS.values / COUNTS.values.sum()
    rows, cols = P.sum(axis=1), P.sum(axis=0)
    np.testing.assert_allclose(rows @ r.scores.values, 0, atol=1e-12)
    np.testing.assert_allclose(rows @ r.scores.values**2, 1, rtol=1e-10)
    np.testing.assert_allclose(r.species_scores.values, (P / cols).T @ r.scores.values, rtol=1e-10, atol=1e-12)
    assert r.eigenvalues.sum() == pytest.approx(r.total_inertia, rel=1e-12)


@pytest.mark.parametrize("op", ["cca", "rda"])
def test_constrained_partition_and_permutation_determinism(op):
    y = COUNTS if op == "cca" else pk.hellinger(COUNTS)
    r = getattr(pk, op)(y, ENV, permutations=99, seed=11)
    inertia = r.inertia
    assert inertia["constrained"] + inertia["unconstrained"] == pytest.approx(inertia["total"], rel=1e-12)
    assert not r.exact and r.permutations == 99 and 1 / 100 <= r.p_value <= 1
    again = getattr(pk, op)(y, ENV, permutations=99, seed=11)
    assert again.p_value == r.p_value
    ordered = y.set_positions(np.arange(12.0))
    for flag in (False, "true"):
        with pytest.raises(pk.PalaeoError) as caught:
            getattr(pk, op)(ordered, ENV, permutations=9, exchangeable=flag)
        assert caught.value.code == "ordered_design"
    declared = getattr(pk, op)(ordered, ENV, permutations=99, exchangeable=True, seed=11)
    assert declared.p_value == r.p_value


def test_rda_near_exact_fit_counts_identity_and_reverse_order():
    y = pk.measurements({"y": [1, 2, 3, 4.000001]})
    e = pk.measurements({"e": [0, 1, 2, 3]})
    r = pk.rda(y, e, permutations=24)
    assert np.isfinite(r.statistic) and r.statistic > 1e12
    assert r.count_extreme == 2 and r.p_value == 2 / 24


@pytest.mark.parametrize("op", ["cca", "rda"])
def test_constrained_perfect_fit_and_blocked_rows(op):
    e = pk.measurements({"e": [0, 1, 2, 3]}, positions=[8, 9, 11, 12])
    y = pk.counts([[4, 1], [3, 2], [2, 3], [1, 4]]) if op == "cca" else pk.measurements({"v": [5, 7, 9, 11]})
    fn = getattr(pk, op)
    with pytest.raises(pk.PalaeoError) as caught:
        fn(y, e, permutations=24)
    assert caught.value.code == "ordered_design"
    free = fn(y, e, permutations=24, exchangeable=True)
    blocked = fn(y, e, permutations=24, strata=["a", "a", "b", "b"])
    assert free.statistic == np.inf and free.inertia["unconstrained"] == 0
    assert free.p_value == 2 / 24 and blocked.p_value == 1 / 4
    assert blocked.exact and blocked.permutations == 4


def test_cca_unequal_row_masses_and_exact_fit():
    y = pk.counts([[7, 1], [2, 2], [1, 7]])
    r = pk.cca(y, pk.measurements({"e": [0, 1, 2]}), permutations=6)
    assert r.statistic == np.inf and r.p_value == 2 / 6


@pytest.mark.parametrize("op", ["ca", "cca", "rda"])
def test_numerically_null_response_refused(op):
    y = pk.counts([[1, 2], [2, 4], [2, 4]]) if op != "rda" else pk.measurements({"v": [0.1] * 3})
    with pytest.raises(pk.PalaeoError) as caught:
        if op == "ca":
            pk.ca(y, dimensions=1)
        else:
            getattr(pk, op)(y, pk.measurements({"e": [1, 2, 3]}))
    assert caught.value.code == "no_variation"


def test_rda_does_not_depend_on_response_units():
    y = pk.hellinger(COUNTS)
    small = pk.measurements(y.values * 1e-5, samples=COUNTS.samples)
    a, b = pk.rda(y, ENV), pk.rda(small, ENV)
    assert a.rank == b.rank and len(a.unconstrained_eigenvalues) == len(b.unconstrained_eigenvalues)
    assert b.constrained_proportion == pytest.approx(a.constrained_proportion, rel=1e-10)


def test_constrained_drops_aliased_variables():
    env = pk.measurements({"temp": ENV.column("temp"), "twice": 2 * ENV.column("temp"), "depth": ENV.column("depth")},
                          samples=COUNTS.samples)
    r = pk.rda(pk.hellinger(COUNTS), env)
    assert r.constraints == ("temp", "depth") and any(w.code == "aliased_constraints" for w in r.warnings)


def test_lda_sphered_scores_and_metadata_groups():
    x = np.vstack([RNG.normal(0, 1, (8, 3)), RNG.normal(1.5, 1, (8, 3)), RNG.normal([3, 0, 1], 1, (8, 3))])
    groups = ["g1"] * 8 + ["g2"] * 8 + ["g3"] * 8
    m = pk.measurements(x, metadata={"g": groups})
    r = pk.lda(m, "g")
    index = np.repeat(np.arange(3), 8)
    scores = r.scores.values
    within = scores - np.vstack([scores[index == j].mean(axis=0) for j in range(3)])[index]
    np.testing.assert_allclose(within.T @ within / (24 - 3), np.eye(2), atol=1e-10)
    table = r.leave_one_out
    assert table.values.sum() == 24 and r.loo_accuracy <= r.resubstitution_accuracy + 1e-12


def test_ordination_plots_draw_with_agg():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from palaeokit.plots import ordination as po
    h = pk.hellinger(COUNTS)
    d = pk.distance(COUNTS, "bray_curtis")
    results = [pk.pca(h, matrix="covariance"), pk.pcoa(d), pk.nmds(d, starts=2, seed=1), pk.ca(COUNTS), pk.cca(COUNTS, ENV),
               pk.rda(h, ENV), pk.lda(pk.measurements(RNG.normal(size=(12, 2))), COUNTS.meta("zone"))]
    for result in results:
        fig, ax = result.plot()
        assert ax.has_data()
    fig, ax = po.scatter(results[0], groups="zone", labels=True)
    assert ax.get_legend() is not None
    fig, given = plt.subplots()
    for result, kind in [(results[0], "scores"), (results[0], "biplot"), (results[4], "triplot"),
                         (results[0], "scree"), (results[1], "scree"), (results[4], "scree"), (results[2], "shepard")]:
        given.clear()
        assert result.plot(ax=given, kind=kind) == (fig, given) and given.has_data()
    assert given.get_xlabel() == "dissimilarity"
    with pytest.raises(pk.PalaeoError) as caught:
        results[0].plot(kind="shepard")
    assert caught.value.code == "invalid_plot_kind"
    plt.close("all")
