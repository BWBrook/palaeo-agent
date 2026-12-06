"""Locate datasets for the recipes. Third-party datasets are fetched, never bundled."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class MissingDataset(FileNotFoundError):
    """A dataset that must be fetched first: `uv run python scripts/fetch_past.py`."""


def legacy(name):
    """Path to one of the 17 legacy PAST example datasets (2 tracked, 15 fetched with checksums)."""
    path = ROOT / "benchmarks/past/legacy-data" / name
    if not path.is_file():
        raise MissingDataset(f"{name} is not present; run: uv run python scripts/fetch_past.py")
    return path


def analysis(*parts):
    """Path to a data file kept with one of the worked analyses under analyses/."""
    path = ROOT.joinpath("analyses", *parts)
    if not path.is_file():
        raise MissingDataset(str(path))
    return path
