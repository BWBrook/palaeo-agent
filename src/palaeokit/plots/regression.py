"""Scatter plots with fitted lines for rma, ols, major_axis, rma_groups and rma_paired."""

import numpy as np

from ._base import PALETTE, axes, group_styles, tidy

LINE_NAMES = {"rma": "RMA", "ols": "OLS", "major_axis": "MA", "rma_groups": "common slope"}


def _draw(ax, x_raw, y_raw, slope, intercept, log, colour, marker, label):
    ax.scatter(x_raw, y_raw, s=18, color=colour, marker=marker, alpha=0.8, linewidths=0, label=label)
    lo, hi = float(np.min(x_raw)), float(np.max(x_raw))
    if log:
        grid = np.logspace(np.log10(lo), np.log10(hi), 100)
        ax.plot(grid, 10 ** (intercept + slope * np.log10(grid)), color=colour, lw=1.4)
    else:
        grid = np.linspace(lo, hi, 100)
        ax.plot(grid, intercept + slope * grid, color=colour, lw=1.4)


def line(result, ax=None, xlabel="x", ylabel="y", title=None):
    """Raw measurements with the fitted line(s); log10 axes when the fit used transform='log10'.

    rma, ols and major_axis draw one line; rma_groups draws each group's own line (solid) and the common
    slope through each group's elevation (dashed); rma_paired draws fit a and fit b.
    """
    fig, ax = axes(ax)
    log = result.transform == "log10"
    name = result.operation
    if name == "rma_groups":
        pairs = result.pairs
        styles = group_styles(result.groups.index)
        common = result.common_slope.estimate
        for i, group in enumerate(result.groups.index):
            colour, marker = styles[group]
            keep = pairs["group"] == group
            _draw(ax, pairs["x_raw"][keep], pairs["y_raw"][keep], result.groups["slope"][i], result.groups["intercept"][i],
                  log, colour, marker, f"{group} (slope {result.groups['slope'][i]:.3g})")
            xs = pairs["x"][keep]
            grid = np.linspace(float(xs.min()), float(xs.max()), 50)
            yy = result.groups["elevation"][i] + common * grid
            ax.plot(10 ** grid if log else grid, 10 ** yy if log else yy, color=colour, lw=1, ls="--")
        ax.legend(frameon=False, fontsize=8, title=f"common slope {common:.3g}", title_fontsize=8)
    elif name == "rma_paired":
        pairs = result.pairs
        for fit, colour, marker in (("a", PALETTE[0], "o"), ("b", PALETTE[1], "s")):
            summary = result[f"fit_{fit}"]
            _draw(ax, pairs[f"{fit}_x_raw"], pairs[f"{fit}_y_raw"], summary["slope"], summary["intercept"], log, colour, marker,
                  f"{fit}: {summary['y']} ~ {summary['x']} (slope {summary['slope']:.3g})")
        low, high = result.bootstrap["interval"]
        ax.legend(frameon=False, fontsize=8, title=f"difference {result.difference:.3g} [{low:.3g}, {high:.3g}]",
                  title_fontsize=8)
    else:
        pairs = result.pairs
        _draw(ax, pairs["x_raw"], pairs["y_raw"], result.slope, result.intercept, log, PALETTE[0], "o",
              f"{LINE_NAMES.get(name, name)} slope {result.slope:.3g}")
        ax.legend(frameon=False, fontsize=8)
    if log:
        ax.set_xscale("log")
        ax.set_yscale("log")
    tidy(ax, xlabel, ylabel, title)
    return fig, ax
