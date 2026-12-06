"""Ranges, range-through diversity, turnover and range confidence intervals: invariants beyond the oracle files."""

import warnings

import numpy as np
import pytest

import palaeokit as pk

M = np.array([[1, 1, 0, 0, 1, 0], [1, 1, 1, 0, 0, 0], [1, 0, 1, 1, 1, 0], [1, 1, 0, 1, 0, 1],
              [0, 1, 1, 1, 1, 0], [1, 1, 1, 0, 1, 0]])


def occ(matrix=M, positions=None):
    positions = list(range(1, len(matrix) + 1)) if positions is None else positions
    return pk.occurrences(matrix, taxa=[f"g{j + 1}" for j in range(matrix.shape[1])], positions=positions)


def test_reversing_table_order_with_ages_matches_forward_bins():
    forward = pk.turnover(occ(), method="foote", older="smaller").table
    ages = occ(M[::-1], positions=[10, 20, 30, 40, 50, 60])
    backward = pk.turnover(ages, method="foote", older="larger").table
    np.testing.assert_array_equal(backward["extinction"][::-1], forward["extinction"])
    np.testing.assert_array_equal(pk.ranges(ages, older="larger").ranges["horizons"], pk.ranges(occ(), older="smaller").ranges["horizons"])


def test_counts_reduce_to_presence():
    counts = pk.counts(M * 7, taxa=[f"g{j + 1}" for j in range(6)], positions=list(range(1, 7)))
    for method in ("foote", "three_timer", "gap_filler"):
        a = pk.turnover(counts, method=method, older="smaller").table
        b = pk.turnover(occ(), method=method, older="smaller").table
        np.testing.assert_array_equal(a["origination"], b["origination"])


def test_taxon_relabelling_and_permutation_leave_level_totals_unchanged():
    permuted = occ(M[:, ::-1])
    a = pk.range_through_diversity(occ(), older="smaller").table
    b = pk.range_through_diversity(permuted, older="smaller").table
    for name in ("sampled", "range_through", "first_appearances", "last_appearances", "through"):
        np.testing.assert_array_equal(a[name], b[name])


def test_range_through_identities():
    t = pk.range_through_diversity(occ(), older="smaller").table
    assert np.all(t["range_through"] >= t["sampled"])
    assert t["first_appearances"].sum() == t["last_appearances"].sum() == M.any(axis=0).sum()


def test_undefined_edge_rates_are_nan_with_a_diagnostic():
    r = pk.turnover(occ(), method="three_timer", older="smaller")
    assert np.isnan(r.table["extinction"][0]) and np.isnan(r.table["origination"][-1])
    assert [d.code for d in r.diagnostics] == ["undefined_rate"]


def test_single_level_taxon_has_zero_range():
    r = pk.ranges(occ(np.array([[1, 0], [1, 1], [1, 0]])), older="smaller")
    assert r.ranges.row("g2") == {"first_appearance": 2.0, "last_appearance": 2.0, "first_sample": "2", "last_sample": "2",
                                  "horizons": 1, "range_length": 0.0, "levels_spanned": 1}


@pytest.mark.parametrize("method", ["single_endpoint", "total_range"])
def test_range_ci_coverage_by_simulation(method):
    """Uniform horizons on [0, 1]: the interval covers the true end point(s) with the stated confidence."""
    rng = np.random.default_rng(1)
    h, confidence, trials = 6, 0.8, 4000
    alpha = pk.range_ci(horizons=h, range_length=1.0, confidence=confidence, method=method).alpha
    draws = rng.uniform(size=(trials, h))
    low, high = draws.min(axis=1), draws.max(axis=1)
    extension = alpha * (high - low)
    covered = (high + extension >= 1) if method == "single_endpoint" else (high + extension >= 1) & (low - extension <= 0)
    assert abs(covered.mean() - confidence) < 4 * np.sqrt(confidence * (1 - confidence) / trials)


def test_range_ci_joint_interval_exceeds_single():
    single = pk.range_ci(horizons=8, range_length=3.0, confidence=0.95, method="single_endpoint").alpha
    joint = pk.range_ci(horizons=8, range_length=3.0, confidence=0.95, method="total_range").alpha
    assert joint > single


def test_range_ci_refuses_a_non_ranges_result():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.range_ci(pk.richness(pk.counts([[1, 2]])), method="single_endpoint")
    assert caught.value.code == "wrong_kind"


def test_range_chart_smoke():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fig, ax = pk.ranges(occ(positions=[60, 50, 40, 30, 20, 10]), older="larger").plot()
    assert len(ax.lines) >= 6
    plt.close(fig)


@pytest.mark.parametrize(("correction", "ori", "ext"), [
    ("adjacent", [np.nan, np.nan, 2/3, 1, np.nan], [np.nan, 4/3, 3/4, np.nan, np.nan]),
    ("focal", [np.nan, 1, 4/3, 3/4, np.nan], [np.nan, 2/3, 1, 1, np.nan]),
])
@pytest.mark.parametrize("older", ["smaller", "larger"])
def test_three_timer_hand_counted_opportunities(correction, ori, ext, older):
    # Five bins, seven species. Interior (lower 2t, upper 2t, 3t, part) =
    # (2, 3, 1, 2), (3, 4, 2, 1), (4, 3, 2, 2), so p = 1/3, 2/3, 1/2.
    matrix = np.array([list(map(int, col)) for col in
                       ("11111", "11011", "10101", "01110", "00110", "01101", "10111")]).T
    dt = np.arange(1, 6)
    bins = occ(matrix, positions=dt if older == "smaller" else -dt)
    result = pk.turnover(bins, method="three_timer", older=older, correction=correction, durations=dt)
    np.testing.assert_allclose(result.table["origination"], np.log(ori) / dt)
    np.testing.assert_allclose(result.table["extinction"], np.log(ext) / dt)
    np.testing.assert_allclose(result.table["sampling_probability"], [np.nan, 1/3, 2/3, 1/2, np.nan])
    if correction == "adjacent":
        default = pk.turnover(bins, method="three_timer", older=older, durations=dt)
        np.testing.assert_equal(default.table["extinction"], result.table["extinction"])
        np.testing.assert_equal(default.table["origination"], result.table["origination"])


@pytest.mark.parametrize("method", ["foote", "three_timer", "gap_filler"])
def test_duration_alignment_in_input_row_order(method):
    table = occ(positions=[1, 2, 3, 4, 5, 6])
    dt = np.arange(1, 7)
    raw = pk.turnover(table, method=method, older="larger")
    scaled = pk.turnover(table, method=method, older="larger", durations=dt)
    for name in ("origination", "extinction"):
        np.testing.assert_allclose(scaled.table[name] * dt, raw.table[name], equal_nan=True)
    with pytest.raises(pk.PalaeoError) as exc:
        pk.turnover(table, method=method, older="larger", durations=[1, 1, 0, 1, 1, 1])
    assert exc.value.code == "invalid_durations"


def test_marshall_binomial_quantile_interval():
    # Five gaps, q=1/2. B=2 or 3 of 5 below the median in 20 of 32 equiprobable patterns.
    gaps = [3, 1, 4, 5, 2]
    result = pk.range_ci(gaps=gaps, method="marshall", confidence=20/32, quantile=0.5)
    assert (result.lower_rank, result.upper_rank) == (2, 4)
    assert (result.extension_lower, result.extension_upper) == (2, 4)
    assert not result.upper_unbounded
    tied = pk.range_ci(gaps=[1, 2, 3], method="marshall", quantile=0.25, confidence=1 - 2 * (3/4)**3)
    assert (tied.lower_rank, tied.upper_rank) == (1, 2)
    positions = np.cumsum([0, *gaps])
    table = occ(np.column_stack([np.zeros(6, int), np.ones(6, int), [1, 0, 0, 0, 0, 0]]), positions=positions)
    ranges = pk.ranges(table, older="larger")
    joint = pk.range_ci(ranges, method="marshall", quantile=0.5, confidence=20/32)
    row = joint.table.row("g2")
    assert (row["first_bound"], row["last_bound"]) == (19, -4)
    assert joint.table.row("g3")["upper_unbounded"]


def test_marshall_small_sample_reports_open_bound():
    for n, bounded in ((71, False), (72, True)):
        result = pk.range_ci(method="marshall", gaps=list(range(1, n + 1)), quantile=0.95, confidence=0.95)
        assert result.upper_unbounded != bounded
        if bounded:
            assert result.extension_upper == n
        else:
            assert np.isnan(result.extension_upper)
            assert [d.code for d in result.diagnostics] == ["unbounded_gap_interval"]
    with pytest.raises(pk.PalaeoError) as exc:
        pk.range_ci(method="marshall", horizons=6, range_length=15)
    assert exc.value.code == "invalid_call"
