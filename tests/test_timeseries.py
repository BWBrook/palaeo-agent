"""Time series: invariants and identities beyond the oracle files, and plot smoke tests."""

import warnings

import numpy as np
import pytest

import palaeokit as pk

RNG = np.random.default_rng(11)
T = np.sort(RNG.uniform(0, 50, 40))
Y = np.sin(2 * np.pi * T / 9) + 0.4 * RNG.normal(size=40)


def test_lomb_power_is_the_least_squares_fraction_of_variance():
    r = pk.lomb_scargle(Y, t=T, detrend="mean", normalisation="standard", oversampling=2)
    y = Y - Y.mean()
    for f, p in list(zip(r.frequency, r.power))[::7]:
        design = np.column_stack([np.cos(2 * np.pi * f * T), np.sin(2 * np.pi * f * T)])
        fitted = design @ np.linalg.lstsq(design, y, rcond=None)[0]
        assert p == pytest.approx(fitted @ fitted / (y @ y), rel=1e-10)


def test_lomb_is_invariant_to_table_order_shift_and_scale():
    base = pk.lomb_scargle(Y, t=T, detrend="linear", normalisation="standard")
    moved = pk.lomb_scargle(3 * Y[::-1] + 5, t=1000 - T[::-1] * 1.0, detrend="linear", normalisation="standard")
    np.testing.assert_allclose(moved.power, base.power, rtol=1e-8, atol=1e-12)
    assert moved.p_value == pytest.approx(base.p_value, rel=1e-8)


def test_lomb_units_follow_the_positions():
    m = pk.measurements({"d18O": Y.tolist()}, positions=T.tolist())
    m = pk.set_positions(m, T.tolist(), name="age", unit="kyr")
    r = pk.lomb_scargle("d18O", data=m, detrend="mean", normalisation="press")
    assert r.frequency_unit == "cycles per kyr" and r.period_unit == "kyr"


def test_four_point_spectrum_survives_an_unavailable_baluev_threshold():
    result = pk.lomb_scargle([1, 4, 2, 3], t=[0, 1, 2, 3], detrend="mean", normalisation="standard")
    assert np.isfinite(result.power).all() and 0 <= result.p_value <= 1
    assert result.significance_level is None and "threshold_unavailable" in [d.code for d in result.diagnostics]


def test_acf_is_affine_invariant_and_refuses_uneven_spacing():
    a = pk.acf(Y, max_lag=5).acf
    np.testing.assert_allclose(pk.acf(2 * Y - 7, max_lag=5).acf, a, rtol=1e-12, atol=1e-15)
    with pytest.raises(pk.PalaeoError) as caught:
        pk.acf(Y, t=T)
    assert caught.value.code == "uneven_spacing" and "lomb_scargle" in caught.value.hint


def test_ccf_lag_convention_x_lags_y():
    y = RNG.normal(size=60)
    x = np.r_[0.0, 0.0, y[:-2]]
    r = pk.ccf(x, y, max_lag=4)
    assert r.lags[np.argmax(r.ccf)] == 2


def test_mann_kendall_sign_follows_position_direction():
    up = pk.mann_kendall(Y, t=T)
    down = pk.mann_kendall(Y, t=-T)
    assert down.statistic == -up.statistic and down.sen_slope == pytest.approx(-up.sen_slope)
    assert down.p_value == pytest.approx(up.p_value)


def test_loess_measurements_and_sequences_agree():
    m = pk.measurements({"x": Y.tolist()}, positions=T.tolist())
    a = pk.loess(m, span=0.4, degree=1, robustness_iterations=2).smooth
    b = pk.loess(Y, t=T, span=0.4, degree=1, robustness_iterations=2).smooth
    np.testing.assert_array_equal(a, b)


def test_running_smooth_warns_on_uneven_spacing():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        r = pk.running_smooth(Y, t=T, statistic="mean", window=5, edges="shrink")
    assert "uneven_spacing" in [w.code for w in r.warnings]


def test_series_without_positions_note_unit_spacing():
    r = pk.mann_kendall([1.0, 2.0, 2.5, 4.0])
    assert "unit_spacing_assumed" in [d.code for d in r.diagnostics]


@pytest.mark.parametrize("make", [
    lambda: pk.lomb_scargle(Y, t=T, detrend="mean", normalisation="standard"),
    lambda: pk.lomb_scargle([1, 4, 2, 3], t=[0, 1, 2, 3], detrend="mean", normalisation="standard"),
    lambda: pk.acf(Y, max_lag=8),
    lambda: pk.ccf(Y, Y[::-1], max_lag=5),
    lambda: pk.loess(Y, t=T, span=0.5, degree=2),
    lambda: pk.running_smooth(Y, statistic="median", window=5, edges="tukey"),
])
def test_plots_smoke(make):
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fig, ax = make().plot()
    assert ax.lines or ax.collections
    plt.close(fig)
