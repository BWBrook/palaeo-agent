"""Derive the public operation index from checked oracle inputs and their source classes."""

import inspect
import itertools
import json
import sys
import typing
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX_PATH = ROOT / "src/palaeokit/_index.py"
ORACLES = ROOT / "oracles"
INDEPENDENT = ("r", "past", "exact", "published")
DOMAINS = ("data", "diversity", "ordination", "multivariate", "univariate", "stratigraphy", "morphometrics", "calibration")


def oracle_files():
    return [(path, json.loads(path.read_text())) for path in sorted(ORACLES.rglob("*.json"))]


def literal_values(annotation):
    if annotation is bool:
        return (True, False)
    if typing.get_origin(annotation) is typing.Literal:
        return typing.get_args(annotation)
    return tuple(v for part in typing.get_args(annotation) for v in literal_values(part))


def independent_source(spec, generators):
    kind, source = spec["class"], spec["source"]
    generator = source.get("generator")
    if kind == "exact" and (source.get("R") or str(generator).lower().endswith(".r")
                            or ".r " in (source.get("kind", "").lower() + " ")
                            or source.get("kind") in {"metamorphic", "invariance"}):
        raise ValueError("Exact evidence requires an independent mathematical truth, not an R export or an invariance")
    if generator and kind in INDEPENDENT:
        if generators.setdefault(generator, kind) != kind:
            raise ValueError(f"{generator} is claimed for multiple independent oracle classes")
    return kind


def scopes(info, arguments, variants):
    from palaeokit._registry import option_key
    parameters = inspect.signature(info.kernel).parameters
    axes = []
    for name in info.variants:
        value = arguments.get(name, parameters[name].default)
        options = variants.get(name, [value])
        if name == "correction" and info.name == "turnover" and arguments.get("method") == "three_timer":
            options = ["adjacent" if v is None else v for v in options]
        axes.append([option_key(v) for v in options if v is not inspect.Parameter.empty])
    return itertools.product(*axes)


def case_scopes(info, case, step):
    args = step.get("args", {})
    variants = {}
    if info.name == "wapls":
        from palaeokit._registry import component_regime
        training = next(s["args"]["x"] for s in case["steps"] if "@" + s["id"] == args["training"])
        count = args["components"]
        # rioja profiles give independent values for each fitted lower component as well.
        profile = any(e["path"].startswith(step["id"] + ".component_performance.")
                      and isinstance(e.get("value"), list) and len(e["value"]) == count for e in case["expect"])
        variants["components"] = [component_regime(c, len(training)) for c in (range(1, count + 1) if profile else [count])]
    return scopes(info, args, variants)


def build():
    sys.path.insert(0, str(ROOT / "src"))
    from palaeokit._registry import load_all, option_key
    registry = load_all()
    proof = defaultdict(lambda: defaultdict(set))
    edge, opened, unknown, generators = set(), set(), set(), {}
    for path, spec in oracle_files():
        kind = independent_source(spec, generators)
        cases = spec.get("cases", ())
        for case in [*cases, *([None] if spec.get("pytest") else [])]:
            names = case.get("operation", spec.get("operation")) if case else spec["operation"]
            for name in names if isinstance(names, list) else [names]:
                if name not in registry:
                    unknown.add(str(name))
                    continue
                if spec.get("open_discrepancy"):
                    opened.add(name)
                if kind == "edge":
                    edge.add(name)
                if kind not in INDEPENDENT or (case and (case.get("raises") or case.get("evidence") == "invariant")):
                    continue
                if case is None:
                    keys = scopes(registry[name], {}, spec.get("variants", {}))
                else:
                    checked = {item["path"].split(".")[0] for item in case.get("expect", ())}
                    keys = (key for step in case["steps"] if step["op"] == name and step.get("id", "out") in checked
                            for key in case_scopes(registry[name], case, step))
                for key in keys:
                    proof[name][key].add(kind)
    rows, gaps = {}, {}
    order = sorted(registry.values(), key=lambda i: (DOMAINS.index(i.domain), i.module, i.kernel.__code__.co_firstlineno))
    for info in order:
        name, parameters = info.name, inspect.signature(info.kernel).parameters
        cases = proof[name]
        defaults = tuple(None if parameters[v].default is inspect.Parameter.empty else option_key(parameters[v].default)
                         for v in info.variants)
        matches = [k for k in cases if all(d is None or d == v for d, v in zip(defaults, k))]
        for i, axis in enumerate(info.variants):
            expected = literal_values(parameters[axis].annotation)
            if name == "wapls" and axis == "components":
                expected = ("one", "intermediate", "saturated")
            missing = sorted({option_key(v) for v in expected} - {k[i] for k in cases})
            if missing:
                gaps.setdefault(name, {})[axis] = missing
        tested = name in edge and name not in opened
        verified = [k for k in cases if len(cases[k]) >= 2 and tested]
        maturity = "verified" if matches and all(k in verified for k in matches) else "cross-checked"
        if not matches or name in gaps:
            maturity = "experimental"
        common = set.intersection(*(cases[k] for k in matches)) if matches else set()
        row = {"module": info.module, "domain": info.domain, "summary": info.summary, "keywords": list(info.keywords),
               "maturity": maturity, "evidence": [c for c in INDEPENDENT if c in common] + (["edge"] if name in edge else []),
               "stochastic": info.stochastic, "plot": info.plot is not None}
        if info.variants:
            row["parameters"] = info.variants
            row["variants"] = {k: tuple(c for c in INDEPENDENT if c in cases[k]) for k in sorted(cases)}
            row["edge_checked"] = tested
        rows[name] = row
    lines = ['"""GENERATED by scripts/build_index.py from the registry and oracles/. Do not edit."""', "", "INDEX = {"]
    return "\n".join([*lines, *(f"    {name!r}: {row!r}," for name, row in rows.items()), "}", ""]), rows, gaps, sorted(unknown)


def _unreachable(name, parameters, combo):
    pair = dict(zip(parameters, combo))
    if name == "turnover" and pair.get("method") != "three_timer" and pair.get("correction") != "None":
        return True
    if name == "running_smooth" and pair.get("statistic") == "mean" and pair.get("edges") == "tukey":
        return True
    return False


def main():
    text, rows, gaps, unknown = build()
    counts = Counter(row["maturity"] for row in rows.values())
    uncovered_valid = 0
    for name, row in rows.items():
        if "variants" not in row:
            continue
        params = row["parameters"]
        axes = [sorted({k[i] for k in row["variants"]}) for i in range(len(params))]
        for combo in itertools.product(*axes):
            if combo not in row["variants"] and not _unreachable(name, params, combo):
                uncovered_valid += 1
    print(json.dumps({"operations": len(rows), "maturity": counts, "uncovered_variants": gaps,
                      "uncovered_valid_tuples": uncovered_valid, "unknown": unknown}, indent=1))
    if "--check" in sys.argv:
        if INDEX_PATH.read_text() != text:
            print("Stale index: run scripts/build_index.py")
            return 1
    else:
        INDEX_PATH.write_text(text)
    return int(bool(unknown or gaps or counts["experimental"]))


if __name__ == "__main__":
    raise SystemExit(main())
