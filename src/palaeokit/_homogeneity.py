"""Counting-error homogeneity of declared sample pairs. The exact fixed-margin Monte Carlo kernel is ported and verified."""

import math
from typing import Literal

import numpy as np

from ._data import Counts, as_container, require_nonempty
from ._errors import PalaeoError
from ._registry import operation, used_seed
from ._result import Result, Table

# Patefield's C recurrence multiplies signed int64 margins before converting to double.
MAX_POOLED_TOTAL = math.isqrt(2**63 - 1)
CHUNK_SIZE = 256
MAX_CHUNK_BYTES = 64 * 1024**2
TIE_RELATIVE_TOLERANCE = float(64 * np.finfo(np.float64).eps)
MIN_SIMULATIONS, MAX_SIMULATIONS = 999, 99_999
LIMITATIONS = (
    "Independent multinomial counting units with a common probability vector within each collection are assumed; "
    "clustering or taphonomic aggregation can make inference anticonservative.",
    "Counting error only: this does not test variation between replicate collections, ecological exchangeability, "
    "cause, time or rate.",
    "Omnibus and taxon tests are separate Holm families; they do not jointly control one error rate.",
    "Monte Carlo intervals are pointwise 95% Clopper-Pearson intervals for unadjusted tail probabilities; the Holm "
    "envelope applies Holm to all lower and all upper bounds and is a sensitivity diagnostic, not a simultaneous interval.",
    "Holm-adjusted values depend on the whole declared family of pairs.",
    "A taxon p-value of 0.0 is float64 underflow of a positive Fisher probability: p_value_underflow marks it and "
    "log10_p_value gives the unadjusted value from a log-space tail sum.",
    "Zero-count upper limits are marginal, pointwise bounds; a zero count is not evidence of absence.",
    "SciPy two-sided Fisher tests sum tables with probability at most the observed one times (1 + 1e-14); R uses (1 + 1e-7).",
)


def _fisher(xa, na, xb, nb):
    """Two-sided Fisher p, an underflow flag, and when underflowed log10 p from a log-space tail sum."""
    from scipy.special import logsumexp
    from scipy.stats import fisher_exact, hypergeom
    p = float(fisher_exact([[xa, na - xa], [xb, nb - xb]], alternative="two-sided").pvalue)
    if p > 0:
        return p, False, None
    total, column = na + nb, xa + xb
    lower, upper = max(0, na - (total - column)), min(column, na)
    estimated = (upper - lower + 1) * 8 * 4
    if estimated > MAX_CHUNK_BYTES:
        raise PalaeoError("resource_limit", "Fisher underflow tail reconstruction exceeds the temporary allocation budget",
                          estimated_bytes=estimated, limit_bytes=MAX_CHUNK_BYTES)
    support = np.arange(lower, upper + 1)
    masses = hypergeom.logpmf(support, total, column, na)
    observed = float(hypergeom.logpmf(xa, total, column, na))
    return p, True, float(logsumexp(masses[masses <= observed + math.log1p(1e-7)])) / math.log(10)


def holm(values):
    """Holm step-down adjusted p-values, in input order."""
    order = sorted(range(len(values)), key=values.__getitem__)
    adjusted = [0.0] * len(values)
    previous = 0.0
    for rank, index in enumerate(order):
        previous = min(1.0, max(previous, (len(values) - rank) * values[index]))
        adjusted[index] = previous
    return adjusted


def clopper_pearson(b, simulations):
    """Pointwise 95% Clopper-Pearson interval for the tail probability behind b of `simulations` draws."""
    from scipy.stats import beta
    lower = 0.0 if b == 0 else float(beta.ppf(0.025, b, simulations - b + 1))
    upper = 1.0 if b == simulations else float(beta.ppf(0.975, b + 1, simulations - b))
    return [lower, upper]


def _check_pairs(pairs, name):
    if isinstance(pairs, (str, bytes)) or not isinstance(pairs, (list, tuple)) or not pairs:
        raise PalaeoError("invalid_pairs", f"{name} must be 'adjacent' or a nonempty list of sample-ID pairs")
    seen = set()
    for pair in pairs:
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or
                any(not isinstance(item, str) or not item.strip() for item in pair)):
            raise PalaeoError("invalid_pairs", "Each pair needs exactly two nonblank string sample IDs", pair=list(pair) if
                              isinstance(pair, (list, tuple)) else pair)
        identity = frozenset(pair)
        if len(identity) != 2 or identity in seen:
            raise PalaeoError("invalid_pairs", "Pairs must be distinct, including reversed duplicates, with different sample IDs",
                              pair=list(pair))
        seen.add(identity)
    return [list(pair) for pair in pairs]


def _resolve_pairs(pairs, extra_pairs, sample_ids):
    if isinstance(pairs, str):
        if pairs != "adjacent":
            raise PalaeoError("invalid_pairs", "pairs must be 'adjacent' or a nonempty list of sample-ID pairs")
        extras = _check_pairs(extra_pairs, "extra_pairs") if extra_pairs else []
        if len(sample_ids) < 2:
            raise PalaeoError("insufficient_samples", "Adjacent pairs need at least two samples")
        adjacent = [[a, b] for a, b in zip(sample_ids, sample_ids[1:])]
        seen = {frozenset(pair) for pair in adjacent}
        repeated = [pair for pair in extras if frozenset(pair) in seen]
        if repeated:
            raise PalaeoError("duplicate_pair", "Extra pairs repeat adjacent pairs; remove them", pairs=repeated)
        return adjacent + extras, {"mode": "adjacent", "n_adjacent": len(adjacent), "n_extra": len(extras)}
    if extra_pairs:
        raise PalaeoError("invalid_pairs", "extra_pairs is allowed only with pairs='adjacent'")
    explicit = _check_pairs(pairs, "pairs")
    return explicit, {"mode": "explicit", "n_adjacent": 0, "n_extra": len(explicit)}


def _pair_data(counts, sample_ids, taxon_ids, pair):
    unknown = [sample for sample in pair if sample not in sample_ids]
    if unknown:
        raise PalaeoError("unknown_pair_sample", "Declared pairs must name samples in the table", sample_ids=unknown)
    a, b = (counts[sample_ids.index(sample)] for sample in pair)
    totals = [sum(int(value) for value in row) for row in (a, b)]
    if min(totals) <= 0:
        raise PalaeoError("empty_pair_sample", "Every declared pair sample must have a positive count total", sample_ids=pair)
    total = sum(totals)
    if total > MAX_POOLED_TOTAL:
        raise PalaeoError("sampler_count_range", "Pooled pair total exceeds the safe signed-int64 product bound of the "
                          "Patefield backend", pooled_total=total, limit=MAX_POOLED_TOTAL, sample_ids=pair)
    pooled = [int(x) + int(y) for x, y in zip(a, b, strict=True)]
    positions = [i for i, value in enumerate(pooled) if value]
    if len(positions) < 2:
        raise PalaeoError("insufficient_pair_taxa", "At least two taxa must be present in each declared pair", sample_ids=pair)
    estimated = CHUNK_SIZE * len(positions) * 2 * 8 * 4
    if estimated > MAX_CHUNK_BYTES:
        raise PalaeoError("resource_limit", "Fixed Monte Carlo chunks exceed the temporary allocation budget",
                          estimated_bytes=estimated, limit_bytes=MAX_CHUNK_BYTES)
    observed = [[int(a[i]), int(b[i])] for i in positions]
    margins = [pooled[i] for i in positions]
    expected = np.asarray(margins, dtype=float)[:, None] * (np.asarray(totals, dtype=float) / total)
    statistic = float(np.sum((np.asarray(observed, dtype=float) - expected)**2 / expected))
    effect = math.fsum(abs(int(x) / totals[0] - int(y) / totals[1]) for x, y in zip(a, b, strict=True)) / 2
    return {"sample_ids": list(pair), "taxon_ids": [taxon_ids[i] for i in positions],
            "taxa_absent_from_pair": [taxon_ids[i] for i, value in enumerate(pooled) if not value],
            "observed_counts": observed, "expected_counts": expected.tolist(), "sample_totals": totals,
            "pooled_taxon_totals": margins, "pearson_chi_squared": statistic, "braycurtis_proportions": effect}


def _count_extreme(pair, simulations, stream):
    """Draws at least as extreme as observed, from fixed-margin Patefield tables in 256-table chunks."""
    from scipy.stats import random_table
    rng = np.random.Generator(np.random.PCG64(stream))
    distribution = random_table(pair["pooled_taxon_totals"], pair["sample_totals"])
    expected = np.asarray(pair["expected_counts"])
    threshold = (1 - TIE_RELATIVE_TOLERANCE) * pair["pearson_chi_squared"]
    b = 0
    for offset in range(0, simulations, CHUNK_SIZE):
        tables = distribution.rvs(size=min(CHUNK_SIZE, simulations - offset), method="patefield", random_state=rng)
        statistics = np.sum((tables - expected)**2 / expected, axis=(1, 2))
        b += int(np.count_nonzero(statistics >= threshold))
    return b


def _zero_limits(counts, sample_ids, taxon_ids, pairs, confidence):
    paired = {sample for pair in pairs for sample in pair}
    present = [any(int(row[i]) > 0 for row in counts) for i in range(len(taxon_ids))]
    result = []
    for sample, row in zip(sample_ids, counts, strict=True):
        if sample not in paired:
            continue
        total = sum(int(value) for value in row)
        result.append({"sample_id": sample, "n": total, "confidence": confidence,
                       "upper_limit": max(math.nextafter(0.0, 1.0), -math.expm1(math.log1p(-confidence) / total)),
                       "taxon_ids": [taxon for taxon, value, exists in zip(taxon_ids, row, present, strict=True)
                                     if value == 0 and exists],
                       "scope": "pointwise"})
    return result


@operation(domain="diversity",
           summary="Counting-error homogeneity of declared sample pairs: fixed-margin Pearson Monte Carlo and Fisher taxon tests",
           keywords=("count homogeneity", "chi-square", "chi squared", "contingency", "fisher", "exact", "pairs", "compare samples",
                     "counting error", "monte carlo", "holm", "adjacent levels", "same population", "patefield"),
           conventions=("omnibus: Pearson chi-square of each 2 x k pair table, Monte Carlo p = (b + 1)/(m + 1) over fixed-margin "
                        "tables drawn by Patefield's algorithm (scipy.stats.random_table); ties within 64 ulp count as extreme",
                        "taxon tests: two-sided Fisher exact test of each pair-present taxon against the rest (SciPy tolerance)",
                        "two Holm families: one over pairs (omnibus), one over every pair-by-taxon test; no joint control",
                        "streams: SeedSequence(seed).spawn(number of pairs), PCG64, in declared pair order",
                        "zero-count limits: one-sided upper binomial limit 1 - (1 - confidence)^(1/n) for taxa absent from a "
                        "paired sample but present elsewhere in the table"),
           plot=None)
def count_homogeneity(x, pairs: Literal["adjacent"] | list | tuple | None = None, *, extra_pairs: list | tuple = (),
                      simulations: int = 9999, confidence: float = 0.95, seed: int | None = None):
    """Test whether declared pairs of samples differ by more than counting error, as one multiplicity family.

    For each declared pair of samples (`pairs="adjacent"` for consecutive samples in table order, then
    any `extra_pairs`; or an explicit list such as `[["S1", "S2"], ["S1", "S5"]]`), the Pearson
    chi-square of the 2 x k table of counts is compared with tables drawn with both margins fixed
    (an exact conditional test, by Monte Carlo), and every taxon present in the pair gets a two-sided
    Fisher exact test of its count against the rest. Omnibus and taxon p-values are Holm-adjusted in
    two separate families. Monte Carlo resolution is reported as a Clopper-Pearson interval, with a
    flag when it straddles 0.05. Needs integer specimen counts; proportions cannot be tested this way.
    Empty samples are refused; remove them first with `exclude(x, empty=True, reason=...)`.

    The test assumes specimens are independent draws within each sample; it says nothing about
    ecological change, time or cause, and stratigraphic order is used only to form adjacent pairs.

    Fields: `omnibus` (table per pair: statistic, p_value, p_value_holm, count_extreme, Monte Carlo
    interval and Holm envelope with flags, braycurtis_proportions), `taxon_tests` (long table),
    `pairs` (full per-pair records), `zero_count_limits`, `multiplicity`, `randomization`,
    `statistic`, `p_value`, `p_value_holm`, `permutations`, `exact`.

    >>> import palaeokit as pk
    >>> c = pk.counts([[30, 5, 2, 0], [28, 9, 1, 3], [10, 20, 5, 1]], samples=["S1", "S2", "S3"])
    >>> r = pk.count_homogeneity(c, "adjacent", simulations=999, seed=3)
    >>> r.omnibus.index, r.multiplicity["taxon"]["size"]
    (('S1~S2', 'S2~S3'), 8)
    """
    table = as_container(x, (Counts,), "count_homogeneity",
                         "The conditional test draws tables of specimens, which proportions or weights do not record")
    require_nonempty(table, "count_homogeneity")
    if isinstance(simulations, bool) or not isinstance(simulations, int) or not MIN_SIMULATIONS <= simulations <= MAX_SIMULATIONS:
        raise PalaeoError("invalid_option", f"simulations must be an integer from {MIN_SIMULATIONS} to {MAX_SIMULATIONS}")
    if (isinstance(confidence, bool) or not isinstance(confidence, float) or not math.isfinite(confidence)
            or not 0 < confidence < 1):
        raise PalaeoError("invalid_option", "confidence must be a float strictly between 0 and 1")
    if pairs is None:
        raise PalaeoError("invalid_pairs", "Declare the sample pairs to test",
                          hint="pairs='adjacent' for consecutive samples (add extra_pairs=[...] if needed), or a list "
                               "such as [['S1', 'S2'], ['S1', 'S5']]; the family of pairs sets the Holm adjustment.")
    sample_ids, taxon_ids = list(table.samples), list(table.taxa)
    declared, declaration = _resolve_pairs(pairs, extra_pairs, sample_ids)
    counts = table.values
    records = [_pair_data(counts, sample_ids, taxon_ids, pair) for pair in declared]
    seed = used_seed(seed)
    streams = np.random.SeedSequence(seed).spawn(len(records))
    for index, (pair, stream) in enumerate(zip(records, streams, strict=True)):
        b = _count_extreme(pair, simulations, stream)
        p = (b + 1) / (simulations + 1)
        interval = clopper_pearson(b, simulations)
        pair.update(p_value=p, p_value_holm=p,
                    monte_carlo={"simulations": simulations, "count_extreme": b, "p_value": p,
                                 "tail_probability_interval": interval, "confidence": 0.95, "reporting_alpha": 0.05,
                                 "monte_carlo_unresolved": interval[0] <= 0.05 <= interval[1],
                                 "unresolved_scope": "unadjusted_tail_only", "spawn_key": [index]}, taxon_tests=[])
        na, nb = pair["sample_totals"]
        for taxon, (xa, xb) in zip(pair["taxon_ids"], pair["observed_counts"], strict=True):
            fisher_p, underflow, log10_p = _fisher(xa, na, xb, nb)
            pair["taxon_tests"].append({"taxon_id": taxon, "counts": [xa, xb],
                                        "proportion_difference_b_minus_a": xb / nb - xa / na,
                                        "p_value": fisher_p, "p_value_holm": fisher_p,
                                        "p_value_underflow": underflow, "log10_p_value": log10_p})
    for pair, adjusted in zip(records, holm([pair["p_value"] for pair in records]), strict=True):
        pair["p_value_holm"] = adjusted
    lower = holm([pair["monte_carlo"]["tail_probability_interval"][0] for pair in records])
    upper = holm([pair["monte_carlo"]["tail_probability_interval"][1] for pair in records])
    for pair, lo, hi in zip(records, lower, upper, strict=True):
        pair["monte_carlo"].update(holm_envelope=[lo, hi], holm_envelope_unresolved=lo <= 0.05 <= hi,
                                   holm_envelope_scope="sensitivity_diagnostic")
    tests = [test for pair in records for test in pair["taxon_tests"]]
    for test, adjusted in zip(tests, holm([test["p_value"] for test in tests]), strict=True):
        test["p_value_holm"] = adjusted
    labels = [f"{a}~{b}" for a, b in declared]
    omnibus = Table({
        "sample_a": [pair["sample_ids"][0] for pair in records], "sample_b": [pair["sample_ids"][1] for pair in records],
        "n_a": [pair["sample_totals"][0] for pair in records], "n_b": [pair["sample_totals"][1] for pair in records],
        "statistic": [pair["pearson_chi_squared"] for pair in records],
        "p_value": [pair["p_value"] for pair in records], "p_value_holm": [pair["p_value_holm"] for pair in records],
        "count_extreme": [pair["monte_carlo"]["count_extreme"] for pair in records],
        "mc_lower": [pair["monte_carlo"]["tail_probability_interval"][0] for pair in records],
        "mc_upper": [pair["monte_carlo"]["tail_probability_interval"][1] for pair in records],
        "monte_carlo_unresolved": [pair["monte_carlo"]["monte_carlo_unresolved"] for pair in records],
        "holm_lower": lower, "holm_upper": upper,
        "holm_envelope_unresolved": [pair["monte_carlo"]["holm_envelope_unresolved"] for pair in records],
        "braycurtis_proportions": [pair["braycurtis_proportions"] for pair in records]}, index=labels, index_name="pair")
    taxon_table = Table({
        "pair": [label for label, pair in zip(labels, records) for _ in pair["taxon_tests"]],
        "taxon": [test["taxon_id"] for test in tests], "count_a": [test["counts"][0] for test in tests],
        "count_b": [test["counts"][1] for test in tests],
        "proportion_difference_b_minus_a": [test["proportion_difference_b_minus_a"] for test in tests],
        "p_value": [test["p_value"] for test in tests], "p_value_holm": [test["p_value_holm"] for test in tests],
        "p_value_underflow": [test["p_value_underflow"] for test in tests],
        "log10_p_value": [math.nan if test["log10_p_value"] is None else test["log10_p_value"] for test in tests]},
        index=[f"{label}|{test['taxon_id']}" for label, pair in zip(labels, records) for test in pair["taxon_tests"]],
        index_name="pair_taxon")
    import scipy
    diagnostics = [{"code": "counting_error_only", "message": " ".join(LIMITATIONS), "details": {}}]
    unresolved = [label for label, pair in zip(labels, records) if pair["monte_carlo"]["monte_carlo_unresolved"]]
    if unresolved:
        diagnostics.append({"code": "monte_carlo_unresolved",
                            "message": "The Monte Carlo interval for these pairs straddles 0.05; more simulations may resolve them",
                            "details": {"pairs": unresolved}})
    if any(test["p_value_underflow"] for test in tests):
        diagnostics.append({"code": "p_value_underflow", "message": "Some Fisher p-values underflow float64; see log10_p_value",
                            "details": {}})
    return Result("count_homogeneity", {
        "omnibus": omnibus, "taxon_tests": taxon_table, "pairs": records, "pair_declaration": declaration,
        "statistic": np.asarray(omnibus["statistic"]), "p_value": np.asarray(omnibus["p_value"]),
        "p_value_holm": np.asarray(omnibus["p_value_holm"]), "permutations": simulations, "exact": False,
        "n": [list(pair["sample_totals"]) for pair in records], "sample_ids": table.samples, "taxon_ids": table.taxa,
        "zero_count_limits": _zero_limits(counts, sample_ids, taxon_ids, declared, confidence), "confidence": confidence,
        "multiplicity": {"omnibus": {"method": "holm", "size": len(records)},
                         "taxon": {"method": "holm", "size": len(tests)}, "joint_control": False},
        "randomization": {"seed": seed, "simulations": simulations, "bit_generator": "PCG64",
                          "sampler": "scipy.stats.random_table", "algorithm": "patefield", "numpy_version": np.__version__,
                          "scipy_version": scipy.__version__, "chunk_size": CHUNK_SIZE, "max_pooled_total": MAX_POOLED_TOTAL,
                          "tie_relative_tolerance": TIE_RELATIVE_TOLERANCE,
                          "stream_policy": "SeedSequence.spawn_declared_pair_order"}},
        warnings=table.warnings, diagnostics=diagnostics, headline=("omnibus",))
