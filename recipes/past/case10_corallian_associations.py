"""PAST case 10: are offshore Corallian bivalve associations more diverse than nearshore ones, after rarefaction?

Associations are columns of jurass.dat (taxa in rows, nearshore PSEUD to offshore MYOPH). Diversity indices, the
Pleuromya association (largest, 2723 shells) rarefied to every other association's size, and correspondence
analysis in place of the page's detrended CA (DCA is outside palaeokit), so the page's DCA axis orders do not
apply. The file repeats the label "Grypha" for two taxa (read_past records the second as "Grypha__2")
and has 53 taxon rows, one all zero (the page says 54 genera). Menhinick, Margalef, equitability and clustering on
Spearman's rho have no palaeokit operation; PCA is left out because the page does not say how it was set up.
"""

import palaeokit as pk
from _data import legacy


def main():
    assoc = pk.read_past(legacy("jurass.dat"), kind="counts", orientation="taxa_by_samples", duplicate_ids="disambiguate")
    assoc = pk.exclude_taxa(assoc, ["Nucleo"], reason="no specimens in any association")
    table = pk.diversity(assoc, ("richness", "dominance", "gini_simpson", "shannon", "fisher_alpha")).table
    others = sorted(int(t) for s, t in zip(assoc.samples, assoc.totals) if s != "PLEUR")
    rarefied = pk.rarefy(pk.select(assoc, ["PLEUR"], reason="largest association"), sizes=others)
    ca = pk.ca(assoc, scaling="sites")
    out = {name: [float(v) for v in table[name]] for name in ("dominance", "gini_simpson", "shannon", "fisher_alpha")}
    out.update({"associations": list(assoc.samples), "richness": [int(v) for v in table["richness"]],
                "individuals": [int(v) for v in table["total"]], "rarefied_sizes": others,
                "pleuromya_rarefied": [float(v) for v in rarefied.estimates["expected_richness"]],
                "ca_eigenvalues": [float(v) for v in ca.eigenvalues]})
    return out


if __name__ == "__main__":
    print(main())
