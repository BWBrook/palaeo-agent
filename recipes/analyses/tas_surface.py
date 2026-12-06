"""Tasmanian surface pollen: is composition associated with altitude band (>= 700 m against < 700 m)?

Core of analyses/tas-surface: extract the 25 IPPD percentage datasets from the saved Neotoma download, keep sample
1 of each, drop the sedge and rush categories, close the rows, and test the band with PERMANOVA on Bray-Curtis
(Jaccard occurrence as the sensitivity), with dispersion and PCoA. Sample altitudes and bands come from the
analysis's samples.csv (read from collection notes at intake). Left out: band means and median diversity.
"""
import csv

import palaeokit as pk
from _data import analysis


def main():
    meta = list(csv.DictReader(analysis("tas-surface", "data", "samples.csv").open()))
    x = pk.neotoma_extract(analysis("tas-surface", "source", "neotoma-tas-surface-download.json"),
                           datasets=[int(r["datasetid"]) for r in meta], units="percent", absent_taxa="zero",
                           elements=["pollen", "pollen/spore", "spore"], ecological_groups=["TRSH", "UPHE"],
                           row_order="source")
    x = x.select([r["sample_id"] for r in meta], reason="one record per dataset: sample 1 (depth is a sample index)")
    x = x.exclude_taxa(["Cyperaceae", "Restionaceae", "Gymnoschoenus"], reason="sedges and rushes: dryland sum")
    x = x.join_metadata(meta)
    d = pk.distance(pk.relative(x), "bray_curtis")  # explicit closure: archived weights sum to 17-243
    bc = pk.permanova(d, "band", permutations=9999, seed=8112026)
    ja = pk.permanova(pk.distance(x, "jaccard"), "band", permutations=9999, seed=8112026)
    o = pk.pcoa(d)
    return {"n_samples": len(x.samples), "n_taxa": len(x.taxa), "pseudo_f": bc.pseudo_f, "r_squared": bc.r_squared,
            "p_value": bc.p_value, "count_extreme": bc.permutation["count_extreme"],
            "tail_interval": list(bc.permutation["tail_probability_interval"]),
            "centroid_distance_high_low": [bc.dispersion["group_mean_distances"][g] for g in ("high", "low")],
            "jaccard_pseudo_f": ja.pseudo_f, "jaccard_p_value": ja.p_value,
            "pcoa_axis1": float(o.axis_positive_inertia[0]), "pcoa_negative": float(o.negative_to_positive_inertia)}


if __name__ == "__main__":
    print(main())
