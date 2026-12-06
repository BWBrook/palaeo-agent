# Golden masters from the `0dae926` kernels

`golden.json.gz` records every kernel call that the baseline test suite made at
commit `5070746` (the `0dae926` code plus the restored CRLF fixture): the
specification, the input bytes (base64, keyed by SHA-256) and either the full
result or the refusal code. 334 unique calls: 275 results and 59 refusals
across `rma`, `rma_paired`, `community`, `permanova`, `rarefaction`,
`count_homogeneity` and `coniss`.

It was produced by running the old suite under the recorder plugin kept here:

    GM_OUT=raw.json PYTHONPATH=references/baseline-0dae926 uv run pytest -q -p record_golden

(733 passed). The old package no longer exists on `main`, so regenerate from a
checkout of `5070746` if ever needed.

These records are **regression evidence only**. They show that the ported
kernels return what the old ones did; they are never counted as an oracle
class when an operation's maturity is derived. `tests/test_golden_masters.py`
replays them through `palaeokit`.
