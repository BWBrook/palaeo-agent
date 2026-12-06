# Univariate, bivariate and allometry oracles against base R stats, smatr and dunn.test.
# Run from the repository root: Rscript references/r/univariate_oracles.R
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages({library(smatr); library(dunn.test)})
generator <- "references/r/univariate_oracles.R"
out_dir <- file.path("oracles", "univariate")

write_r_reference <- function(path, cases, note, operation = NULL) {
  out <- list(class = "r",
              source = list(generator = generator, R = R.version.string, note = note), cases = cases)
  if (!is.null(operation)) out$operation <- operation
  writeLines(toJSON(out, auto_unbox = TRUE, digits = I(17), pretty = TRUE, null = "null", na = "null"), path)
  cat("wrote", path, "with", length(cases), "cases\n")
}
labels_of <- function(g) I(as.character(g))
sha256 <- function(path) {
  out <- system2("shasum", c("-a", "256", shQuote(path)), stdout = TRUE)
  strsplit(out, " ")[[1]][1]
}
file_arg <- function(path) list("$file" = path, sha256 = sha256(path))
read_past_r <- function(path) read.table(path, header = TRUE, sep = "", check.names = FALSE, colClasses = "character",
                                         na.strings = ".", comment.char = "")
two_sided_t <- function(t, df) 2 * pt(abs(t), df, lower.tail = FALSE)
P_REASON <- "p-values: smatr and R tests compute 1 - pf()/1 - pchisq(), exact to about 1e-16 absolute"

# ---------------------------------------------------------------------------------------------------------------------
# rma: smatr::sma (SMA) slope, elevation, exact magnitude interval and slope test; base R correlation test of direction.
rma_case <- function(id, steps, x, y, log, k, missing) {
  keep <- complete.cases(x, y); x <- x[keep]; y <- y[keep]
  ax <- if (log) log10(x) else x; ay <- if (log) log10(y) else y
  n <- length(ax); df <- n - 2; r <- cor(ax, ay)
  fit <- sma(ay ~ ax, slope.test = k * sign(r), alpha = 0.05)
  g <- fit$groupsummary; st <- fit$slopetest[[1]]
  t_r <- r * sqrt(df) / sqrt(1 - r^2)
  ex <- list(
    expect("r.n", n, 0, 0, "count", compare = "exact"),
    expect("r.slope", g$Slope, 1e-10, 0, "smatr and palaeokit sum moments in different orders"),
    expect("r.intercept", g$Int, 1e-10, 1e-12, "smatr and palaeokit sum moments in different orders"),
    expect("r.correlation", r, 1e-10, 0, "summation order"),
    expect("r.inference.magnitude_interval", vec(sort(abs(c(g$Slope_lowCI, g$Slope_highCI)))), 1e-10, 0,
           "smatr's sample-sign slope interval compared by absolute value; summation order"),
    expect("r.inference.magnitude_test.p_value", st$p, 1e-9, 1e-12, P_REASON),
    expect("r.inference.direction_test.p_value", two_sided_t(t_r, df), 1e-9, 1e-300,
           "base R pt(); t amplifies last-bit differences in r by 1/(1-r^2)"))
  case(id, steps, ex, operation = "rma")
}
rma_file_case <- function(id, path, xname, yname, log, k, missing, reader = "past") {
  table <- if (reader == "past") read_past_r(path) else read.delim(path, check.names = FALSE, colClasses = "character")
  read_step <- if (reader == "past") step("m", "read_past", source = file_arg(path), kind = "measurements")
               else step("m", "read_table", source = file_arg(path), kind = "measurements", delimiter = "tab",
                         id_column = "specimen_id")
  steps <- list(read_step, step("r", "rma", x = xname, y = yname, data = "@m", transform = if (log) "log10" else "none",
                                missing = missing, confidence = 0.95, null_magnitude = k))
  rma_case(id, steps, as.numeric(table[[xname]]), as.numeric(table[[yname]]), log, k, missing)
}
inline_x <- c(3.1, 4.7, NA, 6.2, 8.9, 10.4, 12.8, 15.5, 17.1, 21.0)
inline_y <- c(2.0, 3.9, 5.5, 4.4, 7.9, 8.1, 11.6, 12.0, 16.3, 17.2)
rma_cases <- list(
  rma_file_case("smatr-raw-none-error", "references/r/rma/raw.dat", "x", "y", FALSE, 2, "error"),
  rma_file_case("smatr-negative-none-error", "references/r/rma/negative.dat", "x", "y", FALSE, 1.5, "error"),
  rma_file_case("smatr-three-none-error", "references/r/rma/three.dat", "x", "y", FALSE, 1, "error"),
  rma_file_case("smatr-dielasma-L1-log10-drop", "benchmarks/past/legacy-data/dielasma.dat", "L1/X1", "L1/X2", TRUE, 1, "drop_pairs"),
  rma_file_case("smatr-dielasma-L2-none-drop", "benchmarks/past/legacy-data/dielasma.dat", "L2/X1", "L2/X2", FALSE, 1, "drop_pairs"),
  rma_file_case("smatr-dielasma-L3-log10-drop", "benchmarks/past/legacy-data/dielasma.dat", "L3/X1", "L3/X2", TRUE, 1, "drop_pairs"),
  rma_file_case("smatr-limpets-log10-error", "analyses/fossil-limpets/measurements.tsv", "Length_Caliper_mm",
                "Width_Caliper_mm", TRUE, 1, "error", reader = "tsv"),
  rma_case("smatr-inline-log10-drop", list(step("r", "rma", x = vec(inline_x), y = vec(inline_y), transform = "log10",
                                                missing = "drop_pairs", confidence = 0.95, null_magnitude = 1)),
           inline_x, inline_y, TRUE, 1, "drop_pairs")
)
write_oracle(file.path(out_dir, "rma.r.json"), rma_cases, c("smatr"), generator, operation = "rma",
             note = "smatr::sma(y ~ x, slope.test = k sign(r)) slope, elevation, interval and slope-test p; direction p from base R pt()")

# ---------------------------------------------------------------------------------------------------------------------
# rma_paired: base R and smatr refit every replicate from the exported PCG64 resample indices.
paired <- fromJSON("references/r/univariate/rma_paired_indices.json", simplifyVector = TRUE)
index <- paired$index + 1L
base_slope <- function(x, y) sign(cov(x, y)) * sd(y) / sd(x)
smatr_slope <- function(x, y) line.cis(y, x, method = "SMA")[2, 1]
order_band <- function(d, q, replicates) {
  low <- qbinom(0.005, replicates, q); high <- qbinom(0.995, replicates, q) + 1
  s <- sort(d)
  list(order = c(low, high), band = c(if (low > 0) s[low] else NA, if (high <= replicates) s[high] else NA))
}
paired_case <- function(id, log, missing, extra_rows) {
  tab <- paired$table
  cols <- c("L", "W", "L2", "W2")
  values <- lapply(cols, function(name) tab[[name]])
  names(values) <- cols
  inputs <- values
  ids <- tab$sample_id
  if (extra_rows) {
    for (name in cols) inputs[[name]] <- c(inputs[[name]], paired$missing_rows[[name]])
    ids <- c(ids, paired$missing_rows$sample_id)
  }
  f <- if (log) log10 else identity
  a_x <- f(values$L); a_y <- f(values$W); b_x <- f(values$L2); b_y <- f(values$W2)
  reps <- nrow(index)
  sa <- sb <- numeric(reps)
  for (r in seq_len(reps)) {
    i <- index[r, ]
    sa[r] <- smatr_slope(a_x[i], a_y[i]); sb[r] <- smatr_slope(b_x[i], b_y[i])
    stopifnot(abs(sa[r] - base_slope(a_x[i], a_y[i])) <= 1e-12 * abs(sa[r]),
              abs(sb[r] - base_slope(b_x[i], b_y[i])) <= 1e-12 * abs(sb[r]))
  }
  d <- sb - sa
  conf <- 0.95
  qs <- c((1 - conf) / 2, (1 + conf) / 2)
  bands <- lapply(qs, function(q) order_band(d, q, reps))
  lower <- bands[[1]]$band; upper <- bands[[2]]$band
  resolution <- if (any(is.na(c(lower, upper)))) "monte_carlo_unresolved" else
    if (lower[1] > 0 || upper[2] < 0) "zero_excluded" else
    if (lower[2] <= 0 && 0 <= upper[1]) "zero_included" else "monte_carlo_unresolved"
  steps <- list(step("r", "rma_paired", a_x = vec(inputs$L), a_y = vec(inputs$W), b_x = vec(inputs$L2),
                     b_y = vec(inputs$W2), sample_ids = I(ids), transform = if (log) "log10" else "none",
                     missing = missing, replicates = reps, confidence = conf, seed = paired$seed))
  why <- "smatr line.cis refits on the same rows; summation order"
  ex <- list(
    expect("r.n", length(a_x), 0, 0, "count", compare = "exact"),
    expect("r.difference", smatr_slope(b_x, b_y) - smatr_slope(a_x, a_y), 1e-11, 1e-14, why),
    expect("r.bootstrap.slope_a", vec(sa), 1e-11, 0, why),
    expect("r.bootstrap.slope_b", vec(sb), 1e-11, 0, why),
    expect("r.bootstrap.difference", vec(d), 1e-9, 1e-13, "difference of two slopes near 1; summation order"),
    expect("r.bootstrap.interval", vec(quantile(d, qs, type = 7, names = FALSE)), 1e-9, 1e-13,
           "R quantile type 7 equals numpy 'linear'; summation order"),
    expect("r.bootstrap.standard_error", sd(d), 1e-9, 0, "summation order"),
    expect("r.bootstrap.endpoint_bands.0.order_statistics", I(bands[[1]]$order), 0, 0, "integer order statistics", compare = "exact"),
    expect("r.bootstrap.endpoint_bands.1.order_statistics", I(bands[[2]]$order), 0, 0, "integer order statistics", compare = "exact"),
    expect("r.bootstrap.resolution", resolution, 0, 0, "category", compare = "exact"))
  case(id, steps, ex, operation = "rma_paired")
}
paired_cases <- list(paired_case("base-and-smatr-replicates-log10-error", TRUE, "error", FALSE),
                     paired_case("base-and-smatr-replicates-none-drop", FALSE, "drop_pairs", TRUE))
write_oracle(file.path(out_dir, "rma_paired.r.json"), paired_cases, c("smatr"), generator, operation = "rma_paired",
             note = paste("Replicate slopes refitted by smatr::line.cis (and checked against a base-R closed form) on the",
                          "resample rows exported by references/r/univariate/rma_paired_indices.py; percentile interval by",
                          "quantile(type = 7), endpoint bands by qbinom. Shares only the index stream with palaeokit."))

# ---------------------------------------------------------------------------------------------------------------------
# ols: stats::lm
set.seed(20261205)
ox <- round(runif(14, 1, 20), 2)
oy <- round(3 + 0.8 * ox + rnorm(14, 0, 1.5), 2)
ols_case <- function(id, x, y, log, missing) {
  keep <- complete.cases(x, y)
  ax <- if (log) log10(x[keep]) else x[keep]; ay <- if (log) log10(y[keep]) else y[keep]
  fit <- lm(ay ~ ax); s <- summary(fit); co <- s$coefficients; ci <- confint(fit, level = 0.95)
  why <- "QR (lm) against centred sums of squares; double precision"
  steps <- list(step("r", "ols", x = vec(x), y = vec(y), transform = if (log) "log10" else "none", missing = missing,
                     confidence = 0.95))
  case(id, steps, list(
    expect("r.slope", co[2, 1], 1e-10, 0, why), expect("r.intercept", co[1, 1], 1e-10, 1e-12, why),
    expect("r.slope_se", co[2, 2], 1e-9, 0, why), expect("r.intercept_se", co[1, 2], 1e-9, 0, why),
    expect("r.slope_interval", vec(ci[2, ]), 1e-9, 1e-12, why), expect("r.intercept_interval", vec(ci[1, ]), 1e-9, 1e-12, why),
    expect("r.slope_test.t", co[2, 3], 1e-9, 0, why), expect("r.slope_test.p_value", co[2, 4], 1e-8, 1e-300, why),
    expect("r.intercept_test.t", co[1, 3], 1e-9, 1e-12, why),
    expect("r.r_squared", s$r.squared, 1e-10, 0, why), expect("r.adj_r_squared", s$adj.r.squared, 1e-10, 0, why),
    expect("r.residual_se", s$sigma, 1e-10, 0, why),
    expect("r.pairs.residual", vec(residuals(fit)), 1e-8, 1e-10, why)), operation = "ols")
}
ox_missing <- ox; ox_missing[c(3, 9)] <- NA
write_oracle(file.path(out_dir, "ols.r.json"), list(
  ols_case("lm-none-error", ox, oy, FALSE, "error"),
  ols_case("lm-log10-drop", ox_missing, oy, TRUE, "drop_pairs")), character(0), generator, operation = "ols",
  note = "stats::lm with summary.lm and confint")

# ---------------------------------------------------------------------------------------------------------------------
# major_axis: smatr::sma(method = "MA") and slope.test
ma_case <- function(id, x, y, log, missing, k, shape = "bounded") {
  keep <- complete.cases(x, y)
  ax <- if (log) log10(x[keep]) else x[keep]; ay <- if (log) log10(y[keep]) else y[keep]
  fit <- suppressWarnings(sma(ay ~ ax, method = "MA", slope.test = k))
  co <- fit$coef[[1]]; st <- fit$slopetest[[1]]
  why <- "smatr and palaeokit sum moments in different orders"
  ex <- list(expect("r.slope", co[2, 1], 1e-10, 0, why), expect("r.intercept", co[1, 1], 1e-10, 1e-12, why),
             expect("r.interval_shape", shape, 0, 0, "category", compare = "exact"),
             expect("r.intercept_interval", vec(c(co[1, 2], co[1, 3])), 1e-9, 1e-12, why),
             expect("r.slope_test.F", st$F, 1e-9, 1e-14, why), expect("r.slope_test.p_value", st$p, 1e-9, 1e-12, P_REASON))
  if (shape == "bounded") ex[[length(ex) + 1]] <- expect("r.slope_interval", vec(c(co[2, 2], co[2, 3])), 1e-9, 0, why)
  if (shape == "through_vertical") ex[[length(ex) + 1]] <- expect("r.slope_bounds", vec(sort(c(co[2, 2], co[2, 3]))), 1e-9, 0, why)
  steps <- list(step("r", "major_axis", x = vec(x), y = vec(y), transform = if (log) "log10" else "none", missing = missing,
                     confidence = 0.95, null_slope = k))
  case(id, steps, ex, operation = "major_axis")
}
mx <- round(runif(16, 2, 30), 2)
my <- round(mx * 1.15 + rnorm(16, 0, 2.5), 2)
nx <- c(1.2, 2.9, 4.1, 5.5, 6.0, 7.8, 9.1, 10.4)
ny <- c(9.8, 9.1, 8.3, 6.0, 6.4, 4.1, 3.5, 1.9)
vx <- c(1.0, 1.3, 1.1, 1.6, 1.2)   # weak correlation, larger spread in y: the interval passes through the vertical
vy <- c(2.0, 6.5, 1.0, 4.5, 7.0)
v <- var(cbind(vy, vx)) * 4; Q <- qf(0.95, 1, 3) * (v[1, 1] * v[2, 2] - v[1, 2]^2) / 3
stopifnot(Q > v[1, 2]^2, v[1, 1] > v[2, 2], (v[1, 1] - v[2, 2])^2 + 4 * v[1, 2]^2 - 4 * Q >= 0)
mx_missing <- mx; my_missing <- my; my_missing[5] <- NA
write_oracle(file.path(out_dir, "major_axis.r.json"), list(
  ma_case("smatr-ma-none-error", mx, my, FALSE, "error", 1),
  ma_case("smatr-ma-log10-drop", mx_missing, my_missing, TRUE, "drop_pairs", 1),
  ma_case("smatr-ma-negative", nx, ny, FALSE, "error", -1),
  ma_case("smatr-ma-through-vertical", vx, vy, FALSE, "error", 1, shape = "through_vertical")),
  c("smatr"), generator, operation = "major_axis",
  note = "smatr::sma(method = 'MA', slope.test = k): coefficients and intervals from line.cis, test from slope.test")

# ---------------------------------------------------------------------------------------------------------------------
# rma_groups: smatr slope.com / elev.com with convergence tolerances tightened, checked against sma() output.
tighten <- function(f, from, to) {
  text <- deparse(f)
  stopifnot(any(grepl(from, text, fixed = TRUE)))
  g <- eval(parse(text = gsub(from, to, text, fixed = TRUE)))
  environment(g) <- environment(f)
  g
}
tight_env <- new.env(parent = asNamespace("smatr"))
assign("b.com.est", tighten(smatr:::b.com.est, "10^(-6)", "10^(-13)"), tight_env)
assign("com.ci", tighten(smatr:::com.ci, "tol = 1e-04", "tol = 1e-13"), tight_env)
slope_com_tight <- smatr::slope.com; environment(slope_com_tight) <- tight_env
assign("slope.com", slope_com_tight, tight_env)
elev_com_tight <- smatr::elev.com; environment(elev_com_tight) <- tight_env
groups_case <- function(id, x, y, g, method, log, missing) {
  keep <- complete.cases(x, y)
  ax <- if (log) log10(x[keep]) else x[keep]; ay <- if (log) log10(y[keep]) else y[keep]; gg <- g[keep]
  m <- if (method == "rma") "SMA" else "MA"
  sc <- slope_com_tight(ay, ax, gg, method = m, alpha = 0.05)
  ec <- elev_com_tight(ay, ax, gg, method = m, alpha = 0.05)
  loose <- sma(ay ~ ax * gg, method = m)
  stopifnot(abs(loose$commoncoef$b - sc$b) < 1e-4, abs(loose$commoncoef$LR - sc$LR) < 1e-4)
  loose_e <- sma(ay ~ ax + gg, method = m, type = "elevation")
  stopifnot(abs(loose_e$gtr$stat - ec$stat) < 1e-3 * max(1, ec$stat))
  summ <- loose$groupsummary
  why <- "smatr internals with convergence tightened to 1e-13; summation order"
  steps <- list(step("r", "rma_groups", x = vec(x), y = vec(y), groups = labels_of(g), method = method,
                     transform = if (log) "log10" else "none", missing = missing, confidence = 0.95))
  case(id, steps, list(
    expect("r.groups.slope", vec(summ$Slope), 1e-10, 0, "smatr groupsummary; summation order"),
    expect("r.groups.slope_lower", vec(summ$Slope_lowCI), 1e-9, 0, "smatr groupsummary; summation order"),
    expect("r.groups.slope_upper", vec(summ$Slope_highCI), 1e-9, 0, "smatr groupsummary; summation order"),
    expect("r.slope_test.statistic", sc$LR, 1e-8, 1e-12, why),
    expect("r.slope_test.p_value", sc$p, 1e-8, 1e-12, P_REASON),
    expect("r.common_slope.estimate", sc$b, 1e-10, 0, why),
    expect("r.common_slope.variance", sc$varb, 1e-8, 0, why),
    expect("r.common_slope.interval", vec(sc$ci), 1e-9, 0, why),
    expect("r.elevation_test.statistic", as.numeric(ec$stat), 1e-8, 1e-12, why),
    expect("r.elevation_test.p_value", as.numeric(ec$p), 1e-8, 1e-12, P_REASON),
    expect("r.elevation_test.common_elevation", as.numeric(ec$a), 1e-9, 1e-12, why),
    expect("r.elevation_test.interval", vec(ec$ci), 1e-9, 1e-12, why),
    expect("r.groups.elevation", vec(ec$as[, 1]), 1e-9, 1e-12, why),
    expect("r.groups.elevation_lower", vec(ec$as[, 2]), 1e-9, 1e-12, why),
    expect("r.groups.elevation_upper", vec(ec$as[, 3]), 1e-9, 1e-12, why)), operation = "rma_groups")
}
gn <- c(9, 11, 8)
gx <- round(exp(runif(sum(gn), log(3), log(40))), 2)
gl <- rep(c("a", "b", "c"), gn)
gslope <- c(a = 0.92, b = 1.0, c = 1.12); gelev <- c(a = 0.10, b = 0.18, c = 0.02)
gy <- round(10^(gelev[gl] + gslope[gl] * log10(gx) + rnorm(sum(gn), 0, 0.04)), 2)
gx_missing <- gx; gx_missing[c(4, 15)] <- NA
write_oracle(file.path(out_dir, "rma_groups.r.json"), list(
  groups_case("smatr-sma-log10-error", gx, gy, gl, "rma", TRUE, "error"),
  groups_case("smatr-ma-log10-drop", gx_missing, gy, gl, "major_axis", TRUE, "drop_pairs"),
  groups_case("smatr-sma-none-drop", gx_missing, gy, gl, "rma", FALSE, "drop_pairs"),
  groups_case("smatr-ma-none-error", gx, gy, gl, "major_axis", FALSE, "error")),
  c("smatr"), generator, operation = "rma_groups",
  note = paste("smatr 3.5.2 slope.com and elev.com evaluated with b.com.est's stopping rule tightened from 1e-6 to 1e-13 and",
               "com.ci's uniroot tolerance from 1e-4 to 1e-13 (the same equations, converged); each case is also checked",
               "against stock sma(y ~ x * g) to 1e-4 in the common slope and LR, and sma(y ~ x + g, type = 'elevation') to",
               "1e-3 relative in the Wald statistic. Per-group slopes from sma()$groupsummary."))

# ---------------------------------------------------------------------------------------------------------------------
# t_test: stats::t.test, shapiro.test, var.test
tx <- round(rnorm(12, 10, 2), 2)
ty <- round(rnorm(9, 12, 3.5), 2)
t_case <- function(id, variance, alternative) {
  r_alt <- c(two_sided = "two.sided", less = "less", greater = "greater")[[alternative]]
  tt <- t.test(tx, ty, var.equal = variance == "student", alternative = r_alt, conf.level = 0.95)
  why <- "base R and palaeokit use the same closed form; double precision"
  finite <- which(is.finite(tt$conf.int)) - 1
  ex <- list(expect("r.statistic", unname(tt$statistic), 1e-12, 0, why), expect("r.df", unname(tt$parameter), 1e-12, 0, why),
             expect("r.p_value", tt$p.value, 1e-10, 0, "pt() and scipy t distribution agree to ~1e-12 relative"),
             expect("r.mean_difference", unname(tt$estimate[1] - tt$estimate[2]), 1e-12, 1e-14, why),
             expect("r.checks.normality.0.W", unname(shapiro.test(tx)$statistic), 1e-9, 0,
                    "both use Royston's AS R94 algorithm"),
             expect("r.checks.normality.1.p_value", shapiro.test(ty)$p.value, 1e-10, 0, "both use Royston's AS R94 algorithm"),
             expect("r.checks.variance_ratio.ratio", unname(var.test(tx, ty)$statistic), 1e-12, 0, why),
             expect("r.checks.variance_ratio.p_value", var.test(tx, ty)$p.value, 1e-10, 0, "pf() against scipy"))
  for (k in finite) ex[[length(ex) + 1]] <- expect(paste0("r.interval.", k), tt$conf.int[k + 1], 1e-11, 1e-13, why)
  case(id, list(step("r", "t_test", x = vec(tx), y = vec(ty), variance = variance, alternative = alternative,
                     confidence = 0.95)), ex, operation = "t_test")
}
write_oracle(file.path(out_dir, "t_test.r.json"), list(
  t_case("t.test-welch-two_sided", "welch", "two_sided"), t_case("t.test-student-two_sided", "student", "two_sided"),
  t_case("t.test-welch-less", "welch", "less"), t_case("t.test-student-greater", "student", "greater")),
  character(0), generator, operation = "t_test", note = "stats::t.test, shapiro.test and var.test")

# ---------------------------------------------------------------------------------------------------------------------
# mann_whitney: stats::wilcox.test with exact and correct set explicitly
wx <- c(1.83, 0.50, 1.62, 2.48, 1.68, 1.88, 1.55, 3.06)
wy <- c(2.94, 2.38, 3.95, 1.93, 2.64, 3.21, 2.09, 4.12, 2.71, 3.33)
stopifnot(!anyDuplicated(c(wx, wy)))
kx <- c(3, 5, 5, 6, 7, 7, 8, 9, 4, 6, 6)
ky <- c(6, 7, 8, 8, 9, 10, 10, 11, 7, 12, 9, 8, 13)
mw_case <- function(id, x, y, method, alternative, correct) {
  r_alt <- c(two_sided = "two.sided", less = "less", greater = "greater")[[alternative]]
  w <- suppressWarnings(wilcox.test(x, y, alternative = r_alt, exact = method == "exact", correct = correct))
  args <- list(x = vec(x), y = vec(y), alternative = alternative, method = method, correct = correct)
  case(id, list(do.call(step, c(list("r", "mann_whitney"), args))), list(
    expect("r.statistic", unname(w$statistic), 0, 0, "rank sums of mid-ranks", compare = "exact"),
    expect("r.p_value", w$p.value, 1e-10, 0, "R cwilcox (Loeffler 1983 formula) normalised in floating point against palaeokit exact integer counts"),
    expect("r.method", method, 0, 0, "label", compare = "exact")), operation = "mann_whitney")
}
mw_auto <- wilcox.test(wx, wy, exact = TRUE)
write_oracle(file.path(out_dir, "mann_whitney.r.json"), list(
  mw_case("wilcox-exact-two_sided", wx, wy, "exact", "two_sided", TRUE),
  mw_case("wilcox-exact-less", wx, wy, "exact", "less", TRUE),
  mw_case("wilcox-exact-greater", wy, wx, "exact", "greater", TRUE),
  mw_case("wilcox-normal-ties-corrected", kx, ky, "normal", "two_sided", TRUE),
  mw_case("wilcox-normal-ties-uncorrected-less", kx, ky, "normal", "less", FALSE),
  mw_case("wilcox-normal-no-ties-greater", wy, wx, "normal", "greater", TRUE),
  case("wilcox-auto-is-exact", list(step("r", "mann_whitney", x = vec(wx), y = vec(wy), alternative = "two_sided", method = "auto")),
       list(expect("r.p_value", mw_auto$p.value, 1e-10, 0, "R cwilcox (Loeffler 1983 formula) normalised in floating point"),
            expect("r.method", "exact", 0, 0, "R uses exact when n < 50 without ties", compare = "exact")), operation = "mann_whitney")),
  character(0), generator, operation = "mann_whitney", note = "stats::wilcox.test(exact = , correct = ) set explicitly")

# ---------------------------------------------------------------------------------------------------------------------
# kruskal_wallis: stats::kruskal.test and dunn.test(altp = TRUE); Holm from p.adjust (see the conventions ledger)
kv <- c(4.2, 5.1, 3.9, 4.8, 5.1, 4.4, 6.0, 5.8, 6.3, 5.1, 7.0, 6.6, 3.1, 3.5, 4.0, 3.9, 2.8, 4.4, 3.3)
kg <- c(rep("a", 6), rep("b", 6), rep("c", 7))
kw_case <- function(id, adjust) {
  k <- kruskal.test(kv, factor(kg))
  invisible(capture.output(d <- dunn.test(kv, kg, method = "none", altp = TRUE, kw = FALSE, table = FALSE, list = FALSE)))
  lv <- sort(unique(kg))
  ordered <- sapply(seq_len(length(lv) - 1), function(i) sapply((i + 1):length(lv), function(j) c(i, j)), simplify = FALSE)
  pair_list <- do.call(cbind, ordered)
  z <- p <- numeric(ncol(pair_list))
  for (c in seq_len(ncol(pair_list))) {
    a <- lv[pair_list[1, c]]; b <- lv[pair_list[2, c]]
    hit <- which(d$comparisons == paste(a, "-", b))
    z[c] <- -d$Z[hit]; p[c] <- d$altP[hit]
  }
  adjusted <- p.adjust(p, method = adjust)
  if (adjust == "holm") {
    invisible(capture.output(dh <- dunn.test(kv, kg, method = "holm", altp = TRUE, kw = FALSE, table = FALSE, list = FALSE)))
    cat("dunn.test holm altP.adjusted:", format(dh$altP.adjusted, digits = 6), "\n")
    cat("p.adjust holm on altP:       ", format(p.adjust(dh$altP, "holm"), digits = 6), "\n")
    demo_v <- c(2.1, 2.5, 1.9, 3.2, 3.6, 3.0, 4.1, 4.4, 4.0, 1.0); demo_g <- c(rep(c("a", "b", "c"), each = 3), "a")
    invisible(capture.output(dd <- dunn.test(demo_v, demo_g, method = "holm", altp = TRUE, kw = FALSE, table = FALSE, list = FALSE)))
    cat("ledger example altP:", format(dd$altP, digits = 4), "| dunn.test holm:", format(dd$altP.adjusted, digits = 4),
        "| p.adjust holm:", format(p.adjust(dd$altP, "holm"), digits = 4), "\n")
  }
  case(id, list(step("r", "kruskal_wallis", x = vec(kv), groups = labels_of(kg), adjust = adjust)), list(
    expect("r.statistic", unname(k$statistic), 1e-12, 0, "same closed form with mid-ranks"),
    expect("r.df", unname(k$parameter), 0, 0, "integer", compare = "exact"),
    expect("r.p_value", k$p.value, 1e-10, 0, "pchisq() against scipy"),
    expect("r.posthoc.z", vec(z), 1e-12, 0, "dunn.test Z with pair 'b - a' = -Z('a - b')"),
    expect("r.posthoc.p_value", vec(p), 1e-10, 0, "dunn.test altP (two-sided)"),
    expect("r.posthoc.p_adjusted", vec(adjusted), 1e-10, 0, "R p.adjust on dunn.test altP")), operation = "kruskal_wallis")
}
write_oracle(file.path(out_dir, "kruskal_wallis.r.json"), list(
  kw_case("kruskal-dunn-holm", "holm"), kw_case("kruskal-dunn-bonferroni", "bonferroni"), kw_case("kruskal-dunn-none", "none")),
  c("dunn.test"), generator, operation = "kruskal_wallis",
  note = paste("stats::kruskal.test; dunn.test(altp = TRUE) Z and two-sided p; adjusted p from p.adjust because dunn.test's",
               "Holm column is not monotone (it omits the running maximum)"))

# ---------------------------------------------------------------------------------------------------------------------
# anova: stats::aov, TukeyHSD, bartlett.test, a base-R Brown-Forsythe Levene, shapiro.test on residuals
av <- round(c(rnorm(5, 10, 1.2), rnorm(7, 11.5, 1.2), rnorm(6, 10.8, 1.5), rnorm(8, 12.6, 1.1)), 2)
ag <- rep(c("d", "a", "c", "b"), c(5, 7, 6, 8))
af <- factor(ag)
fit <- aov(av ~ af)
tab <- summary(fit)[[1]]
tk <- TukeyHSD(fit, conf.level = 0.95)$af
k <- nlevels(af); dfw <- df.residual(fit); mse <- tab[2, 3]
q_tight <- uniroot(function(q) ptukey(q, k, dfw) - 0.95, c(1, 10), tol = 1e-14)$root
stopifnot(abs(q_tight - qtukey(0.95, k, dfw)) < 1e-4)
lv <- levels(af); nn <- as.numeric(table(af)); means <- tapply(av, af, mean)
pairs <- do.call(rbind, lapply(1:(k - 1), function(i) t(sapply((i + 1):k, function(j) c(i, j)))))
diffs <- means[pairs[, 2]] - means[pairs[, 1]]
se <- sqrt(mse / 2 * (1 / nn[pairs[, 1]] + 1 / nn[pairs[, 2]]))
stopifnot(all(abs(unname(diffs) - tk[, "diff"]) < 1e-12), all(abs(tk[, "lwr"] - (diffs - q_tight * se)) < 1e-6))
dev <- abs(av - ave(av, af, FUN = median))
lev <- anova(lm(dev ~ af))
bt <- bartlett.test(av, af)
res_sw <- shapiro.test(residuals(fit))
write_oracle(file.path(out_dir, "anova.r.json"), list(
  case("aov-tukey", list(step("r", "anova", x = vec(av), groups = labels_of(ag), confidence = 0.95)), list(
    expect("r.statistic", tab[1, 4], 1e-11, 0, "sums of squares; double precision"),
    expect("r.df", I(c(tab[1, 1], tab[2, 1])), 0, 0, "integers", compare = "exact"),
    expect("r.p_value", tab[1, 5], 1e-10, 0, "pf() against scipy"),
    expect("r.sums_of_squares.between", tab[1, 2], 1e-11, 0, "double precision"),
    expect("r.sums_of_squares.within", tab[2, 2], 1e-11, 0, "double precision"),
    expect("r.mean_square_error", mse, 1e-11, 0, "double precision"),
    expect("r.tukey.diff", vec(tk[, "diff"]), 1e-12, 1e-14, "TukeyHSD; double precision"),
    expect("r.tukey.p_adjusted", vec(tk[, "p adj"]), 1e-8, 1e-12,
           "R ptukey (16-point Legendre quadrature, ?Tukey) against scipy studentized_range; measured agreement ~1e-10"),
    expect("r.tukey.lower", vec(diffs - q_tight * se), 1e-8, 1e-12,
           "TukeyHSD form with the quantile re-solved by uniroot on ptukey to 1e-14 (?Tukey: qtukey accurate to the 4th decimal)"),
    expect("r.tukey.upper", vec(diffs + q_tight * se), 1e-8, 1e-12,
           "TukeyHSD form with the quantile re-solved by uniroot on ptukey to 1e-14 (?Tukey: qtukey accurate to the 4th decimal)"),
    expect("r.checks.levene.statistic", lev[1, 4], 1e-11, 0, "anova(lm(|x - group median| ~ g)); double precision"),
    expect("r.checks.levene.p_value", lev[1, 5], 1e-10, 0, "pf() against scipy"),
    expect("r.checks.bartlett.statistic", unname(bt$statistic), 1e-11, 0, "same closed form"),
    expect("r.checks.bartlett.p_value", bt$p.value, 1e-10, 0, "pchisq() against scipy"),
    expect("r.checks.residual_normality.W", unname(res_sw$statistic), 1e-9, 0, "both use Royston's AS R94 algorithm; SciPy 1.17 and 1.18 differ from each other at about 1e-10")),
    operation = "anova")),
  character(0), generator, operation = "anova",
  note = "stats::aov, TukeyHSD (interval quantile re-solved tightly), bartlett.test, Brown-Forsythe Levene in base R, shapiro.test")

# ---------------------------------------------------------------------------------------------------------------------
# permutation_test: exact enumeration of every split with combn (written independently of palaeokit)
px <- c(12.1, 14.3, 11.8, 15.0, 13.6)
py <- c(15.9, 17.2, 14.8, 16.4, 18.1, 15.2)
perm_case <- function(id, statistic, alternative) {
  pooled <- c(px, py); n <- length(pooled); nx <- length(px)
  loc <- if (statistic == "mean_difference") mean else median
  obs <- loc(px) - loc(py)
  splits <- combn(n, nx)
  null <- apply(splits, 2, function(i) loc(pooled[i]) - loc(pooled[-i]))
  tol <- 1e-9 * max(1, abs(obs))
  hit <- switch(alternative, two_sided = abs(null) >= abs(obs) - tol, less = null <= obs + tol, greater = null >= obs - tol)
  case(id, list(step("r", "permutation_test", x = vec(px), y = vec(py), statistic = statistic, alternative = alternative,
                     permutations = 9999, seed = 1)), list(
    expect("r.statistic", obs, 1e-12, 1e-14, "double precision"),
    expect("r.p_value", sum(hit) / ncol(splits), 0, 0, "exact enumeration: a ratio of integer counts", compare = "exact"),
    expect("r.permutations", ncol(splits), 0, 0, "choose(11, 5)", compare = "exact"),
    expect("r.exact", TRUE, 0, 0, "enumerated", compare = "exact")), operation = "permutation_test")
}
write_r_reference(file.path(out_dir, "permutation_test.derivation.r.json"), list(
  perm_case("enumerate-mean-two_sided", "mean_difference", "two_sided"),
  perm_case("enumerate-mean-less", "mean_difference", "less"),
  perm_case("enumerate-median-greater", "median_difference", "greater"),
  perm_case("enumerate-median-two_sided", "median_difference", "two_sided")),
  note = paste("Exact enumeration of all choose(11, 5) = 462 splits with combn in R, written independently of palaeokit;",
               "'as extreme' uses the same 1e-9 relative tolerance stated in the convention"), operation = "permutation_test")
