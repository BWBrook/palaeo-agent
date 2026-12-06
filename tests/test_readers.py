"""Readers and table hygiene: PAST and delimited input, repeated records, the tracked legacy datasets.

Ported from the 0.2 suite's test_delimited_input.py, test_repeated_records.py and test_legacy_data.py.
Dropped as retired machinery: the study DSL tests (run_study, inspect_study, reproduce_study,
including the spaced-name map_taxa study; the label-preservation half is kept below through
read_table and rma), spec-level format/delimiter validation through `run`, and the PERMANOVA format
check (PERMANOVA is ported by another workstream).
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk
from palaeokit._data import repeated_records, repeated_warnings

ROOT = Path(__file__).resolve().parents[1]
DIELASMA = ROOT / "benchmarks/past/legacy-data/dielasma.dat"

TAXA = ["Globigerina bulloides", "Orbulina universa", "Neogloboquadrina incompta"]
ROWS = {"S1": [12, 3, 5], "S2": [4, 9, 1], "S3": [7, 7, 7], "S4": [1, 2, 15]}


def past():
    return "\t".join([".", *TAXA]) + "\n" + "".join("\t".join([s, *map(str, v)]) + "\n" for s, v in ROWS.items())


def delimited(sep):
    return sep.join(["sample", *TAXA]) + "\n" + "".join(sep.join([s, *map(str, v)]) + "\n" for s, v in ROWS.items())


def codes(items):
    return [item.code for item in items]


# ---------------------------------------------------------------------------------------------------------------------
# Delimited and PAST input

def test_community_formats_agree_and_keep_spaced_names(tmp_path):
    (tmp_path / "p.tsv").write_text(past())
    (tmp_path / "t.tsv").write_text(delimited("\t"))
    (tmp_path / "c.csv").write_text(delimited(","))
    reference = pk.read_past(tmp_path / "p.tsv", kind="counts")
    assert list(reference.taxa) == TAXA
    for name, sep in (("t.tsv", "tab"), ("c.csv", "comma")):
        other = pk.read_table(tmp_path / name, kind="counts", delimiter=sep)
        assert other.samples == reference.samples and other.taxa == reference.taxa
        assert pk.distance(other, "bray_curtis").values.tolist() == pk.distance(reference, "bray_curtis").values.tolist()
        for index in (pk.richness, pk.shannon, pk.simpson):
            assert index(other).values.tolist() == index(reference).values.tolist()


def test_delimiter_is_declared_and_missing_is_refused(tmp_path):
    (tmp_path / "c.csv").write_text(delimited(",").replace(",15", ",NA"))
    with pytest.raises(pk.PalaeoError) as caught:
        pk.read_past(tmp_path / "c.csv", kind="counts")
    assert caught.value.code == "invalid_past_header"
    with pytest.raises(pk.PalaeoError) as missing:
        pk.read_table(tmp_path / "c.csv", kind="counts", delimiter="comma")
    assert missing.value.code == "missing_counts"
    (tmp_path / "wrong.csv").write_text(delimited(","))
    with pytest.raises(pk.PalaeoError) as wrong:
        pk.read_table(tmp_path / "wrong.csv", kind="counts", delimiter="tab")
    assert wrong.value.code == "empty_taxa"
    with pytest.raises(pk.PalaeoError) as option:
        pk.read_table(tmp_path / "wrong.csv", kind="counts", delimiter="semicolon")
    assert option.value.code == "invalid_option"


@pytest.mark.parametrize("text,code", [
    ("sample,A,B\n,1,2\nS2,3,5\nS3,6,1\n", "invalid_id"),
    ("sample,,B\nS1,1,2\nS2,3,5\nS3,6,1\n", "invalid_id"),
    ("sample,A,B\nS1,1,2\n,,\nS2,3,5\nS3,6,1\n", "invalid_id"),
    ('sample,A,B\nS1,1,2\nS2,3,5\nS3,6,"1', "invalid_delimited"),
    ("sample,A,B\nS1,1,2\nS2,3,NA\nS3,6,1\n", "missing_counts"),
    ("sample,A,B\nS1,1,2\nS2,3,\nS3,6,1\n", "missing_counts"),
])
def test_delimited_rejects_missing_labels_records_and_malformed_quotes(text, code):
    with pytest.raises(pk.PalaeoError) as error:
        pk.read_table(text.encode(), kind="counts", delimiter="comma")
    assert error.value.code == code


def test_delimited_missing_tokens_do_not_rename_labels():
    text = 'sample,NA," Taxon B "\nNA,1,2\n" S2 ",3,5\nS3,6,1\n'
    table = pk.read_table(text.encode(), kind="counts", delimiter="comma")
    assert list(table.samples) == ["NA", " S2 ", "S3"]
    assert list(table.taxa) == ["NA", " Taxon B "]


def test_delimited_measurements_preserve_spaced_labels():
    text = 'sample,Shell length," Shell width "\nNA,10,5\n" Shell 2 ",20,12\nShell 3,30,20\n'
    table = pk.read_table(text.encode(), kind="measurements", delimiter="comma")
    result = pk.rma("Shell length", " Shell width ", data=table)
    assert list(result.pairs.index) == ["NA", " Shell 2 ", "Shell 3"]
    assert result.n == 3


@pytest.mark.parametrize(("reader", "delimiter"), [("read_past", None), ("read_table", "tab"), ("read_table", "comma")])
@pytest.mark.parametrize("kind", ["counts", "abundance", "occurrences", "measurements"])
def test_duplicate_ids_preserve_originals_and_reserve_suffix_collisions(reader, delimiter, kind):
    source = b".\tx\tx\tx__2\na\t1\t0\t0\na\t0\t1\t0\na__2\t0\t0\t1\n"
    unique = b".\tx\ty\tz\na\t1\t0\t0\nb\t0\t1\t0\nc\t0\t0\t1\n"
    options = {"delimiter": delimiter} if delimiter else {}
    if delimiter == "comma":
        source = source.replace(b"\t", b",")
        unique = unique.replace(b"\t", b",")
    if kind == "abundance":
        options["basis"] = "proportion"
    read = getattr(pk, reader)
    with pytest.raises(pk.PalaeoError) as caught:
        read(source, kind=kind, duplicate_ids="error", **options)
    assert caught.value.code in {"duplicate_id", "duplicate_column_id"}
    with pytest.warns(pk.PalaeoWarning, match="disambiguated_ids"):
        result = read(source, kind=kind, duplicate_ids="disambiguate", **options)
    assert result.samples == ("a", "a__3", "a__2")
    assert result.columns == ("x", "x__3", "x__2")
    assert result.values.tolist() == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    expected = ({"axis": "column", "position": 3, "original": "x", "assigned": "x__3"},
                {"axis": "row", "position": 2, "original": "a", "assigned": "a__3"})
    assert result.attrs["disambiguated_ids"] == expected
    assert next(w for w in result.warnings if w.code == "disambiguated_ids").details["changes"] == expected
    assert result.record.args["duplicate_ids"] == "disambiguate"
    accepted = read(unique, kind=kind, duplicate_ids="error", **options)
    assert accepted.samples == ("a", "b", "c") and accepted.columns == ("x", "y", "z")
    np.testing.assert_array_equal(accepted.values, result.values)


def test_duplicate_header_can_be_selected_explicitly_after_disambiguation():
    source = b"label,x,x,x__2\na,1,2,3\nb,4,5,6\n"
    table = pk.read_table(source, kind="counts", id_column="label", columns=["x__3"], duplicate_ids="disambiguate")
    assert table.columns == ("x__3",) and table.values.tolist() == [[2], [5]]
    assert table.attrs["disambiguated_ids"][0]["position"] == 3


def test_past_rma_header_padding_and_exact_spaced_labels():
    data = b".\tX\tY  \nS1\t10\t5\t \nS2\t20\t12\t \nS3\t30\t20\t \n"
    plain_data = data.replace(b"Y  ", b"Y").replace(b"\t \n", b"\n")
    padded = pk.rma("X", "Y", data=pk.read_past(data, kind="measurements"))
    exact = pk.rma("X", "Y  ", data=pk.read_past(data, kind="measurements"))
    plain = pk.rma("X", "Y", data=pk.read_past(plain_data, kind="measurements"))
    for field in ("slope", "intercept", "correlation", "n"):
        assert exact[field] == plain[field] == padded[field]
    assert codes(exact.warnings) == codes(plain.warnings) == []
    assert [(w.code, w.message) for w in padded.warnings] == [
        ("padded_column_label", "y selector 'Y' uses PAST header label 'Y  ' at data column 2")]


@pytest.mark.parametrize("header,x,y,code", [
    (".\t X\tX \tY", "X", "Y", "ambiguous_column"),
    (".\t X \tY\tZ", " X ", "X", "same_column"),
])
def test_past_padding_never_chooses_ambiguous_or_duplicate_columns(header, x, y, code):
    table = pk.read_past((header + "\nS1\t1\t2\t3\nS2\t4\t5\t6\n").encode(), kind="measurements")
    with pytest.raises(pk.PalaeoError) as error:
        pk.rma(x, y, data=table)
    assert error.value.code == code


@pytest.mark.parametrize("data,code", [
    (b"", "invalid_past_header"),
    (b"X\tY\nS1\t1\t2\n", "invalid_past_header"),
    (b".\tX\tY\nS1\t1\nS2\t1\t2\n", "row_width"),
    (b".\tX\tX\nS1\t1\t2\nS2\t1\t3\n", "duplicate_column_id"),
    (b".\tX\tY\nS1\t1\t2\nS1\t3\t4\n", "duplicate_id"),
    (b".\tX\tY\nS1\t1\tNA\nS2\t3\t4\n", "invalid_numeric"),
    (b".\tX\tY\nS1\t1\t1e400\nS2\t3\t4\n", "invalid_numeric"),
    (".\tX\tY\nS\xe9\t1\t2\nS2\t3\t4\n".encode("latin-1"), "invalid_encoding"),
])
def test_past_measurement_rejections(data, code):
    with pytest.raises(pk.PalaeoError) as error:
        pk.read_past(data, kind="measurements")
    assert error.value.code == code


def test_past_bom_crlf_and_tabs_parse_identically():
    plain = pk.read_past(b".\tX\tY\n1\t1\t3\n2\t2\t5\n", kind="measurements")
    for variant in (b"\xef\xbb\xbf.\tX\tY\r\n1\t1\t3\r\n2\t2\t5\r\n", b". X Y\n1 1 3\n2 2 5\n"):
        other = pk.read_past(variant, kind="measurements")
        assert other.samples == plain.samples and other.variables == plain.variables
        assert other.values.tolist() == plain.values.tolist()


@pytest.mark.parametrize("reader", ["past", "table"])
def test_readers_require_a_declared_kind(reader):
    data = b".\tA\nS1\t1\n" if reader == "past" else b"id,A\nS1,1\n"
    call = pk.read_past if reader == "past" else pk.read_table
    with pytest.raises(pk.PalaeoError) as error:
        call(data, kind="numbers")
    assert error.value.code == "invalid_option"
    with pytest.raises(pk.PalaeoError) as error:
        call(data, kind="abundance")
    assert error.value.code == "invalid_option"


def test_read_table_projects_declared_columns_only():
    text = b"id,a,b,c\nS1,1,2,3\nS2,4,5,6\n"
    table = pk.read_table(text, kind="counts", columns=("c", "a"))
    assert table.taxa == ("c", "a") and table.values.tolist() == [[3, 1], [6, 4]]
    for columns, code in ((("z",), "unknown_column"), (("a", "a"), "duplicate_id")):
        with pytest.raises(pk.PalaeoError) as error:
            pk.read_table(text, kind="counts", columns=columns)
        assert error.value.code == code


# ---------------------------------------------------------------------------------------------------------------------
# Repeated records: the dielasma.dat L2 duplicated block (rows 57-63 repeated as 64-70)

BLOCK = {"first": [str(i) for i in range(57, 64)], "repeat": [str(i) for i in range(64, 71)]}


@pytest.fixture(scope="module")
def dielasma():
    return pk.read_past(DIELASMA, kind="measurements")


def fit(table, locality):
    return pk.rma(f"{locality}/X1", f"{locality}/X2", data=table, transform="none", missing="drop_pairs")


def locality(table, name):
    columns = [table.variables.index(f"{name}/X1"), table.variables.index(f"{name}/X2")]
    return pk.measurements(table.values[:, columns].tolist(), samples=list(table.samples),
                           variables=[f"{name}/X1", f"{name}/X2"], missing="nan")


def test_dielasma_l2_duplicated_block_is_reported_by_rma_without_changing_the_fit(dielasma):
    result = fit(dielasma, "L2")
    block = next(w for w in result.warnings if w.code == "repeated_block")
    assert block.details == BLOCK
    assert result.n == 79 and result.slope == 0.819167040027981


def test_dielasma_l2_pair_table_reports_the_block_in_container_and_check_table(dielasma):
    # Only on the projected L2 pair: the six-column table's records differ in L1, so record-level
    # hygiene on the whole table reports nothing.
    table = locality(dielasma, "L2")
    container = [w for w in table.warnings if w.code == "repeated_block"]
    assert [w.details for w in container] == [BLOCK]
    report = pk.check_table(table)
    assert not report.clean
    assert [w.details for w in report.findings if w.code == "repeated_block"] == [BLOCK]


def test_scattered_coincident_repeats_warn_only_as_repeated_pairs(dielasma):
    assert codes(fit(dielasma, "L3").warnings) == ["repeated_pairs"]
    assert codes(fit(dielasma, "L1").warnings) == []


def test_short_runs_and_overlapping_periodic_runs():
    ids = [str(i) for i in range(8)]
    two = [(1, 1), (2, 2), (3, 5), (1, 1), (2, 2), (4, 4), (5, 9), (6, 1)]
    assert repeated_records(two, ids)[1] == []
    constant = [(1, 1)] * 6
    groups, blocks, omitted = repeated_records(constant, ids[:6])
    assert omitted == 0
    assert groups == [ids[:6]]
    assert {"first": ids[:3], "repeat": ids[3:6]} in blocks
    assert all(len(b["first"]) == len(b["repeat"]) and b["first"][-1] < b["repeat"][0] for b in blocks)


def test_block_warning_identifies_consecutive_retained_records_after_dropping_missing():
    result = pk.rma([1, 2, None, 3, 1, 2, 3], [2, 4, None, 6, 2, 4, 6], sample_ids=list("abcdefg"),
                    transform="none", missing="drop_pairs")
    block = next(w for w in result.warnings if w.code == "repeated_block")
    assert block.details == {"first": ["a", "b", "d"], "repeat": ["e", "f", "g"]}
    assert "consecutive retained records" in block.message
    assert result.n == 6 and result.slope == 2


def test_repetitive_input_bounds_block_payload_and_reports_all_omissions():
    ids = [str(i) for i in range(2048)]
    warnings = repeated_warnings([(i % 2, i % 2) for i in range(2048)], ids, "pairs")
    assert warnings[0]["details"]["groups"] == [ids[::2], ids[1::2]]
    blocks = [w for w in warnings if w["code"] == "repeated_block"]
    assert len(blocks) == 20
    assert blocks[-1]["details"]["omitted_blocks"] == 1001
    assert blocks[-1]["details"]["reported_blocks"] == 20
    assert "1001 additional block pairs omitted" in blocks[-1]["message"]
    for block, offset in zip(blocks, range(4, 44, 2), strict=True):
        assert block["details"]["first"] == ids[:offset]
        assert block["details"]["repeat"] == ids[offset:2 * offset]
    assert len(json.dumps(warnings)) < 50_000


@pytest.mark.parametrize("x,y,options,code", [
    ([1, 2, 3], [2, 4, 6], {"transform": "log10"}, None),
    ([0, 2, 3], [2, 4, 6], {"transform": "log10"}, "nonpositive_log"),
    ([1, 1, 1], [2, 4, 6], {}, "zero_variance"),
    ([1, 2, 3], [5, 5, 5], {}, "zero_variance"),
    ([1, 2, 3, 4], [1, 2, 2, 1], {}, "zero_covariance"),
    ([1, None, 3], [2, 4, 6], {}, "missing_pairs"),
    ([1, None], [2, 4], {"missing": "drop_pairs"}, "insufficient_pairs"),
    ([1, 2], [2, 4, 6], {}, "pair_alignment"),
    ([1, 2, float("inf")], [2, 4, 6], {}, "invalid_numeric"),
    ([1, 2, 3], [2, 4, 6], {"confidence": 0.95}, "invalid_option"),
    ([1, 2, 3], [2, 4, 6], {"transform": "ln"}, "invalid_option"),
])
def test_rma_refusals(x, y, options, code):
    if code is None:
        assert pk.rma(x, y, **options).slope == pytest.approx(1.0)
        return
    with pytest.raises(pk.PalaeoError) as error:
        pk.rma(x, y, **options)
    assert error.value.code == code


# ---------------------------------------------------------------------------------------------------------------------
# Tracked legacy datasets

sys.path.insert(0, str(ROOT / "scripts"))
import fetch_past  # noqa: E402

TRACKED = ["dielasma.dat", "llanvirn.dat"]


def test_tracked_datasets_match_the_recorded_checksums():
    assert fetch_past.ensure(TRACKED, check_only=True) == []


def test_fetched_datasets_match_the_recorded_checksums():
    """Verifies whatever is on disk; the suite never downloads (run scripts/fetch_past.py to fetch)."""
    problems = fetch_past.ensure(check_only=True)
    absent = [problem for problem in problems if "missing" in problem.lower() or "not present" in problem.lower()]
    assert problems == absent, problems
    if absent:
        pytest.skip(f"{len(absent)} legacy PAST datasets not fetched: run scripts/fetch_past.py")
