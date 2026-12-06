# Independent expected values for the PAST 2001 case-study recipes (recipes/past/caseNN_*.py).
# Run from the repository root: Rscript references/r/recipes_past_reference.R
# Writes references/r/recipes/recipes_past_reference.json; recipes/past/expected.json transcribes from it.
# Needs the fetched legacy datasets (uv run python scripts/fetch_past.py).
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages({
  library(vegan); library(MASS); library(smatr); library(circular); library(lomb)
  library(spatstat.geom); library(spatstat.explore); library(Momocs)
})
legacy <- function(name) file.path("benchmarks", "past", "legacy-data", name)
past <- function(name) read.table(legacy(name), header = TRUE, row.names = 1, check.names = FALSE, na.strings = ".")
out <- list()

# Case 1: Dielasma. Pitman-Morgan isometry tests on log10 axes, Mann-Whitney between localities, common-slope test.
d <- past("dielasma.dat")
loc <- lapply(1:3, function(i) na.omit(data.frame(x = d[[2 * i - 1]], y = d[[2 * i]])))
iso <- lapply(loc, function(l) sma(y ~ x, data = l, log = "xy", slope.test = 1))
stack <- do.call(rbind, lapply(1:3, function(i) cbind(loc[[i]], g = paste0("L", i))))
l2 <- loc[[2]][!(rownames(loc[[2]]) %in% as.character(64:70)), ]
mw <- function(a, b) wilcox.test(loc[[a]]$x, loc[[b]]$x)$p.value
out$case01 <- list(
  n = sapply(loc, nrow),
  log10_slope = sapply(iso, function(s) s$coef[[1]][2, 1]),
  isometry_p = sapply(iso, function(s) s$slopetest[[1]]$p),
  mann_whitney_p = c(mw(1, 2), mw(1, 3), mw(2, 3)),
  common_slope_p = slope.com(stack$y, stack$x, stack$g, method = "SMA")$p,
  l2_slope_without_64_70 = sd(l2$y) / sd(l2$x))

# Case 2: Paradoxides tubercles. Clark-Evans R in the convex hull, no edge correction (spatstat).
p <- past("paradox.dat")
X <- ppp(p$X, p$Y, window = convexhull.xy(p$X, p$Y))
ce <- clarkevans.test(X, correction = "none", alternative = "two.sided")
out$case02 <- list(R = unname(ce$statistic), p_value = ce$p.value, area = area(Window(X)),
                   expected_distance = 0.5 / sqrt(npoints(X) / area(Window(X))))

# Case 3: illaenid trilobites. PCA (covariance), LDA (MASS), UPGMA on Euclidean distances.
ill <- rbind(past("glaber.dat"), past("linnars1.dat"), past("linnars2.dat"))
sp <- rep(c("glaber", "linnarssoni"), c(43, 17))
pc <- prcomp(ill)
ld <- lda(ill, sp)
cv <- lda(ill, sp, CV = TRUE)
N <- nrow(ill); g <- 2
out$case03 <- list(
  explained = pc$sdev^2 / sum(pc$sdev^2),
  pc1_loadings = abs(pc$rotation[, 1]),
  lda_eigenvalue = ld$svd^2 * (g - 1) / (N - g),
  loo_accuracy = mean(cv$class == sp),
  cluster_sizes_k2 = as.integer(table(cutree(hclust(dist(ill), "average"), 2))))

# Case 4: Trimerocephalus cephala. EFA (Momocs, 10 harmonics) normalised for size only, then PCA (covariance).
tab <- read.table(legacy("outlines.dat"), header = TRUE, check.names = FALSE)[, -1]
cephala <- lapply(seq(1, ncol(tab), by = 2), function(j) as.matrix(tab[, j:(j + 1)]))
shifted <- function(coo) coo[c(2:nrow(coo), 1), ]     # Momocs starts at the last listed point
coefs <- t(sapply(cephala, function(coo) {
  raw <- efourier(shifted(coo), nb.h = 10)
  c(raw$an, raw$bn, raw$cn, raw$dn) / efourier_norm(raw)$size
}))
pe <- prcomp(coefs)
out$case04 <- list(n = nrow(coefs), coefficients = ncol(coefs), explained = (pe$sdev^2 / sum(pe$sdev^2))[1:3])

# Case 5: Scaphonyx. Log10 RMA of skull measurements on SKULL with the Pitman-Morgan isometry test (smatr).
rh <- past("rhynch.dat")
fits <- lapply(c("FRONW", "PARW", "UTWID"), function(v) sma(rh[[v]] ~ rh$SKULL, log = "xy", slope.test = 1))
out$case05 <- list(slope = sapply(fits, function(s) s$coef[[1]][2, 1]),
                   isometry_p = sapply(fits, function(s) s$slopetest[[1]]$p))

# Case 7: Hirnantian brachiopods (taxa in rows). Binary Jaccard and Dice, UPGMA on Dice, embedded absences.
h <- t(as.matrix(past("hirnanti.dat")))
sor <- vegdist(h, "bray", binary = TRUE)
hc <- hclust(sor, "average")
embedded <- function(m) sum(apply(m, 1, function(r) { w <- which(r > 0); if (length(w)) sum(r[min(w):max(w)] == 0) else 0 }))
cut <- sapply(2:12, function(k) { m <- cutree(hc, k); all(m[c("33", "34", "35")] == m["33"]) && sum(m == m["33"]) == 3 })
out$case07 <- list(
  jaccard_similarity_1_2 = 1 - as.matrix(vegdist(h, "jaccard", binary = TRUE))["1", "2"],
  dice_similarity_7_8 = 1 - as.matrix(sor)["7", "8"],
  cophenetic_correlation = cor(cophenetic(hc), sor),
  edgewood_k = (2:12)[which(cut)[1]],
  embedded_absences_initial = embedded(h) + embedded(t(h)))

# Case 8: Llanvirn horizons: page values only (no R needed).

# Case 9: Llandovery communities (taxa in rows). CA (vegan), UPGMA on Dice.
ll <- t(as.matrix(past("llandov.dat")))
ca9 <- cca(ll)
s9 <- scores(ca9, display = "sites", choices = 1, scaling = 1)[, 1]
out$case09 <- list(raup_crick_similarity = rows(1 - as.matrix(vegdist(ll, "raup", binary = TRUE))),
                   eigenvalues = unname(ca9$CA$eig), axis1_order = names(sort(s9 * sign(s9["CLORI"]))),
                   clusters_k3 = unname(cutree(hclust(vegdist(ll, "bray", binary = TRUE), "average"), 3)))

# Case 10: Corallian associations. Rarefaction of the Pleuromya association (vegan) and CA eigenvalues.
j <- read.table(legacy("jurass.dat"), header = TRUE, check.names = FALSE, row.names = NULL)
jm <- t(as.matrix(j[, -1]))
jm <- jm[, colSums(jm) > 0]
sizes <- c(428, 439, 720, 1748, 1760)
out$case10 <- list(rarefied_pleuromya = as.numeric(rarefy(jm["PLEUR", ], sample = sizes)),
                   eigenvalues = unname(cca(jm)$CA$eig))

# Case 11: Eochonetes facing directions (FDAC) and hinge-line orientations (OBHL), degrees.
dr <- past("directions.dat")
deg <- function(x) circular(x, units = "degrees", template = "none", modulo = "2pi")
r1 <- rayleigh.test(deg(dr$FDAC))
r2 <- rayleigh.test(deg(2 * dr$FDAC))
r3 <- rayleigh.test(deg(2 * dr$OBHL))
# circular applies Mardia's (1972) second-order bracket only for n < 50; the PAST manual applies it at every n.
mardia <- function(rbar, n) { Z <- n * rbar^2
  exp(-Z) * (1 + (2 * Z - Z^2) / (4 * n) - (24 * Z - 132 * Z^2 + 76 * Z^3 - 9 * Z^4) / (288 * n^2)) }
out$case11 <- list(n = nrow(dr), mean_direction = as.numeric(mean(deg(dr$FDAC))) %% 360, rbar = r1$statistic,
                   rayleigh_p_circular = r1$p.value, rayleigh_p_mardia = mardia(r1$statistic, nrow(dr)),
                   axial_rbar = r2$statistic, axial_p_mardia = mardia(r2$statistic, nrow(dr)),
                   rao_U = rao.spacing.test(deg(dr$FDAC))$statistic, obhl_axial_p_mardia = mardia(r3$statistic, nrow(dr)))

# Case 12: Fossil Record 2. Lomb periodogram of extinctions (Kazanian to Recent), exponential and turnover fits.
f <- read.table(legacy("fr2.dat"), header = TRUE, row.names = 1, check.names = FALSE)
late <- f[35:nrow(f), ]
# lomb 2.5.0's lsp takes tau with w where Scargle (1982) has 2 w (see stratigraphy_oracles.R), so only its frequency
# grid is used here; the power is the least-squares fit of the centred series on cos(w t) and sin(w t), / (2 var(y)).
ls_power <- function(y, times, freq) {
  y <- y - mean(y)
  sapply(freq, function(f) { w <- 2 * pi * f; sum(fitted(lm(y ~ 0 + cos(w * times) + sin(w * times)))^2) }) / (2 * var(y))
}
lomb_ls <- function(y, times, ...) {
  s <- lsp(y, times = times, type = "frequency", plot = FALSE, ...)
  power <- ls_power(y, times, s$scanned)
  effm <- 2 * s$n.out / s$ofac                     # Press et al. effective number of frequencies, as lsp
  list(scanned = s$scanned, power = power, peak.at = s$scanned[which.max(power)], peak = max(power),
       p = -expm1(effm * log1p(-exp(-max(power)))))
}
ls12 <- lomb_ls(late$EXT, late$TIME, ofac = 8)
band <- ls12$scanned > 0.03 & ls12$scanned < 0.05
ex <- lm(log(DIV) ~ TIME, data = late)
tv <- lm(`E/DT` ~ `O/DT`, data = f)
out$case12 <- list(peak_frequency = ls12$peak.at[1], peak_power = ls12$peak, peak_p = ls12$p,
                   second_peak_frequency = ls12$scanned[band][which.max(ls12$power[band])],
                   exp_slope = coef(ex)[[2]], exp_intercept = coef(ex)[[1]],
                   turnover_slope = coef(tv)[[2]], turnover_r = cor(f$`O/DT`, f$`E/DT`))

# Case 13: d18O composite, last 1 Myr at 3 kyr spacing. Lomb periodogram and autocorrelation.
cm <- read.table(legacy("composite.dat"), header = TRUE, row.names = 1)
ls13 <- lomb_ls(cm$d18O, cm$MYR, ofac = 8, to = 50)
peak_in <- function(a, b) { k <- ls13$scanned > a & ls13$scanned < b; ls13$scanned[k][which.max(ls13$power[k])] }
ac <- acf(cm$d18O, lag.max = 166, plot = FALSE)$acf[, 1, 1]
out$case13 <- list(peak_frequency = ls13$peak.at[1], peak_power = ls13$peak, peak_p = ls13$p,
                   obliquity_frequency = peak_in(20, 30), precession_frequency = peak_in(35, 50),
                   acf_35_80_110 = ac[c(35, 80, 110) + 1], acf_max_lag_after_20 = (20:166)[which.max(ac[21:167])])

out$source <- list(generator = "references/r/recipes_past_reference.R", R = R.version.string,
                   packages = versions(c("vegan", "MASS", "smatr", "circular", "lomb", "spatstat.explore", "Momocs")))
dir.create(file.path("references", "r", "recipes"), showWarnings = FALSE)
writeLines(toJSON(out, auto_unbox = TRUE, digits = I(15), pretty = TRUE),
           file.path("references", "r", "recipes", "recipes_past_reference.json"))
