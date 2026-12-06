"""Plots for multivariate tests: permutation null distributions, PERMDISP distances, SIMPER contributions."""

import numpy as np

from ._base import PALETTE, axes, tidy

LABELS = {"permanova": "pseudo-F", "anosim": "ANOSIM R", "mantel": "Mantel r", "partial_mantel": "partial Mantel r",
          "permdisp": "PERMDISP F"}


def null_distribution(result, ax=None, bins=40):
    """Histogram of the permuted statistics with the observed value marked."""
    fig, ax = axes(ax)
    permuted = np.asarray(result.permuted, dtype=float)
    finite = permuted[np.isfinite(permuted)]
    ax.hist(finite, bins=bins, color="#9aa5b1", edgecolor="white", linewidth=0.4)
    ax.axvline(result.statistic, color=PALETTE[1], linewidth=1.6, label=f"observed {result.statistic:.4g}")
    infinite = int(np.isinf(permuted).sum())
    note = f", {infinite} infinite" if infinite else ""
    kind = "all allocations" if result.exact else f"{len(permuted)} permutations"
    ax.legend(frameon=False, fontsize=8, title=f"p = {result.p_value:.4g} ({kind}{note})", title_fontsize=8)
    return fig, tidy(ax, LABELS.get(result.operation, "statistic"), "count", result.operation)


def distances_by_group(result, ax=None):
    """Box plot of each sample's distance to its group centre (PERMDISP)."""
    fig, ax = axes(ax)
    table = result.distances
    order = list(result.group_means.index)
    data = [table["distance"][np.asarray(table["group"], dtype=object) == label] for label in order]
    ax.boxplot(data, widths=0.5, medianprops={"color": PALETTE[1]})
    ax.set_xticks(np.arange(1, len(order) + 1), order)
    for i, values in enumerate(data):
        ax.scatter(np.full(len(values), i + 1.0), values, s=12, color=PALETTE[0], zorder=3)
    return fig, tidy(ax, "group", f"distance to group {result.centre}", "permdisp")


def contributions(result, ax=None, pair=None, top=10):
    """Horizontal bars of the largest average SIMPER contributions for one pair of groups."""
    fig, ax = axes(ax)
    pair = pair if pair is not None else next(iter(result.contributions))
    table = result.contributions[pair]
    count = min(top, len(table))
    names = list(table.index[:count])[::-1]
    ax.barh(names, np.asarray(table["average"][:count])[::-1], color=PALETTE[0])
    return fig, tidy(ax, "average contribution to Bray-Curtis dissimilarity", None, f"simper {pair}")
