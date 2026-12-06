# Multivariate tests and indicators against vegan, indicspecies and permute.
# Run from the repository root: Rscript references/r/multivariate_oracles.R
#
# Exact p-values: every permutation of the samples (or every within-block permutation) is supplied as an
# explicit matrix from permute::allPerms (identity excluded, row count asserted). vegan and indicspecies
# then report (1 + b)/(1 + (K - 1)) = b_all / K over all K permutations, which equals palaeokit's b / M
# over the M distinct allocations whenever every permutation of an allocation reproduces its statistic
# (true for PERMANOVA, ANOSIM, Mantel and IndVal; vegan's EPS = sqrt(machine epsilon) absorbs rounding).
# PERMDISP uses the observed F plus all nonidentity row permutations of the full-model residuals.
# To regenerate just its reference, run Rscript --vanilla references/r/multivariate_oracles.R --permdisp
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages({library(vegan); library(permute)})
permdisp_only <- "--permdisp" %in% commandArgs(trailingOnly = TRUE)
generator <- "references/r/multivariate_oracles.R"
EPS <- sqrt(.Machine$double.eps)

counts_step <- function(m, id = "c") step(id, "counts", x = rows(m), samples = rownames(m), taxa = colnames(m))
bray_step <- function(id = "d", from = "@c") step(id, "distance", x = from, method = "bray_curtis")
all_perms <- function(n, blocks = NULL) {
  control <- if (is.null(blocks)) how() else how(blocks = factor(blocks, levels = unique(blocks)))
  control$maxperm <- 1e6
  p <- allPerms(n, control = control)
  total <- if (is.null(blocks)) factorial(n) else prod(factorial(table(blocks)))
  stopifnot(nrow(p) == total - 1, !any(apply(p, 1, function(r) all(r == seq_len(n)))))
  p
}
p_exact <- function(tol = 1e-12) list(rtol = tol, atol = 1e-15, reason = "exact rational b/M; vegan and palaeokit count the same allocations")

# Data ------------------------------------------------------------------------------------------------------------
A <- matrix(c(12, 3, 0, 5, 1, 0,
              9, 5, 1, 4, 0, 2,
              14, 2, 0, 7, 2, 1,
              3, 11, 4, 0, 6, 1,
              2, 9, 6, 1, 5, 0,
              4, 13, 3, 2, 8, 2,
              1, 8, 5, 0, 4, 3,
              0, 2, 10, 3, 1, 9,
              1, 1, 12, 5, 0, 7,
              2, 0, 9, 2, 2, 11,
              0, 3, 14, 4, 1, 8,
              1, 1, 8, 6, 0, 12), ncol = 6, byrow = TRUE,
            dimnames = list(sprintf("a%02d", 1:12), paste0("t", 1:6)))
gA <- c(rep("north", 3), rep("mid", 4), rep("south", 5))
B <- matrix(c(10, 2, 0, 3, 1,
              8, 4, 1, 2, 0,
              11, 1, 2, 5, 2,
              3, 9, 4, 0, 5,
              2, 7, 7, 1, 3,
              4, 10, 2, 2, 6,
              1, 6, 5, 0, 7), ncol = 5, byrow = TRUE,
            dimnames = list(paste0("b", 1:7), paste0("t", 1:5)))
gB <- c("x", "y", "x", "y", "y", "x", "y")
S <- matrix(c(9, 2, 1, 4, 8, 1, 3, 2, 2, 9, 1, 3, 3, 7, 2, 1, 6, 3, 5, 2,
              7, 1, 6, 4, 1, 6, 7, 2, 2, 5, 9, 3, 3, 4, 8, 2), ncol = 4, byrow = TRUE,
            dimnames = list(paste0("s", 1:9), paste0("t", 1:4)))
gS <- c("A", "A", "B", "B", "A", "A", "B", "B", "B")
bS <- c("k1", "k1", "k1", "k1", "k2", "k2", "k2", "k2", "k2")
dA <- vegdist(A, "bray"); dB <- vegdist(B, "bray"); dS <- vegdist(S, "bray")
permB <- all_perms(7)
permS <- all_perms(9, bS)

# PERMDISP --------------------------------------------------------------------------------------------------------
fstat <- function(z, g) {
  means <- tapply(z, g, mean)[g]
  ssw <- sum((z - means)^2)
  ssb <- sum((means - mean(z))^2)
  k <- length(unique(g)); n <- length(z)
  (ssb / (k - 1)) / (ssw / (n - k))
}
weiszfeld <- function(X) {
  # Weiszfeld iteration with the Vardi-Zhang (2000) step when the iterate sits on a data point.
  if (ncol(X) == 0) return(numeric(0))
  y <- apply(X, 2, median)
  scale <- max(1, abs(X))
  for (i in 1:200000) {
    dd <- sqrt(rowSums(sweep(X, 2, y)^2))
    at <- dd <= 1e-15 * scale
    if (all(at)) return(y)
    w <- 1 / dd[!at]
    tt <- colSums(X[!at, , drop = FALSE] * w) / sum(w)
    if (any(at)) {
      r <- sqrt(sum(colSums(sweep(X[!at, , drop = FALSE], 2, y) * w)^2))
      share <- if (r > 0) min(1, sum(at) / r) else 1
      tt <- (1 - share) * tt + share * y
    }
    if (sqrt(sum((tt - y)^2)) <= 1e-14 * scale) return(tt)
    y <- tt
  }
  stop("no convergence")
}
refined_median_distances <- function(fit, g) {
  v <- fit$vectors; pos <- fit$eig > 0
  z2 <- numeric(nrow(v))
  for (lab in unique(g)) {
    w <- g == lab
    mp <- weiszfeld(v[w, pos, drop = FALSE]); mn <- weiszfeld(v[w, !pos, drop = FALSE])
    # Algorithm-free check: the converged median sums no more distance than vegan's own median or the centroid.
    objective <- function(X, centre) sum(sqrt(rowSums(sweep(X, 2, centre)^2)))
    for (side in list(pos, !pos)) if (any(side)) {
      X <- v[w, side, drop = FALSE]; mine <- if (identical(side, pos)) mp else mn
      stopifnot(objective(X, mine) <= objective(X, fit$centroids[lab, side]) + 1e-15,
                objective(X, mine) <= objective(X, colMeans(X)) + 1e-15)
    }
    dp <- rowSums(sweep(v[w, pos, drop = FALSE], 2, mp)^2)
    dn <- if (any(!pos)) rowSums(sweep(v[w, !pos, drop = FALSE], 2, mn)^2) else 0
    z2[w] <- dp - dn
  }
  sqrt(pmax(z2, 0))
}
permdisp_case <- function(id, m, g, d, centre, perms = NULL) {
  fit <- betadisper(d, factor(g, levels = unique(g)), type = centre, bias.adjust = FALSE)
  z <- unname(fit$distances)
  f_vegan <- anova(fit)$`F value`[1]
  gf <- factor(g, levels = unique(g))
  if (centre == "centroid") {
    reason <- "eigenvectors from different LAPACK drivers"
    expects <- list(expect("r.distances.distance", vec(z), rtol = 1e-10, atol = 1e-12, reason = reason),
                    expect("r.group_means.mean", vec(tapply(z, gf, mean)), rtol = 1e-10, atol = 1e-12, reason = reason),
                    expect("r.statistic", f_vegan, rtol = 1e-9, reason = paste("lm/anova QR fit;", reason)))
  } else {
    # vegan's ordimedian stops optim BFGS early (reltol 1e-8 of the summed distance). The comparator's own error is
    # measured here in R against a converged Weiszfeld median, and the vegan tolerance is that gap plus 1e-10.
    z_ref <- refined_median_distances(fit, g)
    gap_z <- max(abs(z - z_ref)); gap_m <- max(abs(tapply(z, gf, mean) - tapply(z_ref, gf, mean)))
    gap_f <- abs(f_vegan - fstat(z_ref, g))
    reason <- "vegan optim BFGS median: tolerance = vegan's own gap to a converged Weiszfeld median (measured in R) + 1e-10"
    expects <- list(expect("r.distances.distance", vec(z), rtol = 0, atol = gap_z + 1e-10, reason = reason),
                    expect("r.group_means.mean", vec(tapply(z, gf, mean)), rtol = 0, atol = gap_m + 1e-10, reason = reason),
                    expect("r.statistic", f_vegan, rtol = 1e-9, atol = gap_f, reason = reason),
                    expect("r.distances.distance", vec(z_ref), rtol = 1e-10, atol = 1e-12,
                           reason = "Weiszfeld (Vardi-Zhang) spatial median in R iterated to 1e-14 on vegan's PCoA axes"),
                    expect("r.statistic", fstat(z_ref, g), rtol = 1e-9, reason = "F on the converged-median distances"))
  }
  if (!is.null(perms)) {
    test <- vegan::permutest(fit, permutations = perms)$tab
    expects <- c(expects, list(expect("r.p_value", test$`Pr(>F)`[1], rtol = 1e-14,
                                      reason = "vegan::permutest, full-model residuals, all nonidentity row permutations plus observed F"),
                               list(path = "r.permutations", compare = "exact", value = test$N.Perm[1]),
                               list(path = "r.exact", compare = "exact", value = TRUE)))
  }
  case(id, list(counts_step(m), bray_step(),
                step("r", "permdisp", x = "@d", groups = g, centre = centre, permutations = 9999L, seed = 1L)),
       expects, operation = "permdisp")
}
pd <- list(permdisp_case("vegan-betadisper-centroid", A, gA, dA, "centroid"),
           permdisp_case("vegan-betadisper-median", A, gA, dA, "median"),
           permdisp_case("betadisper-centroid-complete", B, gB, dB, "centroid", permB),
           permdisp_case("betadisper-median-complete", B, gB, dB, "median", permB))
write_oracle("oracles/multivariate/permdisp.r.json", pd, c("vegan", "permute"), generator,
             note = "Distances and F from vegan::betadisper; P-values from vegan::permutest on all 5039 nonidentity residual permutations of seven samples.",
             operation = "permdisp")
if (permdisp_only) quit(save = "no")

# PERMANOVA with strata -------------------------------------------------------------------------------------------
adonis_fit <- function(d, g, perms) {
  suppressMessages(adonis2(d ~ g, data = data.frame(g = factor(g)), permutations = perms, by = NULL))
}
free <- adonis_fit(dS, gS, all_perms(9))
blocked <- adonis_fit(dS, gS, permS)
stopifnot(abs(free$F[1] - blocked$F[1]) < 1e-12 * free$F[1], free$`Pr(>F)`[1] != blocked$`Pr(>F)`[1])
permanova_case <- function(id, strata, fit) {
  args <- list(x = "@d", groups = gS, permutations = 9999L, seed = 1L)
  if (!is.null(strata)) args$strata <- strata
  case(id, list(counts_step(S), bray_step(), do.call(step, c(list("r", "permanova"), args))),
       list(expect("r.pseudo_f", fit$F[1], rtol = 1e-10, reason = "vegan adonis2 QR fit vs exactly rounded sums"),
            expect("r.r_squared", fit$R2[1], rtol = 1e-10, reason = "vegan adonis2 QR fit vs exactly rounded sums"),
            do.call(expect, c(list("r.p_value", fit$`Pr(>F)`[1]), p_exact())),
            list(path = "r.exact", compare = "exact", value = TRUE)), operation = "permanova")
}
write_oracle("oracles/multivariate/permanova.r.json",
             list(permanova_case("adonis2-free-complete", NULL, free),
                  permanova_case("adonis2-strata-complete", bS, blocked)),
             c("vegan", "permute"), generator,
             note = paste("adonis2 with every permutation of 9 samples (free, 362879 rows) and every within-block",
                          "permutation (blocks of 4 and 5, 2879 rows); same pseudo-F, different exact p.",
                          "The committed vegan reference (references/r/permanova-reference.json) is checked by the listed tests."),
             operation = "permanova")

# ANOSIM ----------------------------------------------------------------------------------------------------------
anosim_case <- function(id, m, g, d, perms, strata = NULL, exact = TRUE) {
  fit <- anosim(d, g, permutations = perms)
  args <- list(x = "@d", groups = g, permutations = 9999L, seed = 1L)
  if (!is.null(strata)) args$strata <- strata
  expects <- list(expect("r.statistic", fit$statistic, rtol = 1e-12, reason = "mean ranks in a different summation order"))
  if (exact) expects <- c(expects, list(do.call(expect, c(list("r.p_value", fit$signif), p_exact())),
                                        list(path = "r.exact", compare = "exact", value = TRUE)))
  case(id, list(counts_step(m), bray_step(), do.call(step, c(list("r", "anosim"), args))), expects, operation = "anosim")
}
write_oracle("oracles/multivariate/anosim.r.json",
             list(anosim_case("vegan-anosim-three-groups", A, gA, dA, 0, exact = FALSE),
                  anosim_case("vegan-anosim-complete", B, gB, dB, permB),
                  anosim_case("vegan-anosim-strata-complete", S, gS, dS, permS, strata = bS),
                  anosim_case("vegan-anosim-ties", round(A / 3), gA, vegdist(round(A / 3), "bray"), 0, exact = FALSE)),
             c("vegan", "permute"), generator,
             note = "anosim statistic; exact p from every permutation (7 samples) and every within-block permutation (blocks of 4 and 5)",
             operation = "anosim")

# Mantel and partial Mantel ---------------------------------------------------------------------------------------
env <- cbind(c(0.3, 1.1, 2.0, 2.9, 4.2, 4.8, 6.1), c(1.0, 0.4, 1.9, 0.7, 2.6, 1.5, 3.3))
geo <- cbind(c(0, 2.2, 1.1, 3.5, 2.9, 5.0, 4.1), c(0, 0.5, 2.4, 1.0, 3.3, 2.1, 4.4))
dE <- dist(env); dG <- dist(geo)
dist_step <- function(id, d) step(id, "as_distance", x = square(d), samples = rownames(B))
strata7 <- c("u", "u", "u", "v", "v", "v", "v")
perm7s <- all_perms(7, strata7)
mantel_case <- function(id, method, perms, strata = NULL) {
  fit <- mantel(dB, dE, method = method, permutations = perms)
  args <- list(x = "@d", y = "@e", method = method, permutations = 9999L, seed = 1L)
  if (!is.null(strata)) args$strata <- strata
  case(id, list(counts_step(B), bray_step(), dist_step("e", dE), do.call(step, c(list("r", "mantel"), args))),
       list(expect("r.statistic", fit$statistic, rtol = 1e-12, reason = "correlation in a different summation order"),
            do.call(expect, c(list("r.p_value", fit$signif), p_exact())),
            list(path = "r.exact", compare = "exact", value = TRUE)), operation = "mantel")
}
partial_case <- function(id, method) {
  fit <- mantel.partial(dB, dE, dG, method = method, permutations = permB)
  case(id, list(counts_step(B), bray_step(), dist_step("e", dE), dist_step("g", dG),
                step("r", "partial_mantel", x = "@d", y = "@e", z = "@g", method = method, permutations = 9999L, seed = 1L)),
       list(expect("r.statistic", fit$statistic, rtol = 1e-12, reason = "correlations in a different summation order"),
            do.call(expect, c(list("r.p_value", fit$signif), p_exact())),
            list(path = "r.exact", compare = "exact", value = TRUE)), operation = "partial_mantel")
}
write_oracle("oracles/multivariate/mantel.r.json",
             list(mantel_case("vegan-mantel-pearson-complete", "pearson", permB),
                  mantel_case("vegan-mantel-spearman-complete", "spearman", permB),
                  mantel_case("vegan-mantel-pearson-strata-complete", "pearson", perm7s, strata7)),
             c("vegan", "permute"), generator,
             note = "mantel statistic and exact p from all 5040 orders of 7 samples (and all 144 within-block orders)",
             operation = "mantel")
write_oracle("oracles/multivariate/partial_mantel.r.json",
             list(partial_case("vegan-mantel-partial-pearson-complete", "pearson"),
                  partial_case("vegan-mantel-partial-spearman-complete", "spearman")),
             c("vegan", "permute"), generator,
             note = "mantel.partial statistic and exact p from all 5040 orders of 7 samples",
             operation = "partial_mantel")

# SIMPER ----------------------------------------------------------------------------------------------------------
sim <- simper(A, gA, permutations = 0)
simper_expects <- list()
for (key in names(sim)) {
  s <- sim[[key]]; o <- s$ord
  path <- paste0("r.contributions.", sub("_", "|", key, fixed = TRUE))
  simper_expects <- c(simper_expects, list(
    list(path = paste0(path, ".index"), compare = "exact", value = I(s$species[o])),
    expect(paste0(path, ".average"), vec(s$average[o]), rtol = 1e-12, reason = "means in a different summation order"),
    expect(paste0(path, ".sd"), vec(s$sd[o]), rtol = 1e-11, reason = "standard deviation in a different summation order"),
    expect(paste0(path, ".ratio"), vec(s$ratio[o]), rtol = 1e-11, reason = "standard deviation in a different summation order"),
    expect(paste0(path, ".mean_a"), vec(s$ava[o]), rtol = 1e-12, reason = "means in a different summation order"),
    expect(paste0(path, ".mean_b"), vec(s$avb[o]), rtol = 1e-12, reason = "means in a different summation order"),
    expect(paste0(path, ".cumulative"), vec(s$cusum), rtol = 1e-12, reason = "running sums in a different order"),
    expect(paste0("r.overall.", sub("_", "|", key, fixed = TRUE)), s$overall, rtol = 1e-12, reason = "means in a different summation order")))
}
write_oracle("oracles/multivariate/simper.r.json",
             list(case("vegan-simper-three-groups", list(counts_step(A), step("r", "simper", x = "@c", groups = gA)),
                       simper_expects, operation = "simper")),
             c("vegan"), generator, note = "simper(permutations = 0), taxa in decreasing order of average contribution",
             operation = "simper")

# IndVal ----------------------------------------------------------------------------------------------------------
suppressPackageStartupMessages(library(indicspecies))
indval_case <- function(id, m, g, perms = NULL) {
  fit <- if (is.null(perms)) multipatt(m, g, func = "IndVal.g", duleg = TRUE, control = how(nperm = 9))
         else multipatt(m, g, func = "IndVal.g", duleg = TRUE, control = NULL, permutations = perms)
  levels_g <- levels(factor(g))
  order_g <- unique(g)
  stopifnot(all(apply(fit$str, 1, function(r) sum(r == max(r)) == 1)))
  ivg <- fit$str^2
  expects <- list(list(path = "r.table.group", compare = "exact", value = I(levels_g[fit$sign$index])),
                  expect("r.table.indval", vec(fit$sign$stat^2), rtol = 1e-12, reason = "indicspecies reports sqrt(A*B); squared here"))
  for (lab in order_g) {
    expects <- c(expects, list(
      expect(paste0("r.specificity_matrix.", lab), vec(fit$A[, lab]), rtol = 1e-12, reason = "group means in a different order"),
      expect(paste0("r.fidelity_matrix.", lab), vec(fit$B[, lab]), rtol = 1e-12, reason = "exact fractions"),
      expect(paste0("r.indval_matrix.", lab), vec(ivg[, lab]), rtol = 1e-12, reason = "indicspecies reports sqrt(A*B); squared here")))
  }
  if (!is.null(perms)) expects <- c(expects, list(do.call(expect, c(list("r.table.p_value", vec(fit$sign$p.value)), p_exact())),
                                                  list(path = "r.exact", compare = "exact", value = TRUE)))
  case(id, list(counts_step(m), step("r", "indval", x = "@c", groups = g, permutations = 9999L, seed = 1L)),
       expects, operation = "indval")
}
write_oracle("oracles/multivariate/indval.r.json",
             list(indval_case("indicspecies-indval-g-unequal-groups", A, gA),
                  indval_case("indicspecies-indval-g-complete", B, gB, permB)),
             c("indicspecies", "permute"), generator,
             note = paste("multipatt(func = 'IndVal.g', duleg = TRUE): A, B and squared stat; exact p from every permutation",
                          "of 7 samples (integer data, so permutations of one allocation give identical sums)"),
             operation = "indval")
