"""Pollen trap against surface sediment at Hartz and Tyndall (Tasmania): how large are the differences, set against
same-medium variation, and how does richness compare at a common count?

Core of analyses/pollen-media: proportional Bray-Curtis and count homogeneity (99,999 simulations, seed 20261108)
for the five predeclared trap pairs and, as its own family, the three Tyndall surface-surface pairs; exact
rarefaction to the smallest dryland total. Left out: the inclusive-sum sensitivity, PCoA and the figures.
"""

import palaeokit as pk
from _data import analysis

TRAPS = [["1466029", "1466027"], ["1466029", "1466028"], ["1480879", "1480880"], ["1480879", "1480881"],
         ["1480879", "1480882"]]  # H3 trap vs H1 core top and H2 moss; T1 trap vs T2-T4 surface samples
SURFACE = [["1480880", "1480881"], ["1480880", "1480882"], ["1480881", "1480882"]]  # Tyndall same-medium baseline
ORDER = ["1466027", "1466028", "1466029", "1480879", "1480880", "1480881", "1480882"]  # H1-H3, T1-T4


def main():
    c = pk.read_table(analysis("pollen-media", "data", "counts.tsv"), kind="counts", delimiter="tab")
    c = c.exclude_taxa(["Cyperaceae", "Restionaceae", "Gymnoschoenus"], reason="dryland sum excludes sedges and rushes")
    out = {}
    for name, pairs in (("trap", TRAPS), ("surface", SURFACE)):
        h = pk.count_homogeneity(c, pairs, simulations=99999, seed=20261108)
        o, t, keys = h.omnibus, h.taxon_tests, [f"{a}~{b}" for a, b in pairs]
        out |= {f"{name}_braycurtis": [o.row(k)["braycurtis_proportions"] for k in keys],
                f"{name}_p_holm": [o.row(k)["p_value_holm"] for k in keys],
                f"{name}_taxa_holm_lt_005": [int(((t["pair"] == k) & (t["p_value_holm"] < 0.05)).sum()) for k in keys],
                f"{name}_taxon_family": h.multiplicity["taxon"]["size"]}
    r = pk.rarefy(c)
    out |= {"rarefaction_size": int(r.sizes[0]), "rarefied": [float(r.values[c.samples.index(s)]) for s in ORDER],
            "rarefied_sd": [float(r.estimates["conditional_sd"][c.samples.index(s)]) for s in ORDER]}
    return out


if __name__ == "__main__":
    print(main())
