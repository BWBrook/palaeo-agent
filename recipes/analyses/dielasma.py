"""Dielasma (Ford Formation): is width-length growth isometric, and do the three localities differ in size?

Core of analyses/dielasma for two L2 scenarios (as archived; repeated block removed): RMA of log10 width on log10
length with exact interval and slope = 1 test, common slope, Kruskal-Wallis and Mann-Whitney on length. Left out:
unique-pairs scenario, bootstraps, OLS, quadratic and mixture fits, shape ratios, elevation (Welch) tests.
"""

import palaeokit as pk
from _data import legacy


def main():
    w = pk.read_past(legacy("dielasma.dat"), kind="measurements")  # wide: X1 = length, X2 = width per locality
    dup = next(f.details for f in pk.check_table(w, columns=("L2/X1", "L2/X2")).findings if f.code == "repeated_block")
    ids, loc, L, W = zip(*[(f"{g}-{s}", g, w.values[i, 2 * k], w.values[i, 2 * k + 1])
                           for k, g in enumerate(("L1", "L2", "L3"))
                           for i, s in enumerate(w.samples) if not w.missing[i, 2 * k]])  # one row per specimen
    m = pk.measurements({"length": L, "width": W}, samples=ids, metadata={"locality": loc})
    out = {"repeated_block": list(dup["repeat"])}
    scenarios = {"archived": m, "deduplicated": m.exclude([f"L2-{s}" for s in dup["repeat"]],
                 reason="L2 specimens 64-70 repeat 57-63 exactly: a suspected duplicated data-entry block")}
    for name, x in scenarios.items():
        by = [x.select([s for s in x.samples if s[:2] == g], reason="one locality") for g in ("L1", "L2", "L3")]
        fits = [pk.rma("length", "width", data=d, transform="log10", confidence=0.95, null_magnitude=1.0) for d in by]
        groups = pk.rma_groups("length", "width", "locality", data=x, transform="log10")  # smatr common-slope test
        out |= {f"{name}_slope": [f.slope for f in fits], f"{name}_common_slope": groups.common_slope["estimate"],
                f"{name}_interval": [list(f.inference["magnitude_interval"]) for f in fits],
                f"{name}_p_slope_1": [f.inference["magnitude_test"]["p_value"] for f in fits],
                f"{name}_lr": groups.slope_test["statistic"], f"{name}_lr_p": groups.slope_test["p_value"],
                f"{name}_length_kruskal_p": pk.kruskal_wallis("length", "locality", data=x).p_value,
                f"{name}_length_mw_p_L1_L2": pk.mann_whitney(by[0].column("length"), by[1].column("length")).p_value}
    return out


if __name__ == "__main__":
    print(main())
