# Worked analyses

Seven completed worked analyses of palaeontological and palaeoecological datasets, made with the previous implementation (`palaeo-agent 0.2`, commit `0dae926`). Each directory holds the script, saved specifications, numerical outputs (`results*.json`) and report (`report*.md` / `REPORT*.md`) as they were produced. They are a historical record: the scripts target the retired specification-and-bundle API and are not expected to run against `palaeokit`.

The living versions are in [`recipes/analyses/`](../recipes/analyses/): one script of at most 40 lines per analysis that answers the same core question with `palaeokit`, checked against the numbers recorded here by `tests/test_recipes.py`.

| Analysis | Question | Report |
| --- | --- | --- |
| `coed-duon-llanvirn` | How does Upper Llanvirn shelly-fauna composition change through the Coed Duon section under unequal counts and abundance transforms? | [report.md](coed-duon-llanvirn/report.md) |
| `dielasma` | Is Permian brachiopod *Dielasma* growth isometric across three Ford Formation localities under three treatments of repeated records? | [report.md](dielasma/report.md) |
| `lake-selina` | Where do successive Lake Selina (western Tasmania) pollen spectra differ beyond counting noise, which taxa carry the changes, and how does rarefied richness vary? | [report-final.md](lake-selina/report-final.md) |
| `tas-surface` | Is Tasmanian modern surface pollen composition (percentages) associated with altitude band (`>= 700 m` vs `< 700 m`), with dispersion described? | [REPORT.md](tas-surface/REPORT.md) |
| `pollen-media` | How do pollen-trap and surface-sediment records compare at Tyndall and Hartz (Tasmania) in dissimilarity and rarefied richness? | [REPORT.md](pollen-media/REPORT.md) |
| `fossil-limpets` | Do AutoMorph and caliper width–length measurements of the same 136 fossil *Lottia edmitchelli* shift allometric scaling estimates? | [REPORT-AMENDED.md](fossil-limpets/REPORT-AMENDED.md) |
| `lake-selina-zonation` | Which CONISS pollen zones emerge from the Lake Selina core, and how sensitive are boundaries to count repair vs taxon weighting? | [REPORT.md](lake-selina-zonation/REPORT.md) |

Earlier turn-by-turn review logs and the paused Application 6 (`lake-selina-analogues`) intake were retired prior to the Track B rebase and remain preserved at Git tag `archive-sprint15-pre-rebase`.
