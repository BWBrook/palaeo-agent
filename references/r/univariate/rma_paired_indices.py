"""Write the specimen table and the seeded bootstrap index matrix used by the R reference for rma_paired.

    uv run python references/r/univariate/rma_paired_indices.py

The table is the 24-specimen fixture of the legacy rma_paired tests (lengths and widths drawn from
numpy.random.default_rng(24) and rounded to 4 decimals), plus two specimens with a declared missing
value for the drop_pairs case. The index matrix is exactly the draw palaeokit's rma_paired makes:
numpy.random.Generator(PCG64(seed)).integers(0, n, size=(replicates, n), dtype=int64), one call, row r
being replicate r (0-based specimen positions among the retained specimens, in table order). R reads
both and refits every replicate independently; the indices are the only shared input.
"""

import json
from pathlib import Path

import numpy as np

N, SEED, REPLICATES = 24, 7, 999
rng = np.random.default_rng(24)
length = np.exp(rng.normal(2.3, 0.35, N))
width = length ** 1.04 * np.exp(rng.normal(0, 0.07, N))
rows = [(f"s{i + 1}", length[i], width[i], length[i] * np.exp(rng.normal(0, 0.03)), width[i] * np.exp(rng.normal(0, 0.06)))
        for i in range(N)]
table = {"sample_id": [row[0] for row in rows], **{name: [float(f"{row[k]:.4f}") for row in rows]
                                                   for k, name in enumerate(("L", "W", "L2", "W2"), start=1)}}
extra = {"sample_id": ["m1", "m2"], "L": [11.0, 9.5], "W": [None, 10.1], "L2": [11.2, 9.4], "W2": [12.0, None]}
index = np.random.Generator(np.random.PCG64(SEED)).integers(0, N, size=(REPLICATES, N), dtype=np.int64)
out = {"generator": "references/r/univariate/rma_paired_indices.py", "numpy": np.__version__, "bit_generator": "PCG64",
       "seed": SEED, "replicates": REPLICATES, "n": N,
       "draw": "integers(0, n, size=(replicates, n), dtype=int64), one call, row r is replicate r",
       "table": table, "missing_rows": extra, "index": index.tolist()}
path = Path(__file__).with_name("rma_paired_indices.json")
path.write_text(json.dumps(out, separators=(",", ":")) + "\n")
print("wrote", path, path.stat().st_size, "bytes")
