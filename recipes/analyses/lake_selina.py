"""Lake Selina pollen: where do successive spectra differ beyond counting noise, which taxa carry it, and how does
rarefied richness vary?

Core of analyses/lake-selina (final report): count homogeneity of the 71 adjacent steps plus the five endpoint
pairs that amendment 2 selected by age window (same family, 99,999 simulations and seed, about 16 s), and exact
rarefaction to the smallest total. Input is the prepared final table (dryland sum; 72 Lagarostrobos grains imputed
at 531331, a repair palaeokit deliberately cannot make). Left out: the age model, the benchmark windows, PCoA.
"""

import numpy as np
import palaeokit as pk
from _data import analysis

ENDPOINTS = [["531339", "531347"], ["531316", "531331"], ["531305", "531309"],  # age-window pairs, amendment 2
             ["531337", "531347"], ["531314", "531320"]]


def main():
    c = pk.read_table(analysis("lake-selina", "data", "counts-final.tsv"), kind="counts", delimiter="tab")
    h = pk.count_homogeneity(c, "adjacent", extra_pairs=ENDPOINTS, simulations=99999, seed=7112026)
    o, t, n = h.omnibus, h.taxon_tests, len(c.samples) - 1  # the first n pairs are the adjacent steps
    bc = np.asarray(o["braycurtis_proportions"][:n])
    top = [o.index[i] for i in np.argsort(-bc)[:6]]
    carriers = lambda pair: sorted(t["taxon"][(t["pair"] == pair) & (t["p_value_holm"] < 0.05)].tolist())
    named, r = o.row("531339~531347"), pk.rarefy(c)
    return {"n_pairs": len(o), "n_adjacent_holm_lt_005": int((o["p_value_holm"][:n] < 0.05).sum()),
            "unresolved_adjacent": [p for p, u in zip(o.index[:n], o["holm_envelope_unresolved"]) if u],
            "top6_adjacent": top, "top6_braycurtis": sorted(bc.tolist(), reverse=True)[:6],
            "top1_taxa": carriers(top[0]), "taxa_45_38ka": carriers("531339~531347"),
            "bc_45_38ka": named["braycurtis_proportions"], "p_holm_45_38ka": named["p_value_holm"],
            "rarefaction_size": int(r.sizes[0]), "coverage_min": float(r.estimates["coverage"].min()),
            "rarefied_min_max": [float(r.values.min()), float(r.values.max())]}


if __name__ == "__main__":
    print(main())
