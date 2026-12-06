"""The short agent guide, shipped inside the package."""

from importlib import resources


def guide():
    """Return the palaeokit agent guide (at most 60 lines of conventions, refusals and idioms).

    >>> import palaeokit as pk
    >>> len(pk.guide().splitlines()) <= 60
    True
    """
    return resources.files("palaeokit").joinpath("guide.md").read_text(encoding="utf-8")
