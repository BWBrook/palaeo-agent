"""Containers: duck-typed intake, immutability, hashing, guardrails and ordered positions."""

import pickle

import numpy as np
import pytest

import palaeokit as pk


class PandasLike:
    """Mimics the parts of a pandas DataFrame palaeokit reads: columns, index, [] and to_numpy()."""

    def __init__(self, data, index=None):
        self._data = {key: list(value) for key, value in data.items()}
        self.columns = list(self._data)
        if index is not None:
            self.index = list(index)
        else:
            self.index = type("RangeIndex", (), {"__iter__": lambda s: iter(range(len(next(iter(self._data.values()))))),
                                                 "__len__": lambda s: len(next(iter(self._data.values())))})()

    def __getitem__(self, key):
        if isinstance(key, list):
            return PandasLike({name: self._data[name] for name in key}, self.index if isinstance(self.index, list) else None)
        return _Series(self._data[key])

    def to_numpy(self):
        return np.array([self._data[name] for name in self.columns], dtype=object).T if any(
            isinstance(v, str) for column in self._data.values() for v in column) else np.array(
            [self._data[name] for name in self.columns]).T


class PolarsLike(PandasLike):
    """A frame with no index attribute at all, as polars has."""

    def __init__(self, data):
        super().__init__(data)
        del self.index

    def __getitem__(self, key):
        if isinstance(key, list):
            return PolarsLike({name: self._data[name] for name in key})
        return _Series(self._data[key])


class _Series(list):
    def to_list(self):
        return list(self)


def test_pandas_like_frame_uses_index_and_columns():
    frame = PandasLike({"Pinus": [4, 0], "Betula": [1, 7]}, index=["top", "base"])
    table = pk.counts(frame)
    assert table.samples == ("top", "base") and table.taxa == ("Pinus", "Betula")
    assert table.values.tolist() == [[4, 1], [0, 7]]


def test_default_range_index_is_not_taken_as_sample_labels():
    assert pk.counts(PandasLike({"a": [4, 0], "b": [1, 7]})).samples == ("1", "2")


def test_masks_survive_every_intake_boundary_until_refused():
    masked = np.ma.array([7, 999], mask=[False, True])
    cells = np.empty((1, 2), dtype=object)
    cells[0, 0], cells[0, 1] = 7, np.ma.array(999, mask=True)
    for call in (lambda: pk.Table({"x": masked}), lambda: pk.counts(cells),
                 lambda: pk.Measurements(cells, ["site"], ["x", "y"])):
        with pytest.raises(pk.PalaeoError) as exc:
            call()
        assert exc.value.code == "masked_values"


def test_numeric_intake_preserves_boolean_and_temporal_types():
    mixed = [3, np.bool_(True)]
    tables = [mixed, pk.Table({"x": mixed}), pk.Table({"x": [2], "y": [np.bool_(True)]})]
    for data in tables:
        with pytest.raises(pk.PalaeoError) as exc:
            pk.counts(data)
        assert exc.value.code == "invalid_count"
    for dtype in ("m8[ns]", "M8[ns]"):
        temporal = np.array([[1, 0]], dtype=dtype)
        for build, code in ((pk.counts, "invalid_count"), (pk.measurements, "invalid_numeric"),
                            (pk.occurrences, "invalid_occurrence")):
            with pytest.raises(pk.PalaeoError) as exc:
                build(temporal)
            assert exc.value.code == code
        with pytest.raises(pk.PalaeoError) as exc:
            pk.Positions(temporal[0])
        assert exc.value.code == "order_mismatch"


def test_keyed_metadata_normalizes_integer_ids_before_joining():
    counts = pk.counts([[1, 2], [3, 4]], samples=[1, 2], metadata={"sample_id": [2, 1], "depth": [20, 10]})
    assert counts.samples == ("1", "2") and counts.meta("depth") == (10, 20)


def test_precomputed_distances_preserve_both_labelled_axes_and_real_values():
    values = [[0, 3], [3, 0]]
    for frame in (pk.Table({"b": [0, 3], "a": [3, 0]}, index=["a", "b"]),
                  PandasLike({"a": [0, 3], "b": [3, 0]}, index=["b", "a"])):
        with pytest.raises(pk.PalaeoError) as exc:
            pk.as_distance(frame)
        assert exc.value.code == "matrix_alignment"
    d = pk.as_distance(values, samples=["a", "b"])
    assert d.samples == d.columns == ("a", "b") and d.values.tolist() == values
    for matrix in (np.array([[0, 1j], [1j, 0]]), np.array(values, dtype="m8[ns]"),
                   [["0", "1"], ["1", "0"]], [[False, True], [True, False]]):
        with pytest.raises(pk.PalaeoError) as exc:
            pk.Distance(matrix, ["a", "b"], ["a", "b"])
        assert exc.value.code == "invalid_distance"
        with pytest.raises(pk.PalaeoError) as exc:
            pk.as_distance(matrix)
        assert exc.value.code == "invalid_distance"
    with pytest.raises(pk.PalaeoError) as exc:
        pk.Distance([[0]], ["a"], ["a"])
    assert exc.value.code == "invalid_distance"


def test_polars_like_frame_needs_no_index_and_can_name_an_id_column():
    frame = PolarsLike({"site": ["s1", "s2"], "a": [4, 0], "b": [1, 7], "zone": ["A", "B"]})
    table = pk.counts(frame, id_column="site", metadata_columns=("zone",))
    assert table.samples == ("s1", "s2") and table.taxa == ("a", "b") and table.meta("zone") == ("A", "B")
    with pytest.raises(pk.PalaeoError) as caught:
        pk.counts(frame, id_column="site")
    assert caught.value.code == "invalid_count"


def test_real_pandas_frame_round_trip():
    pandas = pytest.importorskip("pandas")
    frame = pandas.DataFrame({"a": [4, 0], "b": [1, 7]}, index=["x", "y"])
    table = pk.counts(frame)
    assert table.samples == ("x", "y")
    assert table.to_frame().equals(frame.astype("int64").rename_axis("sample"))
    dated = pandas.DataFrame({"a": [3, 2], "b": [1, 5], "date": pandas.to_datetime(["2020-01-01", "2020-01-02"])})
    with pytest.raises(pk.PalaeoError) as exc:
        pk.counts(dated, metadata_columns=["date"])
    assert exc.value.code == "invalid_argument"
    nullable = pandas.DataFrame({"a": [3, 2], "b": [1, 5], "note": pandas.Series(["ok", pandas.NA], dtype="string")})
    with pytest.raises(pk.PalaeoError) as exc:
        pk.counts(nullable, metadata_columns=["note"])
    assert exc.value.code == "invalid_argument"


def test_frame_unserialisable_metadata_refuses_with_code():
    import datetime
    frame = PandasLike({"a": [3, 2], "b": [1, 5], "date": [datetime.date(2020, 1, 1), datetime.date(2020, 1, 2)]},
                       index=["s1", "s2"])
    with pytest.raises(pk.PalaeoError) as exc:
        pk.counts(frame, metadata_columns=["date"])
    assert exc.value.code == "invalid_argument" and exc.value.hint


def test_arrays_sequences_and_single_samples():
    assert pk.counts(np.array([[1, 2], [3, 4]])).shape == (2, 2)
    assert pk.counts([5, 0, 2]).shape == (1, 3)
    assert pk.counts(np.array([5, 0, 2])).shape == (1, 3)
    assert pk.counts(((1, 2), (3, 4))).values.tolist() == [[1, 2], [3, 4]]


def test_containers_are_immutable_and_arrays_read_only():
    table = pk.counts([[1, 2], [3, 4]])
    with pytest.raises(TypeError):
        table.samples = ("a", "b")
    with pytest.raises(ValueError):
        table.values[0, 0] = 99
    source = np.array([[1, 2], [3, 4]])
    held = pk.counts(source)
    source[0, 0] = 50
    assert held.values[0, 0] == 1, "the container must not alias a caller's mutable array"


def test_hash_is_content_based_and_label_sensitive():
    a, b = pk.counts([[1, 2], [3, 4]]), pk.counts(np.array([[1, 2], [3, 4]]))
    assert a.hash == b.hash and len(a.hash) == 64
    assert pk.counts([[1, 2], [3, 4]], taxa=["x", "y"]).hash != a.hash
    assert pk.abundance([[1.0, 2.0], [3.0, 4.0]], basis="quantity").hash != a.hash


def test_containers_pickle():
    table = pk.counts([[1, 2], [3, 4]], samples=["a", "b"]).set_positions([1.0, 2.0], name="depth")
    clone = pickle.loads(pickle.dumps(table))
    assert clone.hash == table.hash and clone.positions.values == (1.0, 2.0) and clone.kind == "counts"


def test_count_only_methods_refuse_proportions_with_reason_and_alternative():
    proportions = pk.relative(pk.counts([[10, 5, 1], [3, 3, 3]]))
    with pytest.raises(pk.PalaeoError) as caught:
        pk.rarefy(proportions)
    assert caught.value.code == "requires_counts"
    assert "counts" in str(caught.value).lower() and caught.value.hint
    with pytest.raises(pk.PalaeoError) as caught:
        pk.count_homogeneity(proportions)
    assert caught.value.code == "requires_counts"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.rarefy([[0.2, 0.8]])
    assert caught.value.code == "requires_counts"


def test_nothing_is_silently_coerced():
    for bad in ([[1.5, 2]], [[-1, 2]], [[float("nan"), 2]], [[float("inf"), 2]], [["3", 2]], [[True, 2]]):
        with pytest.raises(pk.PalaeoError):
            pk.counts(bad)
    with pytest.raises(pk.PalaeoError) as caught:
        pk.shannon([[0.5, 0.5]])
    assert caught.value.code == "undeclared_kind"
    assert float(pk.shannon(pk.abundance([[0.5, 0.5]], basis="proportion"))) == pytest.approx(np.log(2))


def test_positions_must_be_strictly_monotonic_and_survive_subsetting():
    table = pk.counts([[1, 2], [3, 4], [5, 6]], samples=["a", "b", "c"], positions=[10.0, 20.0, 35.0])
    assert table.positions.increasing and pk.exclude(table, ["b"], reason="slump").positions.values == (10.0, 35.0)
    assert not pk.counts([[1], [2]], positions=[9.0, 3.0]).positions.increasing
    for bad in ([1.0, 1.0, 2.0], [1.0, 3.0, 2.0], [1.0, float("nan"), 2.0]):
        with pytest.raises(pk.PalaeoError) as caught:
            pk.counts([[1, 2], [3, 4], [5, 6]], positions=bad)
        assert caught.value.code == "order_mismatch"
    named = pk.counts([[1, 2], [3, 4]], metadata={"depth": [5.0, 7.5]}, positions="depth")
    assert named.positions.name == "depth" and named.positions.values == (5.0, 7.5)


def test_preparation_keeps_a_log_with_reasons_and_requires_one():
    table = pk.counts([[1, 2, 0], [0, 0, 0], [5, 6, 1]], samples=["a", "b", "c"], taxa=["x", "y", "z"])
    kept = table.exclude(empty=True, reason="barren").exclude_taxa("z", reason="indeterminate")
    assert kept.attrs["excluded_samples"] == ({"sample_id": "b", "reason": "empty_sample"},)
    assert kept.attrs["excluded_taxa"] == ({"taxon_id": "z", "reason": "indeterminate"},)
    assert [record.operation for record in kept.record.lineage()] == ["counts", "exclude", "exclude_taxa"]
    with pytest.raises(pk.PalaeoError) as caught:
        table.exclude(["a"], reason="")
    assert caught.value.code == "missing_reason"


def test_table_hygiene_warns_once_at_intake_and_not_again_downstream():
    rows = [[1, 2, 3], [4, 5, 6], [7, 8, 9], [9, 9, 9], [1, 2, 3], [4, 5, 6], [7, 8, 9]]
    with pytest.warns(pk.PalaeoWarning, match="repeated_block"):
        table = pk.counts(rows)
    assert [item.code for item in table.warnings] == ["identical_samples", "repeated_block"]
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error", pk.PalaeoWarning)
        result = pk.shannon(table)
    assert [item.code for item in result.warnings] == ["identical_samples", "repeated_block"]


def test_resource_guard_refuses_before_allocating():
    limit = pk.limits()["matrix_bytes"]
    try:
        pk.limits(matrix_bytes=1024)
        with pytest.raises(pk.PalaeoError) as caught:
            pk.distance(pk.counts(np.ones((40, 3), dtype=int)), "euclidean")
        assert caught.value.code == "resource_limit" and "limits(" in caught.value.hint
    finally:
        pk.limits(matrix_bytes=limit)


def test_result_tables_feed_the_next_step_directly():
    table = pk.counts([[9, 1, 0, 2], [5, 5, 1, 0], [0, 2, 8, 3], [1, 1, 8, 4], [3, 0, 2, 9]], samples=list("abcde"))
    scores = pk.pcoa(pk.distance(table, "bray_curtis"), dimensions=2).scores
    declared = pk.measurements(scores)
    assert declared.samples == tuple("abcde") and declared.variables == ("PCo1", "PCo2")
    tree = pk.hclust(pk.distance(declared, "euclidean"), method="average")
    assert tree.operation == "hclust"
    import tempfile
    assert pk.replay(pk.save(tree, tempfile.mkdtemp() + "/bundle")).ok


@pytest.mark.parametrize("build", [pk.counts, pk.occurrences, pk.measurements,
                                    lambda x: pk.abundance(x, basis="quantity")])
def test_masks_and_unspecified_nested_cells_are_refused(build):
    masked = np.ma.array([[1, 999]], mask=[[False, True]])
    with pytest.raises(pk.PalaeoError) as exc:
        build(masked)
    assert exc.value.code == "masked_values"
    with pytest.raises(pk.PalaeoError) as exc:
        build({"s1": {"a": 1, "b": 1}, "s2": {"a": 1}})
    assert exc.value.code == "matrix_alignment"


def test_large_count_totals_are_checked_before_fixed_width_sums():
    for cells in (np.full((1, 2048), 2**52, dtype=np.int64), np.full((2048, 1), 2**52, dtype=np.int64)):
        for make in (lambda: pk.counts(cells),
                     lambda: pk.Counts(cells, range(cells.shape[0]), range(cells.shape[1]))):
            with pytest.raises(pk.PalaeoError) as exc:
                make()
            assert exc.value.code == "count_range"


@pytest.mark.parametrize("make", [
    lambda: pk.Counts(np.array([[2.9, 3.1]]), ("a",), ("x", "y")),
    lambda: pk.Abundance([[0.4, 0.4]], ["a"], ["x", "y"], attrs={"basis": "proportion"}),
    lambda: pk.Occurrences([[2]], ["a"], ["x"]),
    lambda: pk.Measurements([[np.inf]], ["a"], ["x"]),
    lambda: pk.Distance([[0, 2], [1, 0]], list("ab"), list("ab")),
    lambda: pk.Landmarks(np.zeros((1, 3, 2)), ["a"], list("xyz")),
    lambda: pk.Outlines([[0, 0], [1, 0], [2, 0]], ["a"], ["x", "y"], attrs={"lengths": (3,)}),
    lambda: pk.Positions([1, 1]),
])
def test_direct_constructors_enforce_semantic_invariants(make):
    with pytest.raises(pk.PalaeoError):
        make()


def test_read_only_view_cannot_be_mutated_through_its_owner():
    owner = np.array([[3.2, 1.0]])
    view = owner.view()
    view.flags.writeable = False
    value = pk.Measurements(view, ["s"], ["x", "y"])
    owner[0, 0] = 9
    assert value.values[0, 0] == 3.2
    with pytest.raises(ValueError):
        value.values.setflags(write=True)


def test_raup_crick_uses_only_observed_taxa():
    x = np.array([[1, 1, 1, 0], [1, 1, 0, 1]])
    base = pk.distance(x, "raup_crick").values
    padded = pk.distance(np.pad(x, ((0, 0), (0, 50))), "raup_crick").values
    assert base[0, 1] == pytest.approx(1.0)
    np.testing.assert_array_equal(base, padded)
