"""Shared plotting helpers: axes creation and restrained publication defaults."""

PALETTE = ("#1b6ca8", "#d1495b", "#3a7d44", "#edae49", "#6d597a", "#00798c", "#8d6a4f", "#5c5c5c")
MARKERS = ("o", "s", "^", "D", "v", "P", "X", "*")


def axes(ax=None, figsize=(5.2, 4.2), **subplot_kw):
    """(fig, ax): the caller's axes, or a new single-axes figure."""
    import matplotlib.pyplot as plt
    if ax is not None:
        return ax.figure, ax
    fig, ax = plt.subplots(figsize=figsize, constrained_layout=True, subplot_kw=subplot_kw or None)
    return fig, ax


def tidy(ax, xlabel=None, ylabel=None, title=None):
    """Light spines, outward ticks and labels."""
    for side in ("top", "right"):
        if side in ax.spines:
            ax.spines[side].set_visible(False)
    ax.tick_params(direction="out", length=3)
    if xlabel is not None:
        ax.set_xlabel(xlabel)
    if ylabel is not None:
        ax.set_ylabel(ylabel)
    if title is not None:
        ax.set_title(title, loc="left", fontsize=10)
    return ax


def group_styles(labels):
    """{group: (colour, marker)} in first-appearance order."""
    order = list(dict.fromkeys(labels))
    return {name: (PALETTE[i % len(PALETTE)], MARKERS[i % len(MARKERS)]) for i, name in enumerate(order)}
