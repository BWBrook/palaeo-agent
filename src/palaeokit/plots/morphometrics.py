"""Plots for directional statistics, Procrustes superimposition, elliptic Fourier outlines and point patterns."""

import math

import numpy as np

from .._errors import PalaeoError
from ._base import PALETTE, axes, tidy


def rose(result, ax=None, bins=None, equal_area=False, orientation="mathematical", color=PALETTE[0]):
    """Rose diagram (polar histogram) of the angles behind a `circular_summary` or `rayleigh` result.

    `equal_area=True` makes petal area, not radius, proportional to the count. `orientation` is
    "mathematical" (0 to the east, anticlockwise) or "geographic" (0 to the north, clockwise); it only
    changes the drawing, since the statistics do not depend on the frame. Axial data are mirrored through
    the origin. The mean direction is drawn as a line, with its confidence arc when the result has one.
    """
    if orientation not in ("mathematical", "geographic"):
        raise PalaeoError("invalid_option", "orientation must be 'mathematical' or 'geographic'")
    if ax is not None and getattr(ax, "name", None) != "polar":
        raise PalaeoError("not_polar_axes", "A rose diagram needs polar axes",
                          hint="Create them with fig.add_subplot(projection='polar'), or pass ax=None.")
    fig, ax = axes(ax, figsize=(4.6, 4.6), projection="polar")
    scale = math.pi / 180 if result.unit == "degrees" else 1.0
    theta = np.mod(np.asarray(result.angles, dtype=float) * scale, 2 * math.pi)
    if result.axial:
        theta = np.mod(np.concatenate([theta, theta + math.pi]), 2 * math.pi)
    bins = 12 if bins is None else int(bins)
    if bins < 2:
        raise PalaeoError("invalid_option", "bins must be at least 2")
    counts, edges = np.histogram(theta, bins=bins, range=(0, 2 * math.pi))
    radii = np.sqrt(counts) if equal_area else counts.astype(float)
    ax.bar(edges[:-1], radii, width=2 * math.pi / bins, align="edge", color=color, alpha=0.75, edgecolor="white",
           linewidth=0.8)
    if orientation == "geographic":
        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
    top = float(radii.max()) if radii.size and radii.max() > 0 else 1.0
    mean = result.mean_direction
    if mean is not None and not (isinstance(mean, float) and math.isnan(mean)):
        directions = [mean * scale] + ([mean * scale + math.pi] if result.axial else [])
        for direction in directions:
            ax.plot([direction, direction], [0, top * 1.05], color=PALETTE[1], linewidth=2)
        ci = result.fields.get("mean_ci")
        if ci is not None:
            lo, hi = ci[0] * scale, ci[1] * scale
            if hi < lo:
                hi += 2 * math.pi
            arc = np.linspace(lo, hi, 60)
            for offset in ([0, math.pi] if result.axial else [0]):
                ax.plot(arc + offset, np.full_like(arc, top * 1.08), color=PALETTE[1], linewidth=1)
    ax.set_yticklabels([])
    ax.set_title(f"{result.operation}: n = {result.n}" + (" (axial)" if result.axial else "")
                 + (", equal area" if equal_area else ""), fontsize=10)
    return fig, ax


def procrustes_plot(result, ax=None, labels=True):
    """Procrustes-aligned landmarks of every specimen (small points) with the consensus configuration."""
    fig, ax = axes(ax, figsize=(5.0, 4.6))
    aligned = np.asarray(result.aligned)
    consensus = np.asarray(result.consensus)
    for j in range(aligned.shape[1]):
        ax.scatter(aligned[:, j, 0], aligned[:, j, 1], s=10, color=PALETTE[j % len(PALETTE)], alpha=0.45, linewidths=0)
    ax.scatter(consensus[:, 0], consensus[:, 1], s=46, color="black", marker="+", linewidths=1.5, label="consensus")
    if labels:
        for name, (x, y) in zip(result.landmarks, consensus):
            ax.annotate(str(name), (x, y), xytext=(4, 4), textcoords="offset points", fontsize=7)
    ax.set_aspect("equal", adjustable="datalim")
    ax.legend(frameon=False, fontsize=8, loc="best")
    tidy(ax, "x (unit centroid size)", "y", f"Procrustes superimposition: {len(result.specimens)} specimens")
    return fig, ax


def efa_plot(result, ax=None, specimen=0):
    """An outline (points and polygon) with its elliptic Fourier reconstruction in the original frame."""
    names = list(result.specimens)
    index = names.index(specimen) if isinstance(specimen, str) else int(specimen)
    if not 0 <= index < len(names):
        raise PalaeoError("invalid_option", f"specimen must be a label or an index below {len(names)}")
    fig, ax = axes(ax, figsize=(5.0, 4.6))
    outline = np.asarray(result.outlines[index])
    closed = np.vstack([outline, outline[:1]])
    ax.plot(closed[:, 0], closed[:, 1], color="0.55", linewidth=1, marker="o", markersize=2.5, label="outline")
    curve = np.asarray(result.reconstruction[index])
    curve = np.vstack([curve, curve[:1]])
    ax.plot(curve[:, 0], curve[:, 1], color=PALETTE[1], linewidth=1.6, label=f"{result.harmonics} harmonics")
    ax.set_aspect("equal", adjustable="datalim")
    ax.legend(frameon=False, fontsize=8, loc="best")
    tidy(ax, "x", "y", f"EFA reconstruction: {names[index]}")
    return fig, ax


def point_pattern(result, ax=None):
    """Two panels: the points in their window, and L(r) - r with the CSR simulation envelope."""
    import matplotlib.pyplot as plt
    if ax is None:
        fig, panels = plt.subplots(1, 2, figsize=(9.0, 4.0), constrained_layout=True)
    else:
        panels = list(ax)
        if len(panels) != 2:
            raise PalaeoError("invalid_option", "point_pattern draws two panels; pass ax=None or a sequence of two axes")
        fig = panels[0].figure
    left, right = panels
    points = np.asarray(result.points)
    left.scatter(points[:, 0], points[:, 1], s=12, color=PALETTE[0])
    if result.fields.get("bounds") is not None:
        xmin, xmax, ymin, ymax = result.bounds
        left.plot([xmin, xmax, xmax, xmin, xmin], [ymin, ymin, ymax, ymax, ymin], color="0.4", linewidth=0.8)
    left.set_aspect("equal", adjustable="datalim")
    tidy(left, "x", "y", f"{result.n} points")
    r = np.asarray(result.r)
    if result.envelope_low is not None:
        right.fill_between(r, result.envelope_low, result.envelope_high, color="0.85", label=f"CSR envelope ({result.simulations})")
    right.axhline(0, color="0.4", linewidth=0.8)
    right.plot(r, result.L_minus_r, color=PALETTE[1], linewidth=1.6, label=f"L(r) - r, {result.correction}")
    right.legend(frameon=False, fontsize=8, loc="best")
    tidy(right, "r", "L(r) - r", "Ripley's L")
    return fig, (left, right)
