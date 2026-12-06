import math

import palaeokit as pk
import palaeokit._io  # noqa: F401  (read() in the community adapter uses pk._io)

from . import metadata_rows
from .community import read


def run(spec, inputs):
    full = read(spec, inputs)
    table, excluded = full, []
    empties = pk.check_table(full).empty_samples
    if empties and spec.get("empty_samples", "error") == "drop":
        table = pk.exclude(full, empty=True, reason="empty_sample")
        excluded = [dict(item) for item in table.attrs["excluded_samples"]]
    result = pk.rarefy(table, sizes=spec.get("sizes", "minimum_total"))
    samples, estimates = result.samples, result.estimates
    records = []
    for i, sample_id in enumerate(table.samples):
        total = int(samples["total"][i])
        single = total == 1
        full_coverage = float(samples["full_coverage"][i])
        rows = [j for j, name in enumerate(estimates.index) if name == sample_id]
        records.append({
            "sample_id": sample_id, "total": total, "observed_richness": int(samples["observed_richness"][i]),
            "f1": int(samples["f1"][i]), "f2": int(samples["f2"][i]),
            "full_coverage": None if math.isnan(full_coverage) else full_coverage,
            "coverage_unavailable_reason": "coverage_unavailable_single_specimen" if single else None,
            "coverage_boundary": bool(samples["coverage_boundary"][i]),
            "coverage_note": "The coverage estimator is at its upper boundary; this does not establish complete sampling."
            if samples["coverage_boundary"][i] else None,
            "estimates": [{"size": int(estimates["size"][j]), "expected_richness": float(estimates["expected_richness"][j]),
                           "variance": float(estimates["variance"][j]), "conditional_sd": float(estimates["conditional_sd"][j]),
                           "coverage": None if single else float(estimates["coverage"][j]),
                           "coverage_unavailable_reason": "coverage_unavailable_single_specimen" if single else None,
                           "variance_clamped": bool(estimates["variance_clamped"][j])} for j in rows]})
    return {"value_type": "count", "n_input": len(full.samples), "n": len(table.samples), "n_taxa": len(table.taxa),
            "input_sample_ids": list(full.samples), "sample_ids": list(table.samples), "taxon_ids": list(table.taxa),
            "retained_counts": table.values.astype(int).tolist(), "sizes_requested": result.sizes_requested,
            "sizes": list(result.sizes), "samples": records, "metadata": metadata_rows(table), "excluded": excluded,
            "warnings": [{"code": item.code} for item in result.warnings]}
