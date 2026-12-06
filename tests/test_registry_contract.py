"""Contracts every registered operation must meet: inventory, generated index, typing, documentation, evidence."""

import importlib.util
import inspect
import re
import typing
from pathlib import Path

import pytest

import palaeokit as pk
from palaeokit._registry import load_all

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = load_all()


def _builder():
    spec = importlib.util.spec_from_file_location("build_index", ROOT / "scripts/build_index.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def planned_inventory():
    block = re.search(r"```inventory\n(.*?)```", (ROOT / "docs/cycle-1-plan.md").read_text(), re.S).group(1)
    return {line.split(":")[0]: line.split(":")[1].split() for line in block.strip().splitlines()}


def test_generated_index_is_current():
    text, _, _, unknown = _builder().build()
    assert not unknown, f"oracle files name unregistered operations: {unknown}"
    assert (ROOT / "src/palaeokit/_index.py").read_text() == text, "run: uv run python scripts/build_index.py"


def test_catalog_matches_the_committed_plan_inventory():
    planned = planned_inventory()
    catalog = pk.catalog()
    actual = {}
    for name, domain in zip(catalog.index, catalog["domain"]):
        actual.setdefault(domain, []).append(name)
    assert {domain: sorted(names) for domain, names in actual.items()} == {d: sorted(n) for d, n in planned.items()}


def test_no_experimental_operation_is_exported():
    catalog = pk.catalog()
    experimental = [name for name, tier in zip(catalog.index, catalog["maturity"]) if tier == "experimental"]
    assert not experimental, experimental


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_operation_contract(name):
    info = REGISTRY[name]
    signature = inspect.signature(info.kernel)
    assert all(p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) for p in signature.parameters.values()), "no *args/**kwargs"
    doc = inspect.getdoc(info.kernel) or ""
    assert len(doc) > 80 and ">>>" in doc, "docstring with a runnable example required"
    hints = typing.get_type_hints(info.kernel)
    for parameter in info.variants:
        assert parameter in signature.parameters and parameter in hints, f"variant {parameter} must be an annotated parameter"
    for parameter, item in signature.parameters.items():
        if isinstance(item.default, (str, bool, int, float)) and item.default is not None:
            assert parameter in hints, f"option {parameter} needs a type annotation (MCP schemas are generated from it)"
    assert info.summary and len(info.summary) <= 120
    assert pk.describe(name).maturity == pk.catalog().row(name)["maturity"]


def test_bespoke_evidence_points_at_real_tests():
    for path, spec in _builder().oracle_files():
        for node in spec.get("pytest", []):
            file, _, function = node.partition("::")
            assert (ROOT / file).is_file(), f"{path}: {file} does not exist"
            assert re.search(rf"^def {re.escape(function.split('[')[0])}\(", (ROOT / file).read_text(), re.M), f"{path}: {node}"


def test_independent_classes_require_independent_sources():
    builder = _builder()
    generators = {}
    builder.independent_source({"class": "r", "source": {"generator": "origin.py"}}, generators)
    for source in ({"generator": "origin.py"}, {"generator": "analysis.R"}, {"kind": "metamorphic"}):
        with pytest.raises(ValueError):
            builder.independent_source({"class": "exact", "source": source}, generators)


def test_result_tiers_follow_the_selected_option():
    import json
    from oracle_runner import run_steps

    counts = pk.counts([[2, 3, 1], [1, 0, 4], [3, 5, 2]])
    assert pk.distance(counts, "bray_curtis").maturity == pk.distance(counts, "jaccard").maturity == "verified"
    assert pk.distance(counts, "raup_crick").record.maturity == "cross-checked"
    assert pk.pca(pk.hellinger(counts), matrix="covariance", constant="drop").record.maturity == "cross-checked"
    with pytest.warns(pk.MaturityWarning, match="combination"):
        untested = pk.mann_whitney([1, 2], [3, 4], alternative="greater", method="normal", correct=False)
    assert untested.record.maturity == "experimental"
    assert pk.catalog().row("distance")["maturity"] == "cross-checked"  # metric is required
    assert pk.catalog().row("ripley_k")["maturity"] == pk.catalog().row("procrustes")["maturity"] == "cross-checked"
    for file, case_id, expected in (
        ("morphometrics/spatial.r.json", "spatstat-kest-none", "verified"),
        ("morphometrics/spatial.r.json", "spatstat-kest-isotropic", "cross-checked"),
        ("calibration/wapls.r.json", "rioja-wapls-3-loo", "cross-checked"),
        ("calibration/wapls.exact.json", "wapls-one-component-equals-wa-inverse", "verified"),
    ):
        cases = json.loads((ROOT / "oracles" / file).read_text())["cases"]
        case = next(c for c in cases if c["id"] == case_id)
        assert run_steps(case)["r"].record.maturity == expected
    for name in ("richness", "shannon", "simpson", "pcoa", "rarefy", "count_homogeneity", "permanova",
                 "rma", "rma_paired", "coniss"):
        assert pk.catalog().row(name)["maturity"] == "verified", name
