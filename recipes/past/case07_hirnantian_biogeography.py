"""PAST case 7: do Hirnantian brachiopod localities fall into the Kosov, Edgewood and Bani provinces?

Localities are columns of hirnanti.dat, so taxa are in rows. Binary Jaccard and Dice (sorensen) similarities
(PAST shows 1 - d), UPGMA on Dice, and unconstrained seriation. As on the page, Edgewood (33-35) forms its own
cluster. The seriation is a local optimum (not exact for 35 localities) and does not put 33-35 at one end as PAST's
did; PAST's own seriation criterion is not reproduced. The file holds 50 taxa by 35 localities (the page says
42 genera across 32 localities for the original data set).
"""

import palaeokit as pk
from _data import legacy


def main():
    sites = pk.read_past(legacy("hirnanti.dat"), kind="occurrences", orientation="taxa_by_samples")
    jaccard, dice = pk.distance(sites, "jaccard"), pk.distance(sites, "sorensen")
    pairs = [("1", "2"), ("6", "7"), ("7", "8"), ("6", "8")]
    at = {s: i for i, s in enumerate(sites.samples)}
    tree = pk.hclust(dice, "average", k=8)
    cluster = dict(zip(tree.membership.index, tree.membership["cluster"].tolist()))
    order = pk.seriate(sites, mode="unconstrained")
    return {"n_sites": len(sites.samples), "n_taxa": len(sites.taxa),
            "jaccard_similarity": [1 - float(jaccard.values[at[a], at[b]]) for a, b in pairs],
            "dice_similarity": [1 - float(dice.values[at[a], at[b]]) for a, b in pairs],
            "cophenetic_correlation": tree.cophenetic_correlation,
            "edgewood_cluster_k8": [s for s in sites.samples if cluster[s] == cluster["33"]],
            "seriation_initial": order.criterion_initial, "seriation_final": order.criterion,
            "seriation_positions_33_35": [list(order.row_order).index(s) + 1 for s in ("33", "34", "35")]}


if __name__ == "__main__":
    print(main())
