import palaeokit as pk


def run(spec, inputs):
    table = pk.read_past(inputs["input"], kind="measurements")
    boot = spec["bootstrap"]
    result = pk.rma_paired(spec["a"]["x"], spec["a"]["y"], spec["b"]["x"], spec["b"]["y"], data=table,
                           transform=spec["transform"], missing=spec["missing"], replicates=boot["replicates"],
                           confidence=boot["confidence"], seed=boot["seed"])
    out = result.to_dict()
    out["pairs"] = result.pairs.rows()
    out["warnings"] = [{"code": item.code} for item in result.warnings]
    return out
