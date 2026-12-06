import palaeokit as pk


def run(spec, inputs):
    table = pk.read_past(inputs["input"], kind="measurements")
    inference = spec.get("inference") or {}
    result = pk.rma(spec["x"], spec["y"], data=table, transform=spec["transform"], missing=spec["missing"],
                    confidence=inference.get("confidence"), null_magnitude=inference.get("null_magnitude"))
    out = result.to_dict()
    out["pairs"] = result.pairs.rows()
    out["warnings"] = [{"code": item.code} for item in result.warnings]
    return out
