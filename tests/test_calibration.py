"""Calibration (MAT, WA, WA-PLS): bootstrap bookkeeping by enumeration, determinism, agreement with LOO, plots."""

import itertools
import json
import math
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk
from palaeokit import _calibration

ROOT = Path(__file__).resolve().parents[1]

# Three training samples, two taxa: proportions (2/3, 1/3), (1/4, 3/4), (0, 1).
SMALL = [[2, 1], [1, 3], [0, 5]]
SMALL_X = np.array([1.0, 4.0, 9.0])
SMALL_FOSSIL = [[1, 1], [3, 1]]


def _props(rows):
    rows = np.asarray(rows, dtype=float)
    return rows / rows.sum(axis=1)[:, None]


def _wa_inverse(p_train, x_train, p_new):
    """Plain weighted averaging with inverse deshrinking; None when deshrinking is undefined."""
    totals = p_train.sum(axis=0)
    present = totals > 0
    optima = (p_train[:, present] * x_train[:, None]).sum(axis=0) / totals[present]
    raw = p_train[:, present] @ optima / p_train[:, present].sum(axis=1)
    if np.ptp(raw) == 0 or np.ptp(x_train) == 0:
        return None
    slope = np.sum((x_train - x_train.mean()) * (raw - raw.mean())) / np.sum((raw - raw.mean()) ** 2)
    intercept = x_train.mean() - slope * raw.mean()
    sub = p_new[:, present]
    return intercept + slope * (sub @ optima / sub.sum(axis=1))


def _mat_k1(p_train, x_train, p_new):
    roots = np.sqrt(p_train)
    d = ((np.sqrt(p_new)[:, None, :] - roots[None, :, :]) ** 2).sum(axis=2)
    return x_train[np.argmin(d, axis=1)]


def _mat_k2_inv(p_train, x_train, p_new):
    roots = np.sqrt(p_train)
    d = ((np.sqrt(p_new)[:, None, :] - roots[None, :, :]) ** 2).sum(axis=2)
    order = np.argsort(d, axis=1, kind="stable")[:, :2]
    nearest = np.take_along_axis(d, order, axis=1)
    weights = 1.0 / np.maximum(nearest, 1e-6)
    return (weights * x_train[order]).sum(axis=1) / weights.sum(axis=1)


def _enumerated(monkeypatch, n):
    draws = [np.array(draw) for draw in itertools.product(range(n), repeat=n)]
    sequence = iter(draws)

    def fake(rng, size):
        drawn = next(sequence)
        return drawn, np.setdiff1d(np.arange(size), drawn)

    monkeypatch.setattr(_calibration, "_bootstrap_draws", fake)
    return draws


def _expected_bootstrap(draws, predict, x, fossil_rows):
    n = len(x)
    oob = [[] for _ in range(n)]
    fossil = []
    for drawn in draws:
        out = np.setdiff1d(np.arange(n), drawn)
        pred_train = predict(drawn, out)
        if pred_train is not None:
            for i, value in zip(out, pred_train):
                oob[i].append(value)
        pred_fossil = predict(drawn, None)
        fossil.append(np.full(len(fossil_rows), np.nan) if pred_fossil is None else pred_fossil)
    counts = [sum(1 for drawn in draws if i not in drawn) for i in range(n)]
    mean = np.array([np.mean(v) if v else np.nan for v in oob])
    rmsep = math.sqrt(np.mean([np.mean([(x[i] - v) ** 2 for v in oob[i]]) for i in range(n) if oob[i]]))
    fossil = np.array(fossil)
    v1 = np.array([np.std(column[np.isfinite(column)], ddof=1) for column in fossil.T])
    ok = np.isfinite(mean)
    v2 = math.sqrt(np.mean((x[ok] - mean[ok]) ** 2))
    return mean, rmsep, counts, np.sqrt(v1**2 + v2**2)


def test_bootstrap_enumerates_all_resamples_wa(monkeypatch):
    """All 27 resamples of three samples: out-of-bag bookkeeping, RMSEP and fossil SEP against a hand implementation."""
    draws = _enumerated(monkeypatch, 3)
    p, pf = _props(SMALL), _props(SMALL_FOSSIL)

    def predict(drawn, out):
        return _wa_inverse(p[drawn], SMALL_X[drawn], p[out] if out is not None else pf)

    mean, rmsep, counts, sep = _expected_bootstrap(draws, predict, SMALL_X, SMALL_FOSSIL)
    r = pk.wa(pk.counts(SMALL), SMALL_X.tolist(), fossil=pk.counts(SMALL_FOSSIL), validation="bootstrap", n_boot=27, seed=1)
    assert r.training["n_out_of_bag"].tolist() == counts == [8, 8, 8]
    np.testing.assert_allclose(r.training["predicted_cv"], mean, rtol=1e-12)
    assert r.rmsep == pytest.approx(rmsep, rel=1e-12)
    np.testing.assert_allclose(r.fossil["sep"], sep, rtol=1e-12)
    assert "undefined_predictions" in [w.code for w in r.warnings]


def test_bootstrap_enumerates_all_resamples_mat(monkeypatch):
    draws = _enumerated(monkeypatch, 3)
    p, pf = _props(SMALL), _props(SMALL_FOSSIL)

    def predict(drawn, out):
        return _mat_k1(p[drawn], SMALL_X[drawn], p[out] if out is not None else pf)

    mean, rmsep, counts, sep = _expected_bootstrap(draws, predict, SMALL_X, SMALL_FOSSIL)
    r = pk.mat(pk.counts(SMALL), SMALL_X.tolist(), fossil=pk.counts(SMALL_FOSSIL), k=1, cutoff=2.0, weighting="mean",
               validation="bootstrap", n_boot=27, seed=1)
    assert r.training["n_out_of_bag"].tolist() == counts
    np.testing.assert_allclose(r.training["predicted_cv"], mean, rtol=1e-12)
    assert r.rmsep == pytest.approx(rmsep, rel=1e-12)
    np.testing.assert_allclose(r.fossil["sep"], sep, rtol=1e-12)


def test_bootstrap_enumerates_all_resamples_mat_inverse_distance(monkeypatch):
    draws = _enumerated(monkeypatch, 3)
    p, pf = _props(SMALL), _props(SMALL_FOSSIL)

    def predict(drawn, out):
        return _mat_k2_inv(p[drawn], SMALL_X[drawn], p[out] if out is not None else pf)

    mean, rmsep, counts, sep = _expected_bootstrap(draws, predict, SMALL_X, SMALL_FOSSIL)
    r = pk.mat(pk.counts(SMALL), SMALL_X.tolist(), fossil=pk.counts(SMALL_FOSSIL), k=2, cutoff=2.0,
               weighting="inverse_distance", validation="bootstrap", n_boot=27, seed=1)
    assert r.training["n_out_of_bag"].tolist() == counts
    np.testing.assert_allclose(r.training["predicted_cv"], mean, rtol=1e-12)
    assert r.rmsep == pytest.approx(rmsep, rel=1e-12)
    np.testing.assert_allclose(r.fossil["sep"], sep, rtol=1e-12)


def test_bootstrap_enumerates_all_resamples_wapls(monkeypatch):
    """One-component WA-PLS equals WA with inverse deshrinking, resample by resample."""
    draws = _enumerated(monkeypatch, 3)
    p, pf = _props(SMALL), _props(SMALL_FOSSIL)

    def predict(drawn, out):
        return _wa_inverse(p[drawn], SMALL_X[drawn], p[out] if out is not None else pf)

    mean, rmsep, counts, sep = _expected_bootstrap(draws, predict, SMALL_X, SMALL_FOSSIL)
    r = pk.wapls(pk.counts(SMALL), SMALL_X.tolist(), fossil=pk.counts(SMALL_FOSSIL), components=1,
                 validation="bootstrap", n_boot=27, seed=1)
    np.testing.assert_allclose(r.training["predicted_cv"], mean, rtol=1e-12)
    assert r.rmsep == pytest.approx(rmsep, rel=1e-12)
    np.testing.assert_allclose(r.fossil["sep"], sep, rtol=1e-12)


def _synthetic():
    spec = json.loads((ROOT / "oracles/calibration/wa.r.json").read_text())
    steps = {step["id"]: step for step in spec["cases"][0]["steps"]}
    train, fossil = steps["train"]["args"], steps["fossil"]["args"]
    return (pk.counts(train["x"], samples=train["samples"], taxa=train["taxa"]), steps["r"]["args"]["environment"],
            pk.counts(fossil["x"], samples=fossil["samples"], taxa=fossil["taxa"]))


def test_bootstrap_draw_scheme_is_documented_and_deterministic():
    train, x, fossil = _synthetic()
    n, seed = len(x), 7
    first = pk.wa(train, x, fossil=fossil, validation="bootstrap", n_boot=40, seed=seed)
    again = pk.wa(train, x, fossil=fossil, validation="bootstrap", n_boot=40, seed=seed)
    other = pk.wa(train, x, fossil=fossil, validation="bootstrap", n_boot=40, seed=seed + 1)
    rng = np.random.default_rng(seed)
    counts = np.zeros(n, dtype=int)
    for _ in range(40):
        counts[np.setdiff1d(np.arange(n), rng.integers(0, n, size=n))] += 1
    assert first.training["n_out_of_bag"].tolist() == counts.tolist()
    assert first.rmsep == again.rmsep and first.fossil["sep"].tolist() == again.fossil["sep"].tolist()
    assert first.rmsep != other.rmsep
    assert first.record.rng["seed"] == seed


@pytest.mark.parametrize("op,args", [("mat", {"k": 5, "cutoff": 2.0}), ("wa", {}), ("wapls", {"components": 2})])
def test_bootstrap_agrees_with_leave_one_out_on_a_well_behaved_gradient(op, args):
    """Out-of-bag samples are predicted from about 63 % of the distinct samples, so bootstrap RMSEP may exceed the LOO
    value modestly; on 30 samples along a clean gradient it stays within 0.9 to 1.5 times LOO, and the mean out-of-bag
    predictions track the LOO predictions closely (correlation above 0.95)."""
    train, x, _ = _synthetic()
    loo = getattr(pk, op)(train, x, validation="loo", **args)
    boot = getattr(pk, op)(train, x, validation="bootstrap", n_boot=300, seed=11, **args)
    assert 0.9 <= boot.rmsep / loo.rmsep <= 1.5
    assert np.corrcoef(boot.training["predicted_cv"], loo.training["predicted_cv"])[0, 1] > 0.95


def test_counts_and_proportions_give_identical_results():
    train, x, fossil = _synthetic()
    as_props = pk.abundance(_props(train.values), samples=train.samples, taxa=train.taxa, basis="proportion")
    for op, args in (("mat", {"k": 4, "cutoff": 0.6}), ("wa", {"tolerance": True}), ("wapls", {"components": 3})):
        a = getattr(pk, op)(train, x, fossil=fossil, **args)
        b = getattr(pk, op)(as_props, x, fossil=fossil, **args)
        np.testing.assert_allclose(a.training["predicted_cv"], b.training["predicted_cv"], rtol=1e-12)
        np.testing.assert_allclose(a.fossil["predicted"], b.fossil["predicted"], rtol=1e-12)


def test_mat_abstention_is_never_filled_and_is_counted():
    train, x, fossil = _synthetic()
    r = pk.mat(train, x, fossil=fossil, k=5, cutoff=0.05, validation="loo")
    withheld = r.fossil["no_analogue"]
    assert withheld.any() and np.isnan(r.fossil["predicted"][withheld]).all()
    assert np.isfinite(r.fossil["predicted"][~withheld]).all()
    assert (r.fossil["min_distance"][withheld] > 0.05).all() and (r.fossil["min_distance"][~withheld] <= 0.05).all()
    warning = next(w for w in r.warnings if w.code == "no_analogue")
    assert warning.details["fossil"] == int(withheld.sum())
    assert (r.fossil["n_analogues"] <= 5).all()


def test_mat_cutoff_is_required_and_quantiles_help_choose_it():
    train, x, _ = _synthetic()
    with pytest.raises(pk.PalaeoError) as error:
        pk.mat(train, x)
    assert error.value.code == "missing_argument" and error.value.details["missing"] == ["cutoff"]
    r = pk.mat(train, x, cutoff=2.0, validation="none")
    quantiles = list(r.training_distance_quantiles.values())
    assert quantiles == sorted(quantiles) and 0 < quantiles[0] < 2


def test_wapls_component_table_and_record():
    train, x, fossil = _synthetic()
    r = pk.wapls(train, x, fossil=fossil, components=3)
    table = r.component_performance
    assert table.index == ("1", "2", "3") and math.isnan(table["rmsep_change_percent"][0])
    assert r.rmsep == table["rmsep"][2]
    assert r.record.operation == "wapls" and r.maturity in {"cross-checked", "verified"}
    assert r.taxa["fossil_only"] == ("F1",) and r.taxa["training_only"] == ("t7", "solo")


@pytest.mark.parametrize("op, options", [("mat", {"k": 1, "cutoff": 2}), ("wa", {}), ("wapls", {"components": 1})])
def test_environment_is_joined_by_sample_id(op, options):
    training = pk.counts(SMALL, samples=["a", "b", "c"])
    run = getattr(pk, op)
    reference = run(training, [10., 20., 30.], **options)
    for env in (pk.measurements({"pH": [30., 20., 10.]}, samples=["c", "b", "a"]),
                pk.Table({"pH": [30., 20., 10.]}, index=["c", "b", "a"]),
                {"c": 30., "b": 20., "a": 10.}):
        result = run(training, env, **options)
        assert result.training["observed"].tolist() == [10., 20., 30.]
        np.testing.assert_allclose(result.training["predicted_cv"], reference.training["predicted_cv"])
        assert result.n_predicted + result.n_withheld == 3
        assert result.performance["n_predicted"].tolist() == result.performance["n"].tolist()
        assert result.average_bias_direction == "observed - predicted"
        residual = result.training["observed"] - result.training["predicted_cv"]
        assert result.performance["average_bias"][-1] == pytest.approx(np.mean(residual))
    with pytest.raises(pk.PalaeoError) as caught:
        run(training, {"a": 10, "b": 20, "wrong": 30}, **options)
    assert caught.value.code == "matrix_alignment"


@pytest.mark.parametrize("validation", ["loo", "bootstrap"])
def test_wapls_preserves_estimable_components_in_each_fold(validation):
    training = pk.counts([[3, 1, 0], [1, 1, 0], [1, 3, 0], [2, 2, 2]])
    args = {"validation": validation, "seed": 7, "n_boot": 100}
    one = pk.wapls(training, [1., 2., 4., 7.], components=1, **args)
    two = pk.wapls(training, [1., 2., 4., 7.], components=2, **args)
    assert two.component_performance["n"][0] == one.n_predicted == 4
    assert two.component_performance["rmsep"][0] == pytest.approx(one.rmsep, rel=1e-12)
    if validation == "loo":
        assert two.component_performance["n_predicted"].tolist() == [4, 3]
        assert two.component_performance["n_withheld"].tolist() == [0, 1]


@pytest.mark.parametrize("validation", ["loo", "bootstrap"])
def test_mat_requires_a_taxon_in_the_training_fold_even_at_maximum_cutoff(validation):
    training = pk.counts(np.eye(3, dtype=int), taxa=["x", "y", "z"])
    fossil = pk.counts([[1]], taxa=["absent"])
    result = pk.mat(training, [10, 20, 30], fossil=fossil, k=1, cutoff=2., validation=validation, n_boot=30, seed=19)
    assert np.isnan(result.training["predicted_cv"]).all()
    assert result.training["no_analogue"].all() and (result.training["n_analogues"] == 0).all()
    assert result.fossil["no_analogue"].all() and result.fossil["no_shared_taxa"].all()
    assert (result.n_predicted, result.n_withheld) == (0, 3)


@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
def test_reconstruction_line_and_ribbon_break_at_withheld_depth(orientation):
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    train = pk.counts(SMALL, taxa=["x", "y"])
    fossil = pk.counts([[1, 1, 0], [2, 1, 0], [0, 0, 2], [1, 2, 0], [1, 1, 0]],
                       taxa=["x", "y", "absent"], positions=[10, 20, 30, 40, 50])
    result = pk.wa(train, SMALL_X, fossil=fossil, validation="bootstrap", n_boot=50, seed=7)
    fig, ax = result.plot(kind="reconstruction", orientation=orientation)
    values = ax.lines[0].get_xdata() if orientation == "vertical" else ax.lines[0].get_ydata()
    assert np.isfinite(values).tolist() == [True, True, False, True, True]
    spans = [path.vertices[:, 1 if orientation == "vertical" else 0] for path in ax.collections[0].get_paths()]
    assert [(span.min(), span.max()) for span in spans] == [(10, 20), (40, 50)]
    plt.close(fig)


def test_plots_smoke(tmp_path):
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    train, x, fossil = _synthetic()
    fossil = fossil.set_positions([10.0, 20.0, 30.0, 40.0, 50.0, 60.0], name="depth", unit="cm")
    r = pk.mat(train, x, fossil=fossil, k=5, cutoff=0.1, validation="bootstrap", n_boot=20, seed=3)
    fig, axes = r.plot()
    assert len(axes) == 2
    fig2, ax = r.plot(kind="reconstruction")
    assert ax.get_ylabel() == "depth (cm)"
    fig2.savefig(tmp_path / "reconstruction.png")
    fig3, ax3 = pk.wa(train, x, fossil=fossil, validation="none").plot(kind="reconstruction", orientation="horizontal")
    fig4, axes4 = plt.subplots(1, 2)
    assert pk.wapls(train, x, components=2).plot(ax=axes4, use="apparent")[0] is fig4
    plt.close("all")
