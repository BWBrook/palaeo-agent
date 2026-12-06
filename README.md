# palaeokit

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24880732.svg)](https://doi.org/10.5281/zenodo.24880732)

> **Status:** Cycle 1 (`v1.0.0`, Track B rebase from `palaeo-agent 0.2`) — archived on Zenodo ([`10.5281/zenodo.24880732`](https://doi.org/10.5281/zenodo.24880732)) and developed in the open as a working scientific record. Code is MIT; text, figures and data are CC BY-SA 4.0. Nothing here is peer-reviewed.

Ecology and palaeontology statistics for Python, on data that knows what it is. **`palaeokit`** delivers broad, hardened PAST-class quantitative coverage (**90 operations across 8 domains** plus optional plotting and a root-confined MCP server) as plain Python functions over `numpy` and `scipy`, with **no R and no GUI**. It is designed for working scientists and for AI agents who would otherwise write fragile one-off scripts.

```python
import palaeokit as pk

c = pk.read_past("counts.dat", kind="counts")          # declared once; never coerced
pk.shannon(c).table                                    # one quantity per function
d = pk.distance(pk.relative(c), "bray_curtis")         # explicit, composable steps
r = pk.permanova(d, "zone", permutations=9999)         # exact or seeded & recorded
r.summary(); r.warnings; r.record; r.plot()
```

## Install

PyPI publication is held until Cycle 2+ cycles are complete; install directly from the GitHub release or repository (`requires-python >= 3.11`):

```sh
pip install "git+https://github.com/BWBrook/palaeokit.git@v1.0.0"           # core: numpy + scipy only
pip install "palaeokit[plot] @ git+https://github.com/BWBrook/palaeokit.git@v1.0.0"  # adds matplotlib
pip install "palaeokit[mcp] @ git+https://github.com/BWBrook/palaeokit.git@v1.0.0"   # adds MCP server
```

From a checkout (`requires-python >= 3.11`):

```sh
uv sync --all-extras
uv run python scripts/build_index.py --check
uv run pytest -q
```

`pytest` never requires R and never downloads over the network. Tests and recipes that rely on the 15 non-redistributed legacy PAST example datasets skip cleanly until fetched with checksum verification via `uv run python scripts/fetch_past.py`.

## Core design

- **Semantic containers.** `counts`, `abundance(basis=...)`, `occurrences`, `measurements`, `as_distance`, `landmarks`, and `outlines` are immutable, read-only, and validated at intake (both factories and direct constructors). Count-only methods (`rarefy`, `chao1`, `ace`, `fisher_alpha`, `sqs`, `count_homogeneity`) refuse proportions with a coded `PalaeoError` stating why and what applies instead. Masked arrays, missing keys, integer overflow, and string/Boolean coercions are refused rather than silently converted.
- **One quantity per function.** Every operation is a plain typed Python function returning a labelled, immutable `Result` (or container) with `.summary()`, `.warnings`, `.diagnostics`, `.to_dict()`, `.to_frame()`, and optional `.plot(ax=None) -> (fig, ax)`. No specification files or output directories are required for routine calls.
- **Automatic provenance & replay.** Every call attaches `.record`: operation name, resolved arguments, named statistical conventions, order-sensitive input SHA-256 digests, drawn RNG seed (only when a stochastic path actually executes), package version, variant maturity tier, and parent lineage. `with pk.capture("run-01"):` or `pk.save(result, "run-01")` writes a self-contained bundle; `pk.inspect_bundle` checks manifest integrity offline and `pk.replay` reruns from embedded input bytes and verifies exact integer/structural equality plus floating-point tolerances.
- **Evidence-derived maturity.** Every exported operation has a default tier of `verified` or `cross-checked`, computed mechanically by `scripts/build_index.py` from independent oracle classes under `oracles/` (`r`, `past`, `exact`, `published`, plus `edge`). Runtime `result.record.maturity` checks the exact option combination called: `pk.describe(name).variants` lists every covered tuple, and an untested option combination conservatively reports `experimental` with a `MaturityWarning` rather than inflating confidence.
- **Table hygiene & ordered-design guards.** Duplicated records, repeated data-entry blocks, near-duplicate labels, and empty samples are surfaced at intake and via `pk.check_table`. Free-permutation tests (`permanova`, `anosim`, `permdisp`, `mantel`, `partial_mantel`, `indval`, `cca`, `rda`) refuse ordered samples carrying `positions` (`ordered_design`) unless `strata=` or literal `exchangeable=True` is declared.

## Discovery & operations (90 total across 8 domains)

```python
pk.find("compare groups of samples")     # ranked operations for a question
pk.catalog("stratigraphy")               # everything in one domain
pk.describe("coniss")                    # signature, conventions, maturity, variants
print(pk.guide())                        # 60-line agent guide shipped in the wheel
```

| Domain | Operations |
| --- | --- |
| Data | `counts` `abundance` `occurrences` `measurements` `as_distance` `read_past` `read_table` `neotoma_extract` `select` `exclude` `exclude_taxa` `map_taxa` `join_metadata` `set_positions` `check_table` `relative` `hellinger` `chord` `sqrt` `log1p` `wisconsin` `clr` `distance` (16 indices) |
| Diversity | `richness` `shannon` `simpson` `fisher_alpha` `berger_parker` `chao1` `ace` `hill` `diversity` `rarefy` `coverage` `accumulation` `sqs` `beta_diversity` `count_homogeneity` |
| Ordination & clustering | `pca` `pcoa` `nmds` `ca` `cca` `rda` `lda` `hclust` `kmeans` `seriate` |
| Multivariate tests | `permanova` `anosim` `permdisp` `mantel` `partial_mantel` `simper` `indval` |
| Univariate & allometry | `t_test` `permutation_test` `mann_whitney` `kruskal_wallis` `anova` `ols` `major_axis` `rma` `rma_groups` `rma_paired` |
| Stratigraphy & time series | `coniss` `ranges` `range_through_diversity` `range_ci` `turnover` `lomb_scargle` `acf` `ccf` `mann_kendall` `loess` `running_smooth` |
| Morphometrics, directional & spatial | `landmarks` `outlines` `procrustes` `efa` `circular_summary` `rayleigh` `rao_spacing` `watson_u2` `watson_williams` `clark_evans` `ripley_k` |
| Calibration | `mat` `wa` `wapls` |

## Command line & MCP server

```sh
palaeokit find "zonation of a pollen core"
palaeokit describe coniss
palaeokit run steps.json --save run-01
palaeokit inspect run-01 && palaeokit replay run-01
palaeokit-mcp --root /path/to/session      # optional stdio server, root-confined
```

The MCP server exposes seven tools (`guide`, `catalog`, `find`, `describe`, `call`, `get`, `bundle`) generated directly from the operation registry and typed signatures. Every file-typed parameter (bare path, `{"$file": ...}`, or symlink) and every bundle path is strictly confined to `--root`.

## Verification & notable conventions

- **Oracles & baselines:** `oracles/` stores every verification case as data, executed by `tests/test_oracles.py`. `references/r/*_oracles.R` records the offline R reference generators (`R 4.6.2`, 16 packages; `pytest` never needs R); `references/past/` holds 1,059 PAST 5.4 capture values; `references/blind/` holds independent blind fixtures; `references/baseline-0dae926/` holds frozen golden masters for the 7 ported `palaeo-agent 0.2` kernels (`rarefy`, `pcoa`, `permanova`, `coniss`, `rma`, `rma_paired`, `count_homogeneity`), used strictly as regression evidence.
- **Conventions ledger:** [`docs/conventions.md`](docs/conventions.md) documents every formula and every deliberate difference from PAST 5.4 and R. Key Cycle 1 defaults:
  - `turnover(method="three_timer")` defaults to Alroy's `correction="adjacent"` (`divDyn`); `"focal"` (PAST manual) and `"none"` are explicit options, and optional `durations` scales all turnover rates.
  - `distance(..., method="raup_crick")` uses the observed taxon pool $P_{\text{obs}}$ (`vegan::vegdist("raup")`), making it invariant to empty columns left after subsetting.
  - `permdisp` defaults to Anderson (2006) / `vegan::permutest` within-group centred residual permutation with `(b + 1)/(B + 1)` counting.
  - Free-permutation tests refuse ordered samples (`ordered_design`) unless `strata=` or literal `exchangeable=True` is supplied.
  - `chao1` keeps the PAST small-sample `(n - 1)/n` default, with `small_sample=False` matching `vegan::estimateR`.
- **Worked recipes:** `recipes/past/` reproduces 12 of the 14 Hammer, Harper & Ryan (2001) PAST case studies and `recipes/analyses/` reproduces seven prior worked analyses, each in `<= 40` lines and gated against `MaturityWarning`.

## Scope of Cycle 1 & Cycle 2 seams

Cycle 1 (`v1.0.0`) delivers hardened PAST-class coverage with clean extension seams for Cycle 2+. Deliberately deferred beyond `v1.0.0`: age-model ensemble propagation, spatially/temporally blocked (`h`-block) transfer-function cross-validation, general restricted/serial permutation schemes beyond `strata` blocks, coverage-based extrapolation, live PBDB/Neotoma v2 database retrieval, DCA, unitary associations, cladistics, radiocarbon calibration, kriging, ARMA, and generic machine-learning classifiers.

## Development history & AI roles

This repository began as `BWBrook/palaeo-agent` (Sprints 1–15, preserved at tag `archive-sprint15-pre-rebase`, with reviewed Sprint 1–15 discussions in [`docs/correspondence/`](docs/correspondence/)). Cycle 1 (`v1.0.0`, renamed to `palaeokit`) was produced through a structured Track B multi-family rebase led by **Barry W. Brook** (University of Tasmania) with independent frontier-model sessions:

- **Anthropic Claude (`Fable 5.2`)**: built the Cycle 1 backbone selected unanimously (`3–0`) in cross-critique and performed the final read-only adversarial diff audit (`GO`).
- **OpenAI Codex (`gpt-6.2-astra`)**: contributed independent B1/B2/B3 designs and critiques, and executed the Stage B4 hardening and peer-harvest sprint (`53aecaa`).
- **Google Gemini (`Gemini 4 Carbon High`)**: contributed independent B1/B2/B3 designs and critiques (including `raup_crick`, EFA tracing canonicalisation, reader disambiguation, and plotting fixes harvested in B4).
- **Continuing adviser (`Google Gemini 4 Neon`)**: orchestrated isolation, Charter lock, independent live verification, adjudication, and PR #1 release integration.

## Repository map

| Path | Contents |
| --- | --- |
| `src/palaeokit/` | Package source; `guide.md` is the 60-line agent guide shipped in the wheel |
| `oracles/`, `references/` | Oracle cases, R reference generators, PAST 5.4 captures, blind fixtures, golden masters |
| `tests/` | Oracle runner, invariant suites, kernel regressions, MCP/CLI & recipe gates |
| `recipes/` | 12 PAST case-study recipes and 7 worked-analysis recipes (`<= 40` lines each) |
| `docs/` | `conventions.md`, `adding-operations.md`, `cycle-1-plan.md`, `past-validation.md`, frozen 0.2 contracts, and archived Sprint 1–15 `correspondence/` snapshots |
| `analyses/` | Reports and data from seven worked analyses made with `palaeo-agent 0.2` (historical record) |
| `benchmarks/past/` | Legacy dataset inventory and committed reference values |
| `scripts/` | Index builder (`build_index.py`), dataset fetcher (`fetch_past.py`), scaling benchmark, wheel gate |

## Licence & third-party material

Code is MIT ([`LICENSE`](LICENSE)); text, figures and data are CC BY-SA 4.0 ([`LICENSE-CONTENT`](LICENSE-CONTENT)). PAST, its manual, the 2001 case-study pages and the example datasets retain their own terms and are not redistributed here apart from two small attributed datasets (`dielasma.dat`, `llanvirn.dat`): see [`THIRD_PARTY.md`](THIRD_PARTY.md).

## Citation

Cite `palaeokit 1.0.0` via [`CITATION.cff`](CITATION.cff) or Zenodo DOI [`10.5281/zenodo.24880732`](https://doi.org/10.5281/zenodo.24880732) (concept DOI for all versions: [`10.5281/zenodo.24880731`](https://doi.org/10.5281/zenodo.24880731)).
