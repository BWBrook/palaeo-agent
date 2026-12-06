"""Paired comparison of two RMA fits on the same specimens by a seeded specimen bootstrap (ported, verified kernel)."""

import math
from typing import Literal

import numpy as np
from scipy.stats import binom

from ._data import Measurements, labels, pick_columns
from ._errors import PalaeoError, option
from ._registry import operation, used_seed
from ._regression import SUMMARY_KEYS, real_or_none, rma
from ._result import Result, Table

MAX_INDEX_ENTRIES = 2_000_000
CHUNK_ENTRIES = 250_000
BAND_LEVEL = 0.99
AXES = ("a_x", "a_y", "b_x", "b_y")
MIN_REPLICATES, MAX_REPLICATES = 999, 100_000
DRAW = "integers(0, n, size=(replicates, n), dtype=int64), one call, row r is replicate r"
LIMITATIONS = (
    "The percentile bootstrap is first-order approximate and assumes independent, exchangeable specimens",
    "The signed RMA slope is discontinuous at zero covariance; intervals are unreliable when replicate slopes change sign",
    "Endpoint bands describe Monte Carlo error at the declared replicate count, not sampling coverage",
    "No measurement-error model; the comparison does not identify which measurement definition is correct",
    "Marginal interval; make no joint claims with intervals from separate analyses",
)


def _columns(a_x, a_y, b_x, b_y, data, sample_ids):
    """({axis: list with None for missing}, ids, labels, warnings) from four sequences or a Measurements table."""
    names = dict(zip(AXES, (a_x, a_y, b_x, b_y)))
    if data is not None:
        if not isinstance(data, Measurements):
            raise PalaeoError("wrong_kind", "rma_paired data= must be a Measurements table",
                              hint="Declare it with measurements(x) or read_past(path, kind='measurements').")
        if not all(isinstance(name, str) for name in names.values()):
            raise PalaeoError("invalid_call", f"With data=, name a_x, a_y, b_x and b_y as strings; variables are {list(data.columns)}")
        for fit in ("a", "b"):
            if names[f"{fit}_x"] == names[f"{fit}_y"]:
                raise PalaeoError("same_column", "x and y must select different columns within a fit", fit=fit)
        selected, warnings = pick_columns(data, tuple(names.values()), ("a.x", "a.y", "b.x", "b.y"))
        for fit, (ix, iy) in (("a", selected[:2]), ("b", selected[2:])):
            if ix == iy:
                raise PalaeoError("same_column", "x and y must select different columns within a fit", fit=fit)
        cells = {axis: [None if math.isnan(v) else v for v in data.values[:, j].tolist()] for axis, j in zip(AXES, selected)}
        return cells, list(data.samples), {"a": (a_x, a_y), "b": (b_x, b_y)}, warnings
    if any(isinstance(name, str) for name in names.values()):
        raise PalaeoError("invalid_call", "rma_paired got a variable name without data=",
                          hint="Pass data=<Measurements> with four variable names, or pass four sequences.")
    cells = {axis: (value.tolist() if isinstance(value, np.ndarray) else list(value)) for axis, value in names.items()}
    n = len(cells["a_x"])
    ids = [str(i + 1) for i in range(n)] if sample_ids is None else list(sample_ids)
    if any(len(column) != n for column in cells.values()) or len(ids) != n:
        raise PalaeoError("pair_alignment", "a_x, a_y, b_x, b_y and sample IDs must have equal lengths")
    return cells, labels(ids, "sample"), {"a": ("a_x", "a_y"), "b": ("b_x", "b_y")}, []


def _signed_slopes(x, y):
    """Signed RMA slopes of each row of x and y (replicates by specimens), with undefined rows flagged by reason."""
    try:
        with np.errstate(over="raise", invalid="raise"):
            sd_x, sd_y = x.std(axis=1, ddof=1), y.std(axis=1, ddof=1)
            covariance = ((x - x.mean(axis=1, keepdims=True)) * (y - y.mean(axis=1, keepdims=True))).sum(axis=1)
    except FloatingPointError as exc:
        raise PalaeoError("numerical_range", "Bootstrap refits exceed the supported numerical range") from exc
    zero_variance = (sd_x == 0) | (sd_y == 0)
    zero_covariance = ~zero_variance & (covariance == 0)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        slopes = np.copysign(sd_y / sd_x, covariance)
    if not np.isfinite(slopes[~zero_variance & ~zero_covariance]).all():
        raise PalaeoError("numerical_range", "Bootstrap slopes exceed the supported numerical range")
    return slopes, zero_variance, zero_covariance


def bootstrap_slopes(analysed, replicates, seed):
    """Replicate slopes for fits a and b; one int64 index draw, refitted in chunks within the index budget."""
    n = len(analysed["a_x"])
    rng = np.random.Generator(np.random.PCG64(seed))
    index = rng.integers(0, n, size=(replicates, n), dtype=np.int64)
    chunk = max(1, CHUNK_ENTRIES // n)
    slopes = {"a": np.empty(replicates), "b": np.empty(replicates)}
    undefined = {fit: {"zero_variance": 0, "zero_covariance": 0} for fit in ("a", "b")}
    for start in range(0, replicates, chunk):
        rows = index[start:start + chunk]
        for fit in ("a", "b"):
            values, zero_variance, zero_covariance = _signed_slopes(analysed[f"{fit}_x"][rows], analysed[f"{fit}_y"][rows])
            slopes[fit][start:start + chunk] = values
            undefined[fit]["zero_variance"] += int(zero_variance.sum())
            undefined[fit]["zero_covariance"] += int(zero_covariance.sum())
    return slopes, undefined


def summarise(slope_a, slope_b, difference, confidence, observed):
    """Interval, standard error, Monte Carlo endpoint bands, resolution and sign changes from saved replicates."""
    d = np.asarray(difference, dtype=np.float64)
    if not np.isfinite(d).all():
        raise PalaeoError("numerical_range", "Bootstrap differences exceed the supported numerical range")
    replicates = len(d)
    quantiles = [(1 - confidence) / 2, (1 + confidence) / 2]
    try:
        with np.errstate(over="raise", invalid="raise"):
            interval = [float(value) for value in np.quantile(d, quantiles, method="linear")]
            standard_error = float(np.std(d, ddof=1))
    except FloatingPointError as exc:
        raise PalaeoError("numerical_range", "Bootstrap summaries exceed the supported numerical range") from exc
    if not all(np.isfinite([*interval, standard_error])):
        raise PalaeoError("numerical_range", "Bootstrap summaries exceed the supported numerical range")
    ordered = np.sort(d)
    bands = []
    for q in quantiles:
        low = int(binom.ppf((1 - BAND_LEVEL) / 2, replicates, q))
        high = int(binom.ppf((1 + BAND_LEVEL) / 2, replicates, q)) + 1
        bands.append({"quantile": q, "order_statistics": [low, high],
                      "band": [float(ordered[low - 1]) if low > 0 else None,
                               float(ordered[high - 1]) if high <= replicates else None],
                      "unbounded": low == 0 or high == replicates + 1})
    lower, upper = bands[0]["band"], bands[1]["band"]
    if any(band["unbounded"] for band in bands):
        resolution = "monte_carlo_unresolved"
    elif lower[0] > 0 or upper[1] < 0:
        resolution = "zero_excluded"
    elif lower[1] <= 0 <= upper[0]:
        resolution = "zero_included"
    else:
        resolution = "monte_carlo_unresolved"
    sign_changes = {fit: int(np.sum(np.sign(np.asarray(values)) != np.sign(observed[fit])))
                    for fit, values in (("a", slope_a), ("b", slope_b))}
    return {"interval": interval, "standard_error": standard_error, "band_level": BAND_LEVEL,
            "endpoint_bands": bands, "resolution": resolution, "sign_changes": sign_changes}


def _sign_warning(sign_changes):
    if not any(sign_changes.values()):
        return []
    return [{"code": "bootstrap_sign_changes",
             "message": "Some replicate slopes change sign; the signed statistic is discontinuous at zero covariance "
                        "and the percentile interval is unreliable across it",
             "details": dict(sign_changes)}]


def _settings(replicates, confidence):
    if isinstance(replicates, bool) or not isinstance(replicates, (int, np.integer)) or not MIN_REPLICATES <= replicates <= MAX_REPLICATES:
        raise PalaeoError("invalid_option", f"replicates must be an integer from {MIN_REPLICATES} to {MAX_REPLICATES}",
                          replicates=replicates)
    if isinstance(confidence, bool) or not isinstance(confidence, float) or not 0 < confidence < 1:
        raise PalaeoError("invalid_option", "confidence must be a float strictly between 0 and 1")
    return int(replicates), confidence


def _fit_summary(xs, ys, ids, transform, names):
    result = rma.operation.kernel(xs, ys, sample_ids=ids, transform=transform, missing="error")
    return {"x": names[0], "y": names[1], **{key: result[key] for key in SUMMARY_KEYS},
            "x_raw_range": list(result["x_raw_range"]), "y_raw_range": list(result["y_raw_range"]),
            "warnings": [item.as_dict() for item in result.warnings]}


@operation(domain="univariate", summary="Paired comparison of two RMA slopes on the same specimens by seeded specimen bootstrap",
           keywords=("rma", "sma", "paired", "bootstrap", "slope difference", "measurement definition", "allometry",
                     "method comparison", "caliper", "reduced major axis"),
           conventions=("difference = slope_b - slope_a of signed RMA slopes (N-1 standard deviations)",
                        "bootstrap: one PCG64 draw integers(0, n, size=(replicates, n), int64); row r is replicate r; "
                        "both slopes refitted on the same resampled specimens",
                        "percentile interval: numpy quantile method 'linear' (R quantile type 7); standard error with ddof=1",
                        "endpoint bands: 99% binomial order-statistic bands for each percentile; resolution "
                        "zero_excluded / zero_included / monte_carlo_unresolved",
                        "no replicate is dropped or redrawn; any undefined replicate slope refuses the analysis"),
           variants=("transform", "missing"), plot="regression:line")
def rma_paired(a_x, a_y, b_x, b_y, *, data=None, transform: Literal["none", "log10"] = "none",
               missing: Literal["error", "drop_pairs"] = "error", replicates: int = 1999, confidence: float = 0.95,
               sample_ids=None, seed: int | None = None):
    """Compare two RMA slopes measured on the same specimens, with a seeded specimen-bootstrap interval.

    Use it when two measurement definitions (two instruments, two landmark schemes) are taken on the same
    specimens and the question is whether the allometric slope depends on the definition. Fit a is
    `a_y` on `a_x`, fit b is `b_y` on `b_x`; the fits may share a column. Pass four sequences, or
    `data=` a Measurements table and four variable names. A specimen missing any of the four values
    is excluded only under `missing="drop_pairs"`.

    Each replicate resamples specimens with replacement and refits both slopes on the same draw, so the
    pairing is preserved. The percentile interval is first-order approximate; the endpoint bands say
    whether the interval's relation to zero is resolved at this replicate count.

    Fields: `difference` (slope_b - slope_a), `fit_a`, `fit_b` (RMA summaries), `bootstrap` (`interval`,
    `standard_error`, `endpoint_bands`, `resolution`, `sign_changes` and every replicate's `slope_a`,
    `slope_b`, `difference`), `pairs` (raw and analysed values), `excluded`, `n`.

    >>> import palaeokit as pk
    >>> L = [5.1, 6.0, 7.2, 8.1, 9.3, 10.2, 11.4, 12.0]
    >>> W = [4.0, 4.9, 5.7, 6.8, 7.4, 8.6, 9.1, 10.2]
    >>> W2 = [4.1, 4.8, 5.9, 6.6, 7.6, 8.5, 9.4, 10.0]
    >>> r = pk.rma_paired(L, W, L, W2, transform="log10", replicates=999, seed=1)
    >>> round(r.difference, 4), r.bootstrap.resolution
    (-0.0128, 'zero_included')
    """
    option(transform, ("none", "log10"), "transform")
    option(missing, ("error", "drop_pairs"), "missing")
    replicates, confidence = _settings(replicates, confidence)
    cells, ids, names, selection = _columns(a_x, a_y, b_x, b_y, data, sample_ids)
    pairs, excluded = [], []
    for i, sample_id in enumerate(ids):
        row = {axis: cells[axis][i] for axis in AXES}
        for axis, value in row.items():
            if value is not None and real_or_none(value) is None:
                raise PalaeoError("invalid_numeric", "Measurements must be finite real numbers within float64 range or declared missing",
                                  sample_id=sample_id, column=axis)
        absent = [axis for axis in AXES if row[axis] is None]
        if absent:
            excluded.append({"sample_id": sample_id, "reason": "declared_missing_value", "columns": absent})
            continue
        pair = {"sample_id": sample_id, **{f"{axis}_raw": float(row[axis]) for axis in AXES}}
        if transform == "log10" and any(pair[f"{axis}_raw"] <= 0 for axis in AXES):
            raise PalaeoError("nonpositive_log", "log10 requires positive measurements", sample_id=sample_id)
        pairs.append(pair)
    if excluded and missing == "error":
        raise PalaeoError("missing_pairs", "Declared missing measurements require an explicit drop_pairs policy",
                          hint="Pass missing='drop_pairs' to analyse complete specimens only.", excluded=excluded)
    n = len(pairs)
    if n < 3:
        raise PalaeoError("insufficient_pairs", "At least three complete specimens are required", n=n)
    if replicates * n > MAX_INDEX_ENTRIES:
        raise PalaeoError("resource_limit", "Bootstrap index matrix exceeds the allocation budget",
                          hint="Reduce replicates so that replicates x n is at most 2,000,000.",
                          entries=replicates * n, limit=MAX_INDEX_ENTRIES)
    retained = [pair["sample_id"] for pair in pairs]
    fits = {fit: _fit_summary([pair[f"{fit}_x_raw"] for pair in pairs], [pair[f"{fit}_y_raw"] for pair in pairs],
                              retained, transform, names[fit]) for fit in ("a", "b")}
    analysed = {}
    for axis in AXES:
        raw = np.asarray([pair[f"{axis}_raw"] for pair in pairs], dtype=np.float64)
        analysed[axis] = np.log10(raw) if transform == "log10" else raw
    seed = used_seed(seed)
    slopes, undefined = bootstrap_slopes(analysed, replicates, seed)
    if any(count for fit in undefined.values() for count in fit.values()):
        raise PalaeoError("degenerate_bootstrap", "Some bootstrap replicates have an undefined RMA slope; no draw is "
                          "dropped or redrawn", undefined=undefined, replicates=replicates)
    with np.errstate(over="ignore", invalid="ignore"):
        difference = slopes["b"] - slopes["a"]
    observed = {fit: fits[fit]["slope"] for fit in ("a", "b")}
    summary = summarise(slopes["a"], slopes["b"], difference, confidence, observed)
    observed_difference = fits["b"]["slope"] - fits["a"]["slope"]
    if not np.isfinite(observed_difference):
        raise PalaeoError("numerical_range", "Observed slope difference exceeds the supported numerical range")
    table = Table({**{f"{axis}_raw": [pair[f"{axis}_raw"] for pair in pairs] for axis in AXES},
                   **{axis: analysed[axis] for axis in AXES}}, index=retained, index_name="sample_id")
    warnings = list(selection) + _sign_warning(summary["sign_changes"])
    for fit in ("a", "b"):
        warnings += [{**item, "message": f"fit {fit}: {item['message']}"} for item in fits[fit]["warnings"]]
    return Result("rma_paired", {
        "transform": transform, "missing": missing, "n_input": len(ids), "n": n, "excluded": excluded,
        "fit_a": fits["a"], "fit_b": fits["b"], "difference": observed_difference,
        "bootstrap": {"replicates": replicates, "seed": seed, "bit_generator": "PCG64", "numpy_version": np.__version__,
                      "dtype": "int64", "draw": DRAW, "confidence": confidence, **summary,
                      "slope_a": slopes["a"], "slope_b": slopes["b"], "difference": difference},
        "pairs": table, "limitations": LIMITATIONS},
        warnings=warnings,
        diagnostics=[{"code": "percentile_bootstrap",
                      "message": "First-order percentile interval from a specimen bootstrap; assumes independent, exchangeable specimens"}],
        headline=("difference", "n"))
