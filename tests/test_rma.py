"""RMA: ported legacy behaviour (exact lines, refusals, policies) and inference against smatr, base-R tails, duality and coverage."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk
from palaeokit._regression import fit_rma, rma_inference

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = json.loads((ROOT / "references/r/rma-inference-reference.json").read_text())
DIELASMA = ROOT / "benchmarks/past/legacy-data/dielasma.dat"


def fit(x, y, **kwargs):
    return pk.rma(x, y, transform="none", missing="error", **kwargs)


def codes(result):
    return [item.code for item in result.warnings]


def test_exact_signed_lines_and_two_pairs():
    for sign in (1, -1):
        result = fit([1, 2, 3], [2 + sign * 3 * value for value in [1, 2, 3]])
        assert result.slope == pytest.approx(sign * 3)
        assert result.intercept == pytest.approx(2)
        assert result.correlation == pytest.approx(sign)
        assert result.vertical_residual_rmse == pytest.approx(0)
    two = fit([1, 2], [3, 7])
    assert two.slope == pytest.approx(4)
    assert codes(two) == ["two_pairs"]


def test_known_log_log_power_law():
    result = pk.rma([1, 10, 100], [10, 1000, 100000], transform="log10", missing="error")
    assert result.slope == pytest.approx(2)
    assert result.intercept == pytest.approx(1)


def test_small_computed_correlation_is_a_numerical_diagnostic():
    result = fit([-1, 0, 1], [1, -2, 1 + 1e-10])
    assert 0 < abs(result.correlation) < 1e-8
    assert result.warnings[0].code == "small_computed_correlation"
    assert "not a statistical test" in result.warnings[0].message


def test_slope_magnitude_does_not_measure_association_strength():
    result = fit([-1, 0, 1], [1, -2, 1.1])
    assert 1e-8 < abs(result.correlation) < 0.1
    assert result.slope == pytest.approx(result.sd_y / result.sd_x)
    assert codes(result) == []
    assert any("independent of correlation strength" in item.message for item in result.diagnostics)


def test_missing_requires_explicit_policy_and_preserves_ids():
    with pytest.raises(pk.PalaeoError, match="drop_pairs") as caught:
        fit([1, None, 3], [2, 4, 6], sample_ids=["a", "b", "c"])
    assert caught.value.code == "missing_pairs"
    result = pk.rma([1, None, 3], [2, 4, 6], sample_ids=["a", "b", "c"], transform="none", missing="drop_pairs")
    assert result.n == 2
    assert result.to_dict()["excluded"] == [{"sample_id": "b", "reason": "declared_missing_pair", "columns": ["x"]}]
    assert result.pairs.index == ("a", "c")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "3", True, 10 ** 1000])
def test_nonfinite_and_nonnumeric_are_not_missing(value):
    with pytest.raises(pk.PalaeoError) as caught:
        pk.rma([1, value, 3], [2, 4, 6], transform="none", missing="drop_pairs")
    assert caught.value.code == "invalid_numeric"


@pytest.mark.parametrize("x,y,code", [
    ([1], [2], "insufficient_pairs"),
    ([1, 1, 1], [1, 2, 3], "zero_variance"),
    ([-1, 0, 1], [1, 0, 1], "zero_covariance"),
    ([1, 2, 3], [1, 2], "pair_alignment"),
])
def test_undefined_fits_are_errors(x, y, code):
    with pytest.raises(pk.PalaeoError) as caught:
        fit(x, y)
    assert caught.value.code == code


def test_log_positivity_and_unique_ids():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.rma([0, 1, 2], [1, 2, 3], transform="log10", missing="error")
    assert caught.value.code == "nonpositive_log"
    with pytest.raises(pk.PalaeoError) as caught:
        fit([1, 2, 3], [2, 4, 6], sample_ids=["a", "a", "c"])
    assert caught.value.code == "duplicate_id"


def test_relabelled_pairs_preserve_fit():
    x = np.array([1.0, 2.5, 4.0, 5.0])
    y = np.array([2.0, 3.0, 7.0, 7.5])
    first, other = fit(x, y), fit(x[::-1], y[::-1], sample_ids=["d", "c", "b", "a"])
    assert first.slope == pytest.approx(other.slope)
    assert first.intercept == pytest.approx(other.intercept)


def test_dielasma_matches_independent_reference():
    if not DIELASMA.exists():
        pytest.skip("Local benchmark corpus has not been extracted")
    references = json.loads((ROOT / "benchmarks/past/references/dielasma-rma.json").read_text())
    table = pk.read_past(DIELASMA, kind="measurements")
    for expected in references["cases"]:
        result = pk.rma(expected["x"], expected["y"], data=table, transform=expected["transform"], missing="drop_pairs")
        assert result.n == expected["n"]
        assert list(result.pairs.index) == expected["retained_ids"]
        assert [item["sample_id"] for item in result.excluded] == expected["excluded_ids"]
        for field in ("slope", "intercept"):
            assert result[field] == pytest.approx(expected[field], rel=references["rtol"], abs=references["atol"])


def close(actual, expected):
    return math.isclose(actual, expected, rel_tol=REFERENCE["rtol"], abs_tol=REFERENCE["atol"])


def test_reference_provenance_is_current():
    generator = ROOT / REFERENCE["generator"]
    assert hashlib.sha256(generator.read_bytes()).hexdigest() == (
        "54fc0374e9ef5ca55c8d051801584a8f796f08215285a9a748c42c9a257ac869")
    assert REFERENCE["packages"]["smatr"] == "3.5.2"


def _reference_table(case):
    path = (ROOT / "references/r" / case["input"]).resolve()
    if not path.exists():
        pytest.skip(f"{path.name} is not present")
    if path.suffix == ".tsv":
        return pk.read_table(path, kind="measurements", delimiter="tab", id_column="specimen_id")
    return pk.read_past(path, kind="measurements")


@pytest.mark.parametrize("case", REFERENCE["cases"], ids=lambda case: case["id"])
def test_inference_matches_smatr_and_base_r_tails(case):
    result = pk.rma(case["x"], case["y"], data=_reference_table(case), transform=case["transform"], missing="drop_pairs",
                    confidence=float(case["confidence"]), null_magnitude=case["null_magnitude"])
    inference, smatr, base = result.inference, case["smatr"], case["base"]
    assert result.n == case["n"]
    assert close(result.slope, smatr["slope"])
    assert all(close(a, b) for a, b in zip(inference.magnitude_interval,
                                           sorted([abs(smatr["slope_low"]), abs(smatr["slope_high"])])))
    test, direction = inference.magnitude_test, inference.direction_test
    assert close(test.r_rf, base["r_rf"]) and close(abs(test.r_rf), abs(smatr["slope_test_r"]))
    # t = r / sqrt(1 - r^2) amplifies last-bit differences in r by about 1 / (1 - r^2); scale the tolerance to it.
    for statistic, r, expected in ((test.t, test.r_rf, base["t_rf"]), (direction.t, direction.r, base["t_r"])):
        assert math.isclose(statistic, expected, rel_tol=1e-10 / (1 - r * r), abs_tol=1e-10)
    assert test.df == base["df"]
    for record, r, key in ((test, test.r_rf, "magnitude_log10_p"), (direction, direction.r, "direction_log10_p")):
        log10_p = record.log10_p_value if record.p_value_underflow else math.log10(record.p_value)
        assert math.isclose(log10_p, base[key], rel_tol=1e-9 / (1 - r * r) ** 0.5, abs_tol=1e-10)
    if not test.p_value_underflow:
        assert close(test.p_value, smatr["slope_test_p"])
        assert close(direction.p_value, smatr["correlation_p"])
    if case["id"] == "extreme_tails":
        assert test.p_value_underflow and direction.p_value_underflow
        assert smatr["slope_test_p"] == 0


def _data(rho, n, rng):
    return rng.multivariate_normal([0, 0], [[1, rho], [rho, 1]], n).T


def test_interval_and_test_are_dual():
    x, y = _data(0.6, 25, np.random.default_rng(1))
    fitted = fit_rma(x, y)
    low, high = rma_inference(x, y, fitted, 0.9, 1)["magnitude_interval"]
    for k in (low, high):
        assert math.isclose(rma_inference(x, y, fitted, 0.9, k)["magnitude_test"]["p_value"], 0.1, abs_tol=1e-10)
    assert rma_inference(x, y, fitted, 0.9, (low + high) / 2)["magnitude_test"]["p_value"] > 0.1
    assert rma_inference(x, y, fitted, 0.9, high * 1.01)["magnitude_test"]["p_value"] < 0.1


@pytest.mark.parametrize("rho", [0.9, 0.3, 0.05, -0.05, -0.6])
def test_magnitude_interval_covers_at_every_correlation(rho):
    rng = np.random.default_rng(int(1000 * (rho + 1)))
    covered, wrong_direction, datasets = 0, 0, 2000
    for _ in range(datasets):
        x, y = _data(rho, 20, rng)
        inference = rma_inference(x, y, fit_rma(x, y), 0.95, 1)
        low, high = inference["magnitude_interval"]
        covered += low <= 1 <= high
        claimed = inference["direction_test"]["direction"]
        wrong_direction += claimed != "not_established" and (claimed == "positive") != (rho > 0)
    band = 3.29 * math.sqrt(0.95 * 0.05 / datasets)
    assert abs(covered / datasets - 0.95) < band
    assert wrong_direction / datasets < 0.025 + band


def test_inference_refusals():
    with pytest.raises(pk.PalaeoError) as caught:
        fit([1, 2], [2, 3], confidence=0.95, null_magnitude=1)
    assert caught.value.code == "inference_unavailable"
    with pytest.raises(pk.PalaeoError) as caught:
        fit([1, 2, 3, 4], [2, 4, 6, 8], confidence=0.95, null_magnitude=1)
    assert caught.value.code == "degenerate_inference"
    with pytest.raises(pk.PalaeoError) as caught:
        fit([1, 2, 3, 4], [2, 4, 6, 8.5], confidence=0.95)
    assert caught.value.code == "invalid_option"
