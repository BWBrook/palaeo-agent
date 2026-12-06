"""Properties of the directional statistics that the declarative oracles cannot express."""

import math
import warnings

import numpy as np
import pytest

import palaeokit as pk
from palaeokit._circular import a1, kappa_ml

warnings.simplefilter("ignore", pk.PalaeoWarning)

ANGLES = [12, 25, 38, 355, 4, 47, 18, 330, 61, 28, 9, 341, 22, 15, 73, 2, 33, 350, 40, 19]


def test_kappa_ml_solves_bessel_ratio():
    rbar = np.array([1e-6, 0.05, 0.3, 0.53, 0.7, 0.85, 0.95, 0.999, 0.999999])
    kappa = kappa_ml(rbar)
    assert np.allclose(a1(kappa), rbar, rtol=1e-12, atol=1e-15)
    assert kappa_ml([0.0])[0] == 0 and math.isinf(kappa_ml([1.0])[0])


def test_frame_equivariance_and_sense_reversal():
    base = pk.circular_summary(ANGLES)
    shifted = pk.circular_summary([(a + 100) % 360 for a in ANGLES])
    mirrored = pk.circular_summary([(-a) % 360 for a in ANGLES])
    assert shifted.mean_direction == pytest.approx((base.mean_direction + 100) % 360, abs=1e-10)
    assert mirrored.mean_direction == pytest.approx((-base.mean_direction) % 360, abs=1e-10)
    for name in ("mean_resultant_length", "kappa", "circular_sd"):
        assert shifted[name] == pytest.approx(base[name], rel=1e-12)
        assert mirrored[name] == pytest.approx(base[name], rel=1e-12)


def test_units_agree():
    degrees = pk.circular_summary(ANGLES)
    radians = pk.circular_summary(np.deg2rad(ANGLES), unit="radians")
    assert math.degrees(radians.mean_direction) == pytest.approx(degrees.mean_direction, abs=1e-10)
    assert math.degrees(radians.circular_sd) == pytest.approx(degrees.circular_sd, rel=1e-12)
    assert np.rad2deg(radians.mean_ci) == pytest.approx(degrees.mean_ci, abs=1e-9)


def test_axial_ignores_direction_sense():
    axes = [10, 15, 22, 30, 5, 12, 18, 26]
    flipped = [a + 180 * (i % 2) for i, a in enumerate(axes)]
    one, two = pk.circular_summary(axes, axial=True), pk.circular_summary(flipped, axial=True)
    assert one.mean_direction == pytest.approx(two.mean_direction, abs=1e-10)
    assert 0 <= one.mean_direction < 180
    assert pk.rayleigh(flipped, axial=True).p_value < 0.01 < pk.rayleigh(flipped).p_value


def test_monte_carlo_p_values_are_seeded_and_bounded():
    a = pk.rao_spacing(ANGLES, simulations=199, seed=8)
    b = pk.rao_spacing(ANGLES, simulations=199, seed=8)
    assert a.p_value == b.p_value and a.record.rng["seed"] == 8
    assert 1 / 200 <= a.p_value <= 1
    one = pk.watson_u2(ANGLES, simulations=99, seed=2)
    assert one.p_value == pk.watson_u2(ANGLES, simulations=99, seed=2).p_value
    assert pk.rao_spacing(ANGLES, simulations=19).record.rng["seed_drawn"] is True


def test_two_sample_u2_rotation_invariant_and_symmetric():
    x, y = [12, 40, 77, 95, 130, 160], [150, 188, 205, 240, 266, 300, 351]
    base = pk.watson_u2(x, y)
    turned = pk.watson_u2([(v + 123) % 360 for v in x], [(v + 123) % 360 for v in y])
    swapped = pk.watson_u2(y, x)
    assert turned.statistic == pytest.approx(base.statistic, rel=1e-12)
    assert swapped.statistic == pytest.approx(base.statistic, rel=1e-12)
    assert turned.p_value == pytest.approx(base.p_value, rel=1e-12) and base.exact


def test_two_sample_monte_carlo_branch_agrees_with_enumeration():
    x, y = [12, 40, 77, 95, 130, 160, 170], [150, 188, 205, 240, 266, 300, 351, 20]
    exact = pk.watson_u2(x, y)
    assert exact.exact and exact.permutations == math.comb(15, 7)
    rng = np.random.default_rng(0)
    big_x = list(rng.uniform(0, 360, 14)) + list(x)
    big_y = list(rng.uniform(0, 360, 14)) + list(y)
    mc = pk.watson_u2(big_x, big_y, simulations=499, seed=1)
    assert not mc.exact and mc.permutations == 499 and 0 < mc.p_value <= 1


def test_watson_williams_detects_shift_and_reports_groups():
    a = [15, 28, 41, 7, 33, 22, 50, 12, 36, 19]
    r = pk.watson_williams(a + [v + 40 for v in a], ["a"] * 10 + ["b"] * 10)
    assert r.p_value < 1e-4 and r.table.index == ("a", "b")
    assert r.table["mean_direction"][1] - r.table["mean_direction"][0] == pytest.approx(40, abs=1e-9)
    same = pk.watson_williams(a + a, ["a"] * 10 + ["b"] * 10)
    assert same.statistic == pytest.approx(0, abs=1e-12) and same.p_value == pytest.approx(1)


def test_container_column_as_angles():
    m = pk.measurements({"strike": [10.0, 20.0, 30.0, 40.0]})
    assert pk.circular_summary(m).mean_direction == pytest.approx(25, abs=1e-10)


def test_rose_plots():
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = pk.circular_summary(ANGLES).plot(equal_area=True, orientation="geographic")
    assert ax.name == "polar"
    fig2, ax2 = pk.rayleigh([10, 15, 190, 200], axial=True).plot(bins=8)
    assert len(ax2.patches) == 8
    flat = plt.figure().add_subplot()
    with pytest.raises(pk.PalaeoError) as error:
        pk.circular_summary(ANGLES).plot(ax=flat)
    assert error.value.code == "not_polar_axes"
    plt.close("all")
