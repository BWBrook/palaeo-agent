"""Write the hand-derived exact and edge oracle files of the ordination domain (closed forms; palaeokit is not imported).

Run from the repository root: uv run python oracles/ordination/exact_edge_oracles.py
The R-derived files (*.r.json, pcoa.past.json, seriate/cca/rda .exact.json) come from references/r/ordination_oracles.R.
"""
import json
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent
OUT.mkdir(parents=True, exist_ok=True)
FP = "closed form evaluated in double precision"


def step(id, op, **args):
    return {"id": id, "op": op, "args": args}


def exp(path, value, rtol=1e-12, atol=1e-12, reason=FP, compare=None):
    out = {"path": path, "value": value, "rtol": rtol, "atol": atol, "reason": reason}
    if compare:
        out["compare"] = compare
    return out


def case(id, steps, expect=None, raises=None, operation=None):
    out = {"id": id, "steps": steps}
    if expect is not None:
        out["expect"] = expect
    if raises is not None:
        out["raises"] = raises
    if operation:
        out["operation"] = operation
    return out


def write(name, cls, source, cases, operation):
    spec = {"class": cls, "source": source, "operation": operation, "cases": cases}
    (OUT / name).write_text(json.dumps(spec, indent=1) + "\n")
    print("wrote", name, len(cases))


EDGE = {"kind": "adversarial inputs with the refusal each must produce", "note": "Refusal codes are part of the public contract."}

# ---------------------------------------------------------------- pca
line = {"a": [1.0, 2.0, 3.0, 4.0], "b": [2.0, 4.0, 6.0, 8.0]}
var_a = 5 / 3
write("pca.exact.json", "exact", {"derivation": "b = 2a exactly: one non-null axis; covariance eigenvalue var(a) + var(b) = 5 var(a) with var(a) = 5/3, "
                                  "loading (1, 2)/sqrt(5); correlation eigenvalues (2, 0); a constant or all-zero column adds nothing under covariance "
                                  "and, when dropped, leaves the correlation result unchanged"}, [
    case("collinear-covariance", [step("m", "measurements", x=line), step("r", "pca", x="@m", matrix="covariance", constant="error")],
         [exp("r.eigenvalues", [5 * var_a, 0.0]), exp("r.explained", [1.0, 0.0]), exp("r.rank", 1, atol=0, rtol=0),
          exp("r.loadings", [[1 / math.sqrt(5)], [2 / math.sqrt(5)]], compare="column_sign"),
          exp("r.scores", [[-1.5 * math.sqrt(5)], [-0.5 * math.sqrt(5)], [0.5 * math.sqrt(5)], [1.5 * math.sqrt(5)]], compare="column_sign")]),
    case("collinear-correlation", [step("m", "measurements", x=line), step("r", "pca", x="@m", matrix="correlation", constant="error")],
         [exp("r.eigenvalues", [2.0, 0.0]), exp("r.total_variance", 2.0)]),
    case("collinear-correlation-constant-dropped", [step("m", "measurements", x={**line, "c": [5.0] * 4}),
                                                    step("r", "pca", x="@m", matrix="correlation", constant="drop")],
         [exp("r.eigenvalues", [2.0, 0.0]), {"path": "r.dropped_columns", "value": ["c"], "compare": "exact"}]),
    case("collinear-covariance-zero-column-kept", [step("m", "measurements", x={**line, "z": [0.0] * 4}),
                                                   step("r", "pca", x="@m", matrix="covariance", constant="error")],
         [exp("r.eigenvalues", [5 * var_a, 0.0, 0.0])]),
], "pca")
write("pca.edge.json", "edge", EDGE, [
    case("pca-nan", [step("m", "measurements", x=[[1.0, 2.0], [None, 3.0], [2.0, 5.0]]),
                     step("r", "pca", x="@m", matrix="covariance")], raises="missing_values"),
    case("pca-constant-correlation", [step("m", "measurements", x={**line, "c": [5.0] * 4}),
                                      step("r", "pca", x="@m", matrix="correlation")], raises="constant_columns"),
    case("pca-all-zero-column-correlation", [step("m", "measurements", x={**line, "z": [0.0] * 4}),
                                             step("r", "pca", x="@m", matrix="correlation")], raises="constant_columns"),
    case("pca-raw-counts", [step("c", "counts", x=[[3, 1, 0], [1, 4, 2], [0, 2, 5]]), step("r", "pca", x="@c", matrix="covariance")],
         raises="raw_counts"),
    case("pca-one-sample", [step("m", "measurements", x=[[1.0, 2.0, 3.0]]), step("r", "pca", x="@m", matrix="covariance")],
         raises="insufficient_samples"),
    case("pca-n-much-less-than-p-too-many-axes", [step("m", "measurements", x=[[1.0, 0.0, 2.0, 5.0, 1.0], [0.0, 3.0, 1.0, 1.0, 2.0], [2.0, 1.0, 0.0, 4.0, 6.0]]),
                                                  step("r", "pca", x="@m", dimensions=3, matrix="covariance")], raises="insufficient_rank"),
    case("pca-tied-eigenvalues-cutoff", [step("m", "measurements", x=[[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0], [0.0, -1.0]]),
                                         step("r", "pca", x="@m", dimensions=1, matrix="covariance")], raises="nonidentifiable_axes"),
    case("pca-all-constant", [step("m", "measurements", x=[[1.0, 2.0], [1.0, 2.0], [1.0, 2.0]]), step("r", "pca", x="@m", matrix="covariance")],
         raises="no_variation"),
], "pca")

# ---------------------------------------------------------------- pcoa
tri = [[0, 1, 1], [1, 0, 1], [1, 1, 0]]
path4 = [[abs(i - j) for j in range(4)] for i in range(4)]
square = [[0, 1, 1, math.sqrt(2)], [1, 0, math.sqrt(2), 1], [1, math.sqrt(2), 0, 1], [math.sqrt(2), 1, 1, 0]]
write("pcoa.exact.json", "exact", {"derivation": "Equilateral triangle of side 1: Gower-centred Gram J(-D^2/2)J has diagonal 1/3 and off-diagonal -1/6, "
                                   "eigenvalues (1/2, 1/2, 0). Four collinear points at 0..3: one axis with coordinates -1.5, -0.5, 0.5, 1.5 and "
                                   "eigenvalue 5 (the sum of squared centred coordinates)"}, [
    case("equilateral-triangle", [step("d", "as_distance", x=tri), step("r", "pcoa", x="@d", dimensions=2)],
         [exp("r.eigenvalues", [0.5, 0.5, 0.0]), exp("r.positive_gram", [[1 / 3, -1 / 6, -1 / 6], [-1 / 6, 1 / 3, -1 / 6], [-1 / 6, -1 / 6, 1 / 3]]),
          exp("r.axis_positive_inertia", [0.5, 0.5])]),
    case("collinear-points", [step("d", "as_distance", x=path4), step("r", "pcoa", x="@d", dimensions=1)],
         [exp("r.eigenvalues", [5.0, 0.0, 0.0, 0.0]), exp("r.scores", [[-1.5], [-0.5], [0.5], [1.5]], compare="column_sign")]),
], "pcoa")
write("pcoa.edge.json", "edge", EDGE, [
    case("pcoa-tied-cutoff-C04", [step("d", "as_distance", x=square), step("r", "pcoa", x="@d", dimensions=1)], raises="nonidentifiable_axes"),
    case("pcoa-too-few-samples", [step("d", "as_distance", x=[[0, 1], [1, 0]]), step("r", "pcoa", x="@d", dimensions=2)], raises="insufficient_samples"),
    case("pcoa-rank-below-request", [step("d", "as_distance", x=path4), step("r", "pcoa", x="@d", dimensions=2)], raises="insufficient_positive_axes"),
    case("pcoa-nan-distance", [step("d", "as_distance", x={"$array": [[0, "nan", 1], ["nan", 0, 1], [1, 1, 0]]}), step("r", "pcoa", x="@d")],
         raises="invalid_distance"),
    case("pcoa-bad-dimensions", [step("d", "as_distance", x=tri), step("r", "pcoa", x="@d", dimensions=0)], raises="invalid_dimensions"),
], "pcoa")

# ---------------------------------------------------------------- nmds
pts = [[0.0, 0.0], [1.0, 0.2], [2.1, -0.4], [0.3, 1.7], [1.4, 2.2], [2.6, 1.1], [3.3, 0.1], [0.9, -1.3], [2.0, 3.1], [3.6, 2.4]]
dist = [[math.dist(a, b) for b in pts] for a in pts]
path6 = [[abs(i - j) * 1.0 for j in range(6)] for i in range(6)]
three = [[0, 1, 2], [1, 0, 3], [2, 3, 0]]
three_tied = [[0, 1, 1], [1, 0, 2], [1, 2, 0]]
cfg = [[0.0], [1.0], [3.0]]
write("nmds.exact.json", "exact", {"derivation": "Euclidean-embeddable dissimilarities (distances of a known configuration) admit stress-1 = 0; the true "
                                   "configuration as init evaluates to exactly 0. Three points: dissimilarities (d12, d13, d23) = (1, 2, 3) with 1-D "
                                   "configuration (0, 1, 3) give distances (1, 3, 2); PAVA gives (1, 2.5, 2.5) and stress-1 = sqrt(0.5 / 14). With tied "
                                   "dissimilarities (1, 1, 2): primary ties sort the tie block by distance, giving the same sqrt(0.5 / 14); secondary ties "
                                   "average the block to 2, giving disparities (2, 2, 2) and stress-1 = sqrt(2 / 14)"}, [
    case("true-configuration-zero-stress-primary", [step("d", "as_distance", x=dist), step("r", "nmds", x="@d", ties="primary", starts=1, max_iter=0, init=pts)],
         [exp("r.stress", 0.0, atol=1e-12)]),
    case("true-configuration-zero-stress-secondary", [step("d", "as_distance", x=dist), step("r", "nmds", x="@d", ties="secondary", starts=1, max_iter=0, init=pts)],
         [exp("r.stress", 0.0, atol=1e-12)]),
    case("embeddable-2d-optimised", [step("d", "as_distance", x=dist), step("r", "nmds", x="@d", dimensions=2, ties="primary", starts=3, seed=1)],
         [exp("r.stress", 1e-3, rtol=0, atol=0, compare="less", reason="stress-1 of an exactly embeddable configuration is 0; 1e-3 bounds the optimiser's convergence")]),
    case("embeddable-1d-optimised", [step("d", "as_distance", x=path6), step("r", "nmds", x="@d", dimensions=1, ties="secondary", starts=2, seed=1)],
         [exp("r.stress", 1e-3, rtol=0, atol=0, compare="less", reason="stress-1 of an exactly embeddable configuration is 0; 1e-3 bounds the optimiser's convergence")]),
    case("three-points-stress", [step("d", "as_distance", x=three), step("r", "nmds", x="@d", dimensions=1, ties="primary", starts=1, max_iter=0, init=cfg)],
         [exp("r.stress", math.sqrt(0.5 / 14)), exp("r.shepard.disparity", [1.0, 2.5, 2.5])]),
    case("three-points-tied-primary", [step("d", "as_distance", x=three_tied), step("r", "nmds", x="@d", dimensions=1, ties="primary", starts=1, max_iter=0, init=cfg)],
         [exp("r.stress", math.sqrt(0.5 / 14))]),
    case("three-points-tied-secondary", [step("d", "as_distance", x=three_tied), step("r", "nmds", x="@d", dimensions=1, ties="secondary", starts=1, max_iter=0, init=cfg)],
         [exp("r.stress", math.sqrt(2 / 14)), exp("r.shepard.disparity", [2.0, 2.0, 2.0])]),
], "nmds")
write("nmds.edge.json", "edge", EDGE, [
    case("nmds-all-equal", [step("d", "as_distance", x=tri), step("r", "nmds", x="@d", dimensions=1)], raises="degenerate_dissimilarities"),
    case("nmds-too-few-samples", [step("d", "as_distance", x=three), step("r", "nmds", x="@d", dimensions=2)], raises="insufficient_samples"),
    case("nmds-bad-init-shape", [step("d", "as_distance", x=path6), step("r", "nmds", x="@d", dimensions=2, init=[[0.0, 1.0]])], raises="invalid_init"),
    case("nmds-nan", [step("d", "as_distance", x={"$array": [[0, "nan", 1], ["nan", 0, 1], [1, 1, 0]]}), step("r", "nmds", x="@d", dimensions=1)],
         raises="invalid_distance"),
    case("nmds-zero-starts", [step("d", "as_distance", x=square), step("r", "nmds", x="@d", dimensions=1, starts=0)], raises="invalid_option"),
], "nmds")

# ---------------------------------------------------------------- hclust
blocks = [[5, 0, 3, 1], [5, 0, 3, 1], [0, 4, 1, 6], [0, 4, 1, 6]]
write("hclust.exact.json", "exact", {"derivation": "Two pairs of identical samples that differ in every taxon: any taxon resample keeps the within-pair "
                                     "distance 0 and the between-pair distance positive, so both pair nodes and the root have 100% bootstrap support. "
                                     "Four collinear points at 0..3 (tied unit distances): single linkage joins at the minimum-spanning-tree edge length, "
                                     "so every cophenetic distance and every height is 1, whatever the tie order"}, [
    case("bootstrap-full-support", [step("c", "counts", x=blocks, samples=["a1", "a2", "b1", "b2"]),
                                    step("r", "hclust", x="@c", method="average", metric="euclidean", bootstrap=20, seed=3)],
         [exp("r.support", [100.0, 100.0, 100.0]), exp("r.heights", [0.0, 0.0, math.sqrt(25 + 16 + 4 + 25)])]),
    case("single-linkage-tied-distances", [step("d", "as_distance", x=path4), step("r", "hclust", x="@d", method="single")],
         [exp("r.heights", [1.0, 1.0, 1.0]), exp("r.cophenetic", [[0 if i == j else 1.0 for j in range(4)] for i in range(4)]),
          {"path": "r.diagnostics", "value": "tied_dissimilarities", "compare": "contains_code"}]),
], "hclust")
write("hclust.edge.json", "edge", EDGE, [
    case("hclust-bootstrap-on-distance", [step("d", "as_distance", x=path4), step("r", "hclust", x="@d", method="average", bootstrap=10)],
         raises="bootstrap_needs_table"),
    case("hclust-table-without-metric", [step("c", "counts", x=blocks), step("r", "hclust", x="@c", method="average")], raises="missing_metric"),
    case("hclust-k-too-large", [step("d", "as_distance", x=path4), step("r", "hclust", x="@d", method="average", k=5)], raises="invalid_option"),
    case("hclust-nan", [step("d", "as_distance", x={"$array": [[0, "nan", 1], ["nan", 0, 1], [1, 1, 0]]}), step("r", "hclust", x="@d", method="single")],
         raises="invalid_distance"),
    case("hclust-unknown-method", [step("d", "as_distance", x=path4), step("r", "hclust", x="@d", method="centroid")], raises="invalid_option"),
], "hclust")

# ---------------------------------------------------------------- kmeans
four = [[0.0, 0.0], [0.0, 2.0], [10.0, 0.0], [10.0, 2.0]]
write("kmeans.exact.json", "exact", {"derivation": "Two separated pairs: the optimal 2-partition is the pairs, centres (0, 1) and (10, 1), within-cluster "
                                     "sums of squares 2 and 2; total sum of squares 4 x (5^2 + 1^2) = 104, so between = 100"}, [
    case("two-pairs", [step("m", "measurements", x=four), step("r", "kmeans", x="@m", k=2, seed=7)],
         [{"path": "r.membership.cluster", "value": [1, 1, 2, 2], "compare": "exact"}, exp("r.centres", [[0.0, 1.0], [10.0, 1.0]]),
          exp("r.within_ss", [2.0, 2.0]), exp("r.total_ss", 104.0), exp("r.between_ss", 100.0)]),
    case("two-pairs-init", [step("m", "measurements", x=four), step("r", "kmeans", x="@m", k=2, init=[[10.0, 0.0], [0.0, 0.0]])],
         [{"path": "r.membership.cluster", "value": [2, 2, 1, 1], "compare": "exact"}, exp("r.total_within_ss", 4.0)]),
], "kmeans")
write("kmeans.edge.json", "edge", EDGE, [
    case("kmeans-k-exceeds-distinct", [step("m", "measurements", x=[[1.0, 1.0], [1.0, 1.0], [2.0, 2.0], [3.0, 3.0]]), step("r", "kmeans", x="@m", k=4)],
         raises="too_many_clusters"),
    case("kmeans-empty-cluster", [step("m", "measurements", x=four), step("r", "kmeans", x="@m", k=2, init=[[0.0, 1.0], [100.0, 100.0]])],
         raises="empty_cluster"),
    case("kmeans-raw-counts", [step("c", "counts", x=[[3, 1], [1, 4], [0, 2]]), step("r", "kmeans", x="@c", k=2)], raises="raw_counts"),
    case("kmeans-nan", [step("m", "measurements", x=[[1.0, None], [2.0, 3.0], [4.0, 5.0]]), step("r", "kmeans", x="@m", k=2)], raises="missing_values"),
    case("kmeans-bad-init", [step("m", "measurements", x=four), step("r", "kmeans", x="@m", k=2, init=[[0.0, 1.0, 2.0]])], raises="invalid_init"),
], "kmeans")

# ---------------------------------------------------------------- seriate
write("seriate.edge.json", "edge", EDGE, [
    case("seriate-counts", [step("c", "counts", x=[[3, 0, 1], [0, 2, 2]]), step("r", "seriate", x="@c")], raises="wrong_kind"),
    case("seriate-raw-array", [step("r", "seriate", x=[[1, 0, 1], [0, 1, 1]])], raises="undeclared_kind"),
    case("seriate-one-sample", [step("o", "occurrences", x=[[1, 0, 1]]), step("r", "seriate", x="@o")], raises="insufficient_data"),
    case("seriate-bad-mode", [step("o", "occurrences", x=[[1, 0], [0, 1]]), step("r", "seriate", x="@o", mode="rows")], raises="invalid_option"),
], "seriate")

# ---------------------------------------------------------------- ca, cca, rda, lda
a, b, c, d = 10, 5, 2, 8
phi2 = (a * d - b * c) ** 2 / ((a + b) * (c + d) * (a + c) * (b + d))
write("ca.exact.json", "exact", {"derivation": "A 2 x 2 table has one CA axis whose eigenvalue equals the total inertia, phi^2 = (ad - bc)^2 / "
                                 "((a+b)(c+d)(a+c)(b+d)) = 4900/23400 for (10, 5; 2, 8). A 3 x 3 diagonal table has total inertia 2 split into "
                                 "two tied eigenvalues of 1; with scaling='sites' each sample's scores then lie at its own taxon's scores"}, [
    case("two-by-two-phi-squared", [step("c", "counts", x=[[a, b], [c, d]]), step("r", "ca", x="@c", dimensions=1, scaling="species")],
         [exp("r.eigenvalues", [phi2]), exp("r.total_inertia", phi2)]),
    case("diagonal-table", [step("c", "counts", x=[[4, 0, 0], [0, 4, 0], [0, 0, 4]]), step("r", "ca", x="@c", scaling="sites")],
         [exp("r.eigenvalues", [1.0, 1.0]), exp("r.total_inertia", 2.0)]),
], "ca")
write("ca.edge.json", "edge", EDGE, [
    case("ca-empty-sample", [step("c", "counts", x=[[3, 1], [0, 0], [1, 4]]), step("r", "ca", x="@c")], raises="empty_samples"),
    case("ca-measurements", [step("m", "measurements", x=[[1.0, 2.0], [3.0, 1.0]]), step("r", "ca", x="@m")], raises="wrong_kind"),
    case("ca-too-many-axes", [step("c", "counts", x=[[a, b], [c, d]]), step("r", "ca", x="@c", dimensions=2)], raises="insufficient_rank"),
    case("ca-identical-profiles", [step("c", "counts", x=[[2, 4], [1, 2], [3, 6]]), step("r", "ca", x="@c")], raises="no_variation"),
], "ca")
asm = [[12, 0, 3, 7], [4, 9, 0, 0], [0, 1, 15, 2], [8, 8, 8, 0], [1, 0, 0, 20]]
envx = {"temp": [12.5, 9.1, 15.2, 11.0, 7.4], "depth": [3.1, 7.4, 1.2, 4.4, 9.8]}
for op, prep in (("cca", []), ("rda", [step("h", "hellinger", x="@y")])):
    src = "@y" if op == "cca" else "@h"
    cases = [
        case(f"{op}-misaligned-env", [step("y", "counts", x=asm, samples=list("abcde")), *prep,
                                      step("e", "measurements", x=envx, samples=list("abced")), step("r", op, x=src, env="@e")], raises="matrix_alignment"),
        case(f"{op}-missing-env", [step("y", "counts", x=asm), *prep, step("e", "measurements", x={"temp": [1.0, None, 2.0, 3.0, 4.0]}),
                                   step("r", op, x=src, env="@e")], raises="missing_values"),
        case(f"{op}-too-many-constraints", [step("y", "counts", x=asm), *prep,
                                            step("e", "measurements", x={**envx, "ph": [7.1, 6.5, 8.0, 7.7, 6.9], "o2": [3.0, 1.0, 4.0, 1.5, 9.0]}),
                                            step("r", op, x=src, env="@e")], raises="insufficient_samples"),
        case(f"{op}-constant-env", [step("y", "counts", x=asm), *prep, step("e", "measurements", x={"k": [1.0] * 5}),
                                    step("r", op, x=src, env="@e")], raises="no_constraints"),
        case(f"{op}-env-not-measurements", [step("y", "counts", x=asm), *prep, step("r", op, x=src, env=[[1.0], [2.0], [3.0], [4.0], [5.0]])],
             raises="wrong_kind"),
    ]
    if op == "rda":
        cases.append(case("rda-raw-counts", [step("y", "counts", x=asm), step("e", "measurements", x=envx), step("r", "rda", x="@y", env="@e")],
                          raises="raw_counts"))
    else:
        cases.append(case("cca-empty-sample", [step("y", "counts", x=[[1, 2], [0, 0], [3, 1], [2, 2]]),
                                               step("e", "measurements", x={"t": [1.0, 2.0, 3.0, 4.0]}), step("r", "cca", x="@y", env="@e")],
                          raises="empty_samples"))
    write(f"{op}.edge.json", "edge", EDGE, cases, op)

xs = [1.0, 2.0, 3.0, 5.0, 6.0, 8.0]
grp = ["a", "a", "a", "b", "b", "b"]
ma, mb = 2.0, 19.0 / 3
ssw = sum((v - ma) ** 2 for v in xs[:3]) + sum((v - mb) ** 2 for v in xs[3:])
sp = math.sqrt(ssw / 4)
grand = sum(xs) / 6
ssb = 3 * (ma - grand) ** 2 + 3 * (mb - grand) ** 2
write("lda.exact.json", "exact", {"derivation": "One variable, two groups of three: the discriminant coefficient is 1/s_p with s_p^2 = SSW/(N - g), "
                                  "scores are (x - grand mean)/s_p (equal priors here, so the prior-weighted centre is the grand mean), and the "
                                  "single W^-1 B eigenvalue is SSB/SSW"}, [
    case("one-variable-two-groups", [step("m", "measurements", x={"x": xs}), step("r", "lda", x="@m", groups=grp)],
         [exp("r.coefficients", [[1 / sp]], compare="abs"), exp("r.scores", [[(v - grand) / sp] for v in xs], compare="column_sign"),
          exp("r.eigenvalues", [ssb / ssw]), exp("r.proportion_of_trace", [1.0])]),
], "lda")
write("lda.edge.json", "edge", EDGE, [
    case("lda-one-group", [step("m", "measurements", x={"x": xs, "y": [2.0, 1.0, 4.0, 3.0, 5.0, 4.5]}), step("r", "lda", x="@m", groups=["a"] * 6)],
         raises="too_few_groups"),
    case("lda-group-of-one", [step("m", "measurements", x={"x": xs}), step("r", "lda", x="@m", groups=["a", "a", "a", "b", "b", "c"])],
         raises="group_too_small"),
    case("lda-loo-refit-singular", [step("m", "measurements", x=[[1.0, 2, 0, 1], [2.0, 1, 1, 0], [0.5, 1.5, 2, 2], [4.0, 6, 5, 0], [5.0, 4, 4, 1], [6.0, 5, 3, 2]]),
                                    step("r", "lda", x="@m", groups=["a", "a", "a", "b", "b", "b"])], raises="singular_within_covariance"),
    case("lda-n-much-less-than-p", [step("m", "measurements", x=[[1.0, 2, 3, 4, 5, 6], [2.0, 1, 0, 3, 2, 1], [5.0, 5, 4, 1, 0, 2], [4.0, 6, 5, 0, 1, 1]]),
                                    step("r", "lda", x="@m", groups=["a", "a", "b", "b"])], raises="singular_within_covariance"),
    case("lda-constant-within-groups", [step("m", "measurements", x={"x": [1.0, 1.0, 1.0, 2.0, 2.0, 2.0]}), step("r", "lda", x="@m", groups=grp)],
         raises="constant_within_groups"),
    case("lda-nan", [step("m", "measurements", x={"x": [1.0, None, 2.0, 3.0, 4.0, 5.0]}), step("r", "lda", x="@m", groups=grp)],
         raises="missing_values"),
    case("lda-closed-proportions", [step("c", "counts", x=[[5, 3, 2], [4, 4, 2], [6, 2, 2], [1, 3, 6], [2, 2, 6], [1, 4, 5], [3, 3, 4]]),
                                    step("p", "relative", x="@c"), step("r", "lda", x="@p", groups=["a", "a", "a", "b", "b", "b", "b"])],
         raises="singular_within_covariance"),
], "lda")
