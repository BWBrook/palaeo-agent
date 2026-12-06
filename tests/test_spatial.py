"""Scale laws, seeding and plotting for the point-pattern statistics."""

import warnings

import numpy as np
import pytest

import palaeokit as pk

warnings.simplefilter("ignore", pk.PalaeoWarning)

RNG = np.random.default_rng(11)
POINTS = RNG.uniform([0, 0], [10, 8], (60, 2))


def test_clark_evans_similarity_invariance():
    base = pk.clark_evans(POINTS, window=(0, 10, 0, 8), correction="donnelly")
    moved = pk.clark_evans(POINTS * 3 + [5, -2], window=(5, 35, -2, 22), correction="donnelly")
    assert moved.statistic == pytest.approx(base.statistic, rel=1e-12)
    assert moved.p_value == pytest.approx(base.p_value, rel=1e-10)
    hull = pk.clark_evans(POINTS, window="convex_hull")
    assert hull.area < pk.clark_evans(POINTS).area


def test_ripley_scale_law_and_csr_expectation():
    radii = np.linspace(0, 2, 21)
    base = pk.ripley_k(POINTS, radii, window=(0, 10, 0, 8), simulations=0)
    scaled = pk.ripley_k(POINTS * 2.5, radii * 2.5, window=(0, 25, 0, 20), simulations=0)
    assert np.allclose(scaled.K, base.K * 2.5**2, rtol=1e-10)
    assert np.all(np.diff(base.K) >= 0)
    assert np.abs(base.L_minus_r).max() < 0.6


def test_ripley_envelope_seeded_and_contains_zero_mostly():
    a = pk.ripley_k(POINTS, window=(0, 10, 0, 8), simulations=39, seed=5)
    b = pk.ripley_k(POINTS, window=(0, 10, 0, 8), simulations=39, seed=5)
    assert np.array_equal(a.envelope_low, b.envelope_low) and a.record.rng["seed"] == 5
    inside = (a.envelope_low[1:] <= 0) & (a.envelope_high[1:] >= 0)
    assert inside.mean() > 0.9


def test_corrections_differ_as_expected_at_large_r():
    radii = [0.0, 1.0, 2.0]
    none = pk.ripley_k(POINTS, radii, window=(0, 10, 0, 8), correction="none", simulations=0)
    iso = pk.ripley_k(POINTS, radii, window=(0, 10, 0, 8), correction="isotropic", simulations=0)
    assert none.K[-1] < iso.K[-1]


def test_measurements_input_and_plot():
    m = pk.measurements({"x": POINTS[:, 0].tolist(), "y": POINTS[:, 1].tolist()})
    r = pk.ripley_k(m, window=(0, 10, 0, 8), simulations=9, seed=1)
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (left, right) = r.plot()
    assert len(right.collections) >= 1
    with pytest.raises(pk.PalaeoError):
        r.plot(ax=[left])
    plt.close("all")


def test_isotropic_corner_pairs_only_enter_at_supported_radii():
    points = [[0, 0], [1, 1], [0.5, 0.5], [0.5, 0.4]]
    with np.errstate(all="raise"):
        supported = pk.ripley_k(points, [0, 0.2], simulations=0)
        assert np.all(np.isfinite(supported.K))
        for r in (np.hypot(0.5, 0.5), 2.0):
            with pytest.raises(pk.PalaeoError) as exc:
                pk.ripley_k(points, [r], simulations=0)
            assert exc.value.code == "unsupported_radius"
        points[1] = [1 - 1e-15, 1 - 1e-15]
        with pytest.raises(pk.PalaeoError) as exc:
            pk.ripley_k(points, [np.hypot(0.5 - 1e-15, 0.5 - 1e-15)], window=(0, 1, 0, 1), simulations=0)
        assert exc.value.code == "unsupported_radius"
