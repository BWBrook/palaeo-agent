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
    result = pk.count_homogeneity(table, spec["pairs"], extra_pairs=spec.get("extra_pairs", []),
                                  simulations=spec["simulations"], confidence=spec.get("confidence", 0.95), seed=spec["seed"])
    out = result.to_dict()
    return {"value_type": "count", "n_input": len(full.samples), "n": len(table.samples), "n_taxa": len(table.taxa),
            "input_sample_ids": list(full.samples), "sample_ids": list(table.samples), "taxon_ids": list(table.taxa),
            "retained_counts": table.values.astype(int).tolist(), "metadata": metadata_rows(table), "excluded": excluded,
            "warnings": [{"code": item.code} for item in result.warnings],
            "pair_declaration": out["pair_declaration"], "pairs": out["pairs"],
            "zero_count_limits": out["zero_count_limits"], "confidence": result.confidence,
            "multiplicity": out["multiplicity"], "randomization": out["randomization"]}
