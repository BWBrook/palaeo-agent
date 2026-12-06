"""Plots for calibration results (MAT, WA, WA-PLS): performance panels and fossil reconstructions."""

import numpy as np

from ._base import PALETTE, tidy


def plot(result, ax=None, kind="performance", **options):
    """`kind="performance"`: observed against predicted and residuals; `kind="reconstruction"`: fossil values."""
    if kind == "reconstruction":
        return reconstruction(result, ax=ax, **options)
    if kind != "performance":
        from .._errors import PalaeoError
        raise PalaeoError("invalid_option", "kind must be 'performance' or 'reconstruction'")
    return performance(result, ax=ax, **options)


def performance(result, ax=None, use=None):
    """Two panels: observed against predicted with the 1:1 line, and residuals (observed - predicted) against observed.

    `use` is "cv" (cross-validated predictions, the default when the result has them) or "apparent".
    `ax` is None or a sequence of two axes. Returns (fig, axes)."""
    import matplotlib.pyplot as plt
    training = result.training
    use = use or ("cv" if "predicted_cv" in training.columns else "apparent")
    column = "predicted_cv" if use == "cv" else "fitted"
    if column not in training.columns:
        from .._errors import PalaeoError
        raise PalaeoError("invalid_option", "This result has no cross-validated predictions; use use='apparent'")
    if ax is None:
        fig, axes = plt.subplots(1, 2, figsize=(9.0, 4.0), constrained_layout=True)
    else:
        axes = list(ax)
        if len(axes) != 2:
            from .._errors import PalaeoError
            raise PalaeoError("invalid_option", "A calibration performance plot needs two axes")
        fig = axes[0].figure
    observed = np.asarray(training["observed"], dtype=float)
    predicted = np.asarray(training[column], dtype=float)
    ok = np.isfinite(predicted)
    label = "cross-validated" if use == "cv" else "apparent"
    lo = float(np.nanmin(np.concatenate([observed, predicted[ok]])))
    hi = float(np.nanmax(np.concatenate([observed, predicted[ok]])))
    axes[0].plot([lo, hi], [lo, hi], color="0.5", lw=1, ls="--", zorder=1)
    axes[0].scatter(observed[ok], predicted[ok], s=18, color=PALETTE[0], zorder=2)
    stats = result.performance
    row = list(stats.index).index(result.validation if use == "cv" else "apparent")
    rmse, r2 = float(stats["rmse"][row]), float(stats["r2"][row])
    axes[0].text(0.03, 0.97, f"RMSE{'P' if use == 'cv' else ''} {rmse:.3g}\nR² {r2:.3f}", transform=axes[0].transAxes,
                 va="top", fontsize=8)
    tidy(axes[0], f"observed {result.environment}", f"{label} prediction", f"{result.method.upper()}: {label}")
    axes[1].axhline(0, color="0.5", lw=1, ls="--")
    axes[1].scatter(observed[ok], observed[ok] - predicted[ok], s=18, color=PALETTE[1])
    tidy(axes[1], f"observed {result.environment}", "residual (observed - predicted)")
    if (~ok).any():
        axes[0].text(0.97, 0.03, f"{int((~ok).sum())} withheld", transform=axes[0].transAxes, ha="right", fontsize=8)
    return fig, axes


def reconstruction(result, ax=None, orientation="vertical"):
    """Fossil predictions against depth or age (or sample order), with withheld samples marked.

    Withheld samples (no analogue within the cutoff, or no shared taxa) are drawn as open markers on
    the axis edge. A bootstrap `sep` band is shaded when present. Returns (fig, ax)."""
    from .._errors import PalaeoError
    from ._base import axes as make_axes
    fossil = result.fossil
    if fossil is None:
        raise PalaeoError("no_fossil", "This calibration has no fossil reconstruction; pass fossil= to the analysis")
    fig, ax = make_axes(ax, figsize=(4.2, 5.2) if orientation == "vertical" else (6.0, 3.6))
    if "position" in fossil.columns:
        where = np.asarray(fossil["position"], dtype=float)
        info = result.fossil_positions or {}
        where_label = info.get("name", "position") + (f" ({info['unit']})" if info.get("unit") else "")
    else:
        where = np.arange(1, len(fossil) + 1, dtype=float)
        where_label = "sample order"
    value = np.asarray(fossil["predicted"], dtype=float)
    ok = np.isfinite(value)
    vertical = orientation == "vertical"
    if "sep" in fossil.columns:
        sep = np.asarray(fossil["sep"], dtype=float)
        fill = ax.fill_betweenx if vertical else ax.fill_between
        fill(where, value - sep, value + sep, where=ok & np.isfinite(sep), color=PALETTE[0], alpha=0.18, lw=0)
    first, second = (value, where) if vertical else (where, value)
    ax.plot(first, second, color=PALETTE[0], lw=1.2, marker="o", ms=3.5)
    if (~ok).any():
        edge = np.nanmin(value) if ok.any() else 0.0
        marks = np.full(int((~ok).sum()), edge)
        first, second = (marks, where[~ok]) if vertical else (where[~ok], marks)
        ax.scatter(first, second, marker="o", facecolors="none", edgecolors=PALETTE[1], s=28, zorder=3,
                   label="withheld (no analogue / no shared taxa)")
        ax.legend(fontsize=7, frameon=False, loc="best")
    value_label = f"reconstructed {result.environment}"
    if vertical:
        tidy(ax, value_label, where_label, result.method.upper())
        if "position" in fossil.columns:
            ax.invert_yaxis()
    else:
        tidy(ax, where_label, value_label, result.method.upper())
    return fig, ax
