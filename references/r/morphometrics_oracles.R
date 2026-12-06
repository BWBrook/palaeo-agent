# Morphometrics, spatial and directional statistics against R circular, shapes, vegan, Momocs and spatstat.
# Run from the repository root:  Rscript references/r/morphometrics_oracles.R
# Writes oracles/morphometrics/{circular,procrustes,efa,spatial}.r.json.
# Momocs 1.4.1 is no longer on CRAN for R 4.6; it was
# installed from the CRAN archive with remotes::install_version("Momocs", "1.4.1") into the b2 library.
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages({
  library(circular); library(shapes); library(vegan); library(Momocs)
  library(spatstat.geom); library(spatstat.explore)
})
generator <- "references/r/morphometrics_oracles.R"
out_dir <- file.path("oracles", "morphometrics")
deg <- function(x) x * 180 / pi
rad <- function(x) x * pi / 180
sha256 <- function(path) {
  out <- system2("shasum", c("-a", "256", shQuote(path)), stdout = TRUE)
  strsplit(out, " ")[[1]][1]
}
file_arg <- function(path) list(`$file` = path, sha256 = sha256(path))
legacy <- function(name) file.path("benchmarks", "past", "legacy-data", name)

# Exact maximum-likelihood von Mises concentration (base R): the root of I1(k)/I0(k) = rbar.
A1_base <- function(k) besselI(k, 1, expon.scaled = TRUE) / besselI(k, 0, expon.scaled = TRUE)
kappa_ml <- function(rbar) uniroot(function(k) A1_base(k) - rbar, c(1e-12, 1e5), tol = 1e-15, maxiter = 5000)$root
rbar_of <- function(theta) sqrt(sum(cos(theta))^2 + sum(sin(theta))^2) / length(theta)
mean_of <- function(theta) atan2(sum(sin(theta)), sum(cos(theta)))

# ---------------------------------------------------------------------------------------------------------------------
# Circular statistics
d1 <- c(12, 25, 38, 355, 4, 47, 18, 330, 61, 28, 9, 341, 22, 15, 73, 2, 33, 350, 40, 19)
d2 <- c(10, 15, 22, 190, 197, 205, 30, 185, 5, 200, 12, 210, 18, 195, 26, 183)   # bidirectional: axial
set.seed(20261205)
d3 <- round(deg(as.numeric(rvonmises(64, circular(rad(120)), 1.2)) %% (2 * pi)), 3) %% 360   # n >= 50
d4 <- c(14, 63, 101, 118, 152, 199, 211, 247, 288, 301, 333, 347, 25, 172, 260)               # weakly non-uniform
d5 <- c(7, 33, 48, 52, 81, 95, 118, 140, 166, 171, 199, 230, 244, 268, 290, 302, 321, 344)    # near-uniform, for U^2
# Samples chosen (by seed search) so that the Monte Carlo p-values fall in mid-range, where the comparison discriminates.
set.seed(1); d6 <- round(c(runif(10, 0, 360), runif(5, 40, 120)), 1)                                   # Rao, p ~ 0.23
set.seed(101); d7 <- round(c(runif(18, 0, 360), runif(7, 200, 260)), 1)                                # Rao, p ~ 0.23
set.seed(202); d8 <- round(c(runif(9, 0, 180), runif(4, 30, 60)), 1)                                   # Rao axial, p ~ 0.06
set.seed(304); d9 <- round(c(as.numeric(rvonmises(14, circular(1), 4)), as.numeric(rvonmises(6, circular(2.6), 4))) * 180 / pi, 1) %% 360
set.seed(401); d10x <- round(as.numeric(rvonmises(18, circular(1), 2)) * 180 / pi, 1) %% 360
d10y <- round(as.numeric(rvonmises(16, circular(1.5), 2)) * 180 / pi, 1) %% 360                        # Watson two-sample, p ~ 0.1
stopifnot(!anyDuplicated(d3), !anyDuplicated(d6), !anyDuplicated(d7), !anyDuplicated((2 * d8) %% 360), !anyDuplicated(d9),
          !anyDuplicated(c(d10x, d10y)))

summary_case <- function(id, d, unit = "degrees", axial = FALSE) {
  theta <- rad(d) * if (axial) 2 else 1
  n <- length(theta)
  x <- circular(theta, units = "radians", template = "none")
  rho <- as.numeric(rho.circular(x))
  mu <- as.numeric(mean.circular(x)) %% (2 * pi)
  sdc <- as.numeric(sd.circular(x))
  k <- kappa_ml(rho)
  se <- mle.vonmises(x, mu = NULL, kappa = k)$se.mu   # circular's se for mu at the exact ML kappa
  half <- qnorm(0.975) * se
  back <- function(a) { a <- if (axial) a / 2 else a; full <- if (axial) pi else 2 * pi; a <- a %% full; if (unit == "degrees") deg(a) else a }
  span <- function(a) { a <- if (axial) a / 2 else a; if (unit == "degrees") deg(a) else a }
  arg <- if (unit == "degrees") d else rad(d)
  case(id, list(step("r", "circular_summary", angles = vec(arg), unit = unit, axial = axial)), list(
    expect("r.mean_direction", back(mu), rtol = 1e-12, atol = 1e-12, reason = "circular mean.circular; atan2 rounding"),
    expect("r.mean_resultant_length", rho, rtol = 1e-12, atol = 1e-15, reason = "circular rho.circular"),
    expect("r.circular_variance", as.numeric(var.circular(x)), rtol = 1e-12, atol = 1e-15, reason = "circular var.circular"),
    expect("r.circular_sd", span(sdc), rtol = 1e-12, atol = 1e-15, reason = "circular sd.circular (radians) converted to the input unit"),
    expect("r.kappa", k, rtol = 1e-9, atol = 0, reason = "base-R uniroot on besselI(k,1)/besselI(k,0) = rbar to 1e-15 absolute"),
    expect("r.mean_ci", c(back(mu - half), back(mu + half)), rtol = 1e-9, atol = 1e-9,
           reason = "mean +/- qnorm(0.975) * circular mle.vonmises()$se.mu evaluated at the exact ML kappa")),
    operation = "circular_summary")
}

rayleigh_case <- function(id, d, unit = "degrees", axial = FALSE) {
  theta <- rad(d) * if (axial) 2 else 1
  n <- length(theta)
  test <- rayleigh.test(circular(theta, units = "radians", template = "none"))
  rbar <- as.numeric(test$statistic)
  z <- n * rbar^2
  expects <- list(expect("r.mean_resultant_length", rbar, rtol = 1e-12, atol = 1e-15, reason = "circular rayleigh.test statistic (Rbar)"),
                  expect("r.statistic", z, rtol = 1e-12, atol = 1e-15, reason = "Z = n * Rbar^2 from circular's Rbar"))
  if (n < 50) {
    expects[[3]] <- expect("r.p_value", test$p.value, rtol = 1e-10, atol = 1e-15, reason = "circular rayleigh.test p (second-order expansion for n < 50)")
  } else {
    p <- exp(-z) * (1 + (2 * z - z^2) / (4 * n) - (24 * z - 132 * z^2 + 76 * z^3 - 9 * z^4) / (288 * n^2))
    expects[[3]] <- expect("r.p_value", min(max(p, 0), 1), rtol = 1e-10, atol = 1e-15,
                           reason = "for n >= 50 circular drops the expansion (p = exp(-Z)); palaeokit keeps it, so p is the expansion evaluated in R")
  }
  arg <- if (unit == "degrees") d else rad(d)
  case(id, list(step("r", "rayleigh", angles = vec(arg), unit = unit, axial = axial)), expects, operation = "rayleigh")
}

rao_sim_p <- function(n, u, m = 200000) {
  set.seed(7)
  sims <- apply(matrix(runif(n * m, 0, 360), nrow = m), 1, function(v) circular:::RaoSpacingTestDeg(v))
  mean(sims >= u - 1e-9)
}
mc_tol <- function(p, m_pk, m_r) 4 * sqrt(max(p * (1 - p), 1e-4) * (1 / (m_pk + 1) + 1 / m_r)) + 1 / (m_pk + 1)
rao_case <- function(id, d, unit = "degrees", axial = FALSE, simulations = 9999) {
  dd <- (d * if (axial) 2 else 1) %% 360
  test <- rao.spacing.test(circular(dd, units = "degrees", template = "none"))
  p <- rao_sim_p(length(dd), test$statistic)
  arg <- if (unit == "degrees") d else rad(d)
  case(id, list(step("r", "rao_spacing", angles = vec(arg), unit = unit, axial = axial, simulations = simulations, seed = 11)), list(
    expect("r.statistic", test$statistic, rtol = 1e-10, atol = 1e-10, reason = "circular rao.spacing.test statistic (degrees)"),
    expect("r.p_value", p, rtol = 0, atol = mc_tol(p, simulations, 200000),
           reason = "R Monte Carlo p from 200000 uniform samples; tolerance = 4 binomial SEs of both estimates + 1/(m+1)")),
    operation = "rao_spacing")
}

u2_vonmises <- function(theta, k) {
  n <- length(theta)
  mu <- mean_of(theta)
  centred <- circular((theta - mu) %% (2 * pi), units = "radians", template = "none")
  z <- sort(as.numeric(pvonmises(centred, circular(0), k)))
  i <- 1:n
  sum((z - (2 * i - 1) / (2 * n))^2) - n * (mean(z) - 0.5)^2 + 1 / (12 * n)
}
watson1_case <- function(id, d, unit = "degrees", simulations = 999, m_r = 4000) {
  theta <- rad(d)
  n <- length(theta)
  k <- kappa_ml(rbar_of(theta))
  u2 <- u2_vonmises(theta, k)
  set.seed(5)
  mu <- mean_of(theta)
  sims <- replicate(m_r, {
    th <- as.numeric(rvonmises(n, circular(mu), k)) %% (2 * pi)
    u2_vonmises(th, kappa_ml(rbar_of(th)))
  })
  p <- mean(sims >= u2 - 1e-12)
  arg <- if (unit == "degrees") d else rad(d)
  case(id, list(step("r", "watson_u2", x = vec(arg), unit = unit, simulations = simulations, seed = 3)), list(
    expect("r.statistic", u2, rtol = 1e-8, atol = 1e-10,
           reason = "U^2 from circular pvonmises (series, tol 1e-20) at the exact ML kappa; circular's watson.test uses the Best-Fisher kappa approximation instead"),
    expect("r.kappa", k, rtol = 1e-9, atol = 0, reason = "base-R uniroot on the Bessel ratio"),
    expect("r.p_value", p, rtol = 0, atol = mc_tol(p, simulations, m_r),
           reason = paste0("R parametric bootstrap (", m_r, " draws, circular rvonmises/pvonmises, exact ML refits); tolerance = 4 binomial SEs of both + 1/(m+1)"))),
    operation = "watson_u2")
}

watson2_exact_case <- function(id, x, y, unit = "degrees", axial = FALSE) {
  rx <- (rad(x) * if (axial) 2 else 1) %% (2 * pi); ry <- (rad(y) * if (axial) 2 else 1) %% (2 * pi)
  stat <- function(a, b) circular:::WatsonTwoTestRad(a, b)$statistic
  obs <- watson.two.test(circular(rx, units = "radians", template = "none"), circular(ry, units = "radians", template = "none"))$statistic
  pooled <- c(rx, ry)
  splits <- combn(length(pooled), length(rx))
  all <- apply(splits, 2, function(s) stat(pooled[s], pooled[-s]))
  p <- mean(all >= obs - 1e-12)
  ax <- if (unit == "degrees") x else rad(x)
  ay <- if (unit == "degrees") y else rad(y)
  case(id, list(step("r", "watson_u2", x = vec(ax), y = vec(ay), unit = unit, axial = axial)), list(
    expect("r.statistic", obs, rtol = 1e-12, atol = 1e-15, reason = "circular watson.two.test statistic (no ties)"),
    expect("r.p_value", p, rtol = 1e-12, atol = 0, reason = paste0("exact enumeration in R of all ", ncol(splits), " label splits with circular's WatsonTwoTestRad")),
    expect("r.exact", TRUE, compare = "exact")), operation = "watson_u2")
}

watson2_mc_case <- function(id, x, y, simulations = 1999, m_r = 20000) {
  rx <- rad(x); ry <- rad(y)
  obs <- watson.two.test(circular(rx, units = "radians", template = "none"), circular(ry, units = "radians", template = "none"))$statistic
  pooled <- c(rx, ry)
  set.seed(9)
  sims <- replicate(m_r, { s <- sample(length(pooled), length(rx)); circular:::WatsonTwoTestRad(pooled[s], pooled[-s])$statistic })
  p <- mean(sims >= obs - 1e-12)
  case(id, list(step("r", "watson_u2", x = vec(x), y = vec(y), simulations = simulations, seed = 4)), list(
    expect("r.statistic", obs, rtol = 1e-12, atol = 1e-15, reason = "circular watson.two.test statistic (no ties)"),
    expect("r.p_value", p, rtol = 0, atol = mc_tol(p, simulations, m_r),
           reason = paste0("R Monte Carlo permutation p (", m_r, " permutations); tolerance = 4 binomial SEs of both + 1/(m+1)"))),
    operation = "watson_u2")
}

ww_case <- function(id, d, g, unit = "degrees", axial = FALSE) {
  theta <- (rad(d) * if (axial) 2 else 1) %% (2 * pi)
  x <- circular(theta, units = "radians", template = "none")
  test <- suppressWarnings(watson.williams.test(x, factor(g, levels = unique(g))))
  kt <- equal.kappa.test(x, factor(g, levels = unique(g)))
  base <- as.numeric(test$statistic) / (1 + 3 / (8 * kt$kappa.all))   # remove circular's Best-Fisher correction factor
  k <- kappa_ml(rbar_of(theta))
  n <- length(theta); ng <- length(unique(g))
  f <- base * (1 + 3 / (8 * k))
  arg <- if (unit == "degrees") d else rad(d)
  case(id, list(step("r", "watson_williams", angles = vec(arg), groups = g, unit = unit, axial = axial)), list(
    expect("r.uncorrected_statistic", base, rtol = 1e-10, atol = 1e-12,
           reason = "circular watson.williams.test F divided by its own factor 1 + 3/(8 kappa.all) (kappa-free part)"),
    expect("r.kappa", k, rtol = 1e-9, atol = 0, reason = "base-R uniroot on the Bessel ratio, combined sample"),
    expect("r.statistic", f, rtol = 1e-9, atol = 1e-12, reason = "kappa-free part times 1 + 3/(8 kappa) at the exact ML kappa"),
    expect("r.p_value", pf(f, ng - 1, n - ng, lower.tail = FALSE), rtol = 1e-8, atol = 1e-15, reason = "F tail from R pf"),
    expect("r.concentration_test.statistic", kt$statistic, rtol = 1e-10, atol = 1e-12, reason = "circular equal.kappa.test statistic"),
    expect("r.concentration_test.p_value", kt$p.value, rtol = 1e-8, atol = 1e-14, reason = "circular equal.kappa.test p")),
    operation = "watson_williams")
}

g1 <- c(15, 28, 41, 7, 33, 22, 50, 12, 36, 19)
g2 <- c(48, 63, 71, 55, 82, 60, 44, 77, 69, 58)
g3 <- c(30, 95, 120, 62, 140, 81, 105, 58, 133, 72)
wwa <- c(g1, g2); wwa_g <- rep(c("north", "east"), each = 10)
wwb <- c(g1, g2, g3); wwb_g <- rep(c("a", "b", "c"), each = 10)
wwc <- c(g1 * 3, g3 * 1.6); wwc_g <- rep(c("p", "q"), each = 10)
ccases <- list(
  summary_case("circular-summary-degrees", d1),
  summary_case("circular-summary-radians", d1, unit = "radians"),
  summary_case("circular-summary-axial", d2, axial = TRUE),
  summary_case("circular-summary-n64", d3),
  rayleigh_case("circular-rayleigh-degrees", d1),
  rayleigh_case("circular-rayleigh-radians", d4, unit = "radians"),
  rayleigh_case("circular-rayleigh-axial", d2, axial = TRUE),
  rayleigh_case("circular-rayleigh-n64", d3),
  rao_case("circular-rao-degrees", d6),
  rao_case("circular-rao-radians", d7, unit = "radians"),
  rao_case("circular-rao-axial", d8, axial = TRUE),
  rao_case("circular-rao-concentrated", d1),
  watson1_case("circular-watson1-degrees", d9),
  watson1_case("circular-watson1-radians", d5, unit = "radians"),
  watson1_case("circular-watson1-concentrated", d1),
  watson2_exact_case("circular-watson2-exact-degrees", c(12, 40, 77, 95, 130, 160), c(150, 188, 205, 240, 266, 300, 351)),
  watson2_exact_case("circular-watson2-exact-radians", c(5, 33, 61, 200, 222), c(100, 128, 150, 171, 260, 290), unit = "radians"),
  watson2_exact_case("circular-watson2-exact-axial", c(10, 25, 170, 185, 40, 200), c(60, 75, 250, 95, 280, 110), axial = TRUE),
  watson2_mc_case("circular-watson2-mc", d10x, d10y),
  watson2_mc_case("circular-watson2-mc-distinct", d1, d4 + 0.5),   # offset keeps cross-sample ties out
  ww_case("circular-ww-two", wwa, wwa_g),
  ww_case("circular-ww-three", wwb, wwb_g),
  ww_case("circular-ww-radians-lowrho", wwc, wwc_g, unit = "radians"),
  ww_case("circular-ww-axial", c(d2[1:8], d2[9:16] + 20), rep(c("u", "v"), each = 8), axial = TRUE),
  ww_case("circular-ww-dispersed", c(10, 30, 60, 100, 150, 330, 300, 350, 170, 200, 230, 260, 120, 90, 300.5, 190),
          rep(c("s", "t"), each = 8))   # combined Rbar < 0.45: the arcsine branch of the equal-kappa test
)

# Brachiopod hinge-line data of the 2001 PAST case study 11 (skipped unless the dataset is fetched).
dirs <- legacy("directions.dat")
if (file.exists(dirs)) {
  tab <- read.table(dirs, header = TRUE, check.names = FALSE)
  fdac <- tab$FDAC; obhl <- tab$OBHL
  fx <- circular(rad(fdac), units = "radians", template = "none")
  ox <- circular(rad(2 * obhl), units = "radians", template = "none")
  fsteps <- list(step("m", "read_past", source = file_arg(dirs), kind = "measurements"),
                 step("f", "exclude_taxa", x = "@m", taxa = "OBHL", reason = "facing directions only"))
  osteps <- list(step("m", "read_past", source = file_arg(dirs), kind = "measurements"),
                 step("f", "exclude_taxa", x = "@m", taxa = "FDAC", reason = "hinge-line orientations only"))
  ccases[[length(ccases) + 1]] <- case("past-study11-fdac-rayleigh", c(fsteps, list(step("r", "rayleigh", angles = "@f"))), list(
    expect("r.mean_resultant_length", as.numeric(rayleigh.test(fx)$statistic), rtol = 1e-12, atol = 1e-15, reason = "circular rayleigh.test"),
    expect("r.mean_direction", deg(as.numeric(mean.circular(fx)) %% (2 * pi)), rtol = 1e-12, atol = 1e-10, reason = "circular mean.circular")),
    operation = "rayleigh")
  ccases[[length(ccases) + 1]] <- case("past-study11-obhl-axial", c(osteps, list(step("r", "circular_summary", angles = "@f", axial = TRUE))), list(
    expect("r.mean_resultant_length", as.numeric(rho.circular(ox)), rtol = 1e-12, atol = 1e-15, reason = "circular rho.circular of doubled angles"),
    expect("r.mean_direction", deg(as.numeric(mean.circular(ox)) %% (2 * pi)) / 2, rtol = 1e-12, atol = 1e-10, reason = "half the circular mean of doubled angles")),
    operation = "circular_summary")
  ccases[[length(ccases) + 1]] <- case("past-study11-fdac-rao", c(fsteps, list(step("r", "rao_spacing", angles = "@f", simulations = 999, seed = 2))), list(
    expect("r.statistic", rao.spacing.test(fx)$statistic, rtol = 1e-10, atol = 1e-10, reason = "circular rao.spacing.test statistic")),
    operation = "rao_spacing")
}
write_oracle(file.path(out_dir, "circular.r.json"), ccases, c("circular"), generator,
             note = paste("circular: mean/rho/var/sd.circular, rayleigh.test, rao.spacing.test, watson.two.test, watson.williams.test,",
                          "equal.kappa.test, pvonmises, rvonmises, mle.vonmises (se.mu at a supplied kappa). Exact ML kappa from base-R uniroot;",
                          "circular's own A1inv (Best & Fisher 1981 approximation) is never patched. Rao and Watson p-values are compared",
                          "with R simulations within Monte Carlo error. One-sample U^2 is recomputed in R from circular's exported",
                          "pvonmises at the exact ML kappa because circular's watson.test uses the approximate kappa."))

# ---------------------------------------------------------------------------------------------------------------------
# Procrustes
set.seed(42)
base_shape <- matrix(c(0, 0, 3, 0.2, 4, 2, 2, 3.5, -0.5, 2.2), ncol = 2, byrow = TRUE)
k <- nrow(base_shape)
similar <- function(m, s, a, tx, ty) { R <- matrix(c(cos(a), sin(a), -sin(a), cos(a)), 2); t(t(s * m %*% R) + c(tx, ty)) }
spec <- lapply(1:7, function(i) similar(base_shape + matrix(rnorm(2 * k, sd = 0.15), ncol = 2), runif(1, 0.5, 3), runif(1, -pi, pi), rnorm(1, 0, 5), rnorm(1, 0, 5)))
flat <- function(m) as.numeric(t(m))
rows_of <- function(lst) lapply(lst, function(m) I(flat(m)))
arr <- array(unlist(lapply(spec, function(m) { c0 <- scale(m, scale = FALSE); c0 / sqrt(sum(c0^2)) })), c(k, 2, length(spec)))
gpa <- procGPA(arr, scale = FALSE, reflect = FALSE, tol1 = 1e-13, tol2 = 1e-13, distances = TRUE, pcaoutput = FALSE)
rotated <- t(sapply(seq_along(spec), function(i) flat(gpa$rotated[, , i])))
mshape <- gpa$mshape / sqrt(sum(gpa$mshape^2))
rho_mean <- sapply(seq_along(spec), function(i) riemdist(gpa$rotated[, , i], mshape))
# procGPA stops at its own criterion; one further rotation step onto its (unit) mean still moves coordinates by this much.
rot_onto <- function(z, t) { s <- svd(t(z) %*% t); R <- s$u %*% t(s$v); if (det(R) < 0) { s$u[, 2] <- -s$u[, 2]; R <- s$u %*% t(s$v) }; z %*% R }
residual <- max(sapply(seq_along(spec), function(i) max(abs(rot_onto(gpa$rotated[, , i], mshape) - gpa$rotated[, , i]))))
cat("procGPA residual rotation step:", residual, "\n")
stopifnot(residual < 1e-8)
tan <- rotated - (rotated %*% flat(mshape)) %*% t(flat(mshape))
pc <- prcomp(tan, center = TRUE, scale. = FALSE)
ev <- pc$sdev^2
ev <- ev[ev > 1e-12 * max(ev)]
nax <- length(ev)
pcases <- list(case("shapes-procGPA", list(step("lm", "landmarks", x = rows_of(spec)), step("r", "procrustes", x = "@lm", tolerance = 1e-13)), list(
  expect("r.distances.rho", rho_mean, rtol = 1e-8, atol = 1e-11, reason = "shapes riemdist to the procGPA mean (tol1 = tol2 = 1e-13)"),
  expect("r.coordinates", rows(rotated), compare = "gram", rtol = 1e-8, atol = 1e-11,
         reason = "procGPA(scale = FALSE) on unit-size configurations = partial GPA; Gram matrix removes the arbitrary common rotation"),
  expect("r.centroid_sizes.centroid_size", sapply(spec, centroid.size), rtol = 1e-12, atol = 0, reason = "shapes centroid.size"),
  expect("r.eigenvalues", ev, rtol = 1e-6, atol = 1e-12, reason = "prcomp of tangent coordinates X(I - mm') built from procGPA's alignment and mean"),
  expect("r.explained", ev / sum(ev), rtol = 1e-6, atol = 1e-10, reason = "prcomp proportions"),
  expect("r.scores", rows(pc$x[, 1:nax]), compare = "column_sign", rtol = 1e-6, atol = 1e-8,
         reason = sprintf("prcomp scores up to axis sign; procGPA's coordinates still move by %.1e under one more rotation step (measured in the generator)", residual))),
  operation = "procrustes"))

two <- function(id, a, b, reflection) {
  ca <- scale(a, scale = FALSE); cb <- scale(b, scale = FALSE)
  sv <- svd(t(cb) %*% ca)
  proper <- det(sv$v %*% t(sv$u)) > 0
  stopifnot(if (reflection) !proper else proper)   # the case must exercise what it claims
  pr <- vegan::procrustes(a, b, symmetric = TRUE)
  rho <- asin(sqrt(pr$ss)) / 2
  case(id, list(step("lm", "landmarks", x = rows_of(list(a, b))), step("r", "procrustes", x = "@lm", reflection = reflection, tolerance = 1e-13)), list(
    expect("r.distances.rho", c(rho, rho), rtol = 1e-9, atol = 1e-12,
           reason = "vegan symmetric Procrustes ss = sin^2(rho) between the two shapes; each lies rho/2 from their consensus")),
    operation = "procrustes")
}
pa <- spec[[1]]; pb <- spec[[2]]
mirror <- spec[[3]] %*% diag(c(-1, 1)) + matrix(rnorm(2 * k, sd = 0.05), ncol = 2)
pcases[[2]] <- two("vegan-procrustes-two-rotation", pa, pb, FALSE)
pcases[[3]] <- two("vegan-procrustes-two-reflection", spec[[3]], mirror, TRUE)
write_oracle(file.path(out_dir, "procrustes.r.json"), pcases, c("shapes", "vegan"), generator,
             note = paste("shapes::procGPA(scale = FALSE, reflect = FALSE) on configurations pre-scaled to unit centroid size (partial GPA),",
                          "riemdist, centroid.size; tangent PCA by prcomp from procGPA's alignment; vegan::procrustes(symmetric = TRUE),",
                          "which allows reflection, for two-specimen identities."))

# ---------------------------------------------------------------------------------------------------------------------
# Elliptic Fourier analysis
blob <- function(m, seed, wobble) {
  set.seed(seed)
  t <- sort(runif(m, 0, 2 * pi))
  r <- 1 + wobble[1] * cos(2 * t + 0.3) + wobble[2] * sin(3 * t) + wobble[3] * cos(5 * t - 1)
  cbind(2.5 * r * cos(t) + 1, 1.4 * r * sin(t) - 2)
}
outs <- list(blob(40, 1, c(0.2, 0.1, 0.05)), blob(52, 2, c(0.1, 0.25, 0.02)), blob(33, 3, c(0.3, 0.05, 0.1)))
H <- 12
shifted <- function(coo) coo[c(2:nrow(coo), 1), ]     # Momocs starts at the last listed point
momocs_raw <- lapply(outs, function(coo) efourier(shifted(coo), nb.h = H))
# Momocs takes psi = atan(Cc/Aa) %% pi (+ pi when Aa < 0), which rotates the normalised frame by a further pi, and so
# returns A1 = -1, whenever Aa * Cc < 0. palaeokit uses psi = atan2(Cc, Aa), so A1 = +1 always. A rotation by pi
# negates every coefficient, so the expected values are Momocs's multiplied by sign(A1).
flips <- 0; kept <- 0
kg_sign <- function(e, raw, outline) {
  Aa <- raw$an[1] * cos(e$theta) + raw$bn[1] * sin(e$theta)
  Cc <- raw$cn[1] * cos(e$theta) + raw$dn[1] * sin(e$theta)
  stopifnot((sign(e$A[1]) == -1) == (Aa * Cc < 0), abs(abs(e$A[1]) - 1) < 1e-12)   # the flip has exactly the diagnosed cause
  if (Aa * Cc < 0) flips <<- flips + 1 else kept <<- kept + 1
  nxt <- outline[c(2:nrow(outline), 1), ]
  winding <- sign(sum(outline[, 1] * nxt[, 2] - outline[, 2] * nxt[, 1]))
  stopifnot(winding != 0)
  s <- sign(e$A[1])
  e$A <- s * e$A; e$C <- s * e$C
  e$B <- s * winding * e$B; e$D <- s * winding * e$D
  e
}
outs[[4]] <- outs[[1]] %*% diag(c(1, -1))[, 2:1]   # turned by 90 degrees: an outline whose Momocs normalisation is not flipped
momocs_raw <- lapply(outs, function(coo) efourier(shifted(coo), nb.h = H))
momocs_norm <- Map(function(raw, coo) kg_sign(efourier_norm(raw), raw, coo), momocs_raw, outs)
coef_mat <- function(lst, field) t(sapply(lst, function(e) e[[field]]))
efa_case <- function(id, normalise, a, b, cc, d) {
  case(id, list(step("o", "outlines", x = lapply(outs, function(m) rows(m))), step("r", "efa", x = "@o", harmonics = H, normalise = normalise)), list(
    expect("r.a", rows(a), rtol = 1e-9, atol = 1e-12, reason = "Momocs efourier (start shifted to the first listed point)"),
    expect("r.b", rows(b), rtol = 1e-9, atol = 1e-12, reason = "Momocs efourier"),
    expect("r.c", rows(cc), rtol = 1e-9, atol = 1e-12, reason = "Momocs efourier"),
    expect("r.d", rows(d), rtol = 1e-9, atol = 1e-12, reason = "Momocs efourier")), operation = "efa")
}
sizes <- sapply(momocs_norm, function(e) e$size)
ecases <- list(
  efa_case("momocs-efourier-none", "none", coef_mat(momocs_raw, "an"), coef_mat(momocs_raw, "bn"), coef_mat(momocs_raw, "cn"), coef_mat(momocs_raw, "dn")),
  efa_case("momocs-efourier-size", "size", coef_mat(momocs_raw, "an") / sizes, coef_mat(momocs_raw, "bn") / sizes,
           coef_mat(momocs_raw, "cn") / sizes, coef_mat(momocs_raw, "dn") / sizes),
  efa_case("momocs-efourier-norm-sign", "kuhl_giardina", coef_mat(momocs_norm, "A"), coef_mat(momocs_norm, "B"), coef_mat(momocs_norm, "C"), coef_mat(momocs_norm, "D"))
)
ecases[[2]]$expect[[5]] <- expect("r.normalisation.size", sizes, rtol = 1e-10, atol = 0, reason = "Momocs efourier_norm size (first-harmonic semi-major axis)")

# Independent quadrature (base R): Fourier integrals of the arc-length parametrised polygon, sampled at 2^18 points.
quad <- function(coo, H) {
  m <- nrow(coo); nxt <- coo[c(2:m, 1), ]
  seg <- sqrt(rowSums((nxt - coo)^2)); tt <- c(0, cumsum(seg)); T <- tt[m + 1]
  N <- 2^18; s <- (0:(N - 1) + 0.5) / N * T
  idx <- findInterval(s, tt, rightmost.closed = TRUE)
  f <- (s - tt[idx]) / seg[idx]
  x <- coo[idx, 1] + f * (nxt[idx, 1] - coo[idx, 1]); y <- coo[idx, 2] + f * (nxt[idx, 2] - coo[idx, 2])
  out <- t(sapply(1:H, function(n) { cs <- cos(2 * pi * n * s / T); sn <- sin(2 * pi * n * s / T)
    2 * c(mean(x * cs), mean(x * sn), mean(y * cs), mean(y * sn)) }))
  list(coef = out, centre = c(mean(x), mean(y)))
}
q <- quad(outs[[2]], 6)
ecases[[4]] <- case("base-r-quadrature-none", list(step("o", "outlines", x = list(rows(outs[[2]]))), step("r", "efa", x = "@o", harmonics = 6, normalise = "none")), list(
  expect("r.a", rows(t(q$coef[, 1])), rtol = 0, atol = 1e-8, reason = "midpoint quadrature with 2^18 nodes of a piecewise-linear curve: error below 1e-9"),
  expect("r.b", rows(t(q$coef[, 2])), rtol = 0, atol = 1e-8, reason = "midpoint quadrature"),
  expect("r.c", rows(t(q$coef[, 3])), rtol = 0, atol = 1e-8, reason = "midpoint quadrature"),
  expect("r.d", rows(t(q$coef[, 4])), rtol = 0, atol = 1e-8, reason = "midpoint quadrature"),
  expect("r.centre.x", vec(q$centre[1]), rtol = 0, atol = 1e-8, reason = "arc-length mean by quadrature"),
  expect("r.centre.y", vec(q$centre[2]), rtol = 0, atol = 1e-8, reason = "arc-length mean by quadrature")), operation = "efa")

ofile <- legacy("outlines.dat")
if (file.exists(ofile)) {
  tab <- read.table(ofile, header = TRUE, check.names = FALSE)[, -1]
  cephala <- lapply(seq(1, ncol(tab), by = 2), function(j) as.matrix(tab[, j:(j + 1)]))
  raw <- lapply(cephala, function(coo) efourier(shifted(coo), nb.h = 10))
  nrm <- Map(function(r, coo) kg_sign(efourier_norm(r), r, coo), raw, cephala)
  ecases[[5]] <- case("past-study4-outlines-momocs", list(step("o", "outlines", x = file_arg(ofile), layout = "points_by_specimens"),
                                                        step("r", "efa", x = "@o", harmonics = 10, normalise = "kuhl_giardina")), list(
    expect("r.a", rows(coef_mat(nrm, "A")), rtol = 1e-9, atol = 1e-11, reason = "Momocs efourier + efourier_norm on case study 4 cephala, times sign(A1)"),
    expect("r.b", rows(coef_mat(nrm, "B")), rtol = 1e-9, atol = 1e-11, reason = "Momocs"),
    expect("r.c", rows(coef_mat(nrm, "C")), rtol = 1e-9, atol = 1e-11, reason = "Momocs"),
    expect("r.d", rows(coef_mat(nrm, "D")), rtol = 1e-9, atol = 1e-11, reason = "Momocs"),
    expect("r.normalisation.size", sapply(nrm, function(e) e$size), rtol = 1e-10, atol = 0, reason = "Momocs size")), operation = "efa")
}
cat("Momocs normalisations flipped:", flips, "unflipped:", kept, "\n")
stopifnot(kept > 0, flips > 0)
write_oracle(file.path(out_dir, "efa.r.json"), ecases, c("Momocs"), generator,
             note = paste("Momocs 1.4.1 (CRAN archive) efourier/efourier_norm with each outline's start shifted so Momocs's",
                          "last-point origin equals palaeokit's first point; Momocs's ao/co DC terms are not compared (a vertex",
                          "average, not the arc-length mean). base-R midpoint quadrature as an independent check of raw coefficients",
                          "and the centre. Normalised sine coefficients B,D use anticlockwise traversal (the signed-area convention)."))

# ---------------------------------------------------------------------------------------------------------------------
# Spatial point patterns
set.seed(99)
px <- runif(45, 0, 10); py <- runif(45, 0, 8)
px[1:12] <- 3 + rnorm(12, sd = 0.4); py[1:12] <- 4 + rnorm(12, sd = 0.4)
pts <- cbind(px, py)
stopifnot(all(px > 0 & px < 10 & py > 0 & py < 8))
set.seed(5)
reg <- as.matrix(expand.grid(x = seq(0.5, 9.5, by = 1.5), y = seq(0.5, 7.5, by = 1.4)))
reg <- reg + matrix(runif(length(reg), -0.3, 0.3), ncol = 2)
ce_case <- function(id, m, window, wargs, correction, alternative) {
  X <- ppp(m[, 1], m[, 2], window = window)
  test <- clarkevans.test(X, correction = if (correction == "donnelly") "Donnelly" else "none",
                          alternative = switch(alternative, two_sided = "two.sided", clustered = "clustered", regular = "regular"))
  R <- unname(test$statistic)
  case(id, list(step("r", "clark_evans", points = rows(m), window = wargs, correction = correction, alternative = alternative)), list(
    expect("r.statistic", R, rtol = 1e-12, atol = 0, reason = "spatstat clarkevans.test statistic"),
    expect("r.p_value", test$p.value, rtol = 1e-9, atol = 1e-15, reason = "spatstat clarkevans.test asymptotic Z-test p"),
    expect("r.area", area(window), rtol = 1e-12, atol = 0, reason = "spatstat area.owin")), operation = "clark_evans")
}
rect <- owin(c(0, 10), c(0, 8))
bbox <- owin(range(pts[, 1]), range(pts[, 2]))
hull <- convexhull.xy(pts[, 1], pts[, 2])
scases <- list(
  ce_case("spatstat-ce-rect-none-two", pts, rect, I(c(0, 10, 0, 8)), "none", "two_sided"),
  ce_case("spatstat-ce-rect-donnelly-clustered", pts, rect, I(c(0, 10, 0, 8)), "donnelly", "clustered"),
  ce_case("spatstat-ce-rect-none-regular", reg, rect, I(c(0, 10, 0, 8)), "none", "regular"),
  ce_case("spatstat-ce-bbox-donnelly-two", pts, bbox, "bounding_box", "donnelly", "two_sided"),
  ce_case("spatstat-ce-hull-none-two", pts, hull, "convex_hull", "none", "two_sided")
)
pfile <- legacy("paradox.dat")
if (file.exists(pfile)) {
  tub <- read.table(pfile, header = TRUE, check.names = FALSE)
  X <- ppp(tub$X, tub$Y, window = owin(range(tub$X), range(tub$Y)))
  test <- suppressWarnings(clarkevans.test(X, correction = "Donnelly"))
  scases[[length(scases) + 1]] <- case("past-study2-paradox-donnelly", list(
    step("m", "read_past", source = file_arg(pfile), kind = "measurements"),
    step("r", "clark_evans", points = "@m", correction = "donnelly")), list(
    expect("r.statistic", unname(test$statistic), rtol = 1e-12, atol = 0, reason = "spatstat clarkevans.test on case study 2 tubercles"),
    expect("r.expected_distance", attr(spatstat.explore:::clarkevansCalc(X, "Donnelly", working = TRUE), "working")$Dkevin, rtol = 1e-12, atol = 0,
           reason = "spatstat Donnelly expectation")), operation = "clark_evans")
}

set.seed(123)
kx <- c(runif(40, 0, 10), 6 + rnorm(15, sd = 0.5)); ky <- c(runif(40, 0, 8), 2 + rnorm(15, sd = 0.5))
keep <- kx > 0 & kx < 10 & ky > 0 & ky < 8
kpts <- cbind(kx[keep], ky[keep])
radii <- seq(0, 2, by = 0.05)
KX <- ppp(kpts[, 1], kpts[, 2], window = rect)
Kfit <- Kest(KX, r = radii, correction = c("none", "border", "isotropic"))
dd <- as.matrix(dist(kpts))
stopifnot(min(abs(outer(dd[upper.tri(dd)], radii, "-"))) > 1e-9)   # no pair distance on the grid
k_case <- function(id, correction, column, wargs = I(c(0, 10, 0, 8)), values = Kfit[[column]]) {
  case(id, list(step("r", "ripley_k", points = rows(kpts), radii = vec(radii), window = wargs, correction = correction, simulations = 0)), list(
    expect("r.K", values, rtol = 1e-10, atol = 1e-12, reason = paste0("spatstat Kest correction '", column, "'"))), operation = "ripley_k")
}
scases[[length(scases) + 1]] <- k_case("spatstat-kest-none", "none", "un")
scases[[length(scases) + 1]] <- k_case("spatstat-kest-border", "border", "border")
scases[[length(scases) + 1]] <- k_case("spatstat-kest-isotropic", "isotropic", "iso")
KB <- ppp(kpts[, 1], kpts[, 2], window = owin(range(kpts[, 1]), range(kpts[, 2])))
scases[[length(scases) + 1]] <- k_case("spatstat-kest-bbox-isotropic", "isotropic", "iso", "bounding_box",
                                       Kest(KB, r = radii, correction = "isotropic")$iso)
write_oracle(file.path(out_dir, "spatial.r.json"), scases, c("spatstat.explore", "spatstat.geom"), generator,
             note = paste("spatstat clarkevans.test (asymptotic Z-test; Donnelly only for rectangles) and Kest with explicit r",
                          "(corrections none = 'un', border, isotropic = Ripley). Convex hull from convexhull.xy."))
