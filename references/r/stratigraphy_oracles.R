# Stratigraphy, ranges and time series against divDyn, lomb, Kendall and base R (stats).
# Run from the repository root: Rscript references/r/stratigraphy_oracles.R
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages({library(divDyn); library(lomb); library(Kendall)})
generator <- "references/r/stratigraphy_oracles.R"
finite_or_na <- function(x) { x <- as.numeric(x); x[!is.finite(x)] <- NA; I(x) }
zero_na <- function(x) { x <- as.numeric(x); x[is.na(x)] <- 0; I(x) }

# ---------------------------------------------------------------------------------------------------------------------
# Ranges and turnover: an 8-bin x 10-taxon incidence table in time order (row 1 oldest) with gaps, part-timers,
# gap-fillers and single-bin taxa.
m <- matrix(c(
  1, 1, 0, 0, 1, 0, 0, 0, 1, 0,
  1, 1, 1, 0, 0, 0, 0, 0, 1, 0,
  1, 0, 1, 1, 1, 0, 0, 1, 0, 0,
  1, 1, 0, 1, 0, 1, 0, 0, 1, 1,
  0, 1, 1, 1, 1, 0, 1, 0, 0, 1,
  1, 1, 1, 0, 1, 0, 0, 0, 1, 1,
  1, 0, 1, 1, 0, 0, 1, 0, 0, 1,
  0, 1, 1, 1, 1, 0, 1, 0, 1, 0), nrow = 8, byrow = TRUE,
  dimnames = list(paste0("b", 1:8), paste0("g", 1:10)))
# Specimen counts with the same incidence, to show counts reduce to presence.
k <- m * matrix(c(3, 1, 7, 2, 5, 1, 4, 9, 2, 6), nrow = 8, ncol = 10, byrow = TRUE)
long <- function(mat, bins) do.call(rbind, lapply(seq_len(nrow(mat)), function(i)
  data.frame(bin = bins[i], genus = colnames(mat)[mat[i, ] > 0])))

# Case A: table oldest first, positions are bin numbers running forward in time (older = "smaller").
# Case B: the same table youngest first, positions are ages in Myr before present (older = "larger"), checked
# against divDyn(revtime = TRUE) on bin numbers that increase with age.
ages_b <- c(10, 20, 30, 40, 50, 60, 70, 80)
mb <- m[nrow(m):1, ]
dd_a <- divDyn(long(m, 1:8), tax = "genus", bin = "bin")
dd_b <- divDyn(long(mb, 1:8), tax = "genus", bin = "bin", revtime = TRUE)
dd_b <- dd_b[order(dd_b$bin), ]  # revtime returns rows in time order; put them back in table (bin) order
stopifnot(all(dd_b$divRT == rev(dd_a$divRT), na.rm = TRUE))
designs <- list(
  list(id = "forward-bins", mat = m, positions = 1:8, older = "smaller", dd = dd_a, op = "occurrences"),
  list(id = "ages-youngest-first", mat = mb, positions = ages_b, older = "larger", dd = dd_b, op = "occurrences"),
  list(id = "counts-forward-bins", mat = k, positions = 1:8, older = "smaller", dd = dd_a, op = "counts"))
table_step <- function(d) {
  values <- if (d$op == "counts") d$mat else (d$mat > 0) * 1
  step("o", d$op, x = rows(values), samples = rownames(d$mat), taxa = colnames(d$mat), positions = vec(d$positions))
}
rates <- list(foote = c("oriPC", "extPC"), three_timer = c("ori3t", "ext3t"), gap_filler = c("oriGF", "extGF"))
for (dd in list(dd_a, dd_b)) for (column in unlist(rates)) stopifnot(all(is.finite(dd[[column]][!is.na(dd[[column]])])))
tcases <- list()
for (d in designs) for (method in names(rates)) {
  args <- list("r", "turnover", x = "@o", method = method, older = d$older)
  if (method == "three_timer") args$correction <- "none"
  tcases[[length(tcases) + 1]] <- case(paste0("divDyn-", method, "-", d$id),
    list(table_step(d), do.call(step, args)),
    list(expect("r.table.origination", finite_or_na(d$dd[[rates[[method]][1]]]), reason = "logarithms of small-integer ratios"),
         expect("r.table.extinction", finite_or_na(d$dd[[rates[[method]][2]]]), reason = "logarithms of small-integer ratios")),
    operation = "turnover")
}
write_oracle("oracles/stratigraphy/turnover.r.json", tcases, c("divDyn"), generator,
             note = paste("divDyn::divDyn columns oriPC/extPC, ori3t/ext3t, oriGF/extGF; the generator asserts that every",
                          "non-NA divDyn rate is finite, so null marks only divDyn's NA, which palaeokit reports as NaN"))

rcases <- list()
for (d in designs) {
  dd <- d$dd
  rcases[[length(rcases) + 1]] <- case(paste0("divDyn-range-through-", d$id),
    list(table_step(d), step("r", "range_through_diversity", x = "@o", older = d$older)),
    list(expect("r.table.sampled", vec(dd$divSIB), rtol = 0, reason = "integer counts"),
         expect("r.table.range_through", vec(dd$divRT), rtol = 0, reason = "integer counts"),
         expect("r.table.singletons", vec(dd$tSing), rtol = 0, reason = "integer counts"),
         expect("r.table.first_appearances", I(as.numeric(zero_na(dd$tOri)) + dd$tSing), rtol = 0,
                reason = "integer counts; divDyn's NA at an edge bin is a category that is empty by definition"),
         expect("r.table.last_appearances", I(as.numeric(zero_na(dd$tExt)) + dd$tSing), rtol = 0,
                reason = "integer counts; divDyn's NA at an edge bin is a category that is empty by definition"),
         expect("r.table.through", zero_na(dd$tThrough), rtol = 0,
                reason = "integer counts; divDyn's NA at an edge bin is a category that is empty by definition")),
    operation = "range_through_diversity")
}
write_oracle("oracles/stratigraphy/range_through_diversity.r.json", rcases, c("divDyn"), generator,
             note = "divDyn::divDyn columns divSIB, divRT, tSing, tOri + tSing, tExt + tSing, tThrough")

fcases <- list()
for (d in designs[1:2]) {
  occ <- long(d$mat, d$positions)
  fl <- if (d$older == "smaller") fadlad(occ, tax = "genus", bin = "bin") else fadlad(occ, tax = "genus", age = "bin")
  fl <- fl[colnames(d$mat)[colSums(d$mat) > 0], ]
  fcases[[length(fcases) + 1]] <- case(paste0("divDyn-fadlad-", d$id),
    list(table_step(d), step("r", "ranges", x = "@o", older = d$older)),
    list(expect("r.ranges.first_appearance", vec(fl$FAD), rtol = 0, reason = "positions copied"),
         expect("r.ranges.last_appearance", vec(fl$LAD), rtol = 0, reason = "positions copied"),
         expect("r.ranges.range_length", vec(abs(fl$duration)), rtol = 0, reason = "differences of small integers"),
         expect("r.ranges.horizons", vec(colSums(d$mat > 0)[rownames(fl)]), rtol = 0, reason = "integer counts")),
    operation = "ranges")
}
write_oracle("oracles/stratigraphy/ranges.r.json", fcases, c("divDyn"), generator,
             note = "divDyn::fadlad (bin = forward bin numbers; age = ages, larger is older); horizons from base colSums")

# ---------------------------------------------------------------------------------------------------------------------
# Lomb-Scargle periodogram against lomb::lsp (version recorded). lsp always subtracts the mean; the linear case feeds
# it lm residuals; detrend = "none" is checked by exact cases instead.
set.seed(20261205)
tu <- sort(round(runif(60, 0, 100), 3))
yu <- round(2 * sin(2 * pi * tu / 12.5) + 0.8 * cos(2 * pi * tu / 31) + 0.02 * tu + rnorm(60, 0, 0.7), 4)
noise <- round(rnorm(60), 4)
baluev_level <- function(fmax, times, alpha) uniroot(function(z) lomb:::pbaluev(z, fmax, times) - alpha,
                                                     c(1e-9, 1 - 1e-9), tol = 1e-15)$root
press_p <- function(peak, effm) -expm1(effm * log1p(-exp(-peak)))
# lomb 2.5.0's lsp sets tau = atan2(sum sin(w t), sum cos(w t)) / (2 w), with w where Scargle (1982) has 2 w, so for
# uneven times its power is not the least-squares periodogram. Power is therefore taken from an explicit least-squares
# fit of the detrended series on cos(w t) and sin(w t) (no intercept) on lsp's own grid; the grid, the false-alarm
# functions and the significance definitions are lsp's. The check below shows that lsp's loop with 2 w gives that fit.
ls_power <- function(y, times, freq, normalisation) {
  fitted_ss <- sapply(freq, function(f) { w <- 2 * pi * f; sum(fitted(lm(y ~ 0 + cos(w * times) + sin(w * times)))^2) })
  if (normalisation == "standard") fitted_ss / sum(y^2) else fitted_ss / (2 * var(y))
}
lsp_loop_2w <- function(y, times, freq) sapply(freq, function(f) {
  w <- 2 * pi * f; tau <- 0.5 * atan2(sum(sin(2 * w * times)), sum(cos(2 * w * times))) / w
  cs <- cos(w * (times - tau)); sn <- sin(w * (times - tau))
  (sum(y * cs))^2 / sum(cs^2) + (sum(y * sn))^2 / sum(sn^2)
})
check_y <- yu - mean(yu)
check_f <- lsp(yu, times = tu, plot = FALSE)$scanned
stopifnot(max(abs(lsp_loop_2w(check_y, tu, check_f) / sum(check_y^2) - ls_power(check_y, tu, check_f, "standard"))) < 1e-12)
stopifnot(max(abs(lsp(yu, times = tu, plot = FALSE)$power - ls_power(check_y, tu, check_f, "standard"))) > 1e-3)
lomb_case <- function(id, y, detrend, normalisation, ofac = 1, from = NULL, to = NULL, alpha = 0.01, via_data = FALSE,
                      p_from_lsp = FALSE) {
  input <- if (detrend == "linear") residuals(lm(y ~ tu)) else y - mean(y)
  s <- lsp(input, times = tu, from = from, to = to, ofac = ofac, alpha = alpha, normalize = normalisation, plot = FALSE)
  power <- ls_power(input, tu, s$scanned, normalisation)
  peak <- which.max(power)
  if (normalisation == "standard") {
    level <- baluev_level(max(s$scanned), tu, alpha)
    p <- lomb:::pbaluev(power[peak], max(s$scanned), tu)
  } else {
    effm <- 2 * s$n.out / ofac
    level <- -log(1 - (1 - alpha)^(1 / effm))
    p <- press_p(power[peak], effm)
    if (p_from_lsp) stopifnot(p > 0.02)
  }
  args <- list(detrend = detrend, normalisation = normalisation, oversampling = ofac, alpha = alpha)
  if (!is.null(from)) args$min_frequency <- from
  if (!is.null(to)) args$max_frequency <- to
  steps <- if (via_data) list(step("m", "measurements", x = rows(cbind(y)), variables = I("d18O"), positions = vec(tu)),
                              do.call(step, c(list("r", "lomb_scargle", x = "d18O", data = "@m"), args)))
           else list(do.call(step, c(list("r", "lomb_scargle", x = vec(y), t = vec(tu)), args)))
  case(paste0("lomb-", id), steps, list(
    expect("r.frequency", vec(s$scanned), rtol = 1e-13, reason = "grid from seq(); one rounding per step"),
    expect("r.power", vec(power), rtol = 1e-10, scale = "max",
           reason = "least-squares fit by QR (R) versus closed-form Scargle sums over 60 points"),
    expect("r.peak_frequency", unbox(s$scanned[peak]), rtol = 1e-13, reason = "grid value"),
    expect("r.peak_power", unbox(power[peak]), rtol = 1e-10, reason = "least-squares fit versus Scargle sums"),
    expect("r.p_value", unbox(p), rtol = 1e-7, reason = "false-alarm probability of a peak known to ~1e-9"),
    expect("r.significance_level", unbox(level), rtol = 1e-9, reason = "root of the false-alarm function to 1e-15")),
    operation = "lomb_scargle")
}
lcases <- list(
  lomb_case("standard-mean", yu, "mean", "standard"),
  lomb_case("standard-mean-data-ofac4", yu, "mean", "standard", ofac = 4, via_data = TRUE),
  lomb_case("press-mean-band", yu, "mean", "press", ofac = 2, from = 0.02, to = 0.2),
  lomb_case("standard-linear", yu, "linear", "standard"),
  lomb_case("press-linear", yu, "linear", "press"),
  lomb_case("press-noise", noise, "mean", "press", p_from_lsp = TRUE),
  lomb_case("standard-noise", noise, "mean", "standard", alpha = 0.05))
write_oracle("oracles/stratigraphy/lomb_scargle.r.json", lcases, c("lomb", "stats"), generator,
             note = paste("grid from lomb::lsp on 60 uneven times; power from an explicit least-squares fit in base R",
                          "(lsp's tau uses w for 2 w, see the generator); standard p-value lomb:::pbaluev of the peak and",
                          "significance level by uniroot on it (lsp's fibsearch is approximate); press p-value",
                          "1 - (1 - exp(-z))^M with lsp's M = 2 n.out / ofac (lsp switches to M exp(-z) below 0.01)"))

# ---------------------------------------------------------------------------------------------------------------------
# ACF and CCF against stats::acf and stats::ccf on evenly spaced series (positions every 2.5 cm).
set.seed(7)
ae <- round(as.numeric(arima.sim(list(ar = 0.6), n = 40)), 4)
be <- round(c(0, head(ae, -1)) * 0.8 + rnorm(40, 0, 0.5), 4)
pe <- seq(100, by = 2.5, length.out = 40)
a1 <- acf(ae, plot = FALSE)
a2 <- acf(ae, lag.max = 5, plot = FALSE)
c1 <- ccf(ae, be, plot = FALSE)
c2 <- ccf(ae, be, lag.max = 4, plot = FALSE)
acases <- list(
  case("stats-acf-default", list(step("m", "measurements", x = rows(cbind(ae)), variables = I("x"), positions = vec(pe)),
                                 step("r", "acf", x = "@m")),
       list(expect("r.lags", vec(a1$lag), rtol = 0, reason = "integers"),
            expect("r.acf", vec(a1$acf), rtol = 1e-12, atol = 1e-15, reason = "double-precision sums"),
            expect("r.band", unbox(qnorm(0.975) / sqrt(40)), reason = "stats::plot.acf white-noise band"),
            expect("r.lag_positions", vec(2.5 * a1$lag), reason = "lags times the 2.5 cm step")), operation = "acf"),
  case("stats-acf-lag5-ci90", list(step("r", "acf", x = vec(ae), t = vec(pe), max_lag = 5L, confidence = 0.9)),
       list(expect("r.acf", vec(a2$acf), rtol = 1e-12, atol = 1e-15, reason = "double-precision sums"),
            expect("r.band", unbox(qnorm(0.95) / sqrt(40)), reason = "white-noise band at 90%")), operation = "acf"),
  case("stats-ccf-default", list(step("m", "measurements", x = rows(cbind(ae, be)), variables = c("a", "b"), positions = vec(pe)),
                                 step("r", "ccf", x = "a", y = "b", data = "@m")),
       list(expect("r.lags", vec(c1$lag), rtol = 0, reason = "integers"),
            expect("r.ccf", vec(c1$acf), rtol = 1e-12, atol = 1e-15, reason = "double-precision sums")), operation = "ccf"),
  case("stats-ccf-lag4", list(step("r", "ccf", x = vec(ae), y = vec(be), max_lag = 4L)),
       list(expect("r.lags", vec(c2$lag), rtol = 0, reason = "integers"),
            expect("r.ccf", vec(c2$acf), rtol = 1e-12, atol = 1e-15, reason = "double-precision sums")), operation = "ccf"))
write_oracle("oracles/stratigraphy/correlation.r.json", acases, c("stats"), generator,
             note = "stats::acf and stats::ccf (lag k of ccf(x, y) estimates cor(x[t+k], y[t])); band qnorm((1+ci)/2)/sqrt(n)")

# ---------------------------------------------------------------------------------------------------------------------
# Mann-Kendall against Kendall::MannKendall (single precision Fortran) and base R in double precision.
ym <- c(2, 2, 3, 1, 5, 5, 5, 4, 7, 6, 9, 8, 8, 10, 12)
tm <- c(0, 1.5, 2, 4, 4.5, 7, 8, 8.5, 11, 12, 15, 15.5, 16, 19, 22)
mk_base <- function(y, t) {
  n <- length(y); s <- 0; slopes <- c()
  for (i in 1:(n - 1)) for (j in (i + 1):n) {
    s <- s + sign(y[j] - y[i]) * sign(t[j] - t[i]); slopes <- c(slopes, (y[j] - y[i]) / (t[j] - t[i]))
  }
  g <- table(y); g <- g[g > 1]
  v <- (n * (n - 1) * (2 * n + 5) - sum(g * (g - 1) * (2 * g + 5))) / 18
  z <- (s - sign(s)) / sqrt(v); n0 <- n * (n - 1) / 2; n1 <- sum(g * (g - 1) / 2)
  list(S = s, varS = v, z = z, p = 2 * pnorm(-abs(z)), tau = s / sqrt((n0 - n1) * n0), sen = median(slopes))
}
mk_case <- function(id, y, t, kendall) {
  b <- mk_base(y, t)
  case(paste0("mann-kendall-", id), list(step("r", "mann_kendall", x = vec(y), t = vec(t))), list(
    expect("r.statistic", unbox(kendall$S), rtol = 0, reason = "integer score from Kendall::MannKendall"),
    expect("r.variance", unbox(kendall$varS), rtol = 1e-6, reason = "Kendall computes in single precision (as.single)"),
    expect("r.tau", unbox(kendall$tau), rtol = 1e-6, reason = "Kendall computes in single precision (as.single)"),
    expect("r.variance", unbox(b$varS), reason = "base R tie-corrected variance in double precision"),
    expect("r.z", unbox(b$z), reason = "base R continuity-corrected score in double precision"),
    expect("r.p_value", unbox(b$p), rtol = 1e-12, reason = "base R pnorm in double precision"),
    expect("r.tau", unbox(b$tau), reason = "base R tau-b in double precision"),
    expect("r.sen_slope", unbox(b$sen), reason = "base R median of pairwise slopes")), operation = "mann_kendall")
}
mcases <- list(
  mk_case("ties-uneven-positions", ym, tm, MannKendall(ym)),
  mk_case("decreasing-positions", ym, 100 - tm, MannKendall(rev(ym))),
  mk_case("no-ties", c(1, 3, 2, 5, 4, 6, 8, 7), 1:8, MannKendall(c(1, 3, 2, 5, 4, 6, 8, 7))))
write_oracle("oracles/stratigraphy/mann_kendall.r.json", mcases, c("Kendall"), generator,
             note = paste("Kendall::MannKendall S, varS and tau (time 1..n; S depends only on order, so it applies to uneven",
                          "positions); Kendall's single-precision p-value is not used; the",
                          "decreasing-positions case reverses the series for Kendall because palaeokit tests y against",
                          "increasing position; Sen slope, z, p and tau also from base R in double precision"))

# ---------------------------------------------------------------------------------------------------------------------
# Smoothers: stats::loess with surface = "direct", stats::filter, stats::runmed and base-R windows.
set.seed(3)
ts_ <- sort(round(runif(25, 0, 50), 2))
ys <- round(sin(ts_ / 6) + 0.3 * ts_ / 10 + rnorm(25, 0, 0.3), 3)
ys[8] <- ys[8] + 3
lo_case <- function(degree, span, robust) {
  fit <- suppressWarnings(loess(ys ~ ts_, span = span, degree = degree, family = if (robust) "symmetric" else "gaussian",
                                control = loess.control(surface = "direct", iterations = if (robust) 4L else 1L)))
  case(sprintf("loess-d%d-s%g%s", degree, span, if (robust) "-robust" else ""),
       list(step("r", "loess", x = vec(ys), t = vec(ts_), span = span, degree = degree,
                 robustness_iterations = if (robust) 3L else 0L)),
       list(expect("r.smooth", vec(fitted(fit)), rtol = 1e-10, atol = 1e-12, scale = "max",
                   reason = "local weighted least squares; QR (R) versus lstsq (numpy) on up to 25 points")), operation = "loess")
}
locases <- list()
for (deg in 0:2) for (sp in c(0.3, 0.75, 1)) for (rob in c(FALSE, TRUE)) locases[[length(locases) + 1]] <- lo_case(deg, sp, rob)
write_oracle("oracles/stratigraphy/loess.r.json", locases, c("stats"), generator,
             note = "stats::loess(y ~ t, span, degree, family, control = loess.control(surface = 'direct', iterations = k + 1))")

window_base <- function(y, k, f, edges) {
  h <- k %/% 2; n <- length(y)
  full <- sapply((h + 1):(n - h), function(i) f(y[(i - h):(i + h)]))
  out <- rep(NA_real_, n); out[(h + 1):(n - h)] <- full
  if (edges == "shrink") for (i in c(1:h, (n - h + 1):n)) out[i] <- f(y[max(1, i - h):min(n, i + h)])
  if (edges == "keep") out[c(1:h, (n - h + 1):n)] <- y[c(1:h, (n - h + 1):n)]
  if (edges == "constant") { out[1:h] <- full[1]; out[(n - h + 1):n] <- full[length(full)] }
  out
}
rs <- function(id, statistic, k, edges, value, reason) {
  case(paste0("running-", id), list(step("r", "running_smooth", x = vec(ys), t = vec(ts_), statistic = statistic,
                                         window = as.integer(k), edges = edges)),
       list(expect("r.smooth", finite_or_na(value), rtol = 1e-14, atol = 1e-15, reason = reason)), operation = "running_smooth")
}
scases <- list(
  rs("mean-nan-filter", "mean", 5, "nan", stats::filter(ys, rep(1 / 5, 5), sides = 2), "stats::filter convolution; summation order"),
  rs("mean-shrink", "mean", 5, "shrink", window_base(ys, 5, mean, "shrink"), "base R means of shrinking windows"),
  rs("mean-keep", "mean", 7, "keep", window_base(ys, 7, mean, "keep"), "base R window means, data kept at the ends"),
  rs("mean-constant", "mean", 3, "constant", window_base(ys, 3, mean, "constant"), "base R window means, ends constant"),
  rs("median-keep-runmed", "median", 5, "keep", runmed(ys, 5, endrule = "keep"), "stats::runmed endrule 'keep'"),
  rs("median-constant-runmed", "median", 7, "constant", runmed(ys, 7, endrule = "constant"), "stats::runmed endrule 'constant'"),
  rs("median-tukey-runmed", "median", 5, "tukey", runmed(ys, 5, endrule = "median"), "stats::runmed endrule 'median' (smoothEnds)"),
  rs("median-tukey-runmed-7", "median", 7, "tukey", runmed(ys, 7, endrule = "median"), "stats::runmed endrule 'median' (smoothEnds)"),
  rs("median-shrink", "median", 5, "shrink", window_base(ys, 5, median, "shrink"), "base R medians of shrinking windows"),
  rs("median-nan", "median", 3, "nan", window_base(ys, 3, median, "nan"), "base R window medians, undefined ends"))
write_oracle("oracles/stratigraphy/running_smooth.r.json", scases, c("stats"), generator,
             note = "stats::filter(sides = 2), stats::runmed (endrule keep, constant, median) and base-R window loops")
