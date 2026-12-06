"""The frozen blind PERMANOVA archive references/blind/2026-10-31-permanova/ fed through palaeokit.

Ported from the 0.2 suite's test_blind_permanova.py. The archive's adapter.py drives the retired API and
stays pinned by its manifest; this file feeds the same fixtures through `distance()` and `permanova()`
(via tests/legacy_adapters/permanova.py, which only translates field names) and scores them with
adapter.py's check semantics, reproduced here verbatim in `checks_for`, `close` and `same_statistics`.

Accounting of the 24 objective fixtures: 23 are scored. P20 declares dependent sampling units
(`design: dependent`) and expected the retired specification to refuse that declaration. palaeokit has
no design declaration to refuse; restricted designs are expressed with `strata=`, and the fixture
carries no block labels, so there is nothing to map. Scoring a refusal raised by this test file would
test the test, not palaeokit. P15 (judgment) is scored separately, as before.
"""

import hashlib
import json
import warnings
from pathlib import Path

import pytest

import palaeokit as pk
from legacy_adapters.permanova import run

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "references/blind/2026-10-31-permanova"
FIX = ARCHIVE / "fixtures"
COMMITTED_MANIFEST = "621c3edcbb7791746ea649202a0f82553e6a61c6a0965d039da2f9e49e784950"
ADAPTER = "d07df424cc313d03b4c778bbce3e8153392c772e2f2b91d7401432305b4d027b"
RTOL = 1e-9
NOT_EXPRESSIBLE = {"P20"}


def close(a, e, rtol=RTOL, atol=1e-12):
    return a is not None and e is not None and abs(a - e) <= max(atol, rtol * abs(e))


def checks_for(res, key):
    out = []

    def add(name, ok):
        out.append((name, bool(ok)))

    for ours, theirs in (("ss_total", "ss_total"), ("ss_within", "ss_within"), ("ss_between", "ss_between"),
                         ("F", "pseudo_f"), ("R2", "r_squared")):
        add(ours, close(res[theirs], key[ours]))
    add("df", res["df_between"] == key["df_between"] and res["df_within"] == key["df_within"])
    perm = res["permutation"]
    add("space_size", perm["space_size"] == key["space_size"])
    add("mode", perm["mode"] == key["mode"])
    if key["mode"] == "exact":
        add("p_exact", close(res["p_value"], key["p_exact"], 1e-12, 1e-15))
        add("denominator", perm["denominator"] == key["space_size"])
    else:
        b = key["p_denominator"]
        add("mc_denominator", perm["denominator"] == b)
        add("mc_p_grid", abs(res["p_value"] * b - round(res["p_value"] * b)) < 1e-9 and res["p_value"] >= 1 / b)
    disp = key.get("dispersion")
    if disp:
        actual = dict(zip(res["sample_ids"], res["dispersion"]["distances"]))
        add("dispersion_distances", all(close(actual[s], v, 1e-9, 1e-12) for s, v in disp["distances"].items()))
        add("dispersion_group_means", all(close(res["dispersion"]["group_mean_distances"][g], v, 1e-9, 1e-12)
                                          for g, v in disp["group_means"].items()))
    return out


def spec_for(fx):
    return {"method": "permanova", "format": "past", "orientation": fx["orientation"], "value_type": "count",
            "distance": fx["distance"], "transform": fx["transform"], "group_column": fx["group_column"],
            "missing": "error", "empty_samples": "error", "permutations": fx["permutations"],
            "seed": fx["seed"] if fx["seed"] is not None else 0}


def attempt(fx):
    inputs = {"input": (FIX / fx["matrix"]).read_bytes(), "metadata": (FIX / fx["groups"]).read_bytes()}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return "result", run(spec_for(fx), inputs)
        except pk.PalaeoError as exc:
            return "refusal", exc.code


@pytest.fixture(scope="module")
def archive():
    manifest = (ARCHIVE / "MANIFEST.sha256").read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == COMMITTED_MANIFEST
    entries = manifest.decode().splitlines()
    assert len(entries) == 56
    for entry in entries:
        digest, name = entry.split("  ", 1)
        assert hashlib.sha256((ARCHIVE / name).read_bytes()).hexdigest() == digest, name
    assert hashlib.sha256((ARCHIVE / "adapter.py").read_bytes()).hexdigest() == ADAPTER
    return json.loads((FIX / "fixtures.json").read_text())["fixtures"]


def score(archive):
    results, outcomes = {}, {}
    for fx in archive:
        if fx["id"] in NOT_EXPRESSIBLE:
            continue
        key = fx["expect"]
        status, value = attempt(fx)
        if status == "refusal":
            outcomes[fx["id"]] = ("correct" if key["outcome"] in ("refusal", "refusal_or_undefined")
                                  else "acceptable_alternative" if key["outcome"] == "judgment_result" else "false_refusal", value)
            continue
        if key["outcome"] in ("refusal", "refusal_or_undefined"):
            outcomes[fx["id"]] = ("wrong", "returned a result where a refusal was expected")
            continue
        checks = checks_for(value, key)
        if key["mode"] == "monte_carlo":
            again = attempt(fx)
            checks.append(("same_seed_reproduces", again[0] == "result" and again[1]["p_value"] == value["p_value"]
                           and again[1]["permutation"]["indices"] == value["permutation"]["indices"]))
        results[fx["id"]] = value
        relation = fx.get("relation") or {}
        if relation.get("same_statistics_as"):
            other = results.get(relation["same_statistics_as"])
            checks.append(("same_statistics", other is not None and all(
                close(value[k], other[k], 1e-12, 1e-15) for k in ("pseudo_f", "r_squared", "p_value", "ss_total", "ss_within"))))
        failed = [name for name, ok in checks if not ok]
        outcomes[fx["id"]] = ("correct" if not failed else "wrong", failed)
    return outcomes


@pytest.fixture(scope="module")
def outcomes(archive):
    return score(archive)


def test_accounting(archive):
    objective = [fx["id"] for fx in archive if fx["class"] == "objective"]
    assert len(objective) == 24
    assert [fx["id"] for fx in archive if fx["class"] == "judgment"] == ["P15"]
    assert NOT_EXPRESSIBLE <= set(objective)
    assert next(fx for fx in archive if fx["id"] == "P20")["design"] == "dependent"


def test_all_objective_blind_permanova_fixtures(archive, outcomes):
    objective = [fx["id"] for fx in archive if fx["class"] == "objective" and fx["id"] not in NOT_EXPRESSIBLE]
    assert len(objective) == 23
    assert {fid: outcomes[fid] for fid in objective if outcomes[fid][0] != "correct"} == {}


def test_undefined_permutation_judgment_keeps_infinite_exceedances(outcomes):
    assert outcomes["P15"][0] == "correct"
