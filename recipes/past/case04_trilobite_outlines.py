"""PAST case 4: does the cephalon of Trimerocephalus lelievrei change shape through growth stages A-E?

Elliptic Fourier analysis (10 harmonics, 40 coefficients) normalised for position and size only, as in PAST 1.x,
then PCA on the covariance matrix; orientation and starting point stay in the coefficients, as digitised. Full
Kuhl-Giardina normalisation is not used: its 180-degree ambiguity flips the even harmonics of 9 of the 51 cephala,
and its PC1 (93%) then just separates those 9. Stage means on PC2 rise A = B < C < D < E (the ontogenetic trend,
with A and B indistinguishable as on the page); PC1 mainly sets D and E apart. Signs of PCs are arbitrary.
"""

import numpy as np
import palaeokit as pk
from _data import legacy


def main():
    cephala = pk.outlines(legacy("outlines.dat"), layout="points_by_specimens")
    stage = np.array([name[0].upper() for name in cephala.specimens])  # columns a1..e1 name the growth stage
    efa = pk.efa(cephala, harmonics=10, normalise="size")
    coefficients = pk.measurements(dict(efa.coefficients.columns), samples=efa.coefficients.index)
    pca = pk.pca(coefficients, matrix="covariance")
    scores = pca.scores.values
    return {"n": len(cephala.specimens), "coefficients": len(coefficients.variables),
            "stage_sizes": [int((stage == s).sum()) for s in "ABCDE"],
            "explained": [float(v) for v in pca.explained[:3]],
            "pc1_stage_means": [float(scores[stage == s, 0].mean()) for s in "ABCDE"],
            "pc2_stage_means": [float(scores[stage == s, 1].mean()) for s in "ABCDE"]}


if __name__ == "__main__":
    print(main())
