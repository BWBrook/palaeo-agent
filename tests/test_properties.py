"""Tier-1 invariants: a universal battery over every operation, and metamorphic laws for the data domain."""

import json
import warnings

import numpy as np
import pytest

import palaeokit as pk
from oracle_runner import MissingData, all_cases, run_steps
from palaeokit._distances import METHODS
from palaeokit._registry import load_all

REGISTRY = load_all()
BOUNDED = {"bray_curtis", "jaccard", "ruzicka", "sorensen", "kulczynski", "canberra", "gower", "morisita_horn", "raup_crick", "cosine"}
METRIC = {"jaccard", "ruzicka", "chord", "hellinger", "chi_square", "euclidean", "manhattan"}


def example_cases():
    """The first declarative, non-refusing oracle case whose last step is each operation."""
    chosen = {}
    for path, spec, case in all_cases():
        if "raises" in case or spec["class"] == "edge":
            continue
        name = case["steps"][-1]["op"]
        chosen.setdefault(name, (path, case))
    return chosen


EXAMPLES = example_cases()


def test_every_operation_has_a_declarative_example():
    assert not sorted(set(REGISTRY) - set(EXAMPLES)), "operations without a declarative oracle case"


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_universal_battery(name, tmp_path):
    if name not in EXAMPLES:
        pytest.skip("no declarative example (reported by test_every_operation_has_a_declarative_example)")
    path, case = EXAMPLES[name]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            out = run_steps(case)[case["steps"][-1].get("id", "out")]
            again = run_steps(case)[case["steps"][-1].get("id", "out")]
    except MissingData as exc:
        pytest.skip(f"dataset not fetched: {exc}")
    record = out.record
    assert record is not None and record.operation == name
    assert record.maturity in {"verified", "cross-checked"} and out.maturity == record.maturity and record.package == f"palaeokit {pk.__version__}"
    assert isinstance(out.summary(), str) and out.summary()
    body = json.loads(json.dumps(out.to_dict(), allow_nan=False))
    assert body
    if record.rng is not None:
        assert REGISTRY[name].stochastic and isinstance(record.rng["seed"], int)
        if case["steps"][-1].get("args", {}).get("seed") is not None:
            assert json.dumps(again.to_dict(), default=str, sort_keys=True) == json.dumps(out.to_dict(), default=str, sort_keys=True)
    else:
        assert record.rng is None
        assert again.record.id == record.id
        assert json.dumps(again.to_dict(), default=str, sort_keys=True) == json.dumps(out.to_dict(), default=str, sort_keys=True)
    arrays = [value for value in (out.fields.values() if isinstance(out, pk.Result) else [out.values]) if isinstance(value, np.ndarray)]
    assert all(not array.flags.writeable for array in arrays), "result arrays must be read-only"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        report = pk.replay(pk.save(out, tmp_path / "bundle"))
    assert report.ok, report.differences


@pytest.fixture(scope="module")
def assemblage():
    rng = np.random.default_rng(7)
    return rng.poisson(rng.gamma(0.7, 6.0, size=9), size=(12, 9)) + np.eye(12, 9, dtype=int)


@pytest.mark.parametrize("method", METHODS)
def test_distance_laws(method, assemblage):
    table = pk.counts(assemblage)
    d = pk.distance(table, method).values
    n = len(d)
    assert np.allclose(d, d.T, rtol=0, atol=0) and np.all(np.diag(d) == 0) and np.all(d >= -1e-15)
    if method in BOUNDED:
        assert d.max() <= 1 + 1e-12
    order = np.random.default_rng(1).permutation(n)
    permuted = pk.distance(pk.counts(assemblage[order]), method).values
    assert np.allclose(permuted, d[np.ix_(order, order)], rtol=1e-12, atol=1e-14), "relabelling samples must permute the matrix"
    if method not in {"raup_crick", "chi_square", "gower"}:
        shuffled = pk.distance(pk.counts(assemblage[:, ::-1]), method).values
        assert np.allclose(shuffled, d, rtol=1e-12, atol=1e-14), "taxon order must not matter"
    if method in METRIC:
        worst = max(d[i, j] - d[i, k] - d[k, j] for i in range(n) for j in range(n) for k in range(n))
        assert worst <= 1e-12, "triangle inequality"
    if method in {"bray_curtis", "ruzicka", "kulczynski", "chord", "hellinger", "squared_chord", "cosine", "morisita_horn", "jaccard", "sorensen"}:
        doubled = np.vstack([assemblage[0], 3 * assemblage[0], assemblage[1]])
        source = pk.counts(doubled) if method in {"jaccard", "sorensen"} else pk.relative(pk.counts(doubled))
        pair = pk.distance(source, method).values[0, 1]
        assert pair <= 1e-12, "proportional samples are identical after closure"


def test_transform_laws(assemblage):
    table = pk.counts(assemblage)
    assert np.allclose(pk.relative(table).values.sum(axis=1), 1.0, atol=1e-15)
    assert np.allclose((pk.hellinger(table).values ** 2).sum(axis=1), 1.0, atol=1e-15)
    assert np.allclose((pk.chord(table).values ** 2).sum(axis=1), 1.0, atol=1e-15)
    assert np.allclose(pk.wisconsin(table).values.sum(axis=1), 1.0, atol=1e-15)
    logratio = pk.clr(table, zeros="pseudocount", pseudocount=0.5).values
    assert np.allclose(logratio.sum(axis=1), 0.0, atol=1e-12)
    scaled = pk.clr(pk.counts(7 * (assemblage + 1))).values
    assert np.allclose(scaled, pk.clr(pk.counts(assemblage + 1)).values, atol=1e-12), "clr is scale invariant"
    assert np.allclose(pk.hellinger(pk.relative(table)).values, pk.hellinger(table).values, atol=1e-15)
    euclid = pk.distance(pk.hellinger(table), "euclidean").values
    assert np.allclose(euclid, pk.distance(table, "hellinger").values, atol=1e-14), "Hellinger distance = Euclidean on Hellinger data"
    assert np.allclose(pk.distance(table, "squared_chord").values, euclid ** 2, atol=1e-14)


def test_diversity_laws(assemblage):
    table = pk.counts(assemblage)
    richness, shannon, simpson = pk.richness(table).values, pk.shannon(table).values, pk.simpson(table).values
    assert np.all(shannon >= 0) and np.all(shannon <= np.log(richness) + 1e-12)
    assert np.all(simpson >= 0) and np.all(simpson <= 1 - 1 / richness + 1e-12)
    assert np.array_equal(pk.shannon(pk.counts(assemblage[:, ::-1])).values, shannon) or np.allclose(
        pk.shannon(pk.counts(assemblage[:, ::-1])).values, shannon, rtol=1e-14)
    assert np.allclose(pk.shannon(pk.relative(table)).values, shannon, rtol=1e-13), "scale invariance"
    assert np.allclose(pk.simpson(table, form="dominance").values, 1 - simpson, atol=1e-15)
    even = pk.counts([[5, 5, 5, 5]])
    assert float(pk.shannon(even)) == pytest.approx(np.log(4)) and float(pk.simpson(even, form="inverse")) == pytest.approx(4.0)
    assert float(pk.shannon([7])) == 0.0 and float(pk.simpson([7])) == 0.0 and float(pk.richness([7])) == 1


def test_pcoa_laws(assemblage):
    table = pk.counts(assemblage)
    euclid = pk.distance(pk.hellinger(table), "euclidean")
    result = pk.pcoa(euclid, dimensions=3)
    assert result.negative_inertia_magnitude == 0 and len(result.negative_eigenvalues) == 0
    full = result.positive_gram
    centred = pk.hellinger(table).values - pk.hellinger(table).values.mean(axis=0)
    assert np.allclose(full, centred @ centred.T, atol=1e-12), "PCoA of Euclidean distances recovers the centred Gram matrix"
    assert np.allclose(result.eigenvalues.sum(), np.trace(full), rtol=1e-10)
    assert np.all(np.diff(result.eigenvalues) <= 1e-12), "eigenvalues descend"
