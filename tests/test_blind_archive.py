"""The frozen blind archive references/blind/2026-10-31/ fed through palaeokit.

Ported from the 0.2 suite's test_blind_fixtures.py. The 61 fixtures (60 objective, one judgment) were
written from the documented definitions without running the implementation; keys are exact rational
arithmetic or closed forms (author.py). The archive's runner.py drives the retired API and stays
pinned by the manifest; evidence_blind.py is the palaeokit-side runner.

Accounting of the 60 objective fixtures:
- 54 pass through palaeokit as they did after the C04 repair (results/after-repair.json), with the
  same refusal codes up to the documented renames;
- 4 are not ported: S02-S05 refuse a sensitivity arm on run-bundle identity (different input bytes,
  changed dimensions, no change, wrong baseline fingerprint). They test the retired
  `compare_community_runs` workflow, which palaeokit does not have; re-implementing the checks here
  would test this helper, not palaeokit;
- S01 passes by recomputing the comparison statistics from two palaeokit results (55 pass in all);
- C05 (relative abundance before binary Jaccard must be refused) is checked on its own below:
  `distance(relative(c), "jaccard")` refuses with `unsupported_combination`, because a transform
  cannot change a presence/absence index.
R09b (judgment) remains the explicit disagreement recorded by the archive.
"""

import pytest

from evidence_blind import (fixtures, numeric_checks, recorded_code, recorded_results, run_spec, attempt,
                            evaluate_checks, sensitivity_report, verify_manifest)

FIXTURES = fixtures()
RECORDED = recorded_results()
BY_ID = {item["id"]: item for item in FIXTURES}

NOT_PORTED = {"S02", "S03", "S04", "S05"}
DIVERGENT = {"C05"}


def select(*, family=None, klass=None, outcomes=None):
    return [item["id"] for item in FIXTURES
            if item["id"] not in NOT_PORTED | DIVERGENT
            and (family is None or item["family"] == family)
            and (klass is None or item["class"] == klass)
            and (outcomes is None or item["expect"]["outcome"] in outcomes)]


NUMERIC = {"result", "relation"}
REFUSAL = {"refusal", "refusal_or_warning"}
RMA_ANALYTIC = select(family="rma", klass="analytic", outcomes=NUMERIC)
COMMUNITY_ANALYTIC = select(family="community", klass="analytic", outcomes=NUMERIC)
METAMORPHIC = select(klass="metamorphic", outcomes=NUMERIC)
ADVERSARIAL_RESULTS = [fid for fid in select(klass="adversarial", outcomes=NUMERIC) if BY_ID[fid]["family"] != "sensitivity"]
RMA_REFUSALS = select(family="rma", outcomes=REFUSAL)
COMMUNITY_REFUSALS = select(family="community", outcomes=REFUSAL)


def test_manifest_and_archive_identity():
    assert verify_manifest() == 48
    assert len(FIXTURES) == 61
    assert [item["id"] for item in FIXTURES if item["class"] == "judgment"] == ["R09b"]
    assert list(RECORDED) == [item["id"] for item in FIXTURES]


def test_every_objective_fixture_is_accounted_for_once():
    groups = [RMA_ANALYTIC, COMMUNITY_ANALYTIC, METAMORPHIC, ADVERSARIAL_RESULTS, RMA_REFUSALS, COMMUNITY_REFUSALS,
              ["S01"], sorted(NOT_PORTED), sorted(DIVERGENT)]
    flat = [fid for group in groups for fid in group]
    objective = [item["id"] for item in FIXTURES if item["class"] != "judgment"]
    assert sorted(flat) == sorted(objective) and len(flat) == len(set(flat)) == 60
    assert len(flat) - len(NOT_PORTED) - len(DIVERGENT) == 55


def assert_checks(fixture_id):
    checks = numeric_checks(BY_ID[fixture_id])
    failed = [check for check in checks if not check["ok"]]
    assert checks and not failed, failed


@pytest.mark.parametrize("fixture_id", RMA_ANALYTIC)
def test_blind_rma_analytic(fixture_id):
    assert_checks(fixture_id)


@pytest.mark.parametrize("fixture_id", COMMUNITY_ANALYTIC)
def test_blind_community_analytic(fixture_id):
    assert_checks(fixture_id)


@pytest.mark.parametrize("fixture_id", METAMORPHIC)
def test_blind_metamorphic(fixture_id):
    assert_checks(fixture_id)


@pytest.mark.parametrize("fixture_id", ADVERSARIAL_RESULTS)
def test_blind_adversarial_result(fixture_id):
    assert_checks(fixture_id)


def assert_refusal(fixture_id):
    fixture = BY_ID[fixture_id]
    status, value = attempt(lambda: run_spec(fixture["spec"]))
    recorded = RECORDED[fixture_id]
    if fixture["expect"]["outcome"] == "refusal_or_warning" and status == "result":
        assert fixture["expect"]["warning"] in [w["code"] for w in value["warnings"]]
        assert recorded["status"] == "result"
        return
    assert status == "refusal", f"{fixture_id} returned a result where a refusal was expected"
    assert value["code"] == recorded_code(recorded["refusal"]["code"])


@pytest.mark.parametrize("fixture_id", RMA_REFUSALS)
def test_blind_rma_refusal(fixture_id):
    assert_refusal(fixture_id)


@pytest.mark.parametrize("fixture_id", COMMUNITY_REFUSALS)
def test_blind_community_refusal(fixture_id):
    assert_refusal(fixture_id)


def test_blind_c04_equilateral_cutoff_is_refused():
    status, value = attempt(lambda: run_spec(BY_ID["C04"]["spec"]))
    assert (status, value["code"]) == ("refusal", "nonidentifiable_axes")


def test_blind_sensitivity_s01():
    fixture = BY_ID["S01"]
    report = sensitivity_report(run_spec(fixture["spec"]["baseline"]), run_spec(fixture["spec"]["sensitivity"]))
    checks = evaluate_checks(report, fixture["expect"]["checks"])
    assert len(checks) == 4 and all(check["ok"] for check in checks), checks


def test_blind_c05_relative_before_binary_jaccard_is_refused():
    status, value = attempt(lambda: run_spec(BY_ID["C05"]["spec"]))
    assert status == "refusal" and value["code"] == "unsupported_combination"


def test_correlation_judgment_remains_an_explicit_disagreement():
    fixture = BY_ID["R09b"]
    status, value = attempt(lambda: run_spec(fixture["spec"]))
    assert status == "result"
    failed = [check for check in evaluate_checks(value, fixture["expect"]["checks"]) if not check["ok"]]
    assert len(failed) == 1
    assert failed[0]["path"] == "warning_codes_include"
    assert failed[0]["expected"] == "near_zero_correlation"
    assert RECORDED["R09b"]["outcome"] == "wrong"
