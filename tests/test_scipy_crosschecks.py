"""Lead-session spot checks against SciPy and NumPy formulas written independently of the builders' code.

Extra evidence only: these do not count toward any maturity tier (SciPy is a runtime dependency).
"""

import warnings

import numpy as np
import pytest
from scipy import signal, spatial, stats

import palaeokit as pk

warnings.simplefilter("ignore")
RNG = np.random.default_rng(11)
X, Y = RNG.normal(3, 1, 23), RNG.normal(3.6, 1.4, 31)
V, G = np.concatenate([X, Y]), ["a"] * 10 + ["b"] * 13 + ["c"] * 31
T = np.sort(RNG.uniform(0, 100, 80))
Z = np.sin(2 * np.pi * T / 9.0) + RNG.normal(0, 0.3, 80)
CLOSE = dict(rel=1e-10, abs=1e-12)


def test_two_sample_tests():
    welch, student = stats.ttest_ind(X, Y, equal_var=False), stats.ttest_ind(X, Y)
    assert pk.t_test(X, Y).statistic == pytest.approx(welch.statistic, **CLOSE)
    assert pk.t_test(X, Y).p_value == pytest.approx(welch.pvalue, **CLOSE)
    assert pk.t_test(X, Y, variance="student").p_value == pytest.approx(student.pvalue, **CLOSE)
    rank = stats.mannwhitneyu(X, Y, method="asymptotic", use_continuity=True)
    assert pk.mann_whitney(X, Y, method="normal", correct=True).p_value == pytest.approx(rank.pvalue, **CLOSE)


def test_k_sample_tests():
    parts = (V[:10], V[10:23], V[23:])
    kruskal, anova = stats.kruskal(*parts), stats.f_oneway(*parts)
    assert pk.kruskal_wallis(V, G).statistic == pytest.approx(kruskal.statistic, **CLOSE)
    assert pk.kruskal_wallis(V, G).p_value == pytest.approx(kruskal.pvalue, **CLOSE)
    assert pk.anova(V, G).statistic == pytest.approx(anova.statistic, **CLOSE)
    assert pk.anova(V, G).p_value == pytest.approx(anova.pvalue, **CLOSE)


def test_trend_regression_and_serial_correlation():
    assert pk.mann_kendall(Z, t=T).tau == pytest.approx(stats.kendalltau(T, Z).statistic, **CLOSE)
    line = stats.linregress(T, Z)
    fit = pk.ols(T, Z)
    assert (fit.slope, fit.intercept) == pytest.approx((line.slope, line.intercept), rel=1e-9)
    series = Z[:60] - Z[:60].mean()
    lag1 = float((series[1:] * series[:-1]).sum() / (series**2).sum())
    assert float(pk.acf(Z[:60]).acf[1]) == pytest.approx(lag1, **CLOSE)


def test_lomb_scargle_matches_scipy_up_to_its_stated_normalisation():
    result = pk.lomb_scargle(Z, t=T, detrend="mean", normalisation="standard")
    centred = Z - Z.mean()
    raw = signal.lombscargle(T, centred, 2 * np.pi * np.asarray(result.frequency))
    assert np.allclose(np.asarray(result.power), raw / centred.var(ddof=1) * 2 / (len(Z) - 1), rtol=1e-8)
    assert result.peak_period == pytest.approx(9.0, rel=0.02)


def test_directions_shapes_points_and_components():
    angles = RNG.vonmises(1.0, 2.0, 40)
    summary = pk.circular_summary(angles, unit="radians")
    assert summary.mean_direction % (2 * np.pi) == pytest.approx(stats.circmean(angles), **CLOSE)
    assert summary.mean_resultant_length == pytest.approx(abs(np.exp(1j * angles).mean()), **CLOSE)
    points = RNG.uniform(0, 10, (60, 2))
    nearest = spatial.cKDTree(points).query(points, 2)[0][:, 1].mean()
    assert pk.clark_evans(points, window=(0, 10, 0, 10)).statistic == pytest.approx(nearest / (0.5 / np.sqrt(60 / 100)), **CLOSE)
    table = pk.hellinger(pk.counts(RNG.poisson(4, (15, 7)) + 1))
    singular = np.linalg.svd(table.values - table.values.mean(0), compute_uv=False)
    assert np.allclose(pk.pca(table, matrix="covariance").eigenvalues, singular**2 / 14, rtol=1e-10)
    shape = RNG.normal(size=(7, 2))
    turn = np.array([[np.cos(0.7), -np.sin(0.7)], [np.sin(0.7), np.cos(0.7)]])
    copy = 2.5 * shape @ turn + 3
    fitted = pk.procrustes(pk.landmarks(np.stack([shape, copy])))
    assert np.allclose(fitted.distances["procrustes_distance"], 0, atol=1e-9)
