"""PERMANOVA against the committed, independently generated vegan reference (references/r/permanova-reference.json).

Ported from the 0.2 suite's test_permanova_reference.py. The reference was written by
references/r/permanova_reference.R (vegan 2.7.6 adonis2 and betadisper) from explicit index
schedules; it is frozen evidence and is read, never regenerated, here.
"""

import hashlib
import json
import warnings
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = json.loads((ROOT / "references/r/permanova-reference.json").read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_case(reference):
    path, metadata = ROOT / reference["input"], ROOT / reference["metadata"]
    assert digest(path) == reference["input_sha256"]
    assert digest(metadata) == reference["metadata_sha256"]
    permutation = reference["permutation"]
    assert digest(ROOT / permutation["schedule_path"]) == permutation["schedule_sha256"]
    lines = metadata.read_text().split()
    header = lines[0].split(",")
    rows = [dict(zip(header, line.split(","))) for line in lines[1:]]
    table = pk.read_past(path, kind="counts", metadata=rows)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        prepared = pk.relative(table) if reference["transform"] == "relative_abundance" else table
        d = pk.distance(prepared, "bray_curtis" if reference["distance"] == "braycurtis" else "jaccard")
        return d, pk.permanova(d, "group", permutations=permutation["requested"], seed=permutation["seed"])


@pytest.fixture(scope="module", params=REFERENCE["cases"], ids=lambda case: case["id"])
def comparison(request):
    return request.param, *run_case(request.param)


def test_reference_provenance_is_current():
    assert REFERENCE["contract_commit"] == "2c335a7"
    assert digest(ROOT / "docs/permanova-contract.md") == REFERENCE["contract_sha256"]
    assert digest(ROOT / REFERENCE["generator"]) == REFERENCE["generator_sha256"]
    assert REFERENCE["packages"]["vegan"] == "2.7.6"


def test_observed_statistics_and_permutation_distribution_match_vegan(comparison):
    reference, d, result = comparison
    tol = {"rel": REFERENCE["rtol"], "abs": REFERENCE["atol"]}
    assert list(d.samples) == reference["sample_ids"]
    assert list(result.groups) == reference["groups"]
    assert dict(result.group_sizes) == reference["group_sizes"]
    for field in ("pseudo_f", "r_squared", "ss_total", "ss_within", "ss_between"):
        assert result[field] == pytest.approx(reference["observed"][field], **tol)
    for field in ("df_between", "df_within"):
        assert result[field] == reference["observed"][field]
    np.testing.assert_allclose(d.values, reference["distances"], rtol=REFERENCE["rtol"], atol=REFERENCE["atol"])
    actual, expected = result.permutation, reference["permutation"]
    for field in ("mode", "requested", "draws", "space_size", "count_extreme", "denominator",
                  "index_semantics", "infinite_count", "tie_tolerance"):
        assert actual[field] == expected[field], field
    if result.exact:
        assert result.record.rng is None and actual["seed"] is None and actual["bit_generator"] is None
    else:
        assert actual["seed"] == expected["seed"] and actual["bit_generator"] == expected["bit_generator"]
    assert actual["indices"].tolist() == expected["indices"]
    assert list(actual["statuses"]) == expected["statuses"]
    finite = np.array(expected["statuses"]) == "finite"
    np.testing.assert_allclose(result.permuted[finite], np.array(expected["statistics"], dtype=float)[finite],
                               rtol=REFERENCE["rtol"], atol=REFERENCE["atol"])
    assert np.all(np.isinf(result.permuted[~finite]))
    assert result.p_value == pytest.approx(expected["p_value"], abs=1e-14)
    assert reference["native_adonis2"]["p_agrees_with_declared_counting"] is True
    assert result.p_value == pytest.approx(reference["native_adonis2"]["p_value"], abs=1e-14)


def test_centroid_dispersion_matches_declared_vegan_convention(comparison):
    reference, _, result = comparison
    tol = {"rtol": REFERENCE["rtol"], "atol": REFERENCE["atol"]}
    expected, actual = reference["dispersion"], result.dispersion
    for field in ("type", "bias_adjust", "sqrt_dist", "add", "retained_positive_axes", "retained_negative_axes"):
        assert actual[field] == expected[field], field
    assert actual["threshold"] == pytest.approx(expected["threshold"], rel=1e-14, abs=0)
    np.testing.assert_allclose(actual["eigenvalues"], expected["eigenvalues"], **tol)
    if expected["status"] == "native_betadisper_error":
        assert reference["id"] == "tiny4_bray_exact"
        assert reference["native_distance_observation"]["status"] == "zero_total_variation"
        expected = expected["zero_mode_contract_control"]
    for field in ("distances", "squared_distances"):
        np.testing.assert_allclose(actual[field], expected[field], **tol)
    assert dict(actual["group_mean_distances"]) == pytest.approx(expected["group_mean_distances"], rel=REFERENCE["rtol"],
                                                                 abs=REFERENCE["atol"])
    assert actual["negative_squared_count"] == expected["negative_squared_count"]
    assert list(actual["truncated_sample_ids"]) == expected["truncated_sample_ids"]


def test_negative_centroid_control_agrees_with_exact_geometry():
    reference = next(case for case in REFERENCE["cases"] if case["id"] == "negative8_jaccard_exact")
    dispersion = reference["dispersion"]
    assert dispersion["squared_distances"][3] == pytest.approx(-1 / 48, abs=1e-14)
    assert dispersion["squared_distances"][7] == pytest.approx(-1 / 48, abs=1e-14)
    _, result = run_case(reference)
    assert result.dispersion["squared_distances"][[3, 7]].tolist() == pytest.approx([-1 / 48, -1 / 48], abs=1e-14)
    assert result.dispersion["truncated_sample_ids"] == ("neg8_4", "neg8_8")


def test_tiny_exact_rational_control_remains_distinct_from_vegan_zapping():
    reference = next(case for case in REFERENCE["cases"] if case["id"] == "tiny4_bray_exact")
    d, result = run_case(reference)
    values = [2**52 + i for i in range(4)]
    expected = np.array([[float(Fraction(abs(a - b), a + b)) for b in values] for a in values])
    np.testing.assert_allclose(d.values, expected, rtol=1e-14, atol=0)
    assert 0 < result.ss_total < 1e-30
    assert result.ss_total == pytest.approx(reference["observed"]["ss_total"], rel=1e-10, abs=0)
    assert result.pseudo_f == pytest.approx(8, rel=1e-12, abs=0)
    assert result.p_value == pytest.approx(1 / 3, abs=1e-14)
    assert np.max(np.abs(result.dispersion["eigenvalues"])) > 0
    assert result.dispersion["retained_positive_axes"] == 0
    assert result.dispersion["distances"].tolist() == [0.0] * 4
    native = reference["native_distance_observation"]
    assert native["documented_ZAP"] == 1e-15
    assert native["distances"] == [[0] * 4 for _ in range(4)]
