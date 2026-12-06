"""neotoma_extract: the legacy intake tests ported to the container API (bundle, inspection, CLI and MCP tests retired)."""

import copy
import csv
import hashlib
import json
from pathlib import Path

import pytest

import palaeokit as pk

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/neotoma/synthetic-download.json"
SURFACE = ROOT / "analyses/tas-surface/source/neotoma-tas-surface-download.json"
SELINA = ROOT / "analyses/lake-selina/source/neotoma-52767-download.json"
SURFACE_IDS = [74429, 75430, 74914, 74643, 74779, 74795, 74778, 74764, 74160, 74142, 74304, 74699, 74569, 74618,
               74701, 74780, 73988, 74777, 74303, 74141, 75423, 74644, 74798, 74766, 75421]
SPEC = {"datasets": [1, 2], "units": "NISP", "elements": ["pollen"], "ecological_groups": ["TRSH", "UPHE"],
        "absent_taxa": "zero", "row_order": "source"}


def _download():
    return json.loads(FIXTURE.read_text())


def _datum(label, value, units="NISP", element="pollen", group="TRSH", taxonid=1, **extra):
    return {"variablename": label, "value": value, "units": units, "element": element, "ecologicalgroup": group,
            "taxonid": taxonid, "elementtype": element, "taxongroup": "Vascular plants", **extra}


def _extract(document=None, raw=None, **changes):
    data = raw.encode() if raw is not None else json.dumps(document or _download()).encode()
    return pk.neotoma_extract(data, **{**SPEC, **changes})


def _samples(d, index):
    return d["data"][index]["site"]["collectionunit"]["dataset"]["samples"]


def _mutate(change):
    document = _download()
    change(document)
    return document


def test_reads_a_path_and_records_the_source_hash():
    digest = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    c = pk.neotoma_extract(str(FIXTURE), **SPEC, source_sha256=digest)
    assert c.attrs["extraction"]["source_sha256"] == digest
    assert c.record.inputs["source"] == digest
    assert c.values.tolist() == [[5, 3], [2, 0], [0, 0], [0, 7]]


def test_synthetic_extraction_fills_zeros_keeps_ids_and_encodes_metadata():
    c = _extract()
    assert isinstance(c, pk.Counts) and c.attrs["extraction"]["all_zero_samples"] == ("13",)
    assert c.samples == ("12", "11", "13", "21") and c.taxa == ("Pinus", "Poaceae")
    assert c.meta("thickness")[0] is None and c.meta("samplename")[0] is None
    assert c.meta("doi")[0] == '["10.1/1"]' and c.meta("dataset_pi")[0] == '[{"contactid":9,"contactname":"PI, A"}]'
    assert (c.meta("geometry_type")[0], c.meta("lon")[0], c.meta("lat")[0]) == ("Point", 146.5, -42.1)
    assert c.meta("shares_coordinates_with") == ("Beta", "Beta", "Beta", "Alpha")
    ages = c.attrs["ages"]
    assert [(a["sample_id"], a["chronologyid"], a["is_default_chronology"], a["ageyounger"]) for a in ages] == [
        ("12", 10, True, None), ("12", 11, False, None), ("11", 10, True, None), ("13", 10, True, None)]
    assert ages[0]["ageolder"] == 250
    assert [(t["label"], t["taxonid"], t["ecologicalgroup"], t["n_samples_positive"]) for t in c.attrs["taxa"]] == [
        ("Pinus", 1, "TRSH", 2), ("Poaceae", 2, "UPHE", 2)]
    assert c.attrs["extraction"]["dropped"] == ({"element": "spore", "ecologicalgroup": "VACR", "units": "NISP", "n": 2},)
    assert "all_zero_samples" in [w.code for w in c.warnings]


def test_depth_order_and_polygon_geometry():
    assert _extract(row_order="depth").samples == ("11", "12", "13", "21")
    poly = _extract(datasets=[3], units="percent")
    assert (poly.meta("geometry_type")[0], poly.meta("lon")[0], poly.meta("lat")[0]) == ("Polygon", None, None)
    assert isinstance(poly, pk.Abundance) and poly.basis == "quantity" and poly.attrs["source_units"] == "percent"


def test_positions_are_attached_only_when_declared_and_monotonic():
    depth = _extract(datasets=[1], row_order="depth", positions="depth")
    assert depth.positions.values == (10.0, 20.0, 30.0)
    age = _extract(datasets=[1], row_order="depth", positions="age", chronology=10)
    assert (age.positions.name, age.positions.unit, age.positions.values) == ("age", "cal BP", (100.0, 200.0, 300.0))
    assert _extract().positions is None
    with pytest.raises(pk.PalaeoError) as error:
        _extract(row_order="depth", positions="depth")
    assert error.value.code == "order_mismatch"


def test_extraction_is_deterministic_and_feeds_analyses():
    first, second = _extract(row_order="depth"), _extract(row_order="depth")
    assert first.hash == second.hash and first.record.id == second.record.id
    with pytest.raises(pk.PalaeoError) as error:
        pk.shannon(first)
    assert error.value.code == "empty_samples"
    kept = first.exclude(empty=True, reason="no kept pollen")
    assert pk.shannon(kept).values.shape == (3,)


@pytest.mark.parametrize("change,specchanges,code", [
    (lambda d: None, {"datasets": "all"}, "mixed_units"),
    (lambda d: None, {"datasets": [1, 9]}, "unknown_dataset"),
    (lambda d: d["data"].append(copy.deepcopy(d["data"][1])), {}, "duplicate_dataset"),
    (lambda d: _samples(d, 1)[0].update(sampleid=12), {}, "duplicate_sample"),
    (lambda d: _samples(d, 0)[0]["datum"].append(_datum("Pinus", 1)), {}, "repeated_label"),
    (lambda d: _samples(d, 1)[0]["datum"].append(_datum("Pinus", 1, taxonid=7)), {}, "label_collision"),
    (lambda d: _samples(d, 1)[0]["datum"].append(_datum("Pinus", 1, elementtype="stomate")), {}, "label_collision"),
    (lambda d: _samples(d, 0)[1]["datum"][0].update(value=2.5), {}, "invalid_count"),
    (lambda d: _samples(d, 0)[1]["datum"][0].update(value=-1), {}, "invalid_count"),
    (lambda d: _samples(d, 2)[0]["datum"][0].update(value=-1.0), {"datasets": [3], "units": "percent"}, "invalid_abundance"),
    (lambda d: _samples(d, 0)[1].update(depth=20), {"row_order": "depth"}, "depth_order"),
    (lambda d: _samples(d, 0)[1].update(depth=None), {"row_order": "depth"}, "depth_order"),
    (lambda d: _samples(d, 0)[1]["ages"].append({"chronologyid": 10, "age": 1}), {}, "duplicate_age"),
    (lambda d: None, {"ecological_groups": ["AQVP"]}, "empty_selection"),
    (lambda d: _samples(d, 0)[0].pop("ages"), {}, "invalid_source"),
    (lambda d: _samples(d, 0)[0]["datum"][0].pop("units"), {}, "invalid_source"),
    (lambda d: d["data"][0]["site"].pop("collectionunit"), {}, "invalid_source"),
])
def test_refusals(change, specchanges, code):
    with pytest.raises(pk.PalaeoError) as error:
        _extract(_mutate(change), **specchanges)
    assert error.value.code == code


def test_infinite_depth_refused_through_raw_json():
    text = json.dumps(_download()).replace('"depth": 10,', '"depth": Infinity,', 1)
    with pytest.raises(pk.PalaeoError) as error:
        _extract(raw=text, row_order="depth")
    assert error.value.code == "depth_order"


def test_source_hash_and_non_json_refusals():
    with pytest.raises(pk.PalaeoError) as error:
        _extract(source_sha256="0" * 64)
    assert error.value.code == "source_hash"
    with pytest.raises(pk.PalaeoError) as error:
        pk.neotoma_extract(b"not json", **SPEC)
    assert error.value.code == "invalid_source"


@pytest.mark.parametrize("token", ["1e-400", "1e400", "1" + "0" * 400])
def test_percent_values_lost_or_overflowing_in_conversion_are_refused(token):
    text = json.dumps(_download()).replace('"value": 1.5', f'"value": {token}')
    assert token in text
    with pytest.raises(pk.PalaeoError) as error:
        _extract(raw=text, datasets=[3], units="percent")
    assert error.value.code == "invalid_abundance"


def test_tiny_but_representable_percent_is_kept_exactly():
    text = json.dumps(_download()).replace('"value": 1.5', '"value": 1e-300')
    assert _extract(raw=text, datasets=[3], units="percent").values[0, 0] == 1e-300


def test_nisp_beyond_exact_float_range_is_refused():
    with pytest.raises(pk.PalaeoError) as error:
        _extract(_mutate(lambda d: _samples(d, 0)[1]["datum"][0].update(value=2**53)))
    assert error.value.code == "invalid_count"


def test_quoted_label_is_kept_as_a_distinct_taxon():
    document = _mutate(lambda d: _samples(d, 0)[1]["datum"][0].update(variablename='"Pinus"', taxonid=8))
    c = _extract(document)
    assert c.taxa == ('"Pinus"', "Pinus", "Poaceae")
    assert '"Pinus"' in [t["label"] for t in c.attrs["taxa"]]


@pytest.mark.parametrize("label", ["Pi\tnus", "Pi\nnus", "Pi\rnus"])
def test_control_characters_in_labels_are_refused(label):
    with pytest.raises(pk.PalaeoError) as error:
        _extract(_mutate(lambda d: _samples(d, 0)[1]["datum"][0].update(variablename=label)))
    assert error.value.code == "unsupported_label"


@pytest.mark.parametrize("field,value", [("element", []), ("ecologicalgroup", {}), ("taxonid", {"bad": 1}),
                                         ("taxonid", True), ("units", None), ("elementtype", 5), ("taxongroup", [])])
def test_required_and_nullable_datum_types_are_checked(field, value):
    with pytest.raises(pk.PalaeoError) as error:
        _extract(_mutate(lambda d: _samples(d, 0)[1]["datum"][0].update({field: value})))
    assert error.value.code == "invalid_source"


@pytest.mark.parametrize("value", [None, {}, [], "1.5", True])
def test_nonnumeric_percent_values_are_refused(value):
    with pytest.raises(pk.PalaeoError) as error:
        _extract(_mutate(lambda d: _samples(d, 2)[0]["datum"][0].update(value=value)), datasets=[3], units="percent")
    assert error.value.code == "invalid_abundance"


@pytest.mark.parametrize("value", [None, {}, [], "5", True, 2.0])
def test_nonnumeric_nisp_values_are_refused(value):
    with pytest.raises(pk.PalaeoError) as error:
        _extract(_mutate(lambda d: _samples(d, 0)[1]["datum"][0].update(value=value)))
    assert error.value.code == "invalid_count"


def _rows(path):
    return list(csv.DictReader(open(path, encoding="utf-8")))


@pytest.mark.skipif(not SURFACE.is_file(), reason="Tasmanian surface download not present")
def test_surface_download_matches_the_application_table_by_identity():
    spec = {"datasets": SURFACE_IDS, "units": "percent", "elements": ["pollen", "pollen/spore", "spore"],
            "ecological_groups": ["TRSH", "UPHE"], "absent_taxa": "zero", "row_order": "source"}
    c = pk.neotoma_extract(str(SURFACE), **spec)
    assert c.shape == (61, 92) and len(c.attrs["ages"]) == 61
    lines = (ROOT / "analyses/tas-surface/data/percent.tsv").read_text().splitlines()
    header = lines[0].split("\t")[1:]
    previous = {line.split("\t")[0]: dict(zip(header, map(float, line.split("\t")[1:]))) for line in lines[1:]}
    assert set(previous) == set(c.samples) and set(header) == set(c.taxa)
    assert all(c.values[i, j] == previous[s][t] for i, s in enumerate(c.samples) for j, t in enumerate(c.taxa))
    with pytest.raises(pk.PalaeoError) as error:
        pk.neotoma_extract(str(SURFACE), **dict(spec, datasets="all"))
    assert error.value.code == "mixed_units"


@pytest.mark.skipif(not SELINA.is_file(), reason="Lake Selina download not present")
def test_selina_download_reproduces_the_count_table_and_ages():
    c = pk.neotoma_extract(str(SELINA), datasets="all", units="NISP", elements=["pollen"], ecological_groups=["TRSH", "UPHE"],
                           absent_taxa="zero", row_order="depth", positions="age", chronology=37590)
    lines = (ROOT / "analyses/lake-selina/data/counts.tsv").read_text().splitlines()
    header = lines[0].split("\t")
    assert list(c.taxa) == header[1:]
    assert [line.split("\t")[0] for line in lines[1:]] == list(c.samples)
    assert c.values.tolist() == [[int(v) for v in line.split("\t")[1:]] for line in lines[1:]]
    ages = c.attrs["ages"]
    assert len(ages) == 144 and sum(a["is_default_chronology"] for a in ages) == 72
    by = {(a["sample_id"], a["chronologyid"]): a["age"] for a in ages}
    levels = _rows(ROOT / "analyses/lake-selina/data/levels.csv")
    assert all(repr(by[(lv["sample_id"], 37590)]) == lv["age_ippd2"] and repr(by[(lv["sample_id"], 37589)]) == lv["age_ippd1"]
               for lv in levels)
    assert set(c.meta("geometry_type")) == {"Polygon"}
    assert c.positions.name == "age" and len(c.positions) == 72
