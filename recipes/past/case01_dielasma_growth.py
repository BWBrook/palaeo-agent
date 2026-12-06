"""PAST case 1: do Dielasma from three Zechstein reef sites differ in size and in shell growth (width on length)?

RMA lines per site, log10 isometry tests (Pitman-Morgan), Mann-Whitney on length, and a common-slope test in place
of PAST 1.x's "F and t from parameters". Histograms, survivorship, normality and Kolmogorov-Smirnov tests (no
palaeokit operation) are left out. L2 rows 57-63 recur as 64-70 (a probable duplicated entry block, which rma
flags); the L2 slope is also given without them.
"""

import numpy as np
import palaeokit as pk
from _data import legacy


def main():
    shells = pk.read_past(legacy("dielasma.dat"), kind="measurements")
    findings = [f.code for f in pk.check_table(shells, columns=("L2/X1", "L2/X2")).findings]
    raw = {s: (shells.column(f"{s}/X1"), shells.column(f"{s}/X2")) for s in ("L1", "L2", "L3")}  # ragged columns
    sites = {s: (x[~np.isnan(x + y)], y[~np.isnan(x + y)]) for s, (x, y) in raw.items()}  # complete pairs per site
    fits = {s: pk.rma(x, y) for s, (x, y) in sites.items()}
    logs = {s: pk.rma(x, y, transform="log10", confidence=0.95, null_magnitude=1.0) for s, (x, y) in sites.items()}
    xs, ys = (np.concatenate([pair[i] for pair in sites.values()]) for i in (0, 1))
    common = pk.rma_groups(xs, ys, np.repeat(list(sites), [len(x) for x, _ in sites.values()]))
    dedup = pk.exclude(shells, [str(i) for i in range(64, 71)], reason="L2 rows 64-70 duplicate rows 57-63")
    return {"n": [len(x) for x, _ in sites.values()], "check_table": findings,
            "slope": [fits[s].slope for s in sites], "slope_L1": fits["L1"].slope,
            "intercept_L1": fits["L1"].intercept, "r_L1": fits["L1"].correlation,
            "log10_slope": [logs[s].slope for s in sites],
            "isometry_p": [logs[s].inference["magnitude_test"]["p_value"] for s in sites],
            "mann_whitney_p": [pk.mann_whitney(sites[a][0], sites[b][0]).p_value
                               for a, b in (("L1", "L2"), ("L1", "L3"), ("L2", "L3"))],
            "common_slope_p": common.slope_test.p_value,
            "slope_L2_without_64_70": pk.rma("L2/X1", "L2/X2", data=dedup, missing="drop_pairs").slope}


if __name__ == "__main__":
    print(main())
