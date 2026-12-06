import numpy as np

import palaeokit as pk
from palaeokit._io import read_metadata_csv

from . import metadata_rows


def read(spec, inputs):
    kind = "counts" if spec.get("value_type", "count") == "count" else "abundance"
    extra = {"basis": "quantity"} if kind == "abundance" else {}
    metadata = None if inputs.get("metadata") is None else read_metadata_csv(inputs["metadata"])
    if spec["format"] == "delimited":
        return pk.read_table(inputs["input"], kind=kind, delimiter=spec["delimiter"], orientation=spec["orientation"],
                             metadata=metadata, **extra)
    return pk.read_past(inputs["input"], kind=kind, orientation=spec["orientation"], metadata=metadata, **extra)


def prepare(spec, inputs):
    table = read(spec, inputs)
    excluded = []
    if spec.get("empty_samples", "error") == "drop" and pk.check_table(table).empty_samples:
        table = pk.exclude(table, empty=True, reason="empty_sample")
        excluded = list(table.attrs["excluded_samples"])
    elif pk.check_table(table).empty_samples:
        raise pk.PalaeoError("empty_samples", "Empty samples require an explicit drop policy")
    return table, excluded


def run(spec, inputs):
    limit = pk.limits()["matrix_bytes"]
    pk.limits(matrix_bytes=128 * 1024**2)
    try:
        return _run(spec, inputs)
    finally:
        pk.limits(matrix_bytes=limit)


def _run(spec, inputs):
    full = read(spec, inputs)
    table, excluded = prepare(spec, inputs)
    if len(table.samples) <= spec["dimensions"]:
        raise pk.PalaeoError("insufficient_samples", "More retained samples than ordination dimensions are required")
    count = table.kind == "counts"
    transformed = pk.relative(table) if spec["transform"] == "relative_abundance" else table
    distances = pk.distance(transformed, "bray_curtis" if spec["distance"] == "braycurtis" else "jaccard")
    ordination = pk.pcoa(distances, dimensions=spec["dimensions"])
    richness, shannon, simpson = pk.richness(table), pk.shannon(table), pk.simpson(table)
    totals = table.values.sum(axis=1)
    diversity = [{"sample_id": name, "total" if count else "weight_sum": float(totals[i]), "richness": int(richness.values[i]),
                  "shannon": float(shannon.values[i]), "simpson": float(simpson.values[i])}
                 for i, name in enumerate(table.samples)]
    return {"value_type": "count" if count else "abundance", "n_input": len(full.samples), "n": len(table.samples),
            "n_taxa": len(table.taxa), "input_sample_ids": list(full.samples), "sample_ids": list(table.samples),
            "taxon_ids": list(table.taxa), "retained_counts" if count else "retained_values": table.values.astype(float).tolist(),
            "transformed_matrix": np.asarray(transformed.values, dtype=float).tolist(), "diversity": diversity,
            "distances": distances.values.tolist(), "eigenvalues": ordination.eigenvalues.tolist(),
            "positive_gram": ordination.positive_gram.tolist(), "coordinates": ordination.scores.values.tolist(),
            "axis_positive_inertia": ordination.axis_positive_inertia.tolist(),
            "eigenvalue_tolerance": ordination.eigenvalue_tolerance,
            "negative_eigenvalues": ordination.negative_eigenvalues.tolist(),
            "negative_inertia_magnitude": ordination.negative_inertia_magnitude,
            "negative_to_positive_inertia": ordination.negative_to_positive_inertia,
            "metadata": metadata_rows(table), "excluded": [dict(item) for item in excluded],
            "warnings": [{"code": item.code} for item in ordination.warnings]}
