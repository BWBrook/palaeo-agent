# palaeo-agent

> **Status:** developed in the open as a working record. This is work in progress: contents may change, and nothing here is peer-reviewed unless stated.

Working name for a native Python toolkit for agent-driven and programmatic ecology and palaeontology. People discuss scientific questions and review evidence through agents such as Codex, Claude or Gemini; the toolkit supplies explicit, validated scientific operations and inspectable, reproducible outputs.

This complements PAST's interactive application without requiring an R runtime or a dedicated GUI. PAST is a source of classic examples and comparative validation evidence, not a runtime dependency or a rigid ceiling.

## Current state (`v0.2.0.dev0`)

`src/palaeo_agent/` (`18` modules, `~6,300` LOC, Python `>=3.12`, core deps `numpy`, `scipy`, `pydantic`, `matplotlib`, optional `mcp`) currently implements seven analytical operations plus declared study composition and Neotoma intake, accessible via the Python API, structured CLI (`palaeo-agent`) and optional local stdio MCP server (`palaeo-agent-mcp`):

| Operation / Layer | Summary | Key docs |
| --- | --- | --- |
| `rma` | Descriptive reduced-major-axis regression (`none`/`log10`) + exact magnitude CI/test and direction test | [sprint-13-contract.md](docs/sprint-13-contract.md) |
| `rma_paired` | Paired measurement-definition comparison on the same specimens (seeded specimen bootstrap) | [sprint-13-contract.md](docs/sprint-13-contract.md) |
| `community` + `compare` | Count or abundance diversity, Bray–Curtis / binary Jaccard dissimilarities, uncorrected PCoA, sensitivity comparisons | [architecture.md](docs/architecture.md), [sprint-10-contract.md](docs/sprint-10-contract.md) |
| `permanova` | One-way free-permutation PERMANOVA (v2, with MC Clopper–Pearson interval) + descriptive centroid dispersion | [permanova-contract.md](docs/permanova-contract.md), [sprint-11.md](docs/sprint-11.md) |
| `rarefaction` | Individual-count interpolation richness, conditional variance/SD, and abundance coverage | [rarefaction-contract.md](docs/rarefaction-contract.md) |
| `count_homogeneity` | Pairwise fixed-margin Pearson Monte Carlo tests, two Holm families, signed taxon effects, zero-count limits | [count-homogeneity-contract.md](docs/count-homogeneity-contract.md), [sprint-9-contracts.md](docs/sprint-9-contracts.md), [sprint-12.md](docs/sprint-12.md) |
| `coniss` | Stratigraphically constrained incremental-SS clustering (exact rational arithmetic) + broken-stick zone retention | [sprint-14-contract.md](docs/sprint-14-contract.md) |
| `study` | Declarative preparation (`exclude`, `select`, `map_taxa`, `exclude_taxa`, metadata join) composed with analysis bundles | [study.md](docs/study.md) |
| `neotoma_extract` | Deterministic extractor and verifier for saved Neotoma `data/downloads` JSON snapshots | [neotoma-reader-contract.md](docs/neotoma-reader-contract.md) |

Additional project docs:

- [Vision and scope](docs/vision.md)
- [Implementation framework](docs/architecture.md)
- [Local scientific tools over MCP](docs/mcp.md)
- [PAST examples and validation design](docs/past-validation.md)
- [Source observations](docs/sources.md)
- [Third-party reference material](THIRD_PARTY.md)
- [Worked analyses](analyses/README.md) (7 completed real-data studies)
- [Published Sprint 1–15 correspondence archive](docs/correspondence/INDEX.md)

The name `palaeo-agent` is provisional and no stable public API is frozen yet. The earlier Sprint 1–15 comparative evaluation harness, sprint review logs and paused Application 6 intake were retired from `main` prior to the Track B rebase and remain preserved in full at Git tag `archive-sprint15-pre-rebase`.

## Quick start

From the checkout, install the locked environment (`uv`):

```sh
uv sync --locked --extra mcp
uv run palaeo-agent primer
uv run palaeo-agent discover
uv run palaeo-agent validate examples/dielasma-l2.json
uv run palaeo-agent run examples/dielasma-l2.json --output runs
```

Inspect or numerically reproduce any saved bundle (for example the stored RMA and community runs under `benchmarks/past/`):

```sh
uv run palaeo-agent inspect benchmarks/past/dielasma-l2-run
uv run palaeo-agent reproduce benchmarks/past/dielasma-l2-run --output runs
uv run palaeo-agent inspect-comparison benchmarks/past/community-comparison
```

Run the optional local MCP stdio server pinned to a dedicated session root:

```sh
uv run --extra mcp palaeo-agent-mcp --root /absolute/path/to/session
```

Or call the numerical core directly from Python:

```python
from palaeo_agent import rma_regression

result = rma_regression(
    [1, 2, 3], [3, 5, 7], sample_ids=["a", "b", "c"],
    transform="none", missing="error",
)
assert result["slope"] == 2
```

## Verification and test suite

Run the test suite (`733` tests covering numerical methods, R/vegan/rioja references, PAST 5.4 captures, blind fixtures, study composition, Neotoma extraction, CLI and MCP):

```sh
uv run python scripts/fetch_past.py
uv run --extra mcp pytest -q
```

Two of the 17 legacy 2001 PAST example datasets (`dielasma.dat`, `llanvirn.dat`) are tracked here; `scripts/fetch_past.py` fetches the remaining 15 into gitignored `benchmarks/past/legacy-data/` and verifies each against the SHA-256 recorded in [benchmarks/past/legacy-cases.json](benchmarks/past/legacy-cases.json). Neither PAST itself nor its manual is redistributed; see [THIRD_PARTY.md](THIRD_PARTY.md).

## Working principles

- Native Python runtime; no R runtime or GUI requirement.
- Make scientific settings, exclusions, assumptions and diagnostics explicit.
- Return compact summaries with inspectable, reproducible evidence bundles.
- Keep scientific operations independent of agent clients and transports.
- Validate against analytical cases and independent references (R, PAST) while preserving and investigating disagreements rather than tuning to any comparator.

## Licence

Code is released under the [MIT Licence](LICENSE). Text, figures and documentation created for this project are released under [CC BY-SA 4.0](LICENSE-CONTENT). Third-party material keeps its own terms where stated in [THIRD_PARTY.md](THIRD_PARTY.md).
