"""PAST case 3: do cranidial measurements separate Stenopareia glaber from S. linnarssoni (Norway and Sweden)?

The three files are stacked into one table (palaeokit has no concatenation operation, so one numpy line does it).
PCA on the covariance matrix, UPGMA on Euclidean distances, and LDA with leave-one-out classification. PAST 1.x's
Hotelling T^2 has no palaeokit operation; the LDA eigenvalue (W^-1 B) carries the same two-group separation.
The bivariate plots and the PCoA arch are left out.
"""

import numpy as np
import palaeokit as pk
from _data import legacy


def main():
    parts = {f: pk.read_past(legacy(f), kind="measurements") for f in ("glaber.dat", "linnars1.dat", "linnars2.dat")}
    species = [("glaber" if f == "glaber.dat" else "linnarssoni") for f, p in parts.items() for _ in p.samples]
    ids = [f"{f[:-4]}:{s}" for f, p in parts.items() for s in p.samples]
    cranidia = pk.measurements(np.vstack([p.values for p in parts.values()]), samples=ids,
                               variables=parts["glaber.dat"].variables)
    pca = pk.pca(cranidia, matrix="covariance")
    lda = pk.lda(cranidia, species)
    tree = pk.hclust(cranidia, "average", metric="euclidean", k=2)
    sizes = sorted(np.unique(tree.membership["cluster"], return_counts=True)[1].tolist(), reverse=True)
    return {"n": len(ids), "pc1_explained": float(pca.explained[0]), "explained": [float(v) for v in pca.explained],
            "pc1_loadings": [float(v) for v in pca.loadings["PC1"]], "lda_eigenvalue": float(lda.eigenvalues[0]),
            "loo_accuracy": lda.loo_accuracy, "cluster_sizes_k2": sizes}


if __name__ == "__main__":
    print(main())
