"""OLS, major axis and multi-group line fitting: behaviour beyond the oracle files, input routes and plots."""

import math

import numpy as np
import pytest

import palaeokit as pk
from palaeokit._regression import _ma_interval, _ma_test, common_slope


@pytest.fixture
def table():
    rng = np.random.default_rng(5)
    x = np.round(np.exp(rng.uniform(1, 3.5, 24)), 3)
    y = np.round(1.3 * x ** 0.9 * np.exp(rng.normal(0, 0.05, 24)), 3)
    return pk.measurements({"length": x.tolist(), "width": y.tolist()}, samples=[f"s{i}" for i in range(24)],
                           metadata={"site": ["north"] * 12 + ["south"] * 12})


def test_data_and_sequence_routes_agree(table):
    for op in (pk.ols, pk.major_axis):
        by_name = op("length", "width", data=table, transform="log10")
        by_value = op(table.values[:, 0], table.values[:, 1], transform="log10", sample_ids=table.samples)
        assert by_name.slope == by_value.slope and by_name.pairs.index == by_value.pairs.index
    with pytest.raises(pk.PalaeoError) as caught:
        pk.ols("length", "width")
    assert caught.value.code == "invalid_call"


def test_ols_matches_normal_equations_and_t_tests():
    rng = np.random.default_rng(2)
    x = rng.uniform(0, 10, 30)
    y = 1.5 + 0.7 * x + rng.normal(0, 1, 30)
    r = pk.ols(x, y)
    design = np.column_stack([np.ones(30), x])
    beta, rss = np.linalg.lstsq(design, y, rcond=None)[:2]
    cov = rss[0] / 28 * np.linalg.inv(design.T @ design)
    assert [r.intercept, r.slope] == pytest.approx(beta, rel=1e-12)
    assert [r.intercept_se, r.slope_se] == pytest.approx(np.sqrt(np.diag(cov)), rel=1e-10)
    assert r.slope_test.t == pytest.approx(r.slope / r.slope_se)
    assert r.r_squared == pytest.approx(r.correlation ** 2, rel=1e-12)
    assert r.pairs["fitted"] + r.pairs["residual"] == pytest.approx(y)


def test_major_axis_is_symmetric_and_rotation_equivariant():
    rng = np.random.default_rng(3)
    x = rng.normal(0, 2, 40)
    y = 0.8 * x + rng.normal(0, 0.7, 40)
    forward, reverse = pk.major_axis(x, y), pk.major_axis(y, x)
    assert forward.slope * reverse.slope == pytest.approx(1, rel=1e-12)
    angle = 0.4
    xr, yr = x * math.cos(angle) - y * math.sin(angle), x * math.sin(angle) + y * math.cos(angle)
    assert math.atan(pk.major_axis(xr, yr).slope) == pytest.approx(math.atan(forward.slope) + angle, rel=1e-10)


def test_major_axis_interval_inverts_the_slope_test():
    rng = np.random.default_rng(4)
    x = rng.normal(0, 1, 15)
    y = 1.2 * x + rng.normal(0, 0.8, 15)
    dx, dy = x - x.mean(), y - y.mean()
    sxx, syy, sxy = dx @ dx, dy @ dy, dx @ dy
    r = pk.major_axis(x, y, confidence=0.9)
    low, high = r.slope_interval
    for bound in (low, high):
        assert _ma_test(sxx, syy, sxy, 15, bound)["p_value"] == pytest.approx(0.1, abs=1e-9)
    assert _ma_test(sxx, syy, sxy, 15, r.slope)["p_value"] == pytest.approx(1.0)


def test_major_axis_interval_shapes_are_named_not_sorted():
    r = pk.major_axis([1.0, 1.3, 1.1, 1.6, 1.2], [2.0, 6.5, 1.0, 4.5, 7.0])
    assert r.interval_shape == "through_vertical" and r.slope_interval is None
    low, high = r.slope_bounds
    assert low < 0 < r.slope and high < r.slope
    assert "unbounded_slope_interval" in [item.code for item in r.warnings]
    everything = _ma_interval(sxx=2.0, syy=2.0, sxy=1.0, slope=1.0, n=3, confidence=0.95)
    assert everything == {"shape": "unbounded", "interval": None, "bounds": None}


def test_rma_groups_by_metadata_column(table):
    r = pk.rma_groups("length", "width", "site", data=table, transform="log10")
    assert r.groups.index == ("north", "south") and r.n == 24
    single = [pk.rma("length", "width", data=pk.select(table, list(table.samples[i:i + 12]), reason="one site"),
                     transform="log10").slope for i in (0, 12)]
    assert list(r.groups["slope"]) == pytest.approx(single, rel=1e-12)
    assert min(single) <= r.common_slope.estimate <= max(single)
    low, high = r.common_slope.interval
    assert low < r.common_slope.estimate < high


def test_common_slope_iteration_reaches_its_fixed_point():
    z = np.array([[2.0, 1.5, 1.6], [3.0, 2.0, 2.3], [1.0, 1.1, 0.95]])
    n = np.array([10.0, 14.0, 8.0])
    for method in ("rma", "major_axis"):
        b, l1, l2 = common_slope(z, n, method)
        weights = n * (1 / l2 + 1 / l1) if method == "rma" else n * (1 / l2 - 1 / l1)
        zc = z.T @ weights
        again = math.copysign(math.sqrt(zc[0] / zc[1]), zc[2]) if method == "rma" else (
            (zc[0] - zc[1] + math.sqrt((zc[0] - zc[1]) ** 2 + 4 * zc[2] ** 2)) / 2 / zc[2])
        assert again == pytest.approx(b, rel=1e-13)


def test_rma_groups_warns_when_slopes_differ():
    x = list(range(1, 9)) * 2
    rng = np.random.default_rng(8)
    y = [0.5 * v + rng.normal(0, 0.1) for v in range(1, 9)] + [2.5 * v + rng.normal(0, 0.1) for v in range(1, 9)]
    r = pk.rma_groups(x, y, ["a"] * 8 + ["b"] * 8)
    assert r.slope_test.p_value < 1e-6
    assert "slopes_differ" in [item.code for item in r.warnings]


@pytest.mark.parametrize("method", ["rma", "major_axis"])
@pytest.mark.parametrize("y", [[1, 3, 2, 4], [1, 2, 3, 4]])
def test_common_signed_slope_refuses_opposite_directions(method, y):
    with np.errstate(all="raise"), pytest.raises(pk.PalaeoError) as caught:
        pk.rma_groups([1, 2, 3, 4] * 2, y + [-v for v in y], ["up"] * 4 + ["down"] * 4, method=method)
    assert caught.value.code == "discordant_slope_signs"
    assert caught.value.details == {"positive": ["up"], "negative": ["down"]}


def test_common_ma_refuses_zero_pooled_covariance():
    with np.errstate(all="raise"), pytest.raises(pk.PalaeoError) as caught:
        common_slope(np.array([[1., 1., 0.]]), np.array([4]), "major_axis")
    assert caught.value.code == "zero_covariance"


@pytest.mark.parametrize("name", ["ols", "major_axis", "rma_groups", "rma"])
def test_plots_draw_lines_on_log_axes(name, table):
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    args = ("length", "width", "site") if name == "rma_groups" else ("length", "width")
    result = getattr(pk, name)(*args, data=table, transform="log10")
    fig, ax = result.plot()
    assert ax.get_xscale() == "log" and len(ax.lines) >= 1
    plt.close(fig)
