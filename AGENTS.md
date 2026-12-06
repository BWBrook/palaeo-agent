# palaeokit

For analytical work, read the 60-line guide first: `palaeokit guide` (CLI), `palaeokit.guide()` (Python), or `src/palaeokit/guide.md`. Discover operations with `palaeokit.find(...)`, `palaeokit.catalog(...)`, and `palaeokit.describe(...)`. Never coerce, round, rescale, or fill inputs to bypass a coded `PalaeoError` refusal; report what was refused and why.

For development:

- Core runtime dependencies are strictly `numpy` and `scipy`; `matplotlib` (`[plot]`) and `mcp` (`[mcp]`) stay optional and lazily imported. `pytest` and CI must never require R.
- Keep statistical kernels independent of the CLI and MCP layers, and preserve all documented conventions in `docs/conventions.md` and `docs/adding-operations.md`.
- Maturity tiers in `src/palaeokit/_index.py` are derived strictly from committed oracles under `oracles/` by `uv run python scripts/build_index.py`; verify with `scripts/build_index.py --check`.
- Never redistribute third-party PAST files beyond the two attributed datasets (`dielasma.dat`, `llanvirn.dat`) listed in `THIRD_PARTY.md`.
- Before pushing, run `uv run python scripts/build_index.py --check`, `uv run pytest -q`, `uv run pytest -W error::palaeokit._errors.MaturityWarning --doctest-modules src/palaeokit tests/test_recipes.py`, and `GIT_CONFIG_GLOBAL=/dev/null gitleaks git --staged --no-banner`.
