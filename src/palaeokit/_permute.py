"""Permutation schedules shared by the distance-based tests.

Two schemes: re-allocating samples to fixed group slots (PERMANOVA, ANOSIM, IndVal) and
permuting rows (Mantel, PERMDISP residuals, CCA, RDA). Either may be free or restricted to strata blocks.
A schedule is enumerated exactly when the number of distinct outcomes is small, and otherwise drawn
as seeded uniform permutations from NumPy's PCG64 generator.
"""

import math
from itertools import combinations, permutations as orders, product

import numpy as np

from ._data import group_labels, near_duplicates
from ._errors import LIMITS, PalaeoError, guard_bytes
from ._registry import used_seed

MAX_EXACT = 10_000
MAX_SPACE_BITS = 12_000
TIE_TOLERANCE = float(np.sqrt(np.finfo(np.float64).eps))
CONFIDENCE = 0.95
ALPHA = 0.05


def check_permutations(permutations):
    """The requested number of Monte Carlo permutations, refused before any allocation."""
    if isinstance(permutations, bool) or not isinstance(permutations, (int, np.integer)) or permutations < 1:
        raise PalaeoError("invalid_permutations", "permutations must be a positive integer", permutations=permutations)
    if permutations > LIMITS["permutations"]:
        raise PalaeoError("resource_limit", f"{permutations} permutations exceed the permutation budget",
                          hint=f"The limit is {LIMITS['permutations']}; raise it deliberately with palaeokit.limits(permutations=...).",
                          requested=int(permutations), limit=LIMITS["permutations"])
    return int(permutations)


def grouping(groups, table, n, *, minimum_size=2, op):
    """(labels per sample, group order, sizes, warnings) after the shared group checks."""
    labels = group_labels(groups, table, n)
    order = list(dict.fromkeys(labels))
    sizes = {label: labels.count(label) for label in order}
    if len(order) < 2:
        raise PalaeoError("insufficient_groups", "At least two groups are required", groups=order)
    small = {label: size for label, size in sizes.items() if size < minimum_size}
    if small:
        raise PalaeoError("small_groups", f"Each group requires at least {minimum_size} samples", group_sizes=small,
                          hint=f"{op} needs within-group replication; merge or remove the small groups explicitly with "
                               "select() or exclude(), stating the reason.")
    return labels, order, sizes, near_duplicates(order, "group")


def blocks(strata, table, exchangeable, op, *others):
    """(stratum label per sample or None, list of position arrays, one per block in first-appearance order)."""
    n = len(table.samples)
    if strata is None and exchangeable is not True and any(t.positions is not None for t in (table, *others)):
        raise PalaeoError("ordered_design", f"{op} requires an exchangeability decision for ordered samples",
                          hint="Supply strata for within-block permutations, or exchangeable=True if free exchange is justified.")
    if not isinstance(exchangeable, bool):
        raise PalaeoError("invalid_option", "exchangeable must be a Boolean")
    if strata is None:
        return None, [np.arange(n)]
    labels = group_labels(strata, table, n, name="strata")
    array = np.asarray(labels, dtype=object)
    return labels, [np.flatnonzero(array == name) for name in dict.fromkeys(labels)]


def _space_size(sizes):
    remaining = sum(sizes)
    size = 1
    for count in sizes:
        size *= math.comb(remaining, count)
        remaining -= count
        if size.bit_length() > MAX_SPACE_BITS:
            raise PalaeoError("resource_limit", "The permutation-space size exceeds the supported integer size",
                              limit_bits=MAX_SPACE_BITS)
    return size


def _allocations(groups):
    """Every distinct allocation of samples to the fixed group slots, as index arrays (slot -> sample)."""
    n = len(groups)
    labels = list(dict.fromkeys(groups))
    sizes = [groups.count(label) for label in labels]
    fixed_positions = [[i for i, group in enumerate(groups) if group == label] for label in labels]
    output = []

    def allocate(group, remaining, selections):
        if group == len(sizes) - 1:
            assigned = selections + [remaining]
            indices = [0] * n
            for positions, chosen in zip(fixed_positions, assigned, strict=True):
                for target, original in zip(positions, chosen, strict=True):
                    indices[target] = original
            output.append(indices)
            return
        for selected in combinations(remaining, sizes[group]):
            chosen = set(selected)
            allocate(group + 1, [index for index in remaining if index not in chosen], selections + [list(selected)])

    allocate(0, list(range(n)), [])
    return output


def _block_sizes(groups, members):
    within = [groups[i] for i in members]
    return [within.count(label) for label in dict.fromkeys(within)]


def _combine(block_lists, members, n):
    out = np.empty((math.prod(len(items) for items in block_lists), n), dtype=np.int64)
    for k, parts in enumerate(product(*block_lists)):
        out[k] = np.arange(n)
        for local, where in zip(parts, members, strict=True):
            out[k, where] = where[np.asarray(local, dtype=np.int64)]
    return out


def _guard(draws, n):
    guard_bytes(draws * n * 8, "The permutation schedule")


def allocation_schedule(groups, requested, seed, members):
    """(mode, space, indices) for re-allocating samples to fixed group slots, within each block of `members`.

    `indices[k][p]` is the sample placed in slot p by draw k; slot p keeps the group label `groups[p]`.
    Exact when M - 1 <= requested and M <= 10,000 (M distinct allocations, the observed one included);
    otherwise `requested` uniform draws, which may repeat or include the observed allocation."""
    n = len(groups)
    space = 1
    for where in members:
        space *= _space_size(_block_sizes(groups, where))
        if space.bit_length() > MAX_SPACE_BITS:
            raise PalaeoError("resource_limit", "The permutation-space size exceeds the supported integer size",
                              limit_bits=MAX_SPACE_BITS)
    if space < 2:
        raise PalaeoError("no_alternative_allocation", "No alternative group allocation exists under this design",
                          hint="Every stratum holds a single group, so permuting within strata cannot change the allocation."
                          if len(members) > 1 else None)
    mode = "exact" if space - 1 <= requested and space <= MAX_EXACT else "monte_carlo"
    draws = space if mode == "exact" else requested
    _guard(draws, n)
    if mode == "monte_carlo":
        rng = np.random.Generator(np.random.PCG64(used_seed(seed)))
        if len(members) == 1:
            return mode, space, _free_draws(rng, n, draws)
        return mode, space, _blocked_draws(rng, members, n, draws)
    if len(members) == 1:
        return mode, space, np.asarray(_allocations(list(groups)), dtype=np.int64).reshape(draws, n)
    lists = [_allocations([groups[i] for i in where]) for where in members]
    return mode, space, _combine(lists, members, n)


def sample_schedule(n, requested, seed, members):
    """(mode, space, indices) for relabelling all samples (Mantel): n! (or the product over blocks) distinct orders."""
    space = 1
    for where in members:
        space *= math.factorial(len(where))
        if space.bit_length() > MAX_SPACE_BITS:
            raise PalaeoError("resource_limit", "The permutation-space size exceeds the supported integer size",
                              limit_bits=MAX_SPACE_BITS)
    if space < 2:
        raise PalaeoError("no_alternative_allocation", "No alternative sample order exists under this design")
    mode = "exact" if space - 1 <= requested and space <= MAX_EXACT else "monte_carlo"
    draws = space if mode == "exact" else requested
    _guard(draws, n)
    if mode == "monte_carlo":
        rng = np.random.Generator(np.random.PCG64(used_seed(seed)))
        if len(members) == 1:
            return mode, space, _free_draws(rng, n, draws)
        return mode, space, _blocked_draws(rng, members, n, draws)
    lists = [list(orders(range(len(where)))) for where in members]
    return mode, space, _combine(lists, members, n)


def _free_draws(rng, n, draws):
    out = np.empty((draws, n), dtype=np.int64)
    for k in range(draws):
        out[k] = rng.permutation(n)
    return out


def _blocked_draws(rng, members, n, draws):
    out = np.empty((draws, n), dtype=np.int64)
    for k in range(draws):
        index = np.arange(n)
        for where in members:
            index[where] = where[rng.permutation(len(where))]
        out[k] = index
    return out


def clopper_pearson(b, draws):
    """95% Clopper-Pearson interval for the randomisation tail probability from b exceedances in `draws` draws."""
    from scipy.stats import beta
    lower = 0.0 if b == 0 else float(beta.ppf(0.025, b, draws - b + 1))
    upper = 1.0 if b == draws else float(beta.ppf(0.975, b + 1, draws - b))
    return [lower, upper]


def monte_carlo_fields(mode, extreme, requested):
    if mode == "exact":
        return {"tail_probability_interval": None, "interval_status": "not_applicable_exact_enumeration",
                "confidence": CONFIDENCE, "reporting_alpha": ALPHA, "monte_carlo_unresolved": None}
    interval = clopper_pearson(extreme, requested)
    return {"tail_probability_interval": interval, "interval_status": "clopper_pearson_draw_exceedances",
            "confidence": CONFIDENCE, "reporting_alpha": ALPHA, "monte_carlo_unresolved": interval[0] <= ALPHA <= interval[1]}


def tail(permuted, observed, mode, space, requested):
    """(p, exceedances, denominator): permuted >= observed - sqrt(eps) counts (vegan's absolute tie tolerance)."""
    extreme = int(np.count_nonzero(permuted >= observed - TIE_TOLERANCE))
    if mode == "exact":
        return extreme / space, extreme, space
    return (extreme + 1) / (requested + 1), extreme, requested + 1


def record(mode, requested, space, extreme, denominator, seed, strata):
    """The permutation record common to every test."""
    return {"mode": mode, "requested": requested, "draws": space if mode == "exact" else requested, "space_size": space,
            "count_extreme": extreme, "denominator": denominator, "seed": None if mode == "exact" else used_seed(seed),
            "bit_generator": None if mode == "exact" else "PCG64",
            "numpy_version": np.__version__, "tie_tolerance": TIE_TOLERANCE,
            "scheme": "free" if strata is None else "within_strata", **monte_carlo_fields(mode, extreme, requested)}


def strata_notes(strata, members, groups, table, exchangeable, op, *others):
    """Diagnostics for blocks that hold a single group, and the within-block exchangeability assumption."""
    if strata is None:
        return []
    notes = []
    single = [strata[where[0]] for where in members if len({groups[i] for i in where}) == 1] if groups is not None else []
    if single:
        notes.append({"code": "single_group_strata",
                      "message": f"{len(single)} strata hold a single group; permuting within them cannot change the allocation",
                      "details": {"strata": single}})
    pos = next((t.positions for t in (table, *others) if t.positions is not None), None)
    if pos is not None and not exchangeable:
        notes.append({"code": "within_strata_exchangeability",
                      "message": f"{op} permutes samples freely within each stratum; ordered positions within a stratum are "
                                 "assumed exchangeable", "details": {"position": pos.name}})
    return notes
