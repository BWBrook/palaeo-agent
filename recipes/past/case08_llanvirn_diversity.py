"""PAST case 8: how do diversity and dominance change up the Coed Duon Llanvirn section, notably 5->6 and 6->7?

Horizons are columns of llanvirn.dat, so taxa are in rows. PAST 1.x printed dominance (sum p^2), Simpson (1 - D),
Shannon and Fisher's alpha; palaeokit names these dominance, gini_simpson, shannon and fisher_alpha. Menhinick,
Margalef and equitability have no palaeokit operation and are not reported.
"""

import palaeokit as pk
from _data import legacy


def main():
    horizons = pk.read_past(legacy("llanvirn.dat"), kind="counts", orientation="taxa_by_samples")
    table = pk.diversity(horizons, ("richness", "dominance", "gini_simpson", "shannon", "fisher_alpha")).table
    out = {name: [float(v) for v in table[name]] for name in ("dominance", "gini_simpson", "shannon", "fisher_alpha")}
    out["horizons"] = list(horizons.samples)
    out["richness"] = [int(v) for v in table["richness"]]
    out["individuals"] = [int(v) for v in table["total"]]
    out["shannon_change_5_6_7"] = [out["shannon"][5] - out["shannon"][4], out["shannon"][6] - out["shannon"][5]]
    return out


if __name__ == "__main__":
    print(main())
