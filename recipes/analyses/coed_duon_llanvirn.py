"""Coed Duon (Upper Llanvirn) shelly fauna: how does composition change, above all at horizons 5-6 and 6-7?

Core of analyses/coed-duon-llanvirn: adjacent proportional Bray-Curtis and its rank, the same without Sowerbyella,
Fisher tests per taxon with Holm within each focal step (as originally), evenness, PCoA of square-root proportions.
Left out: log(1 + x) of standardised counts, rarefied Sorensen, bootstrap, membership tail probabilities. The old
omnibus null and rarefied richness were hand-written Monte Carlo; this Pearson fixed-margin p and exact rarefy differ.
"""

import palaeokit as pk
from _data import legacy


def main():
    c = pk.read_past(legacy("llanvirn.dat"), kind="counts", orientation="taxa_by_samples")
    c = c.map_taxa({t: t[3:] for t in c.taxa}, reason="drop the undocumented _N_ code prefix of each label")
    steps = lambda x: [float(pk.distance(x, "bray_curtis").values[i, i + 1]) for i in range(len(c.samples) - 1)]
    bc, sq = steps(pk.relative(c)), steps(pk.hellinger(c))  # proportions and their square roots
    rest = steps(pk.relative(c.exclude_taxa(["Sower"], reason="does the change go beyond Sowerbyella dominance?")))
    rank = lambda v, i: 1 + sum(x > v[i] for x in v)
    o = pk.pcoa(pk.distance(pk.hellinger(c), "bray_curtis"))
    out = {"bc_5_6": bc[4], "bc_6_7": bc[5], "rank_5_6": [rank(bc, 4), rank(sq, 4)],
           "rank_6_7": [rank(bc, 5), rank(sq, 5)], "bc_without_sower": [rest[4], rest[5]],
           "inverse_simpson": pk.simpson(c, form="inverse").values.tolist(), "rarefied": pk.rarefy(c).values.tolist(),
           "pcoa_axis1": float(o.axis_positive_inertia[0]), "pcoa_negative": float(o.negative_to_positive_inertia)}
    for a, b in (("5", "6"), ("6", "7")):
        h = pk.count_homogeneity(c, [[a, b]], simulations=4999, seed=20261102)
        q = dict(zip(h.taxon_tests["taxon"], h.taxon_tests["p_value_holm"].tolist()))
        out |= {f"p_holm_basil_{a}_{b}": q["Basil"], f"p_holm_talin_{a}_{b}": q.get("Talin"),
                f"taxa_holm_lt_005_{a}_{b}": sorted(k for k, p in q.items() if p < 0.05),
                f"omnibus_p_{a}_{b}": float(h.p_value[0])}  # fixed-margin Pearson, not the old Bray-Curtis null
    out["upper95_unseen_at_7"] = next(z["upper_limit"] for z in h.zero_count_limits if z["sample_id"] == "7")
    return out


if __name__ == "__main__":
    print(main())
