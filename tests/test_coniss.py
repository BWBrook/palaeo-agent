"""CONISS: independent rounding and exact-oracle checks, the rioja 1.0-7 reference, retention, refusals, replay.

Ported from the 0.2 suite (the 0.2 suite's test_coniss.py). The bundle-tampering tests of 0.2 checked its
saved-result validator, which palaeokit replaces with the generic manifest and replay checks below.
"""

import hashlib
import json
import math
import struct
import warnings
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk
from palaeokit import _coniss as module
from palaeokit._coniss import _hierarchy, broken_stick, coordinates, integer_rows, nearest_double, retention

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = json.loads((ROOT / "references/r/coniss-reference.json").read_text())
CASES = json.loads((ROOT / "references/r/coniss/cases.json").read_text())
LARGEST = 0x7FEFFFFFFFFFFFFF


# Independent rounding reference: bisection over binary64 encodings, then exact midpoint rounding.

def from_bits(bits):
    return struct.unpack(">d", struct.pack(">Q", bits))[0]


def reference_round(q, root=False):
    """Nearest binary64 to q (or sqrt q), ties to even; shares no code with the toolkit helper."""
    below = (lambda x: Fraction(x) ** 2 <= q) if root else (lambda x: Fraction(x) <= q)
    low, high = 0, LARGEST
    while high - low > 1:
        middle = (low + high) // 2
        if below(from_bits(middle)):
            low = middle
        else:
            high = middle
    if below(from_bits(high)):
        low = high
    if low == LARGEST:
        return from_bits(low)
    midpoint = (Fraction(from_bits(low)) + Fraction(from_bits(low + 1))) / 2
    target = midpoint ** 2 if root else midpoint
    if q < target or (q == target and low % 2 == 0):
        return from_bits(low)
    return from_bits(low + 1)


def helper(q, root=False):
    return nearest_double(q.numerator, q.denominator, root=root)


ULP1 = Fraction(1, 2**52)
ROUNDING_CASES = [
    Fraction(1, 10**600),                     # float seed underflows to zero; root 1e-300 is normal
    Fraction(10**-323) / (3 + Fraction(10**-323)),  # seed subnormal; root normal
    Fraction(1) + ULP1 / 2,                    # tie between 1 (even) and 1 + ulp (odd): stays 1
    Fraction(1) + 3 * ULP1 / 2,                # tie between 1 + ulp (odd) and 1 + 2 ulp (even): rounds up
    Fraction(1, 2**1022),                      # smallest normal
    Fraction(1, 2**1022) - Fraction(1, 2**1080),  # just below: rounds up to the smallest normal
    Fraction(1, 2**1022) - Fraction(1, 2**1074),  # largest subnormal, exactly
    Fraction(3, 2**1075),                      # subnormal tie: 2^-1074 (odd) vs 2^-1073 (even)
    Fraction(1, 2**1075),                      # tie between 0 and 2^-1074: zero is even
    Fraction(1, 3), Fraction(2, 3), Fraction(7, 10), Fraction(1),
]


@pytest.mark.parametrize("q", ROUNDING_CASES, ids=range(len(ROUNDING_CASES)))
@pytest.mark.parametrize("root", [False, True])
def test_rounding_helper_matches_independent_bisection(q, root):
    assert helper(q, root) == reference_round(q, root)


@pytest.mark.parametrize("low_bits", [0x3FF0000000000000, 0x3FF0000000000001, 0x0000000000000001, 0x0010000000000000])
def test_root_ties_round_half_even(low_bits):
    low, high = from_bits(low_bits), from_bits(low_bits + 1)
    q = ((Fraction(low) + Fraction(high)) / 2) ** 2
    expected = low if low_bits % 2 == 0 else high
    assert helper(q, root=True) == expected == reference_round(q, root=True)


def test_rounding_helper_handles_underflowing_seeds_with_bounded_work():
    assert float(Fraction(1, 10**600)) == 0.0
    assert helper(Fraction(1, 10**600), root=True) == 1e-300
    q = Fraction(10**-323) / (3 + Fraction(10**-323))
    assert helper(q, root=True) == 1.8148749191817537e-162 != math.sqrt(float(q))


# Independent exact oracle: Fraction centroids, every eligible cost recomputed from members, direct partition SS.

def oracle(rows):
    exact = [[Fraction(v) for v in row] for row in rows]
    p = len(exact[0])

    def ss(members):
        centroid = [sum(exact[i][k] for i in members) / len(members) for k in range(p)]
        return sum((exact[i][k] - centroid[k]) ** 2 for i in members for k in range(p))

    groups, records = [[i] for i in range(len(rows))], []
    while len(groups) > 1:
        gains = [ss(a + b) - ss(a) - ss(b) for a, b in zip(groups, groups[1:])]
        j = min(range(len(gains)), key=lambda k: (gains[k], k))
        runner = min(gains[:j] + gains[j + 1:], default=None)
        left, right = groups[j], groups[j + 1]
        groups[j:j + 2] = [left + right]
        records.append({"boundary": left[-1] + 1, "left": (left[0], left[-1], len(left)),
                        "right": (right[0], right[-1], len(right)), "cost": gains[j], "runner_up": runner,
                        "cumulative": sum(ss(g) for g in groups)})
    m = len(records)
    stick = []
    for r in range(1, m + 1):
        gain = records[m - r]["cost"]
        expected = records[-1]["cumulative"] / m * sum(Fraction(1, j) for j in range(r, m + 1))
        stick.append({"rank": r, "zones": r + 1, "gain": gain, "expected": expected, "exceeds": gain > expected})
    return records, stick


def checked_coordinates(values, transform):
    ids, taxa = [f"s{i}" for i in range(len(values))], [f"t{j}" for j in range(len(values[0]))]
    rows = coordinates(values, transform, ids, taxa)
    for row, raw in zip(rows, values):
        total = sum(Fraction(v) for v in raw)
        assert row == [reference_round(Fraction(v) / total, transform == "hellinger") for v in raw]
    return rows


def assert_oracle_agrees(rows):
    merges, _ = _hierarchy(*integer_rows(rows))
    records, stick = oracle(rows)
    assert merges == records
    assert broken_stick(merges) == stick
    return merges, stick


def table_rows(name):
    lines = (ROOT / "references/r/coniss" / name).read_text().splitlines()
    return [[int(v) for v in line.split("\t")[1:]] for line in lines[1:]]


@pytest.mark.parametrize("rows, cost", [([[0.0], [2.0]], [Fraction(2)]), ([[0.0], [1.0], [2.0]], None)])
def test_internal_hierarchy_cases(rows, cost):
    merges, _ = assert_oracle_agrees(rows)
    if cost:
        assert [m["cost"] for m in merges] == cost
    else:
        assert merges[0]["boundary"] == 1 and merges[0]["cost"] == merges[0]["runner_up"] == Fraction(1, 2)


@pytest.mark.parametrize("values, transform", [
    ([[1, 9]] * 4, "relative_abundance"), ([[1, 9]] * 4, "hellinger"),
    ([[1, 1], [1, 1 + 1e-15], [1, 1 + 2e-15]], "relative_abundance"),
    ([[1, 1], [1, 1 + 1e-15], [1, 1 + 2e-15]], "hellinger"),
    ([[1e300, 1e-300], [1e300, 1e300], [1e-300, 1e300]], "hellinger"),
    ([[3, 1e-323], [1, 1], [2, 1]], "hellinger"),
    ([[1, 0], [0, 1], [1, 0]], "relative_abundance"),
    ([[5, 0, 1], [5, 0, 1], [0, 4, 2], [0, 4, 2], [3, 3, 0]], "hellinger"),
])
def test_exact_oracle_on_public_tables(values, transform):
    merges, stick = assert_oracle_agrees(checked_coordinates(values, transform))
    if values[0] == [1, 9]:
        assert all(m["cost"] == 0 for m in merges) and retention(stick)["selected_zones"] == 1
    if values[0] == [1, 0]:
        assert [m["cost"] for m in merges] == [1, Fraction(1, 3)] and merges[0]["boundary"] == 1
        assert retention(stick) == {"rule": "broken_stick_consecutive_prefix", "selected_zones": 1,
                                    "stopped_at_rank": 1, "later_exceedances": [2]}
    if values[0] == [5, 0, 1]:
        assert [m["cost"] for m in merges[:2]] == [0, 0]


@pytest.mark.parametrize("transform", ["relative_abundance", "hellinger"])
def test_ward_identity_on_two_block_table(transform):
    assert_oracle_agrees(checked_coordinates(table_rows("two-block-30x8.dat"), transform))


def two_block_counts(transform_rows=None):
    values = table_rows("two-block-30x8.dat") if transform_rows is None else transform_rows
    return pk.counts(values, samples=[f"s{i + 1}" for i in range(len(values))],
                     taxa=[f"t{j + 1}" for j in range(len(values[0]))], positions=[10.0 * i for i in range(len(values))])


@pytest.mark.parametrize("transform", ["relative_abundance", "hellinger"])
def test_reported_values_are_nearest_doubles_of_oracle(transform):
    values = table_rows("two-block-30x8.dat")
    records, stick = oracle(checked_coordinates(values, transform))
    result = pk.coniss(two_block_counts(), transform=transform)
    assert result.merges["cost"].tolist() == [reference_round(r["cost"]) for r in records]
    assert result.merges["cumulative"].tolist() == [reference_round(r["cumulative"]) for r in records]
    assert result.broken_stick["expected"].tolist() == [reference_round(s["expected"]) for s in stick]
    assert result.total_dispersion == reference_round(records[-1]["cumulative"])


# rioja 1.0-7 reference on ordinary cases.

def test_reference_provenance_is_current():
    assert REFERENCE["packages"]["rioja"] == "1.0.7"
    assert REFERENCE["cases_sha256"] == hashlib.sha256((ROOT / "references/r/coniss/cases.json").read_bytes()).hexdigest()
    assert hashlib.sha256((ROOT / REFERENCE["generator"]).read_bytes()).hexdigest() == (
        "10085765373692bd765fd583c8f8fb1081d41d05899f4e96c8954b2499c2621c")


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda case: case["id"])
def test_matches_rioja(case):
    reference = next(item for item in REFERENCE["cases"] if item["id"] == case["id"])
    values = table_rows(case["input"])
    n = len(values)
    ids, taxa = [f"s{i + 1}" for i in range(n)], [f"t{j + 1}" for j in range(len(values[0]))]
    rows = coordinates(values, case["transform"], ids, taxa)
    assert rows == case["coordinates"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        record = pk.coniss(pk.counts(values, samples=ids, taxa=taxa, positions=[float(i) for i in range(n)]),
                           transform=case["transform"])
    flags = [w for w in record.warnings if w.code.startswith("small_margin")]
    assert [(w.code, w.details) for w in flags] == ([] if case["id"] != "public_tie" else
                                                    [("small_margin_merge", {"steps": [{"step": 1, "exact_tie": True}]})])
    rtol = REFERENCE["rtol"]
    cumulative = dict(zip(record.merges["boundary"].tolist(), record.merges["cumulative"].tolist()))
    assert all(math.isclose(cumulative[b], h, rel_tol=rtol) for b, h in enumerate(reference["per_boundary"], start=1))
    split_rank = dict(zip(record.boundaries["left_id"].tolist(), record.boundaries["split_rank"].tolist()))
    for k, partition in enumerate(reference["partitions"], start=1):
        labels, label = [], 1
        for i in range(n):
            labels.append(label)
            label += i + 1 < n and split_rank[ids[i]] <= k - 1
        assert labels == partition
    stick, expected = record.broken_stick, reference["bstick"]
    assert stick["zones"].tolist()[:-1] == expected["groups"]
    for gain, bs, ours_gain, ours_bs, exceeds in zip(expected["dispersion"], expected["expected"], stick["gain"],
                                                     stick["expected"], stick["exceeds"], strict=False):
        assert math.isclose(ours_gain, gain, rel_tol=rtol) and math.isclose(ours_bs, bs, rel_tol=rtol)
        assert bool(exceeds) == (gain > bs)
    assert math.isclose(stick["gain"][-1], reference["final_rank"]["gain"], rel_tol=rtol)
    assert math.isclose(stick["expected"][-1], reference["final_rank"]["expected"], rel_tol=rtol)
    if case["id"].startswith("two_block"):
        costs = record.merges["cost"].tolist()
        assert any(b < a for a, b in zip(costs, costs[1:])) and record.retention["later_exceedances"]


# Retention rule.

def stick_records(pairs):
    return [{"rank": r, "zones": r + 1, "gain": Fraction(g), "expected": Fraction(e), "exceeds": Fraction(g) > Fraction(e)}
            for r, (g, e) in enumerate(pairs, start=1)]


@pytest.mark.parametrize("pairs, zones, stopped, later", [
    ([(5, 3), (4, 2), (1, 2), (3, 1)], 3, 3, [4]),
    ([(5, 3), (2, 2), (3, 1)], 2, 2, [3]),
    ([(1, 2), (3, 1), (4, 1)], 1, 1, [2, 3]),
    ([(5, 3), (4, 2), (3, 1)], 4, None, []),
    ([(0, 0), (0, 0)], 1, 1, []),
])
def test_consecutive_prefix_retention(pairs, zones, stopped, later):
    assert retention(stick_records(pairs)) == {"rule": "broken_stick_consecutive_prefix", "selected_zones": zones,
                                               "stopped_at_rank": stopped, "later_exceedances": later}


# Public interface and refusals.

def table(values, positions=None, kind="counts"):
    n = len(values)
    positions = [10.0 * i for i in range(n)] if positions is None else positions
    ids, taxa = [f"s{i + 1}" for i in range(n)], [f"t{j + 1}" for j in range(len(values[0]))]
    if kind == "counts":
        return pk.counts(values, samples=ids, taxa=taxa, positions=positions)
    return pk.abundance(values, samples=ids, taxa=taxa, basis="quantity", positions=positions)


@pytest.mark.parametrize("positions", [[0, 10, 5], [0, 10, 10], [0, math.nan, 20], [0, math.inf, 20]])
def test_positions_must_be_strictly_monotonic_and_finite(positions):
    with pytest.raises(pk.PalaeoError) as caught:
        table([[1, 2], [3, 1], [2, 2]], positions)
    assert caught.value.code == "order_mismatch"


def test_decreasing_positions_label_but_do_not_change_the_hierarchy():
    values = table_rows("two-block-30x8.dat")
    up = pk.coniss(table(values), transform="hellinger")
    down = pk.coniss(table(values, [1000.0 - 10 * i for i in range(len(values))]), transform="hellinger")
    assert down.merges["cost"].tolist() == up.merges["cost"].tolist()
    assert down.zones["size"].tolist() == up.zones["size"].tolist()
    assert down.zones["first_position"][0] == 1000.0


def test_missing_positions_are_refused():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.coniss(pk.counts([[1, 2], [3, 1], [2, 2]]), transform="hellinger")
    assert caught.value.code == "missing_positions"


def test_three_samples_is_the_minimum():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.coniss(table([[1, 2], [3, 1]]), transform="hellinger")
    assert caught.value.code == "insufficient_samples"
    assert pk.coniss(table([[1, 2], [3, 1], [2, 2]]), transform="hellinger").n == 3


def test_resource_limit_before_computing(monkeypatch):
    monkeypatch.setattr(module, "zonation", lambda *a, **k: pytest.fail("computed"))
    with pytest.raises(pk.PalaeoError) as caught:
        pk.coniss(table([[1, 1]] * 2001), transform="hellinger")
    assert caught.value.code == "resource_limit"
    with pytest.raises(pk.PalaeoError) as caught:
        pk.coniss(table([[1] * 200_000] * 3), transform="hellinger")
    assert caught.value.code == "resource_limit"


@pytest.mark.parametrize("values, transform", [
    ([[3, 1e-323], [1, 1], [2, 1]], "relative_abundance"),               # coordinate below 2^-1022
    ([[1, 1e-200], [1, 2e-200], [1, 3e-200]], "relative_abundance"),     # costs below 2^-1022
])
def test_numerical_range_refusals(values, transform):
    with pytest.raises(pk.PalaeoError) as caught:
        pk.coniss(table(values, kind="abundance"), transform=transform)
    assert caught.value.code == "numerical_range"


def test_empty_samples_are_refused_and_must_be_excluded_explicitly():
    c = table([[1, 2], [0, 0], [3, 1], [2, 2]], [0, 99, 100, 120])
    with pytest.raises(pk.PalaeoError) as caught:
        pk.coniss(c, transform="hellinger")
    assert caught.value.code == "empty_samples"
    r = pk.coniss(pk.exclude(c, empty=True, reason="barren level"), transform="hellinger")
    assert r.positions.tolist() == [0.0, 100.0, 120.0]
    assert list(zip(r.boundaries["left_id"], r.boundaries["right_id"])) == [("s1", "s3"), ("s3", "s4")]


def test_tied_merge_costs_break_to_the_lowest_index_and_warn():
    r = pk.coniss(table([[1, 0], [0, 1], [1, 0]]), transform="relative_abundance")
    assert r.merges["boundary"].tolist() == [1, 2] and r.merges["cost"].tolist() == [1.0, 1 / 3]
    assert any(w.code == "small_margin_merge" for w in r.warnings)


def test_occurrences_and_measurements_are_refused():
    with pytest.raises(pk.PalaeoError) as caught:
        pk.coniss(pk.occurrences(table([[1, 0], [0, 1], [1, 1]])), transform="hellinger")
    assert caught.value.code == "wrong_kind"


def test_abundance_and_counts_give_identical_zonations():
    values = table_rows("dirichlet-40x12.dat")
    counted = pk.coniss(table(values), transform="relative_abundance")
    weighed = pk.coniss(table(np.asarray(values, dtype=float) * 0.5, kind="abundance"), transform="relative_abundance")
    assert counted.merges["cost"].tolist() == weighed.merges["cost"].tolist()


def test_save_and_replay_reproduce_exactly(tmp_path):
    result = pk.coniss(two_block_counts(), transform="hellinger")
    bundle = pk.save(result, tmp_path / "bundle")
    assert pk.inspect_bundle(bundle).intact
    assert pk.replay(bundle, rtol=0.0, atol=0.0).ok


def test_diagram_draws_from_the_result_alone():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    result = pk.coniss(two_block_counts(), transform="hellinger")
    fig, axes = result.plot(min_percent=2.0)
    assert len(axes) >= 2
    fig2, axes2 = result.plot(style="bars", zones=4)
    fig3, existing = plt.subplots(1, len(axes))
    supplied, panels = result.plot(ax=existing, min_percent=2.0)
    assert supplied is fig3 and panels == list(existing)
    assert all(a.has_data() and a.get_ylim() == axes[0].get_ylim() for a in panels)
    with pytest.raises(pk.PalaeoError) as caught:
        result.plot(ax=existing[:-1], min_percent=2.0)
    assert caught.value.code == "invalid_axes"
    plt.close(fig)
    plt.close(fig2)
    plt.close(fig3)
