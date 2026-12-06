"""Box and strip plots for group comparisons (t_test, permutation_test, mann_whitney, kruskal_wallis, anova)."""

import numpy as np

from ._base import PALETTE, axes, tidy


def groups(result, ax=None, kind="box", ylabel="value", title=None):
    """Box plot (kind='box') or strip plot (kind='strip') of the compared samples, titled with the test and p-value."""
    fig, ax = axes(ax)
    names = list(result.groups.index)
    labels, values = result["values"]["group"], result["values"]["value"]
    samples = [values[labels == name] for name in names]
    positions = np.arange(1, len(samples) + 1)
    if kind == "box":
        ax.boxplot(samples, positions=positions, widths=0.5, showfliers=False,
                   medianprops={"color": PALETTE[1]}, boxprops={"color": "#444444"})
    rng = np.random.default_rng(0)
    spread = 0.12 if kind == "box" else 0.2
    for i, sample in enumerate(samples):
        ax.scatter(positions[i] + rng.uniform(-spread, spread, len(sample)), sample, s=14, color=PALETTE[0], alpha=0.7,
                   linewidths=0, zorder=3)
    ax.set_xticks(positions, [str(name) for name in names])
    tidy(ax, None, ylabel, title or f"{result.test}: p = {result.p_value:.3g}")
    return fig, ax
