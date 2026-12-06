"""Palaeoenvironmental calibration (transfer functions): MAT, WA and WA-PLS, with stated validation."""

import math
from typing import Literal, NamedTuple

import numpy as np

from ._data import Abundance, Container, Counts, as_container, is_frame, labels, require_nonempty, square_guard, vector
from ._errors import PalaeoError, option
from ._registry import frame_index, operation
from ._result import Result, Table

VALIDATIONS = ("none", "loo", "bootstrap")
DISTANCE_FLOOR = 1e-6
MAX_BIAS_BINS = 10
MAX_BOOT = 100_000
WHY = "Calibration works on relative abundances of taxa, computed here from counts or abundances"

PERFORMANCE = ("rmse: sqrt(mean((observed - predicted)^2)) with no degrees-of-freedom correction; called RMSEP when cross-validated",
               "r2: squared Pearson correlation of observed and predicted",
               "average_bias: mean(observed - predicted); residuals are observed - predicted throughout",
               "maximum_bias: observed range cut into 10 equal-width intervals (right-closed, lowest included); "
               "largest |mean residual| over non-empty intervals (rioja .max.bias)",
               "bootstrap: replicate b draws n training indices with numpy.random.default_rng(seed).integers(0, n, n); "
               "out-of-bag samples are predicted from the in-bag fit; RMSEP = sqrt(mean_i mean_b (x_i - xhat_ib)^2) over "
               "out-of-bag predictions; predicted_cv is the mean out-of-bag prediction",
               "bootstrap fossil SEP = sqrt(v1^2 + v2^2), v1 the SD over replicates of the fossil prediction, v2 the RMSE of "
               "observed - predicted_cv (Birks et al. 1990; rioja predict(sse = TRUE))",
               "rows are closed to proportions before fitting, so counts and the same data as proportions give identical results")
ALIGNMENT_RULE = ("Fossil and training taxa are matched by exact name. Taxa found only in the fossil table have no training "
                  "information: MAT keeps them in the squared-chord distance (they raise dissimilarity to every analogue, as "
                  "rioja's Merge does); WA and WA-PLS drop them and take the weighted average over the shared taxa. Training "
                  "taxa absent from the fossil table count as zero. A fossil sample sharing no taxon with the training set is "
                  "withheld.")


# ---------------------------------------------------------------------------------------------------------------------
# Input handling shared by the three methods

def _closed(table):
    values = np.asarray(table.values, dtype=np.float64)
    return values / values.sum(axis=1)[:, None]


def _environment(table, source):
    if isinstance(source, str):
        return source, vector(table.meta(source), name=source)
    name, ids = "environment", None
    if getattr(source, "ndim", None) == 1 and callable(getattr(source, "to_frame", None)):
        source = source.to_frame()
    if isinstance(source, dict):
        ids, source = list(source), list(source.values())
    elif isinstance(source, (Container, Table)) or is_frame(source):
        if len(source.columns) != 1:
            raise PalaeoError("invalid_vector", "Supply one environmental variable per labelled training sample")
        name = str(next(iter(source.columns)))
        if isinstance(source, Table):
            ids, source = source.index, source[name]
        elif isinstance(source, Container):
            ids, source = source.samples, source.values[:, 0]
        else:
            ids, source = frame_index(source), source.to_numpy()[:, 0]
    env = vector(source, name=name)
    if ids is not None:
        ids = labels(ids, "environment_sample")
        lookup = {sample: i for i, sample in enumerate(ids)}
        if len(env) != len(ids) or set(ids) != set(table.samples):
            raise PalaeoError("matrix_alignment", "Environmental and assemblage sample IDs must match exactly",
                              missing=sorted(set(table.samples) - set(ids)), extra=sorted(set(ids) - set(table.samples)))
        env = env[[lookup[sample] for sample in table.samples]]
    return name, env


def _training(x, environment, op):
    table = as_container(x, (Counts, Abundance), op, WHY)
    require_nonempty(table, op)
    name, env = _environment(table, environment)
    if len(env) != len(table.samples):
        raise PalaeoError("matrix_alignment", "The environmental vector needs one value per training sample",
                          values=len(env), samples=len(table.samples))
    if len(env) < 3:
        raise PalaeoError("insufficient_samples", f"{op} needs at least three training samples", retained=len(env))
    if np.ptp(env) == 0:
        raise PalaeoError("constant_environment", "The environmental variable is constant over the training set, so there "
                          "is no gradient to calibrate", hint="Check that the right variable was supplied.", value=float(env[0]))
    proportions = _closed(table)
    present = proportions.sum(axis=0) > 0
    taxa = [name_ for name_, keep in zip(table.taxa, present) if keep]
    dropped = [name_ for name_, keep in zip(table.taxa, present) if not keep]
    diagnostics = [{"code": "closed_to_proportions",
                    "message": f"Each training sample was divided by its total ({table.kind} input); calibration uses proportions",
                    "details": {"kind": table.kind, "basis": table.attrs.get("basis")}}]
    if dropped:
        diagnostics.append({"code": "empty_training_taxa",
                            "message": f"{len(dropped)} taxa are absent from every training sample and carry no information; "
                                       "they are treated as absent from the training set", "details": {"taxa": dropped}})
    return table, proportions[:, present], taxa, env, name, diagnostics


class _Fossil(NamedTuple):
    table: Container
    proportions: np.ndarray
    unmatched: np.ndarray
    alignment: dict
    warnings: list


def _fossil(fossil, taxa, op):
    """Fossil proportions aligned to the training taxa, the mass in fossil-only taxa, and the alignment record."""
    if fossil is None:
        return None
    table = as_container(fossil, (Counts, Abundance), op, WHY)
    require_nonempty(table, op)
    full = _closed(table)
    index = {name: j for j, name in enumerate(taxa)}
    aligned = np.zeros((len(table.samples), len(taxa)))
    unmatched = np.zeros(len(table.samples))
    fossil_only = []
    for j, name in enumerate(table.taxa):
        if name in index:
            aligned[:, index[name]] = full[:, j]
        else:
            unmatched += full[:, j]
            if full[:, j].any():
                fossil_only.append(name)
    present = set(table.taxa)
    training_only = [name for name in taxa if name not in present]
    folded = {name.strip().casefold(): name for name in taxa}
    near = [[name, folded[name.strip().casefold()]] for name in fossil_only if name.strip().casefold() in folded]
    record = {"rule": ALIGNMENT_RULE, "fossil_only": fossil_only, "training_only": training_only, "near_matches": near}
    warnings = []
    if near:
        warnings.append({"code": "near_duplicate_taxa",
                         "message": "Some fossil-only taxa differ from training taxa only by case or padding; they were not "
                                    "matched. Harmonise names with map_taxa if they are the same taxon",
                         "details": {"pairs": near}})
    return _Fossil(table, aligned, unmatched, record, warnings)


def _check_int(value, name, low, high=None):
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or value < low or (high is not None and value > high):
        bound = f"between {low} and {high}" if high is not None else f"at least {low}"
        raise PalaeoError("invalid_option", f"{name} must be an integer {bound}; got {value!r}")
    return int(value)


def _bin_codes(observed):
    lo, hi = float(observed.min()), float(observed.max())
    edges = np.linspace(lo, hi, MAX_BIAS_BINS + 1)
    codes = np.searchsorted(edges, observed, side="left") - 1
    return np.clip(codes, 0, MAX_BIAS_BINS - 1)


def _performance(observed, predicted, rmse=None):
    """RMSE, R2, average and maximum bias over the samples that have a prediction."""
    ok = np.isfinite(predicted)
    n = int(ok.sum())
    counts = {"n": n, "n_predicted": n, "n_withheld": len(observed) - n}
    if n < 2:
        return {"rmse": math.nan, "r2": math.nan, "average_bias": math.nan, "maximum_bias": math.nan, **counts}
    residual = observed[ok] - predicted[ok]
    codes = _bin_codes(observed)[ok]
    means = [residual[codes == j].mean() for j in range(MAX_BIAS_BINS) if (codes == j).any()]
    spread = predicted[ok].std() * observed[ok].std()
    r2 = float(np.corrcoef(observed[ok], predicted[ok])[0, 1] ** 2) if spread > 0 else math.nan
    return {"rmse": float(np.sqrt(np.mean(residual**2))) if rmse is None else float(rmse), "r2": r2,
            "average_bias": float(residual.mean()), "maximum_bias": float(np.max(np.abs(means))), **counts}


def _performance_table(rows):
    keys = rows[0][1]
    return Table({key: [row[key] for _, row in rows] for key in keys}, index=[name for name, _ in rows], index_name="validation")


def _bootstrap_draws(rng, n):
    drawn = rng.integers(0, n, size=n)
    out = np.setdiff1d(np.arange(n), drawn)
    return drawn, out


class _Validation(NamedTuple):
    predicted: np.ndarray | None
    rmsep: list
    n_oob: np.ndarray | None
    undefined: int
    fossil_sep: np.ndarray | None


def _validate(env, validation, n_boot, seed, predict, *, components=1, n_fossil=0, loo=None):
    """Refit on training indices and predict query indices (modern sites, followed by optional fossils)."""
    n = len(env)
    if validation != "bootstrap":
        if validation == "loo" and loo is None:
            rows = np.arange(n)
            loo = np.vstack([predict(rows[rows != i], [i]) for i in rows])
        undefined = int((~np.isfinite(loo[:, -1])).sum()) if loo is not None else 0
        return _Validation(loo, [None] * components, None, undefined, None)

    from ._registry import used_seed
    rng = np.random.default_rng(used_seed(seed))
    fossil_ids = np.arange(n, n + n_fossil)
    n_oob, used = np.zeros(n, dtype=int), np.zeros((n, components), dtype=int)
    totals, squared = np.zeros((n, components)), np.zeros((n, components))
    f_count, f_mean, f_m2 = np.zeros(n_fossil, dtype=int), np.zeros(n_fossil), np.zeros(n_fossil)
    for _ in range(n_boot):
        train, test = _bootstrap_draws(rng, n)
        query = np.concatenate((test, fossil_ids))
        if not len(query):
            continue
        prediction = predict(train, query)
        modern = prediction[:len(test)]
        ok = np.isfinite(modern)
        n_oob[test] += 1
        used[test] += ok
        totals[test] += np.where(ok, modern, 0.0)
        squared[test] += np.where(ok, (env[test, None] - modern) ** 2, 0.0)
        fossil = prediction[len(test):, -1]
        ok = np.isfinite(fossil)
        f_count[ok] += 1
        delta = fossil[ok] - f_mean[ok]
        f_mean[ok] += delta / f_count[ok]
        f_m2[ok] += delta * (fossil[ok] - f_mean[ok])
    denom = np.where(used > 0, used, np.nan)
    means, site_mse = totals / denom, squared / denom
    rmsep = [float(np.sqrt(np.mean(col[np.isfinite(col)]))) if np.isfinite(col).any() else math.nan for col in site_mse.T]
    ok = np.isfinite(means[:, -1])
    v2_squared = np.mean((env[ok] - means[ok, -1]) ** 2) if ok.any() else math.nan
    sep = np.sqrt(f_m2 / np.where(f_count > 1, f_count - 1, np.nan) + v2_squared)
    return _Validation(means, rmsep, n_oob, int((n_oob - used[:, -1]).sum()), sep)


def _assemble(op, fields, table, env, fitted, cv, validation, extra_training, fossil, fossil_columns, warnings, diagnostics):
    rows = [("apparent", _performance(env, fitted))]
    training = {"observed": env, "fitted": fitted, "residual": env - fitted}
    if validation != "none":
        predicted = cv.predicted[:, -1]
        rows.append((validation, _performance(env, predicted, cv.rmsep[-1])))
        training.update({"predicted_cv": predicted, "residual_cv": env - predicted})
        if op != "mat":
            warnings += _undefined_warning(cv.undefined, "cross-validated")
        if rows[-1][1]["n"] < 2:
            warnings.append({"code": "no_performance",
                             "message": "Fewer than two training samples received a cross-validated prediction, so validation "
                                        "statistics are undefined (NaN)"})
    if cv.n_oob is not None:
        training["n_out_of_bag"] = cv.n_oob
        warnings += _oob_warning(cv.n_oob, table.samples)
    training.update(extra_training)
    performance = _performance_table(rows)
    fossil_part = {"fossil": None, "taxa": None, "fossil_positions": None}
    if fossil is not None:
        no_shared = ~fossil.proportions.any(axis=1)
        if cv.fossil_sep is not None:
            fossil_columns["sep"] = np.where(np.isfinite(fossil_columns["predicted"]), cv.fossil_sep, np.nan)
        fossil_part = {"fossil": _fossil_table(fossil.table, fossil_columns, fossil.unmatched, no_shared),
                       **_fossil_fields(fossil.table, fossil.alignment)}
        warnings += fossil.warnings + _no_shared_warning(no_shared, fossil.table)
        diagnostics.append({"code": "taxon_alignment", "message": ALIGNMENT_RULE, "details": fossil.alignment})
    out = {"method": op, "validation": validation, "n_train": len(env), **fields,
           "average_bias_direction": "observed - predicted",
           "n_predicted": rows[-1][1]["n_predicted"], "n_withheld": rows[-1][1]["n_withheld"],
           "performance": performance,
           "rmsep": None if validation == "none" else rows[-1][1]["rmse"],
           "training": Table(training, index=table.samples, index_name="sample"), **fossil_part}
    return Result(op, out, warnings=warnings, diagnostics=diagnostics, headline=("performance",))


def _fossil_table(ftable, columns, unmatched, no_shared):
    data = dict(columns)
    data["unmatched_fraction"] = unmatched
    data["no_shared_taxa"] = no_shared
    if ftable.positions is not None:
        data = {"position": np.asarray(ftable.positions.values), **data}
    return Table(data, index=ftable.samples, index_name="sample")


def _fossil_fields(ftable, record):
    positions = None if ftable.positions is None else {"name": ftable.positions.name, "unit": ftable.positions.unit}
    return {"taxa": record, "fossil_positions": positions}


def _no_shared_warning(no_shared, ftable):
    if not no_shared.any():
        return []
    names = [s for s, flag in zip(ftable.samples, no_shared) if flag]
    return [{"code": "no_shared_taxa",
             "message": f"{len(names)} fossil samples share no taxon with the training set; their predictions are withheld (NaN)",
             "details": {"samples": names}}]


def _undefined_warning(count, where):
    if not count:
        return []
    return [{"code": "undefined_predictions",
             "message": f"{count} {where} predictions are undefined (a training subset without a usable gradient, taxa or "
                        "component) and are withheld (NaN)", "details": {"count": int(count)}}]


def _oob_warning(n_oob, samples):
    never = [s for s, count in zip(samples, n_oob) if count == 0]
    if not never:
        return []
    return [{"code": "never_out_of_bag",
             "message": f"{len(never)} training samples were never out of bag; increase n_boot",
             "details": {"samples": never}}]


def _settings(validation, n_boot):
    option(validation, VALIDATIONS, "validation")
    return _check_int(n_boot, "n_boot", 2, MAX_BOOT)


# ---------------------------------------------------------------------------------------------------------------------
# Modern analogue technique

def _sq_chord_rows(roots_a, roots_b):
    out = np.empty((len(roots_a), len(roots_b)))
    for i, row in enumerate(roots_a):
        out[i] = ((roots_b - row) ** 2).sum(axis=1)
    return out


def _mat_predict(distances, env, k, cutoff, weighting, shared):
    """Predictions from the k nearest analogues that lie within the cutoff (ties broken by training order)."""
    order = np.argsort(distances, axis=1, kind="stable")[:, :k]
    nearest = np.take_along_axis(distances, order, axis=1)
    values = env[order]
    qualifies = (nearest <= cutoff) & shared[:, None]
    used = qualifies.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        if weighting == "mean":
            predicted = np.where(qualifies, values, 0.0).sum(axis=1) / used
        else:
            weights = np.where(qualifies, 1.0 / np.maximum(nearest, DISTANCE_FLOOR), 0.0)
            predicted = (weights * values).sum(axis=1) / weights.sum(axis=1)
    predicted = np.where(used > 0, predicted, np.nan)
    spread = np.full(len(distances), np.nan)
    for i in range(len(distances)):
        if used[i] >= 2:
            spread[i] = values[i][qualifies[i]].std(ddof=1)
    return predicted, used, distances.min(axis=1), spread


@operation(domain="calibration", summary="Modern analogue technique: squared-chord k nearest analogues with a declared cutoff and abstention",
           keywords=("mat", "modern analogue", "analogue", "transfer function", "calibration", "reconstruction",
                     "palaeoenvironment", "squared chord", "nearest neighbour", "no analogue", "pollen", "diatom",
                     "temperature", "rmsep"),
           conventions=("squared-chord distance sum((sqrt p - sqrt q)^2) on proportions (0..2); rioja's paldist works on the "
                        "values as given, so percentages give 100x larger distances",
                        "weighting='mean': mean of the analogues' values; 'inverse_distance': weights 1/max(d, 1e-6) (rioja's floor)",
                        "only analogues with d <= cutoff are used, up to k; a site with no qualifying analogue or no taxon "
                        "shared with the training fold is withheld (NaN, no_analogue)",
                        "each training sample is excluded from its own analogues by identity, so the apparent fit is "
                        "leave-one-out (rioja's fitted values skip the nearest sample instead)",
                        "ties in distance are broken by training-table order (R's stable order())",
                        *PERFORMANCE, ALIGNMENT_RULE),
           variants=("weighting", "validation"), plot="calibration:plot")
def mat(training, environment, *, fossil=None, k: int = 5, cutoff: float,
        weighting: Literal["mean", "inverse_distance"] = "mean",
        validation: Literal["none", "loo", "bootstrap"] = "loo", n_boot: int = 1000, seed: int | None = None):
    """Modern analogue technique (MAT) calibration with a declared no-analogue cutoff.

    `training` is a Counts or Abundance table of modern samples (samples by taxa); `environment` is
    the observed value of each training sample (an aligned sequence, metadata column, or sample-labelled vector).
    `fossil` is an optional Counts or Abundance table to reconstruct. Every sample is closed to
    proportions and compared by squared-chord distance (0 identical .. 2 no shared taxa).

    A prediction uses the `k` nearest analogues that lie within `cutoff`; analogues beyond the cutoff
    never contribute. When none qualifies the value is withheld (NaN) and flagged `no_analogue`, with a
    warning that counts the samples affected. Choose the cutoff before looking at the reconstruction;
    a common choice is a low percentile of the modern pairwise distances, which are reported in
    `training_distance_quantiles`. Even at `cutoff=2.0`, a site must share a taxon with its training set.

    Validation: `"loo"` predicts each training sample from the others (for MAT this is the apparent
    fit too, because a sample is never its own analogue); `"bootstrap"` refits on `n_boot` resamples
    and predicts the out-of-bag samples, and adds a sample-specific error `sep` for fossil samples.

    Fields: `performance` (rows `apparent` and the validation; columns `rmse`, `r2`, `average_bias`,
    `maximum_bias`, `n_predicted`, `n_withheld`), `rmsep`, `training` (observed, fitted, residual = observed - predicted,
    cross-validated predictions, `min_distance`, `n_analogues`, `no_analogue`), `fossil` (predicted,
    `min_distance` to the nearest training sample, `n_analogues`, `analogue_sd`, `no_analogue`,
    `unmatched_fraction`, `no_shared_taxa`, and `sep` under bootstrap), and the `taxa` alignment record.

    >>> import palaeokit as pk
    >>> train = pk.counts([[8, 2, 0], [6, 4, 0], [2, 6, 1], [0, 4, 6], [0, 1, 9]])
    >>> r = pk.mat(train, [2.0, 4.0, 6.0, 8.0, 10.0], k=1, cutoff=2.0)
    >>> r.training["predicted_cv"].tolist()
    [4.0, 2.0, 4.0, 10.0, 8.0]
    """
    option(weighting, ("mean", "inverse_distance"), "weighting")
    n_boot = _settings(validation, n_boot)
    k = _check_int(k, "k", 1)
    if isinstance(cutoff, bool) or not isinstance(cutoff, (int, float)) or math.isnan(cutoff) or cutoff < 0:
        raise PalaeoError("invalid_option", "cutoff must be a non-negative squared-chord dissimilarity (0..2; 2 admits all)")
    cutoff = float(cutoff)
    table, proportions, taxa, env, name, diagnostics = _training(training, environment, "mat")
    n = len(env)
    if n < k + 1:
        raise PalaeoError("insufficient_samples", f"MAT with k={k} needs at least k + 1 = {k + 1} training samples, because "
                          "each sample is predicted from the others", hint="Reduce k or add training samples.",
                          retained=n, k=k)
    square_guard(n, 3, "The training distance matrix")
    fossil = _fossil(fossil, taxa, "mat")
    query = proportions if fossil is None else np.vstack((proportions, fossil.proportions))
    distances = _sq_chord_rows(np.sqrt(query), np.sqrt(proportions))
    train_d = distances[:n]
    if fossil is not None:
        distances[n:] += fossil.unmatched[:, None]
    np.fill_diagonal(train_d, 0.0)
    warnings = list(table.warnings)
    pairs = [(table.samples[i], table.samples[j]) for i, j in zip(*np.nonzero(np.triu(train_d < DISTANCE_FLOOR, 1)))]
    if pairs:
        warnings.append({"code": "zero_distances",
                         "message": f"{len(pairs)} pairs of training samples have identical compositions (distance below "
                                    f"{DISTANCE_FLOOR:g}); each serves as the other's analogue, and inverse-distance weights "
                                    f"use the floor {DISTANCE_FLOOR:g}", "details": {"pairs": pairs[:50]}})
    shared_elsewhere = (proportions > 0).sum(axis=0) > 1
    np.fill_diagonal(train_d, np.inf)
    fitted, used, nearest, _ = _mat_predict(train_d, env, k, cutoff, weighting, proportions[:, shared_elsewhere].any(axis=1))
    np.fill_diagonal(train_d, 0.0)
    no_analogue_train = used == 0

    def predict(train, rows):
        shared = query[rows][:, proportions[train].any(axis=0)].any(axis=1)
        return _mat_predict(distances[np.ix_(rows, train)], env[train], k, cutoff, weighting, shared)[0][:, None]

    cv = _validate(env, validation, n_boot, seed, predict, n_fossil=len(query) - n, loo=fitted[:, None])
    upper = train_d[np.triu_indices(n, 1)]
    quantiles = {str(q): float(np.quantile(upper, q)) for q in (0.01, 0.025, 0.05, 0.1)}
    fields = {"k": k, "cutoff": cutoff, "weighting": weighting, "distance": "squared_chord", "environment": name,
              "n_taxa": len(taxa), "training_distance_quantiles": quantiles}
    extra = {"min_distance": nearest, "n_analogues": used, "no_analogue": no_analogue_train}
    withheld_train = int(no_analogue_train.sum()) if validation != "bootstrap" else cv.undefined
    columns = {}
    withheld_fossil = 0
    if fossil is not None:
        predicted, f_used, f_nearest, spread = _mat_predict(distances[n:], env, k, cutoff, weighting,
                                                           fossil.proportions.any(axis=1))
        no_analogue = f_used == 0
        columns = {"predicted": predicted, "min_distance": f_nearest, "n_analogues": f_used, "analogue_sd": spread,
                   "no_analogue": no_analogue}
        withheld_fossil = int(no_analogue.sum())
    if withheld_fossil or withheld_train:
        warnings.append({"code": "no_analogue",
                         "message": f"No shared taxon or no analogue within cutoff {cutoff:g}: {withheld_fossil} fossil samples and "
                                    f"{withheld_train} training "
                                    + ("out-of-bag predictions" if validation == "bootstrap" else "samples")
                                    + " have withheld predictions (NaN)",
                         "details": {"fossil": withheld_fossil, "training": withheld_train, "cutoff": cutoff}})
    diagnostics.append({"code": "mat_apparent_is_loo",
                        "message": "A training sample is never its own analogue, so MAT's apparent fit is a leave-one-out "
                                   "prediction"})
    return _assemble("mat", fields, table, env, fitted, cv, validation, extra, fossil, columns, warnings, diagnostics)


# ---------------------------------------------------------------------------------------------------------------------
# Weighted averaging

def _deshrink_coefficients(raw, env):
    if not (np.isfinite(raw).all() and np.ptp(raw) > 0 and np.ptp(env) > 0):
        return None
    xs, rs = env - env.mean(), raw - raw.mean()
    cross = float((xs * rs).sum())
    inverse_slope = cross / float((rs**2).sum())
    classical_slope = cross / float((xs**2).sum())
    if classical_slope == 0:
        return None
    return {"inverse": (float(env.mean() - inverse_slope * raw.mean()), inverse_slope),
            "classical": (float(raw.mean() - classical_slope * env.mean()), classical_slope)}


def _wa_raw(proportions, optima, inverse_tol2):
    usable = np.isfinite(optima)
    weights = proportions[:, usable] * (1.0 if inverse_tol2 is None else inverse_tol2[usable])
    denominator = weights.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        raw = weights @ optima[usable] / denominator
    return np.where(denominator > 0, raw, np.nan)


def _wa_fit(proportions, env, tolerance, min_tolerance):
    totals = proportions.sum(axis=0)
    optima = np.full(proportions.shape[1], np.nan)
    present = totals > 0
    optima[present] = (proportions[:, present] * env[:, None]).sum(axis=0) / totals[present]
    model = {"optima": optima, "inverse_tol2": None, "tolerances": None}
    if tolerance:
        variance = np.full(len(optima), np.nan)
        squared = (proportions[:, present] * (env[:, None] - optima[present]) ** 2).sum(axis=0) / totals[present]
        n2 = 1.0 / ((proportions[:, present] / totals[present]) ** 2).sum(axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            variance[present] = squared / (1.0 - 1.0 / n2)
        variance[~np.isfinite(variance)] = np.nan
        tol = np.sqrt(variance)
        mean_tol = float(np.nanmean(tol)) if np.isfinite(tol).any() else math.nan
        replace = ~np.isfinite(tol) | (tol < min_tolerance)
        tol[replace] = mean_tol
        tol[~np.isfinite(tol) | (tol < min_tolerance)] = 1.0
        tol[~present] = np.nan
        model["tolerances"] = tol
        model["inverse_tol2"] = 1.0 / tol**2
    model["raw"] = _wa_raw(proportions, optima, model["inverse_tol2"])
    model["coefficients"] = _deshrink_coefficients(model["raw"], env)
    return model


def _wa_apply(model, proportions, deshrink):
    raw = _wa_raw(proportions, model["optima"], model["inverse_tol2"])
    if model["coefficients"] is None:
        return np.full(len(proportions), np.nan)
    intercept, slope = model["coefficients"][deshrink]
    return intercept + slope * raw if deshrink == "inverse" else (raw - intercept) / slope


@operation(domain="calibration", summary="Weighted-averaging calibration (WA) with inverse or classical deshrinking",
           keywords=("wa", "weighted averaging", "optimum", "tolerance", "deshrinking", "transfer function", "calibration",
                     "reconstruction", "palaeoenvironment", "pollen", "diatom", "chironomid", "ph", "rmsep"),
           conventions=("optimum u_k = sum_i p_ik x_i / sum_i p_ik on proportions p; raw estimate = sum_k p_k u_k / sum_k p_k "
                        "over taxa with an optimum",
                        "deshrink='inverse': x = b0 + b1*raw from regressing x on raw; 'classical': raw = b0 + b1*x, "
                        "x = (raw - b0)/b1 (ter Braak & van Dam 1989; rioja WA)",
                        "tolerance down-weighting: t_k^2 = sum_i p_ik (x_i - u_k)^2 / sum_i p_ik / (1 - 1/N2_k), N2 Hill's N2 "
                        "of the taxon; t below min_tolerance or undefined is replaced by the mean tolerance; weights p_k/t_k^2 "
                        "(rioja tolDW = TRUE, use.N2 = TRUE, tol.cut = min_tolerance)",
                        "in leave-one-out and bootstrap folds, taxa absent from the fold's training samples have no optimum "
                        "and are left out of that fold's weighted average (as rioja does)",
                        *PERFORMANCE, ALIGNMENT_RULE),
           variants=("deshrink", "validation", "tolerance"), plot="calibration:plot")
def wa(training, environment, *, fossil=None, deshrink: Literal["inverse", "classical"] = "inverse",
       tolerance: bool = False, min_tolerance: float = 0.01,
       validation: Literal["none", "loo", "bootstrap"] = "loo", n_boot: int = 1000, seed: int | None = None):
    """Weighted-averaging (WA) calibration of an environmental variable from assemblages.

    Each taxon's optimum is the abundance-weighted mean of the environmental variable over the
    training samples; a sample's raw estimate is the abundance-weighted mean of its taxa's optima.
    Averaging twice shrinks the estimates towards the mean, so they are deshrunk by linear regression:
    `"inverse"` (regress the observed value on the raw estimate; the usual choice, smallest RMSE) or
    `"classical"` (regress the raw estimate on the observed value and invert; less bias at the ends of
    the gradient). `tolerance=True` down-weights taxa with broad tolerances (rioja's tolDW).

    `training` and `fossil` are Counts or Abundance tables (closed to proportions); `environment` is a
    sequence, sample-labelled vector, or metadata column name. Validation `"loo"` refits without each sample in turn;
    `"bootstrap"` refits on `n_boot` resamples and adds a sample-specific `sep` for fossil samples. With
    `"loo"` the fossil uncertainty is the model's `rmsep`.

    Fields: `performance` (rows `apparent` and the validation; `rmse`, `r2`, `average_bias`,
    `maximum_bias`, `n_predicted`, `n_withheld`), `rmsep`, `optima` (per taxon, with `tolerance` when requested and `n2`),
    `deshrink_coefficients`, `training` and `fossil` tables, and the `taxa` alignment record.

    >>> import palaeokit as pk
    >>> train = pk.counts([[8, 2, 0], [6, 4, 0], [2, 6, 1], [0, 4, 6], [0, 1, 9]])
    >>> r = pk.wa(train, [2.0, 4.0, 6.0, 8.0, 10.0], validation="none")
    >>> [round(v, 4) for v in r.optima["optimum"].tolist()]
    [3.2877, 5.7736, 8.9793]
    """
    option(deshrink, ("inverse", "classical"), "deshrink")
    n_boot = _settings(validation, n_boot)
    if not isinstance(tolerance, bool):
        raise PalaeoError("invalid_option", "tolerance must be True or False")
    if isinstance(min_tolerance, bool) or not isinstance(min_tolerance, (int, float)) or not math.isfinite(min_tolerance) \
            or min_tolerance < 0:
        raise PalaeoError("invalid_option", "min_tolerance must be a finite non-negative number in environmental units")
    table, proportions, taxa, env, name, diagnostics = _training(training, environment, "wa")
    warnings = list(table.warnings)
    model = _wa_fit(proportions, env, tolerance, min_tolerance)
    if model["coefficients"] is None:
        raise PalaeoError("degenerate_fit", "The raw weighted-average estimates do not vary, so deshrinking is undefined",
                          hint="Every training sample has the same weighted average; the assemblages carry no gradient.")
    fitted = _wa_apply(model, proportions, deshrink)
    fossil = _fossil(fossil, taxa, "wa")
    query = proportions if fossil is None else np.vstack((proportions, fossil.proportions))

    def predict(train, rows):
        fold = _wa_fit(proportions[train], env[train], tolerance, min_tolerance)
        return _wa_apply(fold, query[rows], deshrink)[:, None]

    cv = _validate(env, validation, n_boot, seed, predict, n_fossil=len(query) - len(env))
    columns = {} if fossil is None else {"predicted": _wa_apply(model, fossil.proportions, deshrink)}
    totals = proportions.sum(axis=0)
    optima = {"optimum": model["optima"], "n2": 1.0 / ((proportions / totals) ** 2).sum(axis=0)}
    if tolerance:
        optima["tolerance"] = model["tolerances"]
    intercept, slope = model["coefficients"][deshrink]
    fields = {"deshrink": deshrink, "tolerance": tolerance, "min_tolerance": float(min_tolerance), "environment": name,
              "n_taxa": len(taxa), "optima": Table(optima, index=taxa, index_name="taxon"),
              "deshrink_coefficients": {"intercept": intercept, "slope": slope}}
    return _assemble("wa", fields, table, env, fitted, cv, validation, {}, fossil, columns, warnings, diagnostics)


# ---------------------------------------------------------------------------------------------------------------------
# Weighted-averaging partial least squares

def _wapls_fit(proportions, env, components):
    """ter Braak & Juggins (1993) WA-PLS on closed rows. Unextractable components keep NaN coefficients."""
    totals = proportions.sum(axis=0)
    present = totals > 0
    y = proportions[:, present]
    rows = y / y.sum(axis=1)[:, None]
    mean = float(env.mean())
    residual = env - mean
    scores, weights = [], []
    betas = np.full((components, len(present)), np.nan)
    beta = np.zeros(y.shape[1])
    first = None
    for c in range(components):
        species = (y * residual[:, None]).sum(axis=0) / totals[present]
        t = rows @ species
        w = species.copy()
        for previous, previous_w in zip(scores, weights):
            projection = float(t @ previous) / float(previous @ previous)
            t = t - projection * previous
            w = w - projection * previous_w
        size = float(t @ t)
        first = size if first is None else first
        if not size > 1e-24 * max(first, 1e-300) or not np.isfinite(size):
            break
        b = float(t @ residual) / size
        residual = residual - b * t
        beta = beta + b * w
        scores.append(t)
        weights.append(w)
        betas[c, present] = beta
    return mean, betas


def _wapls_apply(model, proportions):
    """Predictions (samples by components) over the taxa with a coefficient, rows re-closed over those taxa."""
    mean, betas = model
    usable = np.isfinite(betas[0])
    sub = proportions[:, usable]
    total = sub.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        predicted = mean + (sub / total[:, None]) @ betas[:, usable].T
    predicted[total == 0] = np.nan
    return predicted


@operation(domain="calibration", summary="Weighted-averaging partial least squares (WA-PLS) calibration with per-component validation",
           keywords=("wapls", "wa-pls", "weighted averaging partial least squares", "pls", "components", "transfer function",
                     "calibration", "reconstruction", "palaeoenvironment", "pollen", "diatom", "chironomid", "rmsep"),
           conventions=("ter Braak & Juggins (1993): component scores by two-way weighted averaging of the current residuals, "
                        "orthogonalised against earlier components, regressed on the residuals; site weights are equal "
                        "because rows are closed to proportions (rioja WAPLS on proportions)",
                        "prediction = mean(x) + sum_k p_k beta_k over taxa with a coefficient, rows re-closed over those taxa",
                        "the caller declares the number of components; per-component apparent and cross-validated statistics "
                        "are reported in component_performance to inform that choice",
                        *PERFORMANCE, ALIGNMENT_RULE),
           variants=("validation", "components"), plot="calibration:plot")
def wapls(training, environment, *, components: int, fossil=None,
          validation: Literal["none", "loo", "bootstrap"] = "loo", n_boot: int = 1000, seed: int | None = None):
    """Weighted-averaging partial least squares (WA-PLS) calibration (ter Braak & Juggins 1993).

    The first component is weighted averaging with inverse deshrinking; each further component uses
    the residual structure of the assemblages to reduce bias along the gradient. `components` is the
    number of components used for `training`, `fossil` and `performance`; declare it. The table
    `component_performance` reports apparent and cross-validated statistics for components 1 to
    `components`, so a choice can be checked: the usual rule keeps an extra component only when it
    lowers the cross-validated RMSEP substantially (for example by 5 % or more). Choosing by the
    lowest apparent RMSE overfits.

    `training` and `fossil` are Counts or Abundance tables (closed to proportions); `environment` is a
    sequence, sample-labelled vector, or metadata column name. Validation `"loo"` refits without each sample in turn;
    `"bootstrap"` refits on `n_boot` resamples and adds a sample-specific `sep` for fossil samples.

    Fields: `performance`, `rmsep`, `component_performance` (index = number of components),
    `coefficients` (taxa by components), `training` and `fossil` tables and the `taxa` record.

    >>> import palaeokit as pk
    >>> train = pk.counts([[8, 2, 0], [6, 4, 0], [2, 6, 1], [0, 4, 6], [0, 1, 9]])
    >>> r = pk.wapls(train, [2.0, 4.0, 6.0, 8.0, 10.0], components=2, validation="loo")
    >>> r.component_performance.index
    ('1', '2')
    """
    n_boot = _settings(validation, n_boot)
    components = _check_int(components, "components", 1)
    table, proportions, taxa, env, name, diagnostics = _training(training, environment, "wapls")
    n = len(env)
    limit = min(n - 1, len(taxa) - 1)
    if components > limit:
        raise PalaeoError("insufficient_components", f"WA-PLS can extract at most min(n - 1, taxa - 1) = {limit} components "
                          f"here; {components} were requested", hint="Declare fewer components.", maximum=limit)
    model = _wapls_fit(proportions, env, components)
    mean, betas = model
    extracted = int(np.isfinite(betas).any(axis=1).sum())
    if extracted < components:
        raise PalaeoError("insufficient_components", f"Only {extracted} WA-PLS components could be extracted from these data",
                          hint="Declare fewer components.", extracted=extracted)
    warnings = list(table.warnings)
    fitted_all = _wapls_apply(model, proportions)
    fossil = _fossil(fossil, taxa, "wapls")
    query = proportions if fossil is None else np.vstack((proportions, fossil.proportions))

    def predict(train, rows):
        fold = _wapls_fit(proportions[train], env[train], components)
        return _wapls_apply(fold, query[rows])

    cv = _validate(env, validation, n_boot, seed, predict, components=components, n_fossil=len(query) - n)
    columns = {} if fossil is None else {"predicted": _wapls_apply(model, fossil.proportions)[:, -1]}
    rows = []
    previous = math.nan
    for c in range(components):
        apparent = _performance(env, fitted_all[:, c])
        row = {f"{key}_apparent": apparent[key] for key in ("rmse", "r2", "average_bias", "maximum_bias")}
        stats = apparent
        if cv.predicted is not None:
            stats = _performance(env, cv.predicted[:, c], cv.rmsep[c])
            row.update({f"{key}_cv": stats[key] for key in ("r2", "average_bias", "maximum_bias")})
            row["rmsep"] = stats["rmse"]
            row["rmsep_change_percent"] = 100 * (stats["rmse"] - previous) / previous if previous > 0 else math.nan
            previous = stats["rmse"]
        row.update({key: stats[key] for key in ("n", "n_predicted", "n_withheld")})
        rows.append(row)
    fields = {"components": components, "environment": name, "n_taxa": len(taxa), "mean": mean,
              "component_performance": Table({key: [row[key] for row in rows] for key in rows[0]},
                                             index=[str(c + 1) for c in range(components)],
                                             index_name="components"),
              "coefficients": Table({f"comp{c + 1}": betas[c] for c in range(components)}, index=taxa, index_name="taxon")}
    return _assemble("wapls", fields, table, env, fitted_all[:, -1], cv, validation, {}, fossil, columns, warnings, diagnostics)
