import math
import re

import palaeokit as pk
from palaeokit._io import read_metadata_csv

from . import metadata_rows

# The 0.2 specification accepted only plain decimal tokens in the position column and required them to
# increase strictly in table order; palaeokit's Positions also accepts strictly decreasing values.
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def _positions(table, column):
    if table.metadata is None or column not in table.metadata:
        raise pk.PalaeoError("missing_position_column", "Position column is missing", position_column=column)
    positions = []
    for name, token in zip(table.samples, table.metadata[column]):
        token = str(token).strip()
        value = float(token) if NUMBER.fullmatch(token) else math.nan
        if not math.isfinite(value):
            raise pk.PalaeoError("order_mismatch", "Positions must be finite decimal numbers", sample_id=name)
        positions.append(value)
    if any(not b > a for a, b in zip(positions, positions[1:])):
        raise pk.PalaeoError("order_mismatch", "Positions must strictly increase in table order")
    return positions


def run(spec, inputs):
    kind = "counts" if spec["value_type"] == "count" else "abundance"
    extra = {"basis": "quantity"} if kind == "abundance" else {}
    metadata = read_metadata_csv(inputs["metadata"])
    if spec["format"] == "delimited":
        full = pk.read_table(inputs["input"], kind=kind, delimiter=spec["delimiter"], orientation=spec["orientation"],
                             metadata=metadata, **extra)
    else:
        full = pk.read_past(inputs["input"], kind=kind, orientation=spec["orientation"], metadata=metadata, **extra)
    table, excluded = full, []
    if pk.check_table(full).empty_samples:
        if spec["empty_samples"] != "drop":
            raise pk.PalaeoError("empty_samples", "Empty samples require an explicit drop policy")
        table = pk.exclude(full, empty=True, reason="empty_sample")
        excluded = [dict(item) for item in table.attrs["excluded_samples"]]
    n = len(table.samples)
    if 3 <= n <= 2000 and n * len(table.taxa) <= 500_000:  # the 0.2 order: size refusals before position checks
        table = pk.set_positions(table, _positions(table, spec["position_column"]), name=spec["position_column"])
    return _result(spec, full, table, excluded, pk.coniss(table, transform=spec["transform"]))


def _rows(table, key):
    return [{key: int(label), **row} for label, row in ((label, table.row(label)) for label in table.index)]


def _result(spec, full, table, excluded, result):
    merges = _rows(result.merges, "step")
    for item in merges:
        if item["runner_up_cost"] is None or item["runner_up_cost"] != item["runner_up_cost"]:
            item["runner_up_cost"] = None
    count = spec["value_type"] == "count"
    return {"value_type": spec["value_type"], "orientation": spec["orientation"], "empty_samples": spec["empty_samples"],
            "position_column": spec["position_column"], "n": result.n, "n_input": len(full.samples),
            "n_taxa": result.n_taxa, "input_sample_ids": list(full.samples), "sample_ids": list(result.samples),
            "taxon_ids": list(result.taxa),
            "retained_counts" if count else "retained_values": table.values.astype(float).tolist(),
            "metadata": metadata_rows(table), "excluded": excluded, "positions": result.positions.tolist(),
            "merges": merges, "boundaries": _rows(result.boundaries, "boundary"),
            "total_dispersion": result.total_dispersion, "broken_stick": _rows(result.broken_stick, "rank"),
            "retention": {**result.retention, "later_exceedances": list(result.retention["later_exceedances"])},
            "zones": _rows(result.zones, "label"),
            "warnings": [{"code": item.code} for item in result.warnings]}
