# Ordination and clustering oracles: stats, MASS and vegan, plus exact enumerations in base R.
# Run from the repository root: Rscript references/r/ordination_oracles.R
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages({library(vegan); library(MASS)})
generator <- "references/r/ordination_oracles.R"
out_dir <- file.path("oracles", "ordination")

write_r_reference <- function(path, cases, derivation, operation = NULL) {
  out <- list(class = "r", source = list(generator = generator, R = R.version.string, derivation = derivation),
              cases = cases)
  if (!is.null(operation)) out$operation <- operation
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  writeLines(toJSON(out, auto_unbox = TRUE, digits = I(17), pretty = TRUE, null = "null", na = "null"), path)
  cat("wrote", path, "with", length(cases), "cases\n")
}
measure_step <- function(m, id = "m") step(id, "measurements", x = rows(m), samples = rownames(m), variables = colnames(m))
counts_step <- function(m, id = "c") step(id, "counts", x = rows(m), samples = rownames(m), taxa = colnames(m))
lapack <- "LAPACK SVD/eigen in R and NumPy agree to about 1e-12 relative on well-conditioned problems"
signs <- "axis signs are arbitrary in both implementations; compared column by column up to sign"

# ---------------------------------------------------------------------------------------------------------------
# Shared data
meas <- matrix(c(12.1, 3.2, 0.51, 140, 7.7,
                 10.4, 2.9, 0.47, 151, 6.1,
                 14.8, 4.1, 0.62, 133, 9.0,
                  9.2, 2.2, 0.40, 160, 5.5,
                 13.3, 3.9, 0.58, 128, 8.4,
                 11.0, 2.7, 0.55, 149, 6.6,
                 15.6, 4.6, 0.49, 122, 9.9,
                  8.7, 2.5, 0.44, 158, 4.9), nrow = 8, byrow = TRUE,
               dimnames = list(paste0("sp", 1:8), c("length", "width", "ratio", "angle", "mass")))
assemblage <- matrix(c(12, 0, 3, 7, 0, 1, 4,
                        4, 9, 0, 0, 2, 5, 1,
                        0, 1, 15, 2, 6, 0, 0,
                        8, 8, 8, 0, 0, 3, 2,
                        1, 0, 0, 20, 4, 2, 6,
                        5, 2, 1, 1, 1, 9, 3,
                        0, 13, 4, 6, 0, 0, 1,
                        3, 3, 2, 9, 5, 1, 7), nrow = 8, byrow = TRUE,
                     dimnames = list(paste0("s", 1:8), paste0("t", 1:7)))

# ---------------------------------------------------------------------------------------------------------------
# PCA against stats::prcomp
pca_expect <- function(fit, k, id = "r") {
  m <- min(nrow(fit$x) - 1, nrow(fit$rotation))
  list(expect(paste0(id, ".eigenvalues"), vec(fit$sdev[seq_len(m)]^2), rtol = 1e-10, atol = 1e-14, reason = lapack),
       expect(paste0(id, ".explained"), vec((fit$sdev^2 / sum(fit$sdev^2))[seq_len(m)]), rtol = 1e-10, atol = 1e-14, reason = lapack),
       expect(paste0(id, ".scores"), rows(fit$x[, seq_len(k), drop = FALSE]), rtol = 1e-8, atol = 1e-10, compare = "column_sign",
              reason = paste(lapack, signs, sep = "; ")),
       expect(paste0(id, ".loadings"), rows(fit$rotation[, seq_len(k), drop = FALSE]), rtol = 1e-8, atol = 1e-10, compare = "column_sign",
              reason = paste(lapack, signs, sep = "; ")))
}
with_constant <- cbind(meas, flat = 2.5)
hell <- decostand(assemblage[1:4, ], "hellinger")
pca_cases <- list(
  case("prcomp-covariance", list(measure_step(meas), step("r", "pca", x = "@m", matrix = "covariance", constant = "error")),
       pca_expect(prcomp(meas), 5)),
  case("prcomp-correlation", list(measure_step(meas), step("r", "pca", x = "@m", matrix = "correlation", constant = "error")),
       pca_expect(prcomp(meas, scale. = TRUE), 5)),
  case("prcomp-correlation-constant-dropped", list(measure_step(with_constant), step("r", "pca", x = "@m", matrix = "correlation", constant = "drop")),
       pca_expect(prcomp(meas, scale. = TRUE), 5)),
  case("prcomp-covariance-constant-kept", list(measure_step(with_constant), step("r", "pca", x = "@m", matrix = "covariance", constant = "error")),
       pca_expect(prcomp(with_constant), 5)),
  case("prcomp-n-less-than-p-hellinger", list(counts_step(assemblage[1:4, ]), step("h", "hellinger", x = "@c"),
                                             step("r", "pca", x = "@h", matrix = "covariance", constant = "error")),
       pca_expect(prcomp(hell), 3))
)
write_oracle(file.path(out_dir, "pca.r.json"), pca_cases, c("stats", "vegan"), generator, operation = "pca",
             note = "stats::prcomp (sdev^2, x, rotation); n < p case on vegan::decostand Hellinger values keeps the n - 1 non-null axes")

# ---------------------------------------------------------------------------------------------------------------
# NMDS: (a) the stress of R's own configurations, evaluated by palaeokit with max_iter = 0;
#       (b) palaeokit's optimised stress is no worse than the best of many vegan::monoMDS starts (1% margin).
bray <- vegdist(assemblage, "bray")
jacc <- vegdist(assemblage > 0, "jaccard", binary = TRUE)
dist_step <- function(d, id = "d") step(id, "as_distance", x = square(d), samples = labels(d))
mono <- function(d, weakties, seed) { set.seed(seed); monoMDS(d, k = 2, model = "global", stress = 1, weakties = weakties, maxit = 500) }
eval_case <- function(id, d, fit, ties, stress, reason) {
  case(id, list(dist_step(d), step("r", "nmds", x = "@d", dimensions = 2L, ties = ties, starts = 1L, max_iter = 0L,
                                   init = rows(fit$points))),
       list(expect("r.stress", stress, rtol = 1e-10, atol = 1e-14, reason = reason)))
}
m_bp <- mono(bray, TRUE, 11); m_bs <- mono(bray, FALSE, 12)
m_jp <- mono(jacc, TRUE, 13); m_js <- mono(jacc, FALSE, 14)
iso <- isoMDS(bray, k = 2, trace = FALSE)
mono_reason <- "stress-1 of the same configuration evaluated in double precision by both implementations"
best_bray <- min(sapply(1:50, function(s) mono(bray, TRUE, 100 + s)$stress))
best_jacc <- min(sapply(1:50, function(s) mono(jacc, FALSE, 200 + s)$stress))
nmds_cases <- list(
  eval_case("monoMDS-primary-bray", bray, m_bp, "primary", m_bp$stress, mono_reason),
  eval_case("monoMDS-secondary-bray", bray, m_bs, "secondary", m_bs$stress, mono_reason),
  eval_case("monoMDS-primary-tied-jaccard", jacc, m_jp, "primary", m_jp$stress, mono_reason),
  eval_case("monoMDS-secondary-tied-jaccard", jacc, m_js, "secondary", m_js$stress, mono_reason),
  eval_case("isoMDS-percent-bray", bray, iso, "primary", iso$stress / 100,
            "isoMDS reports stress in percent (divided by 100 here), in double precision; this Bray-Curtis matrix has two tied pairs"),
  case("best-stress-vs-50-monoMDS-starts-bray", list(dist_step(bray), step("r", "nmds", x = "@d", dimensions = 2L, ties = "primary", starts = 10L, seed = 1L)),
       list(expect("r.stress", best_bray * 1.01, rtol = 0, atol = 0, compare = "less",
                   reason = "local optimisation: palaeokit's best of 10 starts must be within 1% of the best of 50 monoMDS starts"))),
  case("best-stress-vs-50-monoMDS-starts-jaccard-secondary", list(dist_step(jacc), step("r", "nmds", x = "@d", dimensions = 2L, ties = "secondary", starts = 10L, seed = 1L)),
       list(expect("r.stress", best_jacc * 1.01, rtol = 0, atol = 0, compare = "less",
                   reason = "local optimisation: palaeokit's best of 10 starts must be within 1% of the best of 50 monoMDS starts")))
)
cat("bray distinct:", length(unique(round(bray, 12))) == length(bray), " jaccard tied pairs:", length(jacc) - length(unique(round(jacc, 12))), "\n")
cat("best bray", best_bray, "best jacc", best_jacc, "\n")
write_oracle(file.path(out_dir, "nmds.r.json"), nmds_cases, c("vegan", "MASS"), generator, operation = "nmds",
             note = "vegan::monoMDS (global model, stress = 1, weakties TRUE = primary, FALSE = secondary) and MASS::isoMDS configurations evaluated by palaeokit without optimisation; best-of-50 monoMDS stress as a bound on palaeokit's optimised stress")

# ---------------------------------------------------------------------------------------------------------------
# PCoA (ported kernel): vegan::wcmdscale / stats::cmdscale, and the PAST 5.4 capture c4-bray-raw read from its TSV exports.
w <- wcmdscale(bray, eig = TRUE)
cm <- cmdscale(bray, k = 3, eig = TRUE)
full_eig <- eigen(-0.5 * (diag(8) - 1/8) %*% as.matrix(bray)^2 %*% (diag(8) - 1/8), symmetric = TRUE, only.values = TRUE)$values
pos <- w$points
pcoa_cases <- list(
  case("wcmdscale-bray", list(dist_step(bray), step("r", "pcoa", x = "@d", dimensions = 3L)),
       list(expect("r.eigenvalues", vec(full_eig), rtol = 1e-10, atol = 1e-13, reason = lapack),
            expect("r.scores", rows(cm$points), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = paste(lapack, signs, sep = "; ")),
            expect("r.positive_gram", rows(pos %*% t(pos)), rtol = 1e-8, atol = 1e-12,
                   reason = "Gram matrix over all positive axes from vegan::wcmdscale points; sign- and rotation-free"),
            expect("r.axis_positive_inertia", vec(w$eig[1:3] / sum(w$eig[w$eig > 0])), rtol = 1e-10, atol = 1e-14, reason = lapack)))
)
write_oracle(file.path(out_dir, "pcoa.r.json"), pcoa_cases, c("vegan", "stats"), generator, operation = "pcoa",
             note = "Full Gower-centred spectrum by base eigen(); scores from stats::cmdscale; positive-axis Gram matrix and positive-inertia proportions from vegan::wcmdscale")

capture <- file.path("references", "past", "captures", "c4-bray-raw", "raw")
past_eig <- read.delim(file.path(capture, "eigenvalues.tsv"), check.names = FALSE)
past_scores <- as.matrix(read.delim(file.path(capture, "scores.tsv"), check.names = FALSE, row.names = 1))
llanvirn <- file.path("benchmarks", "past", "legacy-data", "llanvirn.dat")
sha256_file <- function(path) sub(" .*", "", system2("shasum", c("-a", "256", path), stdout = TRUE))
past_reason <- "PAST exports 5 significant digits: a half unit in the last place is at most 5e-5 relative; atol covers exported zeros and the structural null eigenvalue"
past_out <- list(class = "past",
                 source = list(extractor = generator, capture = "references/past/captures/c4-bray-raw/capture.json",
                               comparator = "PAST 5.4 (bundle 1.0.12), Multivariate > Ordination > Principal coordinates, Bray-Curtis, c = 2, eigenvalue scale on",
                               note = "Expected values are read by the generator from the native PAST Copy exports (eigenvalues.tsv, scores.tsv); coordinates compared on the first four axes only, as in the capture notes"),
                 operation = "pcoa",
                 cases = list(case("past-c4-bray-raw", list(
                   step("c", "read_past", source = list("$file" = llanvirn, sha256 = sha256_file(llanvirn)),
                        kind = "counts", orientation = "taxa_by_samples"),
                   step("d", "distance", x = "@c", method = "bray_curtis"),
                   step("r", "pcoa", x = "@d", dimensions = 4L)),
                   list(expect("r.eigenvalues", vec(past_eig$Eigenvalue), rtol = 5e-5, atol = 1e-9, reason = past_reason),
                        expect("r.scores", rows(past_scores[, 1:4]), rtol = 5e-5, atol = 1e-9, compare = "column_sign", reason = past_reason)))))
writeLines(toJSON(past_out, auto_unbox = TRUE, digits = I(17), pretty = TRUE, null = "null", na = "null"), file.path(out_dir, "pcoa.past.json"))
cat("wrote", file.path(out_dir, "pcoa.past.json"), "\n")

# ---------------------------------------------------------------------------------------------------------------
# Hierarchical clustering against stats::hclust, cophenetic and cutree (tie-free Euclidean distances).
de <- dist(meas)
hc_case <- function(method, rmethod, k = 3L) {
  h <- hclust(de, rmethod)
  case(paste0("hclust-", rmethod), list(measure_step(meas), step("d", "distance", x = "@m", method = "euclidean"),
                                          step("r", "hclust", x = "@d", method = method, k = k)),
       list(expect("r.heights", vec(h$height), rtol = 1e-12, atol = 1e-12),
            expect("r.cophenetic", square(cophenetic(h)), rtol = 1e-12, atol = 1e-12),
            expect("r.cophenetic_correlation", cor(cophenetic(h), de), rtol = 1e-12, atol = 1e-14),
            list(path = "r.membership.cluster", value = vec(cutree(h, k)), compare = "exact")))
}
ward_d <- hclust(de^2, "ward.D")
hb <- hclust(bray, "average")
hclust_cases <- list(
  hc_case("average", "average"), hc_case("complete", "complete"), hc_case("single", "single"), hc_case("ward", "ward.D2"),
  case("ward-equals-sqrt-of-wardD-on-squared-distances", list(measure_step(meas), step("d", "distance", x = "@m", method = "euclidean"),
                                                              step("r", "hclust", x = "@d", method = "ward", k = 2L)),
       list(expect("r.heights", vec(sqrt(ward_d$height)), rtol = 1e-12, atol = 1e-12,
                   reason = "hclust(d^2, 'ward.D') heights are squared Ward.D2 heights; merges are identical"),
            list(path = "r.membership.cluster", value = vec(cutree(ward_d, 2)), compare = "exact"))),
  case("hclust-table-bray-average", list(counts_step(assemblage), step("r", "hclust", x = "@c", method = "average", metric = "bray_curtis", k = 4L)),
       list(expect("r.heights", vec(hb$height), rtol = 1e-12, atol = 1e-12),
            expect("r.cophenetic", square(cophenetic(hb)), rtol = 1e-12, atol = 1e-12),
            list(path = "r.membership.cluster", value = vec(cutree(hb, 4)), compare = "exact")))
)
write_oracle(file.path(out_dir, "hclust.r.json"), hclust_cases, c("stats", "vegan"), generator, operation = "hclust",
             note = "stats::hclust heights, cophenetic, cor(cophenetic, d) and cutree; Ward via 'ward.D2' and, equivalently, sqrt of 'ward.D' on squared distances")

# ---------------------------------------------------------------------------------------------------------------
# k-means: stats::kmeans(algorithm = "Lloyd") from the same starting centres.
hell8 <- decostand(assemblage, "hellinger")
km_case <- function(id, steps, x, rowsel, iter.max = 100L) {
  centres <- x[rowsel, , drop = FALSE]
  fit <- kmeans(x, centers = centres, algorithm = "Lloyd", iter.max = iter.max)
  case(id, c(steps, list(step("r", "kmeans", x = "@x", k = length(rowsel), init = rows(centres), max_iter = iter.max))),
       list(list(path = "r.membership.cluster", value = vec(fit$cluster), compare = "exact"),
            expect("r.centres", rows(fit$centers), rtol = 1e-12, atol = 1e-14),
            expect("r.within_ss", vec(fit$withinss), rtol = 1e-10, atol = 1e-14),
            expect("r.total_ss", fit$totss, rtol = 1e-12, atol = 1e-14),
            list(path = "r.iterations", value = fit$iter, compare = "exact")))
}
kmeans_cases <- list(
  km_case("kmeans-lloyd-hellinger-k3", list(counts_step(assemblage), step("x", "hellinger", x = "@c")), hell8, c(1, 4, 7)),
  km_case("kmeans-lloyd-measurements-k2", list(measure_step(meas, "x")), meas, c(2, 3)),
  km_case("kmeans-lloyd-measurements-k3-poor-start", list(measure_step(meas, "x")), meas, c(1, 2, 6))
)
write_oracle(file.path(out_dir, "kmeans.r.json"), kmeans_cases, c("stats", "vegan"), generator, operation = "kmeans",
             note = "stats::kmeans(centers = <same rows>, algorithm = 'Lloyd'): cluster, centers, withinss, totss and iter")

# ---------------------------------------------------------------------------------------------------------------
# Seriation: criterion (embedded absences) by brute-force enumeration in base R, and recovery of banded matrices.
embedded <- function(m) sum(apply(m, 1, function(r) { w <- which(r > 0); if (length(w) < 2) 0 else max(w) - min(w) + 1 - length(w) }))
criterion <- function(m) embedded(m) + embedded(t(m))
perms <- function(k) { if (k == 1) return(matrix(1, 1, 1)); p <- perms(k - 1); do.call(rbind, lapply(seq_len(k), function(i) cbind(i, p + (p >= i)))) }
brute <- function(m, constrained) {
  rp <- if (constrained) matrix(seq_len(nrow(m)), 1) else perms(nrow(m))
  cp <- perms(ncol(m))
  best <- Inf
  for (i in seq_len(nrow(rp))) for (j in seq_len(nrow(cp))) best <- min(best, criterion(m[rp[i, ], cp[j, ], drop = FALSE]))
  best
}
occ_step <- function(m) step("o", "occurrences", x = rows(m), samples = paste0("s", seq_len(nrow(m))), taxa = paste0("t", seq_len(ncol(m))))
set.seed(42)
ser_cases <- list()
shapes <- list(c(5, 5, 0), c(4, 6, 0), c(5, 4, 0), c(6, 6, 1), c(5, 7, 1), c(7, 6, 1))
for (s in seq_along(shapes)) {
  sh <- shapes[[s]]
  m <- matrix(rbinom(sh[1] * sh[2], 1, 0.45), sh[1])
  mode <- if (sh[3] == 1) "constrained" else "unconstrained"
  ser_cases[[length(ser_cases) + 1]] <- case(sprintf("brute-force-%s-%dx%d", mode, sh[1], sh[2]),
    list(occ_step(m), step("r", "seriate", x = "@o", mode = mode)),
    list(list(path = "r.criterion", value = brute(m, sh[3] == 1), compare = "exact"),
         list(path = "r.criterion_initial", value = criterion(m), compare = "exact")))
}
band <- function(n, p, w) outer(seq_len(n), seq_len(p), function(i, j) as.integer(j - i >= 0 & j - i < w))
for (spec in list(c(6, 8, 3, 0), c(10, 12, 3, 0), c(9, 11, 4, 1))) {
  b <- band(spec[1], spec[2], spec[3])
  ri <- if (spec[4] == 1) seq_len(spec[1]) else sample(spec[1])
  ci <- sample(spec[2])
  mode <- if (spec[4] == 1) "constrained" else "unconstrained"
  ser_cases[[length(ser_cases) + 1]] <- case(sprintf("band-recovery-%s-%dx%d", mode, spec[1], spec[2]),
    list(occ_step(b[ri, ci]), step("r", "seriate", x = "@o", mode = mode)),
    list(list(path = "r.criterion", value = 0L, compare = "exact"),
         list(path = "r.matrix", value = rows(b), compare = "exact")))
}
write_r_reference(file.path(out_dir, "seriate.derivation.r.json"), ser_cases, operation = "seriate",
            derivation = paste("Criterion = embedded absences (zeros between the first and last presence of each row and of each column).",
                               "Minimum by brute-force enumeration of every row and column permutation (rows fixed when constrained) in base R;",
                               "banded matrices with shuffled rows and columns must be restored exactly to the band (zero criterion),",
                               "oriented with presences on the descending diagonal from the top-left corner"))

# ---------------------------------------------------------------------------------------------------------------
# CA, CCA and RDA against vegan::cca / vegan::rda, every scaling, up to axis sign.
env <- data.frame(temp = c(12.5, 9.1, 15.2, 11.0, 7.4, 10.3, 14.1, 8.2),
                  depth = c(3.1, 7.4, 1.2, 4.4, 9.8, 6.0, 2.5, 8.9), row.names = rownames(assemblage))
env_step <- function(e, id = "e") step(id, "measurements", x = rows(as.matrix(e)), samples = rownames(e), variables = colnames(e))
scal_names <- c(sites = 1, species = 2, symmetric = 3)
sc <- function(m, display, scaling, choices) scores(m, display = display, scaling = scaling, choices = choices)
sign_reason <- paste(lapack, signs, sep = "; ")
ca_fit <- cca(assemblage)
ca_cases <- lapply(names(scal_names), function(s) {
  case(paste0("vegan-cca-unconstrained-", s), list(counts_step(assemblage), step("r", "ca", x = "@c", dimensions = 3L, scaling = s)),
       list(expect("r.eigenvalues", vec(ca_fit$CA$eig), rtol = 1e-10, atol = 1e-14, reason = lapack),
            expect("r.total_inertia", ca_fit$tot.chi, rtol = 1e-12, atol = 0),
            expect("r.scores", rows(sc(ca_fit, "sites", scal_names[[s]], 1:3)), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.species_scores", rows(sc(ca_fit, "species", scal_names[[s]], 1:3)), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason)))
})
write_oracle(file.path(out_dir, "ca.r.json"), ca_cases, c("vegan"), generator, operation = "ca",
             note = "vegan::cca(x) without constraints; scores(..., scaling = 1, 2, 3)")

constrained_case <- function(fun, op, scaling, steps, input) {
  m <- if (fun == "cca") cca(input ~ temp + depth, data = env) else rda(input ~ temp + depth, data = env)
  rk <- m$CCA$rank
  s <- scal_names[[scaling]]
  resid <- (rk + 1):(rk + m$CA$rank)
  case(sprintf("vegan-%s-%s", fun, scaling), c(steps, list(env_step(env), step("r", op, x = "@y", env = "@e", scaling = scaling))),
       list(expect("r.constrained_eigenvalues", vec(m$CCA$eig), rtol = 1e-10, atol = 1e-14, reason = lapack),
            expect("r.unconstrained_eigenvalues", vec(m$CA$eig), rtol = 1e-10, atol = 1e-14, reason = lapack),
            expect("r.inertia.total", m$tot.chi, rtol = 1e-12, atol = 0),
            expect("r.inertia.constrained", m$CCA$tot.chi, rtol = 1e-10, atol = 0, reason = lapack),
            expect("r.scores", rows(sc(m, "wa", s, 1:rk)), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.lc_scores", rows(sc(m, "lc", s, 1:rk)), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.species_scores", rows(sc(m, "species", s, 1:rk)), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.biplot_scores", rows(sc(m, "bp", s, 1:rk)), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.residual_scores", rows(sc(m, "sites", s, resid)), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.residual_species_scores", rows(sc(m, "species", s, resid)), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.statistic", (m$CCA$tot.chi / rk) / (m$CA$tot.chi / (nrow(input) - rk - 1)), rtol = 1e-10, atol = 0, reason = lapack)))
}
cca_cases <- lapply(names(scal_names), function(s) constrained_case("cca", "cca", s, list(counts_step(assemblage, "y")), assemblage))
rda_cases <- lapply(names(scal_names), function(s) constrained_case("rda", "rda", s,
  list(counts_step(assemblage), step("y", "hellinger", x = "@c")), decostand(assemblage, "hellinger")))

# Permutation tests: complete enumeration of the 6! = 720 row orders (allPerms gives the 719 non-identity ones).
a6 <- assemblage[1:6, ]; e6 <- env[1:6, ]; h6 <- decostand(a6, "hellinger")
perm_case <- function(fun, steps, input) {
  m <- if (fun == "cca") cca(input ~ temp + depth, data = e6) else rda(input ~ temp + depth, data = e6)
  pt <- permutest(m, permutations = allPerms(6))
  p <- (sum(pt$F.perm >= pt$F.0 - sqrt(.Machine$double.eps)) + 1) / (pt$nperm + 1)
  case(sprintf("vegan-%s-permutest-complete-enumeration", fun),
       c(steps, list(env_step(e6), step("r", fun, x = "@y", env = "@e", scaling = "species", permutations = 1000L, seed = 1L))),
       list(expect("r.statistic", pt$F.0, rtol = 1e-10, atol = 0, reason = lapack),
            expect("r.p_value", p, rtol = 1e-12, atol = 0, reason = "exact enumeration: count / 720 in both"),
            list(path = "r.exact", value = TRUE, compare = "exact"), list(path = "r.permutations", value = 720L, compare = "exact")))
}
cca_cases[[length(cca_cases) + 1]] <- perm_case("cca", list(counts_step(a6, "y")), a6)
rda_cases[[length(rda_cases) + 1]] <- perm_case("rda", list(counts_step(a6), step("y", "hellinger", x = "@c")), h6)
write_oracle(file.path(out_dir, "cca.r.json"), cca_cases, c("vegan", "permute"), generator, operation = "cca",
             note = "vegan::cca(Y ~ temp + depth); scores(display = wa, lc, species, bp, sites on residual axes; scaling = 1, 2, 3); permutest with allPerms(6)")
write_oracle(file.path(out_dir, "rda.r.json"), rda_cases, c("vegan", "permute"), generator, operation = "rda",
             note = "vegan::rda(decostand(Y, 'hellinger') ~ temp + depth); scores as for cca, with vegan's rda scaling constant; permutest with allPerms(6)")

# ---------------------------------------------------------------------------------------------------------------
# LDA against MASS::lda (explicit proportional priors), predict.lda and lda(CV = TRUE).
lda_case <- function(id, x, g) {
  g <- factor(g)
  prior <- as.vector(table(g)) / length(g)
  fit <- lda(x, g, prior = prior)
  pr <- predict(fit)
  cv <- lda(x, g, prior = prior, CV = TRUE)
  centre <- colSums(prior * fit$means)
  W <- crossprod(x - fit$means[as.integer(g), ])
  B <- crossprod(sqrt(as.vector(table(g))) * scale(fit$means, center = colMeans(x), scale = FALSE))
  rk <- length(fit$svd)
  ev <- Re(eigen(solve(W) %*% B, only.values = TRUE)$values[seq_len(rk)])
  case(id, list(measure_step(x), step("r", "lda", x = "@m", groups = as.character(g))),
       list(expect("r.scores", rows(pr$x), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.coefficients", rows(fit$scaling), rtol = 1e-8, atol = 1e-10, compare = "column_sign", reason = sign_reason),
            expect("r.centroids", rows(scale(fit$means, center = centre, scale = FALSE) %*% fit$scaling), rtol = 1e-8, atol = 1e-10,
                   compare = "column_sign", reason = sign_reason),
            expect("r.singular_values", vec(fit$svd), rtol = 1e-10, atol = 0, reason = lapack),
            expect("r.eigenvalues", vec(ev), rtol = 1e-9, atol = 0, reason = "eigenvalues of W^-1 B from SSCP matrices by base eigen()"),
            expect("r.proportion_of_trace", vec(fit$svd^2 / sum(fit$svd^2)), rtol = 1e-10, atol = 0, reason = lapack),
            list(path = "r.predictions.resubstitution", value = as.character(pr$class), compare = "exact"),
            list(path = "r.predictions.leave_one_out", value = as.character(cv$class), compare = "exact"),
            expect("r.posterior", rows(pr$posterior), rtol = 1e-8, atol = 1e-12, reason = lapack),
            expect("r.loo_accuracy", mean(cv$class == g), rtol = 1e-12, atol = 0)))
}
ir <- as.matrix(iris[seq(1, 150, by = 5), 1:4]); rownames(ir) <- paste0("i", seq(1, 150, by = 5))
ir_g <- as.character(iris$Species[seq(1, 150, by = 5)])
ir2 <- as.matrix(iris[51:150, 1:4][seq(1, 100, by = 4), ]); rownames(ir2) <- paste0("v", seq_len(nrow(ir2)))
ir2_g <- as.character(iris$Species[51:150][seq(1, 100, by = 4)])
lda_cases <- list(lda_case("MASS-lda-iris-three-groups", ir, ir_g), lda_case("MASS-lda-iris-two-overlapping-groups", ir2, ir2_g))
loo <- lda(ir2, factor(ir2_g), prior = as.vector(table(ir2_g)) / length(ir2_g), CV = TRUE)
lda_cases[[2]]$expect[[length(lda_cases[[2]]$expect) + 1]] <-
  expect("r.predictions.loo_posterior:versicolor", vec(loo$posterior[, "versicolor"]), rtol = 1e-8, atol = 1e-12, reason = lapack)
write_oracle(file.path(out_dir, "lda.r.json"), lda_cases, c("MASS", "datasets"), generator, operation = "lda",
             note = "MASS::lda with prior = group proportions passed explicitly; predict.lda (x, class, posterior) and lda(CV = TRUE); iris subsets from the datasets package")

# ---------------------------------------------------------------------------------------------------------------
# Closed forms for constrained ordination, independent of vegan (weighted and ordinary least squares in base R).
# CCA of a two-taxon table: total inertia = sum_i r_i (f_i - fbar)^2 / (fbar (1 - fbar)) with f_i the share of taxon 1;
# constrained inertia = the same sum over the r_i-weighted least-squares fit of f on the explanatory variables.
two <- assemblage[, 1:2] + 1
f <- two[, 1] / rowSums(two); r <- rowSums(two) / sum(two); fbar <- sum(two[, 1]) / sum(two)
wfit <- fitted(lm(f ~ temp + depth, data = env, weights = r))
cca_total <- sum(r * (f - fbar)^2) / (fbar * (1 - fbar)); cca_constr <- sum(r * (wfit - fbar)^2) / (fbar * (1 - fbar))
# RDA of a single response: constrained proportion = R^2 of the OLS regression; total inertia = var(y).
y1 <- meas[, "mass"]; env8 <- env; rownames(env8) <- rownames(meas)
ols <- summary(lm(y1 ~ temp + depth, data = env8))
write_r_reference(file.path(out_dir, "cca.derivation.r.json"), operation = "cca",
  derivation = "Two-taxon table: CA is one-dimensional with total inertia sum r_i (f_i - fbar)^2 / (fbar(1 - fbar)); CCA's constrained inertia replaces f_i by its r_i-weighted least-squares fit on the explanatory variables (base R lm with weights)",
  cases = list(case("two-taxa-weighted-regression", list(counts_step(two, "y"), env_step(env), step("r", "cca", x = "@y", env = "@e", scaling = "species")),
    list(expect("r.inertia.total", cca_total, rtol = 1e-12, atol = 0), expect("r.inertia.constrained", cca_constr, rtol = 1e-10, atol = 1e-15,
         reason = "QR least squares in R and NumPy"), expect("r.inertia.unconstrained", cca_total - cca_constr, rtol = 1e-9, atol = 1e-15,
         reason = "difference of the two closed forms")))))
write_r_reference(file.path(out_dir, "rda.derivation.r.json"), operation = "rda",
  derivation = "Single response variable: RDA reduces to multiple regression, so constrained / total inertia is the OLS R^2 and the total inertia is the sample variance (base R lm and var)",
  cases = list(case("one-response-is-regression", list(step("y", "measurements", x = rows(cbind(mass = y1)), samples = rownames(meas), variables = I("mass")),
                                                        env_step(env8), step("r", "rda", x = "@y", env = "@e", scaling = "species")),
    list(expect("r.constrained_proportion", ols$r.squared, rtol = 1e-10, atol = 0, reason = "QR least squares in R and NumPy"),
         expect("r.inertia.total", var(y1), rtol = 1e-12, atol = 0)))))
