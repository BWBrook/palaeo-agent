"""Diversity, dissimilarity and PCoA kernels against committed R references, hand truth and adversarial inputs.

Ported from the 0.2 suite's test_community_references.py and the numerical and edge-case parts of
the 0.2 suite's test_community.py. Every committed-reference comparison keeps its original tolerance.
Dropped as retired machinery (no counterpart in palaeokit): CommunityResult/model_validate checks on
saved results (rotation acceptance, malformed-structure and spectral-consistency rejection), the
spec schema (`value_type`, undeclared options, `dimensions=True`), `validate_community` (including
"validation does not compute eigenvalues" and the `metadata_input` file-role refusal), and the
`validate`/`run` bundle entry points of the abundance-range test (the kernel refusal is kept).

Not ported because palaeokit diverges: the legacy engine refused relative abundance before binary
Jaccard (`unsupported_combination`, a no-op transform); palaeokit composes it without refusal or
warning. The same case is blind fixture C05, held as a strict xfail in test_blind_archive.py.
"""

import hashlib
import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk
from palaeokit._ordination import selected_subspace_info

ROOT = Path(__file__).resolve().parents[1]
METHOD = {"braycurtis": "bray_curtis", "jaccard": "jaccard"}


def community(table, transform="none", distance="braycurtis", dimensions=2):
    """The old fused community fields, each computed by its own palaeokit operation."""
    transformed = pk.relative(table) if transform == "relative_abundance" else table
    distances = pk.distance(transformed, METHOD[distance])
    ordination = pk.pcoa(distances, dimensions=dimensions)
    return {"table": table, "transformed": transformed, "distances": distances.values,
            "richness": pk.richness(table).values, "shannon": pk.shannon(table).values,
            "simpson": pk.simpson(table).values, "totals": table.values.sum(axis=1), "pcoa": ordination}


def counts(matrix, samples=("a", "b", "c"), taxa=("x", "y", "z")):
    return pk.counts(matrix, samples=list(samples), taxa=list(taxa))


def codes(items):
    return [item.code for item in items]


# ---------------------------------------------------------------------------------------------------------------------
# Committed R references

BASE_R_REFERENCE = json.loads((ROOT / "benchmarks/past/references/community-base-r.json").read_text())


@pytest.mark.parametrize("reference", BASE_R_REFERENCE["cases"], ids=lambda r: f"{r['transform']}-{r['distance']}")
def test_community_matches_base_r_library_reference(reference):
    data = (ROOT / BASE_R_REFERENCE["input"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == BASE_R_REFERENCE["input_sha256"]
    table = pk.read_past(data, kind="counts", orientation="taxa_by_samples")
    result = community(table, reference["transform"], reference["distance"])
    rtol, atol = BASE_R_REFERENCE["rtol"], BASE_R_REFERENCE["atol"]
    assert list(table.samples) == reference["sample_ids"]
    assert list(table.taxa) == reference["taxon_ids"]
    for i, expected in enumerate(reference["diversity"]):
        assert table.samples[i] == expected["sample_id"]
        assert result["totals"][i] == pytest.approx(expected["total"], rel=rtol, abs=atol)
        for key in ("richness", "shannon", "simpson"):
            assert result[key][i] == pytest.approx(expected[key], rel=rtol, abs=atol)
    np.testing.assert_allclose(result["distances"], reference["distances"], rtol=rtol, atol=atol)
    np.testing.assert_allclose(result["pcoa"].eigenvalues, reference["eigenvalues"], rtol=rtol, atol=atol)
    np.testing.assert_allclose(result["pcoa"].positive_gram, reference["positive_gram"], rtol=rtol, atol=atol)


VEGAN_REFERENCE = json.loads((ROOT / "references/r/community-vegan.json").read_text())
TOLERANCE = 1e-10


def nonnull(eigenvalues, scale):
    values = np.asarray(eigenvalues, dtype=float)
    return np.sort(values[np.abs(values) > 1e-8 * scale])[::-1]


@pytest.fixture(scope="module")
def llanvirn():
    data = (ROOT / VEGAN_REFERENCE["input"]["path"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == VEGAN_REFERENCE["input"]["sha256"]
    return pk.read_past(data, kind="counts", orientation=VEGAN_REFERENCE["input"]["orientation"])


@pytest.mark.parametrize("case", VEGAN_REFERENCE["cases"].values(), ids=lambda case: case["id"])
def test_community_matches_vegan(case, llanvirn):
    result = community(llanvirn, case["transform"], case["distance"], VEGAN_REFERENCE["dimensions"])
    ordination = result["pcoa"]
    assert list(llanvirn.samples) == VEGAN_REFERENCE["sample_ids"]
    assert list(llanvirn.taxa) == VEGAN_REFERENCE["taxon_ids"]
    for i, expected in enumerate(VEGAN_REFERENCE["diversity"]):
        assert llanvirn.samples[i] == expected["sample_id"]
        assert result["richness"][i] == expected["richness"]
        assert result["totals"][i] == pytest.approx(expected["total"], rel=TOLERANCE, abs=TOLERANCE)
        for key in ("shannon", "simpson"):
            assert result[key][i] == pytest.approx(expected[key], rel=TOLERANCE, abs=TOLERANCE)
    np.testing.assert_allclose(result["distances"], case["distances"], rtol=TOLERANCE, atol=TOLERANCE)

    # vegan drops the structural null eigenvalue of double centring; compare the non-null spectrum.
    eigenvalues = ordination.eigenvalues
    scale = max(np.abs(eigenvalues).max(), np.abs(case["eigenvalues"]).max())
    ours, theirs = nonnull(eigenvalues, scale), nonnull(case["eigenvalues"], scale)
    assert len(ours) == len(theirs)
    np.testing.assert_allclose(ours, theirs, rtol=0, atol=TOLERANCE * scale)
    assert len(ordination.negative_eigenvalues) == int(np.sum(theirs < 0))
    np.testing.assert_allclose(ordination.positive_gram, case["positive_gram"], rtol=0, atol=TOLERANCE * scale)

    assert eigenvalues[1] - eigenvalues[2] > 0
    gap = (eigenvalues[1] - eigenvalues[2]) / eigenvalues[0]
    assert gap == pytest.approx(case["relative_eigengap"], rel=1e-8)
    assert case["selected_gram"] is not None
    coordinates = ordination.scores.values
    np.testing.assert_allclose(coordinates @ coordinates.T, case["selected_gram"], rtol=0, atol=TOLERANCE * scale)


def test_raw_braycurtis_respects_total_imbalance_bound(llanvirn):
    distances = community(llanvirn)["distances"]
    totals = np.asarray([row["total"] for row in VEGAN_REFERENCE["diversity"]])
    bound = np.abs(totals[:, None] - totals[None, :]) / (totals[:, None] + totals[None, :])
    assert np.all(np.asarray(VEGAN_REFERENCE["cases"]["braycurtis_none"]["distances"]) >= bound - 1e-12)
    assert np.all(distances >= bound - 1e-12)


def pair(matrix, transform, distance):
    width = len(matrix[0])
    table = pk.counts([*matrix, [1] * width], samples=["a", "b", "c"], taxa=[f"t{i}" for i in range(width)])
    table = pk.relative(table) if transform == "relative_abundance" else table
    return pk.distance(table, METHOD[distance]).values[0, 1]


@pytest.mark.parametrize("name, field, transform, distance", [
    ("disjoint_supports", "bray", "none", "braycurtis"),
    ("disjoint_supports", "jaccard_binary", "none", "jaccard"),
    ("proportional_rows", "bray_relative", "relative_abundance", "braycurtis"),
    ("proportional_rows", "bray_raw", "none", "braycurtis"),
])
def test_analytical_controls_agree_with_vegan_and_theory(name, field, transform, distance):
    control = VEGAN_REFERENCE["analytical_controls"][name]
    expected = control["expected_" + field.removesuffix("_binary")]
    assert control[field] == pytest.approx(expected, abs=1e-14)
    assert pair(control["matrix"], transform, distance) == pytest.approx(expected, abs=1e-14)


# ---------------------------------------------------------------------------------------------------------------------
# Hand truth

def test_exact_diversity_and_distances():
    table = counts([[2, 2, 0], [0, 4, 0], [0, 0, 4]])
    assert pk.richness(table).values.tolist() == [2, 1, 1]
    assert pk.shannon(table).values[0] == pytest.approx(np.log(2))
    assert pk.simpson(table).values[0] == 0.5
    assert pk.richness(table).table["total"].tolist() == [4, 4, 4]
    np.testing.assert_allclose(pk.distance(table, "bray_curtis").values, [[0, 0.5, 1], [0.5, 0, 1], [1, 1, 0]])
    assert pk.shannon(table).values[1] == 0
    assert pk.simpson(table).values[1] == 0


def test_jaccard_is_binary_not_quantitative():
    first = pk.distance(counts([[1, 1, 0], [0, 9, 0], [0, 0, 5]]), "jaccard").values
    np.testing.assert_allclose(first, [[0, 0.5, 1], [0.5, 0, 1], [1, 1, 0]])
    scaled = pk.distance(counts([[10, 10, 0], [0, 1, 0], [0, 0, 90]]), "jaccard").values
    np.testing.assert_array_equal(first, scaled)


def test_transform_is_explicit_and_does_not_change_raw_diversity():
    table = counts([[2, 2, 0], [1, 1, 0], [0, 0, 5]])
    raw = pk.distance(table, "bray_curtis").values
    relative = pk.relative(table)
    assert raw[0, 1] == pytest.approx(1 / 3)
    assert pk.distance(relative, "bray_curtis").values[0, 1] == 0
    np.testing.assert_allclose(relative.values.sum(axis=1), 1)
    np.testing.assert_array_equal(table.values, [[2, 2, 0], [1, 1, 0], [0, 0, 5]])
    for index in (pk.shannon, pk.simpson):
        weights = pk.abundance(relative.values, samples=list(table.samples), taxa=list(table.taxa), basis="proportion")
        np.testing.assert_allclose(index(table).values, index(weights).values, rtol=1e-15, atol=0)


def test_pcoa_geometry_for_equilateral_three_points():
    result = pk.pcoa(pk.distance(counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]]), "bray_curtis"), dimensions=2)
    points = result.scores.values
    gram = points @ points.T
    np.testing.assert_allclose(gram, (np.eye(3) - np.ones((3, 3)) / 3) / 2, atol=1e-14)
    np.testing.assert_allclose(result.eigenvalues, [0.5, 0.5, 0], atol=1e-14)
    np.testing.assert_allclose(result.axis_positive_inertia, [0.5, 0.5])
    np.testing.assert_allclose(result.positive_gram, gram, atol=1e-14)


def test_full_positive_geometry_inside_a_retained_tied_block():
    table = pk.counts(np.eye(4, dtype=int), samples=list("abcd"), taxa=list("wxyz"))
    result = pk.pcoa(pk.distance(table, "bray_curtis"), dimensions=3)
    expected = (np.eye(4) - np.ones((4, 4)) / 4) / 2
    np.testing.assert_allclose(result.positive_gram, expected, atol=1e-14)
    points = result.scores.values
    np.testing.assert_allclose(points @ points.T, expected, atol=1e-14)


# ---------------------------------------------------------------------------------------------------------------------
# PCoA identifiability, near ties and negative inertia

def equilateral(dimensions):
    return pk.pcoa(pk.distance(counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]]), "bray_curtis"), dimensions=dimensions)


def test_equilateral_c04_cutoff_refuses_one_axis_and_allows_two():
    with pytest.raises(pk.PalaeoError, match="numerically unresolved") as caught:
        equilateral(1)
    assert caught.value.code == "nonidentifiable_axes"
    details = caught.value.details
    assert details["requested_dimensions"] == 1
    assert details["positive_rank"] == 2
    assert details["allowed_identifiable_dimensions"] == [2]
    assert details["largest_allowed_dimensions_at_or_below_requested"] == 0
    assert details["relative_cutoff_gap"] <= details["threshold"]
    assert len(details["eigenvalues"]) == 3
    assert equilateral(2).dimensions == 2


def test_subspace_rule_allows_internal_ties_and_full_positive_rank():
    internal = selected_subspace_info([3, 3, 1, 0], 2, 1e-14)
    assert internal["identifiable"] is True
    assert internal["allowed_identifiable_dimensions"] == [2, 3]
    assert internal["largest_allowed_dimensions_at_or_below_requested"] == 2
    complete = selected_subspace_info([1, 1e-10, 0], 2, 1e-14)
    assert complete["positive_rank"] == 2
    assert complete["identifiable"] is True
    assert complete["relative_cutoff_gap"] is None


@pytest.mark.parametrize("second,identifiable", [
    (2.0, False),
    (float(np.nextafter(2.0, np.inf)), True),
    (float(np.nextafter(2.0, -np.inf)), False),
])
def test_selected_subspace_cutoff_threshold_is_strict(second, identifiable):
    info = selected_subspace_info([1e8, second, 1, 0], 2, 1e-14)
    assert info["threshold"] == 1e-8
    assert info["identifiable"] is identifiable
    assert (2 in info["allowed_identifiable_dimensions"]) is identifiable


def test_near_tied_positive_cutoff_is_refused():
    info = selected_subspace_info([1, 1 - 5e-9, 0], 1, 1e-14)
    assert info["identifiable"] is False
    assert info["allowed_identifiable_dimensions"] == [2]


def force_spectrum(monkeypatch, eigenvalues):
    original = np.linalg.eigh

    def eigendecomposition(matrix):
        _, eigenvectors = original(matrix)
        return np.asarray(eigenvalues, dtype=float), eigenvectors
    monkeypatch.setattr(np.linalg, "eigh", eigendecomposition)


def identity_distance():
    return pk.distance(pk.counts(np.eye(4, dtype=int), samples=list("abcd"), taxa=list("wxyz")), "bray_curtis")


def test_pcoa_rejects_near_tie_before_returning_coordinates(monkeypatch):
    distances = pk.distance(counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]]), "bray_curtis")
    force_spectrum(monkeypatch, [0, 0.5, 0.5 + 1e-9])
    with pytest.raises(pk.PalaeoError) as caught:
        pk.pcoa(distances, dimensions=1)
    assert caught.value.code == "nonidentifiable_axes"
    assert 0 < caught.value.details["relative_cutoff_gap"] < caught.value.details["threshold"]


def test_pcoa_allows_a_complete_retained_tied_block_below_full_rank(monkeypatch):
    distances = identity_distance()
    force_spectrum(monkeypatch, [0, 0.1, 0.5, 0.5])
    result = pk.pcoa(distances, dimensions=2)
    assert result.identifiability["identifiable"] is True
    np.testing.assert_allclose(result.eigenvalues[:2], [0.5, 0.5])


def test_pcoa_allows_full_rank_with_tiny_last_positive_axis(monkeypatch):
    distances = pk.distance(counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]]), "bray_curtis")
    force_spectrum(monkeypatch, [0, 1e-10, 1])
    result = pk.pcoa(distances, dimensions=2)
    assert result.eigenvalues[1] / result.eigenvalues[0] < 1e-8


def test_pcoa_cutoff_threshold_is_strict_at_equality(monkeypatch):
    distances = identity_distance()
    force_spectrum(monkeypatch, [0, 1, 2, 1e8])
    assert pk.pcoa(distances, dimensions=3).dimensions == 3
    with pytest.raises(pk.PalaeoError) as caught:
        pk.pcoa(distances, dimensions=2)
    assert caught.value.code == "nonidentifiable_axes"
    assert caught.value.details["relative_cutoff_gap"] == caught.value.details["threshold"]


def test_ordination_records_material_negative_eigenvalues():
    data = (ROOT / "benchmarks/past/legacy-data/llanvirn.dat").read_bytes()
    table = pk.read_past(data, kind="counts", orientation="taxa_by_samples")
    assert table.shape == (10, 23)
    result = pk.pcoa(pk.distance(table, "bray_curtis"), dimensions=2)
    assert len(result.eigenvalues) == 10
    assert len(result.negative_eigenvalues)
    assert result.negative_inertia_magnitude > 0
    assert "negative_eigenvalues" in codes(result.warnings)
    assert all(v < -result.eigenvalue_tolerance for v in result.negative_eigenvalues)


def test_positive_rank_and_sample_count_requirements():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.pcoa(pk.distance(counts([[1, 0, 0], [1, 0, 0], [1, 0, 0]]), "bray_curtis"), dimensions=2)
    assert caught.value.code == "insufficient_positive_axes"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.pcoa(pk.distance(counts([[1, 0, 0], [0, 1, 0]], samples=("a", "b")), "bray_curtis"), dimensions=2)
    assert caught.value.code == "insufficient_samples"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.distance(counts([[1, 0, 0]], samples=("a",)), "bray_curtis")
    assert caught.value.code == "insufficient_samples"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.counts(np.zeros((0, 1), dtype=int), samples=[], taxa=["x"])
    assert caught.value.code == "insufficient_samples"


@pytest.mark.parametrize("dimensions", [0, -1, True, 1.0])
def test_pcoa_refuses_invalid_dimensions(dimensions):
    with pytest.raises(pk.PalaeoError) as caught:
        pk.pcoa(pk.distance(counts([[2, 1, 0], [0, 2, 1], [1, 0, 2]]), "bray_curtis"), dimensions=dimensions)
    assert caught.value.code == "invalid_dimensions"


def test_pcoa_refuses_tables_that_are_not_distances():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.pcoa(counts([[2, 1, 0], [0, 2, 1], [1, 0, 2]]))
    assert caught.value.code == "wrong_kind"


@pytest.fixture
def restore_limits():
    saved = pk.limits()
    yield
    pk.limits(**saved)


def test_pairwise_memory_guard_precedes_allocation(restore_limits):
    table = counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]])
    distances = pk.distance(table, "bray_curtis")
    pk.limits(matrix_bytes=1)
    for call in (lambda: pk.distance(table, "bray_curtis"), lambda: pk.pcoa(distances, dimensions=2)):
        with pytest.raises(pk.PalaeoError) as caught:
            call()
        assert caught.value.code == "resource_limit"


# ---------------------------------------------------------------------------------------------------------------------
# Samples, labels, metadata and value types

def test_explicit_orientation_and_metadata_reordering():
    data = b". a b c\nx 2 0 0\ny 0 2 0\nz 0 0 2\n"
    metadata = pk._io.read_metadata_csv(b"sample_id,site\nc,C\na,A\nb,B\n")
    table = pk.read_past(data, kind="counts", orientation="taxa_by_samples", metadata=metadata)
    assert list(table.samples) == ["a", "b", "c"]
    assert list(table.taxa) == ["x", "y", "z"]
    assert list(table.meta("site")) == ["A", "B", "C"]


def test_metadata_sets_checked_before_exclusions():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.counts([[2, 0, 0], [0, 2, 0], [0, 0, 2], [0, 0, 0]], samples=["a", "b", "c", "empty"], taxa=["x", "y", "z"],
                  metadata=[{"sample_id": name} for name in ["a", "b", "c"]])
    assert caught.value.code == "metadata_alignment"
    assert caught.value.details["missing"] == ["empty"]


def test_empty_sample_policy_preserves_omissions():
    table = counts([[2, 0, 0], [0, 2, 0], [0, 0, 0]])
    for call in (lambda: pk.distance(table, "bray_curtis"), lambda: pk.distance(table, "jaccard"),
                 lambda: pk.relative(table)):
        with pytest.raises(pk.PalaeoError) as caught:
            call()
        assert caught.value.code == "empty_samples"
        assert caught.value.details["excluded"] == [{"sample_id": "c", "reason": "empty_sample"}]
    kept = pk.exclude(table, empty=True, reason="empty_sample")
    assert list(kept.samples) == ["a", "b"]
    assert list(table.samples) == ["a", "b", "c"]
    assert list(kept.attrs["excluded_samples"]) == [{"sample_id": "c", "reason": "empty_sample"}]
    assert pk.distance(kept, "bray_curtis").values[0, 1] == 1


@pytest.mark.parametrize("index", [pk.shannon, pk.simpson, pk.richness])
def test_diversity_refuses_empty_samples(index):
    with pytest.raises(pk.PalaeoError) as caught:
        index(counts([[2, 0, 0], [0, 2, 0], [0, 0, 0]]))
    assert caught.value.code == "empty_samples"
    assert caught.value.details["excluded"] == [{"sample_id": "c", "reason": "empty_sample"}]


@pytest.mark.parametrize("index", [pk.shannon, pk.simpson])
def test_weighted_diversity_refuses_occurrences(index):
    table = pk.occurrences([[1, 0, 1], [0, 1, 1]], samples=["a", "b"], taxa=["x", "y", "z"])
    with pytest.raises(pk.PalaeoError) as caught:
        index(table)
    assert caught.value.code == "wrong_kind"
    assert pk.richness(table).values.tolist() == [2, 2]


def test_diversity_refuses_undeclared_tables_and_unknown_forms():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.shannon([[0.5, 0.5], [0.2, 0.8]])
    assert caught.value.code in {"requires_counts", "undeclared_kind"}
    with pytest.raises(pk.PalaeoError) as caught:
        pk.simpson([5, 5], form="gini")
    assert caught.value.code == "invalid_option"


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), -1, 0.2, True, "1", 2**53])
def test_invalid_count_never_becomes_missing_or_zero(value):
    with pytest.raises(pk.PalaeoError) as caught:
        counts([[2, 0, 0], [0, value, 0], [0, 0, 2]])
    assert caught.value.code == "invalid_count"


def test_count_totals_remain_exactly_representable():
    with pytest.raises(pk.PalaeoError) as caught:
        counts([[2**53 - 1, 1, 0], [0, 1, 0], [0, 0, 2]])
    assert caught.value.code == "count_range"


def test_duplicate_ids_fail_but_near_labels_warn_without_merging():
    with pytest.raises(pk.PalaeoError) as caught:
        counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]], samples=["a", "a", "c"])
    assert caught.value.code == "duplicate_id"
    table = counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]], taxa=["Taxon", "taxon ", "z"])
    assert list(table.taxa) == ["Taxon", "taxon ", "z"]
    assert codes(table.warnings)[0] == "near_duplicate_labels"
    assert "near_duplicate_labels" in codes(pk.pcoa(pk.distance(table, "bray_curtis"), dimensions=2).warnings)
    unicode_table = counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]], taxa=["Ａ", "A", "z"])
    assert list(unicode_table.taxa) == ["Ａ", "A", "z"]
    assert unicode_table.warnings[0].details["groups"] == [["Ａ", "A"]]


def test_identical_count_profiles_are_reported():
    table = counts([[3, 1, 0], [0, 2, 5], [3, 1, 0]])
    warning = next(w for w in table.warnings if w.code == "identical_samples")
    assert warning.details["groups"] == [["a", "c"]]
    assert "identical_samples" in codes(pk.check_table(table).findings)


@pytest.mark.parametrize("body,code", [
    (b". x y\na 1 .\nb 2 3", "missing_counts"),
    (b". x x\na 1 2\nb 2 3", "duplicate_id"),
    (b". x y\na 1\nb 2 3", "row_width"),
    (b". x y\na 1.00000000000000001 2\nb 2 3", "invalid_count"),
])
def test_past_structure_rejections(body, code):
    with pytest.raises(pk.PalaeoError) as caught:
        pk.read_past(body, kind="counts")
    assert caught.value.code == code


# ---------------------------------------------------------------------------------------------------------------------
# Abundance weights

ABUNDANCE_TABLE = ".\tA\tB\tC\nS1\t50.5\t30.25\t19.25\nS2\t10\t60\t30\nS3\t0\t80.5\t19.5\nS4\t25\t25\t50\nS5\t70\t0\t30\nS6\t5.5\t44.5\t50\n"


def abundance_table(text=ABUNDANCE_TABLE, factors=None):
    rows = [line.split("\t") for line in text.strip().split("\n")]
    if factors:
        rows = [rows[0]] + [[r[0], *[repr(float(v) * f) for v in r[1:]]] for r, f in zip(rows[1:], factors)]
    return ("\n".join("\t".join(r) for r in rows) + "\n").encode()


def weights(data):
    return pk.read_past(data, kind="abundance", basis="quantity")


def test_abundance_diversity_labels_weights_honestly():
    table = weights(abundance_table())
    assert table.values[0].tolist() == [50.5, 30.25, 19.25]
    shannon = pk.shannon(table)
    assert "total" not in shannon.table.columns and shannon.table["weight_sum"][0] == 100
    assert pk.richness(table).values[0] == 3
    p = np.array([50.5, 30.25, 19.25]) / 100
    assert shannon.values[0] == pytest.approx(-(p * np.log(p)).sum(), rel=1e-12)
    assert pk.simpson(table).values[0] == pytest.approx(1 - (p**2).sum(), rel=1e-12)
    assert "no_sampling_model" in codes(shannon.diagnostics)


def test_common_factor_leaves_distances_and_diversity_unchanged():
    base, scaled = weights(abundance_table()), weights(abundance_table(factors=[0.01] * 6))
    np.testing.assert_allclose(pk.distance(base, "bray_curtis").values, pk.distance(scaled, "bray_curtis").values,
                               rtol=0, atol=1e-12)
    for index in (pk.richness, pk.shannon, pk.simpson):
        np.testing.assert_allclose(index(base).values, index(scaled).values, rtol=1e-12)


def test_row_specific_scaling_affects_raw_braycurtis_only_before_closure():
    factors = [1, 2, 0.5, 3, 1, 0.25]
    base, scaled = weights(abundance_table()), weights(abundance_table(factors=factors))
    assert not np.allclose(pk.distance(base, "bray_curtis").values, pk.distance(scaled, "bray_curtis").values)
    np.testing.assert_allclose(pk.distance(pk.relative(base), "bray_curtis").values,
                               pk.distance(pk.relative(scaled), "bray_curtis").values, rtol=0, atol=1e-12)
    np.testing.assert_array_equal(pk.distance(base, "jaccard").values, pk.distance(scaled, "jaccard").values)


@pytest.mark.parametrize("token", ["-1", "inf", "NaN", "1e-400", "1e400", "abc"])
def test_unsupported_abundance_tokens_are_refused(token):
    with pytest.raises(pk.PalaeoError) as error:
        weights(abundance_table(ABUNDANCE_TABLE.replace("50.5", token)))
    assert error.value.code == "invalid_abundance"


def test_empty_abundance_rows_are_refused_until_excluded():
    table = weights(abundance_table(ABUNDANCE_TABLE.replace("S3\t0\t80.5\t19.5", "S3\t0\t0\t0.0")))
    with pytest.raises(pk.PalaeoError) as error:
        pk.distance(table, "bray_curtis")
    assert error.value.code == "empty_samples"
    kept = pk.exclude(table, empty=True, reason="empty_sample")
    assert [e["sample_id"] for e in kept.attrs["excluded_samples"]] == ["S3"]


def test_count_input_still_refuses_fractions_and_points_to_abundance():
    with pytest.raises(pk.PalaeoError) as error:
        pk.read_past(abundance_table(), kind="counts")
    assert error.value.code == "invalid_count" and "abundance" in str(error.value)


OVERFLOW = ".\tA\tB\nx\t1e308\t0\ny\t1e308\t1e307\nz\t0\t1\n"


@pytest.mark.parametrize("table", [OVERFLOW, ".\tA\tB\nx\t1e308\t1e308\ny\t1\t2\nz\t2\t1\n"])
def test_abundance_range_is_refused(table):
    with pytest.raises(pk.PalaeoError) as error:
        pk.distance(weights(table.encode()), "bray_curtis")
    assert error.value.code == "abundance_range"


def test_rescaled_overflow_table_gives_the_exact_distance():
    rescaled = OVERFLOW.replace("1e308", "1").replace("1e307", "0.1").replace("z\t0\t1", "z\t0\t1e-308")
    assert pk.distance(weights(rescaled.encode()), "bray_curtis").values[0, 1] == pytest.approx(1 / 21, rel=1e-15)


def test_native_positive_weights_may_not_underflow_or_overflow():
    common = dict(samples=["A", "B", "C"], taxa=["x", "y", "z"], basis="quantity")
    for tiny in (Fraction(1, 10**400), Fraction(10**400)):
        with pytest.raises(pk.PalaeoError) as error:
            pk.abundance([[tiny, 1, 0], [1, 0, 0], [0, 1, 1]], **common)
        assert error.value.code == "invalid_abundance"
    with pytest.raises(pk.PalaeoError) as error:
        pk.distance(pk.abundance([[1e308, 1e308, 0], [1, 0, 0], [0, 1, 1]], **common), "jaccard")
    assert error.value.code == "abundance_range"
    ok = pk.abundance([[Fraction(1, 10**300), 1, 0], [1, 0, 0], [0, 1, 1]], **common)
    assert pk.richness(ok).values[0] == 2 and pk.distance(ok, "jaccard").values[0, 1] == 0.5


def test_distance_refuses_negative_and_missing_values():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.distance(pk.measurements([[1.0, -2.0], [3.0, 4.0]]), "bray_curtis")
    assert caught.value.code == "negative_values"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.distance(pk.measurements([[1.0, None], [3.0, 4.0]]), "bray_curtis")
    assert caught.value.code == "missing_values"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.distance(counts([[2, 0, 0], [0, 2, 0], [0, 0, 2]]), "braycurtis")
    assert caught.value.code == "invalid_option"
