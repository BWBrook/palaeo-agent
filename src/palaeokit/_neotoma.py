"""Deterministic intake of a saved Neotoma `data/downloads` JSON file into a palaeokit table. No live retrieval."""

import hashlib
import json
import math
import re
from decimal import Decimal
from typing import Literal

from ._data import MAX_EXACT_COUNT, Positions, abundance, counts
from ._errors import Diagnostic, PalaeoError, option
from ._registry import operation
from ._result import freeze

EXTRACTOR_VERSION = 2
TAXON_KEYS = ("taxonid", "element", "elementtype", "ecologicalgroup", "taxongroup")
SAMPLE_FIELDS = ("datasetid", "datasetname", "doi", "siteid", "sitename", "collectionunitid", "handle", "collunittype",
                 "depositionalenvironment", "depth", "thickness", "samplename", "analysisunitname", "geometry_type", "lon",
                 "lat", "site_altitude", "collectionunit_notes", "sample_notes", "dataset_pi", "shares_coordinates_with")
SCOPE = ("Deterministic intake only: units, filters and zero-fill are declared; sample selection, overrides, harmonisation, "
         "closure, imputation and chronology choice remain with the caller")


class _Number(float):
    """A float that remembers its JSON text, so positive values lost in conversion can be refused."""

    text: str

    def __new__(cls, text):
        value = super().__new__(cls, text)
        value.text = text
        return value


def _require(container, key, kind, where):
    if not isinstance(container, dict) or key not in container or not isinstance(container[key], kind) \
            or isinstance(container[key], bool):
        raise PalaeoError("invalid_source", "Saved download lacks a required key or has the wrong type", key=key, where=where)
    return container[key]


def _native(value):
    """Metadata value: None, str, int and float as they are; lists and objects as canonical JSON text."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, _Number):
        return float(value)
    if isinstance(value, (int, float)):
        return value
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _geometry(site):
    raw = site.get("geography")
    if not isinstance(raw, str):
        return None, None, None
    try:
        geometry = json.loads(raw)
    except json.JSONDecodeError:
        return None, None, None
    kind = geometry.get("type") if isinstance(geometry, dict) else None
    coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
    if kind == "Point" and isinstance(coordinates, list) and len(coordinates) >= 2:
        return kind, _native(coordinates[0]), _native(coordinates[1])
    return _native(kind), None, None


def _value(datum, units, sample_id, label):
    value = datum["value"]
    if units == "NISP":
        if type(value) is not int or not 0 <= value <= MAX_EXACT_COUNT:
            raise PalaeoError("invalid_count", "NISP values must be integers from zero to 2**53 - 1", sample_id=sample_id, label=label)
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PalaeoError("invalid_abundance", "Percent values must be JSON numbers", sample_id=sample_id, label=label)
    try:
        exact = Decimal(value.text) if isinstance(value, _Number) else Decimal(value)
        number = float(value) if isinstance(value, _Number) else float(exact)
        valid = exact.is_finite() and exact >= 0 and math.isfinite(number) and not (exact > 0 and number == 0)
    except (OverflowError, ValueError, ArithmeticError):
        valid = False
    if not valid:
        raise PalaeoError("invalid_abundance", "Percent values must be finite, nonnegative and representable in float64; a "
                          "positive value may not underflow to zero", sample_id=sample_id, label=label)
    return float(value)


def _names(values, name):
    items = list(values) if isinstance(values, (list, tuple)) else None
    if not items or any(not isinstance(item, str) for item in items) or len(set(items)) != len(items):
        raise PalaeoError("invalid_specification", f"{name} must be a non-empty list of distinct strings; it is never defaulted",
                          field=name)
    return items


def _specification(datasets, units, elements, ecological_groups, absent_taxa, row_order, positions, chronology, source_sha256):
    option(units, ("NISP", "percent"), "units")
    option(absent_taxa, ("zero",), "absent_taxa")
    option(row_order, ("source", "depth"), "row_order")
    option(positions, ("none", "depth", "age"), "positions")
    if datasets != "all":
        items = list(datasets) if isinstance(datasets, (list, tuple)) else None
        if (not items or any(type(item) is not int for item in items) or len(set(items)) != len(items)):
            raise PalaeoError("invalid_specification", "datasets must be 'all' or a non-empty list of distinct integer dataset IDs",
                              field="datasets")
        datasets = items
    if positions == "age":
        if type(chronology) is not int:
            raise PalaeoError("invalid_specification", "positions='age' needs chronology=<chronologyid>; no chronology is "
                              "chosen for you", field="chronology")
    elif chronology is not None:
        raise PalaeoError("invalid_specification", "chronology is used only with positions='age'", field="chronology")
    if source_sha256 is not None and (not isinstance(source_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", source_sha256)):
        raise PalaeoError("invalid_specification", "source_sha256 must be 64 lowercase hexadecimal characters", field="source_sha256")
    return {"datasets": datasets, "units": units, "elements": _names(elements, "elements"),
            "ecological_groups": _names(ecological_groups, "ecological_groups"), "absent_taxa": absent_taxa,
            "row_order": row_order, "positions": positions, "chronology": chronology}


def _datasets(document, wanted):
    records = _require(document, "data", list, "top")
    found, seen = [], set()
    for index, record in enumerate(records):
        site = _require(record, "site", dict, f"data[{index}]")
        for key, kind in (("siteid", int), ("sitename", str)):
            _require(site, key, kind, f"data[{index}].site")
        unit = _require(site, "collectionunit", dict, f"data[{index}].site")
        _require(unit, "collectionunitid", int, f"data[{index}].collectionunit")
        dataset = _require(unit, "dataset", dict, f"data[{index}].collectionunit")
        dataset_id = _require(dataset, "datasetid", int, f"data[{index}].dataset")
        _require(dataset, "samples", list, f"dataset {dataset_id}")
        if dataset_id in seen:
            raise PalaeoError("duplicate_dataset", "A dataset ID appears twice in the download", datasetid=dataset_id)
        seen.add(dataset_id)
        found.append((site, unit, dataset))
    if wanted != "all":
        unknown = sorted(set(wanted) - seen)
        if unknown:
            raise PalaeoError("unknown_dataset", "Declared datasets are absent from the download", datasets=unknown)
        found = [item for item in found if item[2]["datasetid"] in set(wanted)]
    return records, found


def _check_datum(datum, where, sample_id):
    label = _require(datum, "variablename", str, where)
    if not label.strip():
        raise PalaeoError("invalid_source", "Blank variablename", where=where)
    for key in ("units", "element", "ecologicalgroup"):
        _require(datum, key, str, where)
    _require(datum, "taxonid", int, where)
    if "value" not in datum:
        raise PalaeoError("invalid_source", "Datum lacks a required key", key="value", where=where)
    for key in ("elementtype", "taxongroup"):
        if datum.get(key) is not None and not isinstance(datum[key], str):
            raise PalaeoError("invalid_source", "Nullable taxon field must be a string or null", key=key, where=where)
    if any(ord(char) < 32 or char == "\x7f" for char in label):
        raise PalaeoError("unsupported_label", "Taxon labels with control characters (tab, newline) cannot pass through "
                          "palaeokit tables", label=label, sample_id=sample_id)
    return label


def _extract(data, spec):
    """Rows, labels, taxa identities, the per-file tallies and the parsed document, from source bytes."""
    try:
        document = json.loads(bytes(data).decode("utf-8"), parse_float=_Number)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PalaeoError("invalid_source", "Saved download is not UTF-8 JSON") from exc
    records, datasets = _datasets(document, spec["datasets"])
    rows, sample_ids, taxa, dropped = [], set(), {}, {}
    data_seen = data_kept = 0
    elements, groups = set(spec["elements"]), set(spec["ecological_groups"])
    for site, unit, dataset in datasets:
        samples = []
        for sample in dataset["samples"]:
            sample_id = str(_require(sample, "sampleid", int, f"dataset {dataset['datasetid']}"))
            _require(sample, "datum", list, f"sample {sample_id}")
            _require(sample, "ages", list, f"sample {sample_id}")
            if sample_id in sample_ids:
                raise PalaeoError("duplicate_sample", "A sample ID repeats", sample_id=sample_id)
            sample_ids.add(sample_id)
            values = {}
            for datum in sample["datum"]:
                label = _check_datum(datum, f"sample {sample_id}", sample_id)
                data_seen += 1
                if datum["element"] not in elements or datum["ecologicalgroup"] not in groups:
                    key = (str(datum["element"]), str(datum["ecologicalgroup"]), str(datum["units"]))
                    dropped[key] = dropped.get(key, 0) + 1
                    continue
                if datum["units"] != spec["units"]:
                    raise PalaeoError("mixed_units", "A kept datum has other units than declared", declared=spec["units"],
                                      found=datum["units"], sample_id=sample_id, datasetid=dataset["datasetid"], label=label)
                if label in values:
                    raise PalaeoError("repeated_label", "One sample has two kept data with the same label",
                                      sample_id=sample_id, label=label)
                identity = tuple(datum.get(key) for key in TAXON_KEYS)
                if taxa.setdefault(label, identity) != identity:
                    raise PalaeoError("label_collision", "One label maps to more than one taxon identity; harmonise later "
                                      "with map_taxa", label=label, identities=[list(taxa[label]), list(identity)])
                values[label] = _value(datum, spec["units"], sample_id, label)
                data_kept += 1
            samples.append((sample, values))
        if spec["row_order"] == "depth":
            depths = [s.get("depth") for s, _ in samples]
            if (any(isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d) for d in depths)
                    or len(set(depths)) != len(depths)):
                raise PalaeoError("depth_order", "Depth ordering needs a distinct finite numeric depth for every sample",
                                  datasetid=dataset["datasetid"])
            samples.sort(key=lambda item: item[0]["depth"])
        rows.extend((site, unit, dataset, sample, values) for sample, values in samples)
    if not data_kept:
        raise PalaeoError("empty_selection", "No kept datum remains after the declared filters")
    tallies = {"datasets_in_source": len(records), "datasets_selected": [d["datasetid"] for _, _, d in datasets],
               "data_seen": data_seen, "data_kept": data_kept,
               "dropped": [{"element": e, "ecologicalgroup": g, "units": u, "n": n} for (e, g, u), n in sorted(dropped.items())]}
    return rows, sorted(taxa), taxa, tallies


def _metadata(rows):
    points = {}
    for site, *_ in rows:
        kind, lon, lat = _geometry(site)
        if kind == "Point":
            points.setdefault((lon, lat), set()).add(site["sitename"])
    columns = {name: [] for name in SAMPLE_FIELDS}
    for site, unit, dataset, sample, _ in rows:
        kind, lon, lat = _geometry(site)
        shared = sorted(points.get((lon, lat), set()) - {site["sitename"]}) if kind == "Point" else []
        values = (dataset["datasetid"], dataset.get("datasetname"), dataset.get("doi"), site["siteid"], site["sitename"],
                  unit["collectionunitid"], unit.get("handle"), unit.get("collunittype"), unit.get("depositionalenvironment"),
                  sample.get("depth"), sample.get("thickness"), sample.get("samplename"), sample.get("analysisunitname"),
                  kind, lon, lat, site.get("altitude"), unit.get("notes"), sample.get("samplenotes"), dataset.get("datasetpi"),
                  "; ".join(shared) or None)
        for name, value in zip(SAMPLE_FIELDS, values):
            columns[name].append(_native(value))
    return columns


def _ages(rows):
    out, keys = [], set()
    for _, unit, _, sample, _ in rows:
        sample_id = str(sample["sampleid"])
        default = unit.get("defaultchronology")
        for age in sample["ages"]:
            chronology = _require(age, "chronologyid", int, f"sample {sample_id} ages")
            if (sample_id, chronology) in keys:
                raise PalaeoError("duplicate_age", "A sample has two ages for one chronology", sample_id=sample_id,
                                  chronologyid=chronology)
            keys.add((sample_id, chronology))
            out.append({"sample_id": sample_id, "chronologyid": chronology,
                        **{key: _native(age.get(key)) for key in ("chronologyname", "agetype", "age", "ageolder", "ageyounger")},
                        "is_default_chronology": default is not None and chronology == default})
    return out


def _positions(rows, ages, spec):
    if spec["positions"] == "none":
        return None
    ids = [str(sample["sampleid"]) for *_, sample, _ in rows]
    if spec["positions"] == "depth":
        values, name, unit = [sample.get("depth") for *_, sample, _ in rows], "depth", None
    else:
        chosen = {row["sample_id"]: row for row in ages if row["chronologyid"] == spec["chronology"]}
        missing = [sample_id for sample_id in ids if sample_id not in chosen]
        if missing:
            raise PalaeoError("missing_position", f"Samples have no age in chronology {spec['chronology']}",
                              samples=missing[:20], chronologyid=spec["chronology"])
        values = [chosen[sample_id]["age"] for sample_id in ids]
        kinds = {chosen[sample_id]["agetype"] for sample_id in ids}
        name, unit = "age", kinds.pop() if len(kinds) == 1 else None
    bad = [sample_id for sample_id, value in zip(ids, values)
           if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)]
    if bad:
        raise PalaeoError("missing_position", f"Samples lack a finite numeric {name}", samples=bad[:20])
    try:
        return Positions(values, name, unit)
    except PalaeoError as exc:
        raise PalaeoError("order_mismatch", f"Archived {name}s are not strictly monotonic in table order, so they cannot be "
                          "attached as positions", hint="Select one sequence (datasets=[id]) with row_order='depth', or keep "
                          "positions='none'; depth is always kept in metadata.", position=name) from exc


@operation(domain="data", summary="Extract a counts or abundance table from a saved Neotoma download JSON (no live retrieval)",
           files=("source",),
           keywords=("neotoma", "pollen", "download", "json", "import", "load", "fossil", "core", "nisp", "percent",
                     "chronology", "age", "depth", "intake"),
           conventions=("units='NISP' gives Counts; units='percent' gives Abundance(basis='quantity') because a filtered "
                        "subset of Neotoma percentages does not sum to 100 and the archived pollen sum is not in the download",
                        "taxa are the source variablename labels sorted by code point; absent_taxa='zero' declares that a "
                        "taxon missing from a sample's kept data is zero",
                        "row_order='source' keeps file order; 'depth' sorts samples by archived depth within each dataset",
                        "positions are attached only when declared and strictly monotonic; positions='age' uses only the "
                        "chronology the caller names",
                        "values are never rescaled or converted; NISP must be exact integers and percent values finite and "
                        "representable in float64 (parsed from their JSON text)"),
           variants=("units", "row_order", "positions"))
def neotoma_extract(source, *, datasets: Literal["all"] | list[int], units: Literal["NISP", "percent"], elements: list[str],
                    ecological_groups: list[str], absent_taxa: Literal["zero"], row_order: Literal["source", "depth"],
                    positions: Literal["none", "depth", "age"] = "none", chronology: int | None = None,
                    source_sha256: str | None = None):
    """Build a sample-by-taxon table from a saved Neotoma `data/downloads` JSON file.

    `source` is a path or the file's bytes; nothing is fetched. Every interpretive choice is declared:
    `datasets` ("all" or dataset IDs; units validate the selection and never filter it), `units`
    ("NISP" gives a Counts table, "percent" an Abundance table on basis "quantity"), the exact
    `elements` and `ecological_groups` to keep, `absent_taxa="zero"` (Neotoma omits zero cells), and
    `row_order` ("source" or "depth" within each dataset). `positions="depth"` or `"age"` (with the
    `chronology` ID you choose) attaches strictly monotonic positions; a multi-site table cannot have
    them. `source_sha256`, when given, must match the bytes (the record always stores the input hash).

    Samples are rows named by Neotoma `sampleid`; site, dataset and sample fields are metadata (lists
    and objects as canonical JSON text). `attrs` holds the extraction record (`extraction`: selection,
    counts seen and kept, dropped-datum tallies, all-zero samples), every archived age (`ages`) and the
    taxon identities (`taxa`). A sample whose kept data are all absent stays as an all-zero row, with a
    warning; analyses that divide by totals refuse it until you exclude it. Refusal codes include
    `source_hash`, `invalid_source`, `unknown_dataset`, `duplicate_dataset`, `duplicate_sample`,
    `repeated_label`, `label_collision`, `mixed_units`, `invalid_count`, `invalid_abundance`,
    `depth_order`, `unsupported_label`, `duplicate_age` and `empty_selection`.

    >>> import json, palaeokit as pk
    >>> datum = {"variablename": "Pinus", "value": 5, "units": "NISP", "element": "pollen",
    ...          "ecologicalgroup": "TRSH", "taxonid": 1}
    >>> site = {"siteid": 1, "sitename": "A", "collectionunit": {"collectionunitid": 2, "dataset": {
    ...     "datasetid": 3, "samples": [{"sampleid": 4, "depth": 10, "datum": [datum], "ages": []}]}}}
    >>> c = pk.neotoma_extract(json.dumps({"data": [{"site": site}]}).encode(), datasets="all", units="NISP",
    ...                        elements=["pollen"], ecological_groups=["TRSH"], absent_taxa="zero", row_order="source")
    >>> c.samples, c.taxa, c.values.tolist()
    (('4',), ('Pinus',), [[5]])
    """
    spec = _specification(datasets, units, elements, ecological_groups, absent_taxa, row_order, positions, chronology,
                          source_sha256)
    data = source.encode() if isinstance(source, str) else source
    if not isinstance(data, (bytes, bytearray)):
        raise PalaeoError("invalid_call", "source must be a path or the bytes of a saved Neotoma download")
    digest = hashlib.sha256(data).hexdigest()
    if source_sha256 is not None and digest != source_sha256:
        raise PalaeoError("source_hash", "Source bytes do not match the declared SHA-256", declared=source_sha256, actual=digest)
    rows, labels, taxa, tallies = _extract(data, spec)
    ids = [str(sample["sampleid"]) for *_, sample, _ in rows]
    values = [[row[4].get(label, 0) for label in labels] for row in rows]
    ages = _ages(rows)
    where = _positions(rows, ages, spec)
    metadata = _metadata(rows)
    all_zero = [sample_id for sample_id, row in zip(ids, rows) if not any(v > 0 for v in row[4].values())]
    positive = {label: sum(1 for row in rows if row[4].get(label, 0) > 0) for label in labels}
    taxa_rows = [{"label": label, **dict(zip(TAXON_KEYS, taxa[label])), "units": units, "n_samples_positive": positive[label]}
                 for label in labels]
    kind = "counts" if units == "NISP" else "abundance"
    extraction = {"extractor": "neotoma_extract", "extractor_version": EXTRACTOR_VERSION, "specification": spec,
                  "source_sha256": digest, "kind": kind, **tallies, "n_samples": len(ids), "n_labels": len(labels),
                  "n_age_rows": len(ages), "all_zero_samples": all_zero, "scope": SCOPE}
    if units == "NISP":
        table = counts.operation.kernel(values, ids, labels, metadata=metadata, positions=where)
    else:
        table = abundance.operation.kernel(values, ids, labels, basis="quantity", metadata=metadata, positions=where)
    warnings = list(table.warnings)
    if all_zero:
        warnings.append(Diagnostic("all_zero_samples", f"{len(all_zero)} samples have no kept datum and are all-zero rows; "
                                   "exclude them explicitly before analyses that divide by sample totals",
                                   {"samples": all_zero}))
    attrs = {**table.attrs, "source": "neotoma", "source_units": units, "extraction": extraction, "ages": ages,
             "taxa": taxa_rows}
    return table._with(attrs=freeze(attrs), warnings=tuple(Diagnostic.of(item) for item in warnings), _digest=None)
