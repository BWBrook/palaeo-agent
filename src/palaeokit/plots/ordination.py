"""Ordination and clustering figures: scatter/biplot/triplot, scree, Shepard, dendrogram and seriation plots."""

import numpy as np

from .._errors import PalaeoError
from ._base import PALETTE, axes, group_styles, tidy

PROPORTION_FIELD = {"pca": "explained", "pcoa": "axis_positive_inertia", "ca": "explained", "cca": "explained",
                    "rda": "explained", "lda": "proportion_of_trace"}


def plot(result, ax=None, kind=None, **options):
    """Choose scores, a biplot, a constrained triplot, an eigenvalue scree plot or an NMDS Shepard diagram."""
    op = result.operation
    if kind is None:
        return scatter(result, ax=ax, **options)
    if kind == "scree" and op in PROPORTION_FIELD:
        return scree(result, ax=ax, **options)
    if kind == "shepard" and op == "nmds":
        return shepard(result, ax=ax, **options)
    if kind == "scores":
        return scatter(result, ax=ax, **{**options, "arrows": False, "species": False})
    if kind == "biplot" and op in ("pca", "ca", "cca", "rda"):
        return scatter(result, ax=ax, **{**options, "arrows": True, "species": op == "ca"})
    if kind == "triplot" and op in ("cca", "rda"):
        return scatter(result, ax=ax, **{**options, "arrows": True, "species": True})
    raise PalaeoError("invalid_plot_kind", f"{op} does not provide a {kind!r} plot", hint="Use kind='scores' for site scores.")


def _groups(result, groups):
    if groups is None:
        if result.operation == "lda":
            return list(result.predictions["group"])
        return None
    if isinstance(groups, str):
        metadata = result.fields.get("metadata")
        if metadata is None or groups not in metadata:
            raise ValueError(f"No metadata column {groups!r} on this result; pass the labels as a sequence")
        return [str(value) for value in metadata[groups]]
    labels = [str(value) for value in groups]
    if len(labels) != len(result.scores.index):
        raise ValueError("groups must have one label per sample")
    return labels


def _axis_label(result, name, k):
    field = PROPORTION_FIELD.get(result.operation)
    if field and field in result and k < len(result[field]):
        return f"{name} ({100 * float(result[field][k]):.1f}%)"
    return name


def _arrows(ax, table, columns, reach, colour, labels=True):
    vectors = table.values[:, columns]
    longest = float(np.max(np.hypot(vectors[:, 0], vectors[:, 1]))) if len(vectors) else 0.0
    if longest == 0:
        return
    factor = 0.85 * reach / longest
    tips = vectors * factor
    for name, (u, v) in zip(table.index, tips):
        ax.annotate("", xy=(u, v), xytext=(0, 0), arrowprops={"arrowstyle": "->", "color": colour, "lw": 1.0}, zorder=4)
        if labels:
            ax.text(u * 1.08, v * 1.08, str(name), color=colour, fontsize=7, ha="center", va="center")
    ax.update_datalim(np.vstack([tips * 1.15, [[0.0, 0.0]]]))
    ax.autoscale_view()


def scatter(result, ax=None, axes_shown=(1, 2), groups=None, labels=False, arrows=True, species=True):
    """Samples on two ordination axes; a biplot for `pca` (loading arrows), a triplot for `cca`/`rda`.

    `groups` (a sequence or a metadata column name) colours the samples; `lda` colours by its groups
    by default and marks the group centroids. `axes_shown` picks two 1-based axes. `species` draws taxon
    scores for `ca`, `cca` and `rda`; `arrows` draws loadings (`pca`) or explanatory variables (`cca`, `rda`).
    """
    fig, ax = axes(ax)
    scores = result.scores
    names = list(scores.columns)
    first, second = (a - 1 for a in axes_shown)
    if first >= len(names):
        raise ValueError(f"This ordination has {len(names)} axes")
    x = scores.values[:, first]
    y = scores.values[:, second] if second < len(names) else np.zeros_like(x)
    labelled = _groups(result, groups)
    if labelled is None:
        ax.scatter(x, y, s=22, color=PALETTE[0], edgecolor="white", linewidth=0.4, zorder=3)
    else:
        for name, (colour, marker) in group_styles(labelled).items():
            mask = np.array([label == name for label in labelled])
            ax.scatter(x[mask], y[mask], s=24, color=colour, marker=marker, edgecolor="white", linewidth=0.4, label=name, zorder=3)
        ax.legend(frameon=False, fontsize=7, loc="best")
    if labels:
        for name, u, v in zip(scores.index, x, y):
            ax.text(u, v, f" {name}", fontsize=7, va="center")
    reach = float(max(np.abs(x).max(), np.abs(y).max(), 1e-12))
    pair = [first, second] if second < len(names) else None
    if pair and arrows and result.operation == "pca":
        _arrows(ax, result.loadings, pair, reach, PALETTE[1])
    if pair and species and result.operation in ("ca", "cca", "rda"):
        taxa = result.species_scores.values[:, pair]
        ax.scatter(taxa[:, 0], taxa[:, 1], marker="+", s=30, color=PALETTE[1], zorder=2, label="taxa")
        if labels:
            for name, (u, v) in zip(result.species_scores.index, taxa):
                ax.text(u, v, f" {name}", fontsize=6, color=PALETTE[1], va="center")
    if pair and arrows and result.operation in ("cca", "rda") and max(pair) < result.biplot_scores.values.shape[1]:
        _arrows(ax, result.biplot_scores, pair, reach, PALETTE[2])
    if pair and result.operation == "lda" and max(pair) < result.centroids.values.shape[1]:
        c = result.centroids.values[:, pair]
        ax.scatter(c[:, 0], c[:, 1], marker="X", s=80, color="black", zorder=4)
    ax.axhline(0, color="0.8", lw=0.6, zorder=1)
    ax.axvline(0, color="0.8", lw=0.6, zorder=1)
    title = f"stress-1 = {result.stress:.3f}" if result.operation == "nmds" else None
    tidy(ax, _axis_label(result, names[first], first), _axis_label(result, names[second], second) if second < len(names) else None, title)
    return fig, ax


def _broken_stick(m):
    return np.array([sum(1.0 / j for j in range(k, m + 1)) / m for k in range(1, m + 1)])


def scree(result, ax=None, broken_stick=True, max_axes=20):
    """Eigenvalue proportions per axis, with the broken-stick expectation for comparison."""
    fig, ax = axes(ax)
    if result.operation in ("cca", "rda"):
        values = np.concatenate([result.constrained_eigenvalues, result.unconstrained_eigenvalues])
        colours = [PALETTE[2]] * len(result.constrained_eigenvalues) + [PALETTE[0]] * len(result.unconstrained_eigenvalues)
    else:
        values = np.asarray(result.eigenvalues, dtype=float)
        values = values[values > 0] if result.operation == "pcoa" else values
        colours = [PALETTE[0]] * len(values)
    share = values / values.sum()
    k = min(len(share), max_axes)
    positions = np.arange(1, k + 1)
    ax.bar(positions, share[:k], color=colours[:k], width=0.7)
    if broken_stick and result.operation not in ("cca", "rda"):
        ax.plot(positions, _broken_stick(len(share))[:k], color=PALETTE[1], marker="o", ms=3, lw=1, label="broken stick")
        ax.legend(frameon=False, fontsize=7)
    ax.set_xticks(positions)
    tidy(ax, "axis", "proportion of inertia")
    return fig, ax


def shepard(result, ax=None):
    """Shepard diagram of an `nmds` result: ordination distance against dissimilarity, with the monotone fit."""
    fig, ax = axes(ax)
    table = result.shepard
    ax.scatter(table["dissimilarity"], table["distance"], s=8, color=PALETTE[0], alpha=0.7, linewidth=0)
    ax.step(table["dissimilarity"], table["disparity"], where="post", color=PALETTE[1], lw=1.2)
    tidy(ax, "dissimilarity", "ordination distance", f"stress-1 = {result.stress:.3f}")
    return fig, ax


def dendrogram(result, ax=None, labels=True, support=True):
    """Dendrogram of an `hclust` result (leaves along x, merge heights on y), with bootstrap support if computed."""
    from scipy.cluster.hierarchy import leaves_list
    fig, ax = axes(ax, figsize=(6.0, 3.8))
    merge, heights = np.asarray(result.merge), np.asarray(result.heights)
    n = len(merge) + 1
    Z = np.column_stack([merge, heights, result.sizes]).astype(float)
    order = leaves_list(Z)
    x = np.empty(2 * n - 1)
    h = np.zeros(2 * n - 1)
    x[order] = np.arange(n)
    for i, (a, b) in enumerate(merge):
        node = n + i
        x[node], h[node] = (x[a] + x[b]) / 2, heights[i]
        ax.plot([x[a], x[a], x[b], x[b]], [h[a], heights[i], heights[i], h[b]], color="0.25", lw=0.9)
        if support and "support" in result and np.isfinite(result.support[i]) and i < n - 2:
            ax.text(x[node], heights[i], f"{result.support[i]:.0f}", fontsize=6, color=PALETTE[1], ha="center", va="bottom")
    ax.set_xlim(-0.6, n - 0.4)
    if labels and n <= 80:
        ax.set_xticks(np.arange(n), [result.samples[i] for i in order], rotation=90, fontsize=7)
    else:
        ax.set_xticks([])
    tidy(ax, None, "height", f"{result.method} linkage ({result.metric})")
    return fig, ax


def seriation(result, ax=None, labels=True):
    """The reordered presence/absence matrix of a `seriate` result (samples down, taxa across)."""
    fig, ax = axes(ax, figsize=(5.6, 4.4))
    matrix = np.asarray(result.matrix)
    ax.imshow(matrix, cmap="Greys", aspect="auto", interpolation="nearest", vmin=0, vmax=1)
    n, p = matrix.shape
    if labels and n <= 60 and p <= 60:
        ax.set_yticks(np.arange(n), result.row_order, fontsize=6)
        ax.set_xticks(np.arange(p), result.column_order, rotation=90, fontsize=6)
    tidy(ax, "taxa", "samples", f"seriation ({result.mode}): {result.criterion} embedded absences")
    return fig, ax
