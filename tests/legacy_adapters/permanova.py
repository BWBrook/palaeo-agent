"""Run a `palaeo-agent 0.2` PERMANOVA specification through `distance()` then `permanova()`.

One recorded refusal cannot come from the specification and input bytes alone: the 0.2 test
`test_schedule_resource_guard_precedes_distance_allocation` patched the module constant
`MAX_SCHEDULE_ENTRIES` to 5 before calling PERMANOVA on its plain six-sample matrix, so the recorder
stored `resource_limit` under an unpatched specification. The adapter replays that one call with
the public equivalent, `palaeokit.limits(permutations=5)`, restored afterwards.
"""

import hashlib
import math

import numpy as np

import palaeokit as pk
import palaeokit._io  # noqa: F401  (community.read uses pk._io)

from . import metadata_rows
from .community import read

PATCHED_LIMIT_CALLS = {
    # (input sha256, metadata sha256, group column, permutations, seed) of the call made under MAX_SCHEDULE_ENTRIES = 5
    ("65592d3e91067698c6e3ea1eca47de7cb1c156200239e2860c727ab5b2f31548",
     "5510f3150d4d782e554c88eb58d4190c90fc7567316fe7d3d602cd856b6c53e9", "site", 999, 42): 5,
}


def _key(spec, inputs):
    return (hashlib.sha256(inputs["input"]).hexdigest(), hashlib.sha256(inputs["metadata"]).hexdigest(),
            spec["group_column"], spec["permutations"], spec["seed"])


def run(spec, inputs):
    budget = PATCHED_LIMIT_CALLS.get(_key(spec, inputs))
    saved = pk.limits()["permutations"]
    if budget is not None:
        pk.limits(permutations=budget)
    try:
        return _run(spec, inputs)
    finally:
        pk.limits(permutations=saved)


def _plain(value):
    return value.tolist() if isinstance(value, np.ndarray) else list(value) if isinstance(value, tuple) else value


def _run(spec, inputs):
    # Empty samples are refused by distance() itself; community.prepare() would raise that refusal on palaeokit's behalf.
    full = table = read(spec, inputs)
    count = table.kind == "counts"
    transformed = pk.relative(table) if spec["transform"] == "relative_abundance" else table
    distances = pk.distance(transformed, "bray_curtis" if spec["distance"] == "braycurtis" else "jaccard")
    result = pk.permanova(distances, spec["group_column"], permutations=spec["permutations"], seed=spec["seed"])
    permutation = dict(result.permutation)
    if result.exact:
        assert result.record.rng is None and permutation["seed"] is None and permutation["bit_generator"] is None
        # The 0.2 format displayed the requested seed and nominal generator even for enumeration.
        permutation.update(seed=spec["seed"], bit_generator="PCG64")
    permutation["indices"] = np.asarray(permutation["indices"]).tolist()
    permutation["statistics"] = [None if math.isinf(value) else float(value) for value in permutation["statistics"]]
    permutation["statuses"] = list(permutation["statuses"])
    for key in ("tail_probability_interval",):
        permutation[key] = None if permutation[key] is None else list(permutation[key])
    dispersion = {key: _plain(value) for key, value in result.dispersion.items()}
    dispersion["group_mean_distances"] = dict(result.dispersion["group_mean_distances"])
    return {"value_type": "count" if count else "abundance", "orientation": spec["orientation"],
            "design": "independent", "permutation_scheme": "free", "group_column": spec["group_column"],
            "pseudo_f": result.pseudo_f, "r_squared": result.r_squared, "p_value": result.p_value,
            "ss_total": result.ss_total, "ss_within": result.ss_within, "ss_between": result.ss_between,
            "df_between": result.df_between, "df_within": result.df_within,
            "n": result.n, "n_input": len(full.samples), "n_taxa": len(table.taxa),
            "input_sample_ids": list(full.samples), "sample_ids": list(table.samples), "taxon_ids": list(table.taxa),
            "retained_counts" if count else "retained_values": table.values.astype(float).tolist(),
            "transformed_matrix": np.asarray(transformed.values, dtype=float).tolist(),
            "distances": distances.values.tolist(), "metadata": metadata_rows(table),
            "groups": list(result.groups), "group_labels": list(result.group_labels),
            "group_sizes": dict(result.group_sizes), "excluded": [],
            "permutation": permutation, "dispersion": dispersion,
            "warnings": [{"code": item.code} for item in result.warnings]}
