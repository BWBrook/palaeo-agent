"""Paired RMA bootstrap: independent recomputation, controls, refusals, the R index fixture and replay."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk
from palaeokit import _rma_paired as module

ROOT = Path(__file__).resolve().parents[1]
N = 24


def columns(rows=None):
    if rows is None:
        rng = np.random.default_rng(24)
        length = np.exp(rng.normal(2.3, 0.35, N))
        width = length ** 1.04 * np.exp(rng.normal(0, 0.07, N))
        rows = [(f"s{i + 1}", length[i], width[i], length[i] * np.exp(rng.normal(0, 0.03)),
                 width[i] * np.exp(rng.normal(0, 0.06))) for i in range(N)]
    names = ("L", "W", "L2", "W2")
    return pk.measurements({name: [float(f"{row[k]:.4f}") for row in rows] for k, name in enumerate(names, start=1)},
                           samples=[str(row[0]) for row in rows])


def compute(table, a=("L", "W"), b=("L2", "W2"), replicates=999, seed=7, confidence=0.95, transform="log10"):
    return pk.rma_paired(a[0], a[1], b[0], b[1], data=table, transform=transform, missing="error",
                         replicates=replicates, confidence=confidence, seed=seed)


def plain_slope(x, y):
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((v - mx) ** 2 for v in x) / (n - 1)
    syy = sum((v - my) ** 2 for v in y) / (n - 1)
    sxy = sum((u - mx) * (v - my) for u, v in zip(x, y))
    return math.copysign(math.sqrt(syy) / math.sqrt(sxx), sxy)


@pytest.mark.parametrize("transform", ["none", "log10"])
def test_replicates_recompute_independently_and_replay(transform):
    table = columns()
    result = compute(table, transform=transform)
    pairs = result.pairs.rows()
    index = np.random.Generator(np.random.PCG64(7)).integers(0, N, size=(999, N), dtype=np.int64)
    for r in range(999):
        rows = [pairs[i] for i in index[r]]
        for fit in ("a", "b"):
            expected = plain_slope([p[f"{fit}_x"] for p in rows], [p[f"{fit}_y"] for p in rows])
            assert math.isclose(result.bootstrap[f"slope_{fit}"][r], expected, rel_tol=1e-12)
    d = np.asarray(result.bootstrap["difference"])
    assert list(result.bootstrap["interval"]) == pytest.approx(np.quantile(d, [0.025, 0.975]), rel=1e-15)
    again = compute(table, transform=transform)
    assert again.to_dict()["bootstrap"] == result.to_dict()["bootstrap"]


def test_identity_and_swap_controls():
    table = columns()
    identity = compute(table, b=("L", "W")).bootstrap
    assert list(identity["interval"]) == [0.0, 0.0] and identity["standard_error"] == 0.0
    assert identity["resolution"] == "zero_included"
    forward, swapped = compute(table), compute(table, a=("L2", "W2"), b=("L", "W"))
    assert swapped.difference == -forward.difference
    assert list(swapped.bootstrap["interval"]) == pytest.approx([-v for v in reversed(forward.bootstrap["interval"])])
    assert swapped.bootstrap["standard_error"] == pytest.approx(forward.bootstrap["standard_error"])
    shared = compute(table, b=("L", "W2"))
    assert shared.fit_b["x"] == shared.fit_a["x"] == "L"


def test_degenerate_draws_are_refused_not_dropped():
    rows = [(f"s{i}", 10.0, 8.0, 10.0, 8.0) for i in range(20)] + [("odd", 20.0, 17.0, 20.0, 17.0)]
    with pytest.raises(pk.PalaeoError) as caught:
        compute(columns(rows))
    assert caught.value.code == "degenerate_bootstrap"
    assert caught.value.details["undefined"]["a"]["zero_variance"] > 0


def test_budget_is_refused_before_allocation(monkeypatch):
    monkeypatch.setattr(module, "bootstrap_slopes", lambda *a, **k: pytest.fail("bootstrap allocated"))
    with pytest.raises(pk.PalaeoError) as caught:
        compute(columns(), replicates=100_000)
    assert caught.value.code == "resource_limit"


def test_extreme_endpoint_bands_keep_unbounded_limits():
    result = compute(columns(), confidence=0.999).bootstrap
    lower, upper = result["endpoint_bands"]
    assert lower["order_statistics"][0] == 0 and lower["band"][0] is None
    assert upper["order_statistics"][1] == 1000 and upper["band"][1] is None
    assert lower["unbounded"] and upper["unbounded"]
    assert result["resolution"] == "monte_carlo_unresolved"


def test_overflow_only_in_bootstrap_is_a_structured_refusal():
    rows = [(str(i), v, v, v, v) for i, v in enumerate([*range(1, 24), 1e154])]
    with pytest.raises(pk.PalaeoError) as caught:
        compute(columns(rows), transform="none")
    assert caught.value.code == "numerical_range"


@pytest.mark.parametrize("values", [[-1e308, 1e308], [1e200, 2e200]])
def test_summary_overflow_is_a_structured_refusal(values):
    with pytest.raises(pk.PalaeoError) as caught:
        module.summarise(values, values, values, 0.95, {"a": 1, "b": 1})
    assert caught.value.code == "numerical_range"


def test_sequences_missing_policy_and_record():
    table = columns()
    L, W, L2, W2 = (list(table.values[:, j]) for j in range(4))
    with pytest.raises(pk.PalaeoError) as caught:
        pk.rma_paired(L + [3.0], W + [None], L2 + [3.0], W2 + [2.0], replicates=999, seed=1)
    assert caught.value.code == "missing_pairs"
    result = pk.rma_paired(L + [3.0], W + [None], L2 + [3.0], W2 + [2.0], missing="drop_pairs", replicates=999, seed=1)
    assert result.n == N and result.n_input == N + 1
    assert result.to_dict()["excluded"] == [{"sample_id": "25", "reason": "declared_missing_value", "columns": ["a_y"]}]
    assert result.record.rng["seed"] == 1 and result.maturity == "verified"
    drawn = pk.rma_paired(L, W, L2, W2, replicates=999)
    assert drawn.record.rng["seed_drawn"] and drawn.bootstrap["seed"] == drawn.record.rng["seed"]


def test_r_fixture_indices_are_the_seeded_draw():
    fixture = json.loads((ROOT / "references/r/univariate/rma_paired_indices.json").read_text())
    expected = np.random.Generator(np.random.PCG64(fixture["seed"])).integers(
        0, fixture["n"], size=(fixture["replicates"], fixture["n"]), dtype=np.int64)
    assert np.array_equal(np.asarray(fixture["index"]), expected)
    assert fixture["draw"] == module.DRAW


def test_result_replays_from_a_saved_bundle(tmp_path):
    result = compute(columns())
    bundle = pk.save(result, tmp_path / "bundle")
    assert pk.inspect_bundle(bundle).intact
    replayed = pk.replay(bundle, rtol=0.0, atol=0.0)
    assert replayed.ok, replayed.differences


def test_plot_draws_both_fits():
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    fig, ax = compute(columns()).plot()
    assert len(ax.lines) == 2 and ax.get_xscale() == "log"
    import matplotlib.pyplot as plt
    plt.close(fig)


def test_complete_case_fits_match_independent_r_replicates_under_both_policies():
    from oracle_runner import check
    spec = json.loads((ROOT / "oracles/univariate/rma_paired.r.json").read_text())
    for case in spec["cases"]:
        args = dict(case["steps"][0]["args"])
        cols = ("a_x", "a_y", "b_x", "b_y")
        keep = [i for i in range(len(args["a_x"])) if all(args[k][i] is not None for k in cols)]
        for k in (*cols, "sample_ids"):
            args[k] = [args[k][i] for i in keep]
        for missing in ("error", "drop_pairs"):
            result = pk.rma_paired(**{**args, "missing": missing})
            for expect in case["expect"]:
                if expect["path"].startswith("r.bootstrap.") or expect["path"] in {"r.difference", "r.n"}:
                    check(expect, {"r": result})
