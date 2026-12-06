"""Test-side runner for the frozen blind archive references/blind/2026-10-31/.

The archive's own runner.py drives the retired palaeo_agent API and is pinned by MANIFEST.sha256, so
it is left untouched. This module feeds the same fixture specifications through palaeokit, via the
legacy adapters, and evaluates them with the archive's check semantics (`derived`, `close`,
`evaluate_checks` and `relation` follow runner.py). The retired sensitivity comparison's statistics
(Pearson and average-rank Spearman correlation of distances, symmetric Procrustes m^2 and the
total-imbalance bound) are recomputed here from two palaeokit results with plain NumPy, following
the 0.2 package's sensitivity.py.
"""

import hashlib
import json
import warnings
from pathlib import Path

import numpy as np

import palaeokit as pk
from legacy_adapters import RENAMED_CODES, run

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "references/blind/2026-10-31"
FIXTURES = ARCHIVE / "fixtures"
COMMITTED_MANIFEST = "1e249c530fe5b7e5ef18ed3049cbe9c2919c7e29dda5cba47ec703e122731807"


def verify_manifest():
    """Number of verified entries; raises AssertionError on any hash mismatch."""
    manifest = (ARCHIVE / "MANIFEST.sha256").read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == COMMITTED_MANIFEST
    entries = manifest.decode().splitlines()
    for entry in entries:
        digest, name = entry.split("  ", 1)
        assert hashlib.sha256((ARCHIVE / name).read_bytes()).hexdigest() == digest, name
    return len(entries)


def fixtures():
    return json.loads((FIXTURES / "fixtures.json").read_text())["fixtures"]


def recorded_results():
    """Per-fixture records of the old implementation after the C04 repair (refusal codes, outcomes)."""
    return {item["id"]: item for item in json.loads((ARCHIVE / "results/after-repair.json").read_text())["results"]}


def run_spec(spec):
    inputs = {"input": (FIXTURES / spec["input"]).read_bytes()}
    if "metadata" in spec:
        inputs["metadata"] = (FIXTURES / spec["metadata"]).read_bytes()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", pk.PalaeoWarning)
        return run(spec["method"], spec, inputs)


def attempt(call):
    try:
        return "result", call()
    except pk.PalaeoError as exc:
        return "refusal", {"code": exc.code, "message": str(exc), "details": exc.details}


def recorded_code(code):
    return RENAMED_CODES.get(code, code)


def derived(result, path):
    if path in ("slope", "intercept", "correlation", "n", "n_input", "sample_ids", "positive_gram",
                "pearson_distance_correlation", "spearman_distance_correlation", "symmetric_procrustes_m2",
                "raw_count_total_imbalance_bound"):
        return result[path]
    if path == "residuals":
        return [pair["residual"] for pair in result["pairs"]]
    if path in ("warning_codes", "warning_codes_include"):
        return sorted(w["code"] for w in result["warnings"])
    if path == "excluded_ids":
        return sorted(e["sample_id"] for e in result["excluded"])
    if path == "excluded_reasons":
        return sorted({e["reason"] for e in result["excluded"]})
    if path == "distance_pairs":
        ids = result["sample_ids"]
        return {f"{a}|{b}": result["distances"][i][j] for i, a in enumerate(ids) for j, b in enumerate(ids) if i < j}
    if path == "diversity_by_id":
        return {d["sample_id"]: d for d in result["diversity"]}
    lam = np.asarray(result.get("eigenvalues", []), float)
    if path == "eigenvalues_nonnull_desc":
        return sorted((float(v) for v in lam if abs(v) > 1e-8 * np.abs(lam).max()), reverse=True)
    if path == "eigen_trace":
        return float(lam.sum())
    if path == "eigen_sumsq":
        return float((lam ** 2).sum())
    if path == "negative_count":
        return len(result["negative_eigenvalues"])
    if path == "abs_axis1":
        return [abs(row[0]) for row in result["coordinates"]]
    raise KeyError(path)


def close(actual, expected, tol):
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(expected) - set(actual):
            return False
        return all(close(actual[k], v, tol) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(
            close(a, e, tol) for a, e in zip(actual, expected))
    if isinstance(expected, str) or tol == 0:
        return actual == expected
    return abs(actual - expected) <= tol * max(1.0, abs(expected))


def evaluate_checks(result, checks):
    out = []
    for path, expected, tol in checks:
        actual = derived(result, path)
        if path == "warning_codes_include":
            ok = expected in actual
        elif path == "diversity_by_id":
            ok = all(actual.get(s, {}).get("richness") == e["richness"] and actual[s]["total"] == e["total"]
                     and close(actual[s]["shannon"], e["shannon"], tol) and close(actual[s]["simpson"], e["simpson"], tol)
                     for s, e in expected.items())
        else:
            ok = close(actual, expected, tol)
        out.append({"path": path, "ok": ok, "expected": expected, "actual": actual, "tol": tol})
    return out


def relation(kind, a, b, params, rtol):
    if kind == "rma_swap":
        pairs = [("slope_product", a["slope"] * b["slope"], 1.0),
                 ("intercept_swapped", b["intercept"], -a["intercept"] / a["slope"]),
                 ("r_equal", b["correlation"], a["correlation"])]
    elif kind == "rma_affine":
        sx, cx, sy, cy = params["sx"], params["cx"], params["sy"], params["cy"]
        slope = sy * a["slope"] / sx
        pairs = [("slope", b["slope"], slope), ("intercept", b["intercept"], sy * a["intercept"] - slope * cx + cy),
                 ("r", b["correlation"], a["correlation"] * (1 if sx * sy > 0 else -1))]
    else:
        raise KeyError(kind)
    return [{"path": name, "ok": close(actual, expected, rtol), "expected": expected, "actual": actual, "tol": rtol}
            for name, actual, expected in pairs]


def numeric_checks(fixture):
    """Run a result or relation fixture through palaeokit and return its evaluated checks."""
    expect = fixture["expect"]
    if expect["outcome"] == "relation":
        return relation(expect["relation"], run_spec(fixture["spec"]), run_spec(expect["partner"]),
                        expect.get("params"), expect["rtol"])
    return evaluate_checks(run_spec(fixture["spec"]), expect["checks"])


# ---------------------------------------------------------------------------------------------------------------------
# The retired sensitivity comparison's descriptive statistics, recomputed from two palaeokit results

def average_ranks(values):
    values = np.asarray(values, dtype=float)
    order = np.argsort(values, kind="stable")
    ranked = np.empty(len(values), dtype=float)
    start = 0
    while start < len(values):
        end = start + 1
        while end < len(values) and values[order[end]] == values[order[start]]:
            end += 1
        ranked[order[start:end]] = (start + end - 1) / 2 + 1
        start = end
    return ranked


def correlation(left, right):
    left, right = np.asarray(left, dtype=float), np.asarray(right, dtype=float)
    if len(left) < 2 or np.ptp(left) == 0 or np.ptp(right) == 0:
        return None
    return float(np.clip(np.corrcoef(left, right)[0, 1], -1, 1))


def procrustes_m2(left, right):
    left, right = np.asarray(left, dtype=float), np.asarray(right, dtype=float)
    left, right = left - left.mean(axis=0), right - right.mean(axis=0)
    norm_left, norm_right = np.linalg.norm(left), np.linalg.norm(right)
    if norm_left == 0 or norm_right == 0:
        return None
    singular_values = np.linalg.svd((left / norm_left).T @ (right / norm_right), compute_uv=False)
    return float(np.clip(1 - float(singular_values.sum()) ** 2, 0, 1))


def sensitivity_report(baseline, sensitivity):
    assert baseline["sample_ids"] == sensitivity["sample_ids"]
    d1, d2 = np.asarray(baseline["distances"]), np.asarray(sensitivity["distances"])
    upper = np.triu_indices(len(d1), 1)
    x, y = d1[upper], d2[upper]
    totals = np.asarray([row["total"] for row in baseline["diversity"]], dtype=float)
    return {"pearson_distance_correlation": correlation(x, y),
            "spearman_distance_correlation": correlation(average_ranks(x), average_ranks(y)),
            "symmetric_procrustes_m2": procrustes_m2(baseline["coordinates"], sensitivity["coordinates"]),
            "raw_count_total_imbalance_bound":
                (np.abs(totals[:, None] - totals[None, :]) / (totals[:, None] + totals[None, :])).tolist()}
