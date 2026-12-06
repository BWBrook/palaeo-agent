"""PAST case 9: do the five Llandovery brachiopod communities line up along the onshore-offshore depth gradient?

Communities are columns of llandov.dat (presence/absence of 14 taxa in rows; PAST 1.x row-colour codes stay in the
taxon labels as "_N_"). Binary Jaccard, Dice and Raup-Crick similarities (palaeokit's Raup-Crick is the analytic
hypergeometric form; PAST 1.x simulated it), correspondence analysis in place of the page's detrended CA (DCA is
outside palaeokit), unconstrained seriation and UPGMA on Dice. Clustering taxa on Spearman's rho is left out
(palaeokit has no correlation distance).
"""

import palaeokit as pk
from _data import legacy


def main():
    communities = pk.read_past(legacy("llandov.dat"), kind="occurrences", orientation="taxa_by_samples")
    jaccard = 1 - pk.distance(communities, "jaccard").values
    dice = 1 - pk.distance(communities, "sorensen").values
    raup_crick = 1 - pk.distance(communities, "raup_crick").values
    ca = pk.ca(communities, scaling="sites")
    axis1 = ca.scores["CA1"] * (1 if ca.scores["CA1"][-1] > 0 else -1)  # orient: Clorinda (deepest) positive
    tree = pk.hclust(pk.distance(communities, "sorensen"), "average", k=3)
    return {"communities": list(communities.samples),
            "jaccard_similarity": jaccard.round(12).tolist(), "dice_similarity": dice.round(12).tolist(),
            "raup_crick_similarity": raup_crick.round(12).tolist(),
            "ca_eigenvalues": [float(v) for v in ca.eigenvalues],
            "ca_axis1_order": [communities.samples[i] for i in axis1.argsort()],
            "seriation_order": list(pk.seriate(communities).row_order),
            "clusters_k3": [int(v) for v in tree.membership["cluster"]]}


if __name__ == "__main__":
    print(main())
