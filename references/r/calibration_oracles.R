# MAT, WA and WA-PLS calibration against rioja (MAT, WA, WAPLS, crossval, performance, predict).
# Run from the repository root: Rscript references/r/calibration_oracles.R
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages(library(rioja))
generator <- "references/r/calibration_oracles.R"

# Synthetic training set: 30 samples, 8 taxa with Gaussian responses along a gradient, plus a taxon that occurs
# in one training sample only (it drops out of that sample's leave-one-out fold). Synthetic, so it can be committed.
set.seed(20261205)
n <- 30
x <- round(runif(n, 2, 22), 3)
optima <- c(3, 6, 9, 12, 15, 18, 21, 11)
tols <- c(2.5, 3, 3.5, 3, 2.5, 3, 2.5, 8)
lambda <- sapply(seq_along(optima), function(j) 60 * exp(-(x - optima[j])^2 / (2 * tols[j]^2)))
y <- matrix(rpois(length(lambda), lambda), nrow = n)
single <- rep(0, n); single[which.max(x)] <- 7
y <- cbind(y, single)
colnames(y) <- c(paste0("t", 1:8), "solo")
rownames(y) <- sprintf("m%02d", 1:n)
stopifnot(all(rowSums(y) > 0), all(colSums(y) > 0), sum(y[, "solo"] > 0) == 1)

# Fossil samples: taxa in another order, one training taxon (t7) missing, one fossil-only taxon (F1).
xf <- c(4.5, 8.2, 12.7, 16.1, 19.4, 10.3)
lf <- sapply(seq_along(optima), function(j) 50 * exp(-(xf - optima[j])^2 / (2 * tols[j]^2)))
f <- matrix(rpois(length(lf), lf), nrow = length(xf))
colnames(f) <- paste0("t", 1:8)
f <- cbind(F1 = c(0, 3, 0, 9, 0, 1), f[, c(3, 1, 2, 4, 5, 6, 8)])
rownames(f) <- sprintf("f%d", seq_along(xf))
stopifnot(all(rowSums(f) > 0))

p <- y / rowSums(y)
pf <- f / rowSums(f)
train_step <- step("train", "counts", x = rows(y), samples = rownames(y), taxa = colnames(y))
fossil_step <- step("fossil", "counts", x = rows(f), samples = rownames(f), taxa = colnames(f))
inputs <- list(train_step, fossil_step)
tol_reason <- "rioja C and R double-precision arithmetic against NumPy; sums in a different order"
loo <- seq_len(n)

# MAT -----------------------------------------------------------------------------------------------------------------
mat_case <- function(id, k, weighting) {
  m <- MAT(p, x, k = k, dist.method = "sq.chord", lean = FALSE)
  cv <- crossval(m, cv.method = "lgo", ngroups = loo, verbose = FALSE)
  perf <- performance(cv)
  col <- if (weighting == "mean") sprintf("N%02d", k) else sprintf("N%02d.wm", k)
  pr <- predict(m, pf, k = k)
  fitcol <- if (weighting == "mean") "MAT" else "MAT.wm"
  case(id, c(inputs, list(step("r", "mat", training = "@train", environment = vec(x), fossil = "@fossil", k = k,
                                cutoff = 2.0, weighting = weighting, validation = "loo"))),
       list(expect("r.training.fitted", vec(cv$fitted.values[, col]), rtol = 1e-12, reason = tol_reason),
            expect("r.training.predicted_cv", vec(cv$predicted[, col]), rtol = 1e-12, reason = tol_reason),
            expect("r.training.min_distance", vec(cv$minDC.cv), rtol = 1e-10, atol = 1e-15, reason = tol_reason),
            expect("r.performance.rmse", vec(c(perf$object[col, "RMSE"], perf$crossval[col, "RMSE"])), rtol = 1e-12, reason = tol_reason),
            expect("r.performance.r2", vec(c(perf$object[col, "R2"], perf$crossval[col, "R2"])), rtol = 1e-12, reason = tol_reason),
            expect("r.performance.average_bias", vec(c(perf$object[col, "Avg.Bias"], perf$crossval[col, "Avg.Bias"])),
                   rtol = 1e-9, atol = 1e-13, reason = paste(tol_reason, "(a mean of residuals near zero)")),
            expect("r.performance.maximum_bias", vec(c(perf$object[col, "Max.Bias"], perf$crossval[col, "Max.Bias"])), rtol = 1e-12, reason = tol_reason),
            expect("r.fossil.predicted", vec(pr$fit[, fitcol]), rtol = 1e-12, reason = tol_reason),
            expect("r.fossil.min_distance", vec(pr$diagnostics$minD), rtol = 1e-10, atol = 1e-15, reason = tol_reason),
            expect("r.fossil.analogue_sd", vec(pr$diagnostics$Stdev), rtol = 1e-12, reason = tol_reason)),
       operation = "mat")
}
mat_cases <- list(mat_case("rioja-mat-k5-mean-loo", 5, "mean"), mat_case("rioja-mat-k3-inverse-distance-loo", 3, "inverse_distance"))

m4 <- MAT(p, x, k = 4, lean = FALSE)
mat_cases[[3]] <- case("rioja-mat-k4-none", c(list(train_step),
  list(step("r", "mat", training = "@train", environment = vec(x), k = 4, cutoff = 2.0, weighting = "mean", validation = "none"))),
  list(expect("r.training.fitted", vec(m4$fitted.values[, "N04"]), reason = tol_reason),
       expect("r.performance.rmse", vec(performance(m4)$object["N04", "RMSE"]), reason = tol_reason)),
  operation = "mat")

# Duplicated training samples: zero distances, rioja's 1e-6 floor in inverse-distance weights (leave-one-out).
yd <- rbind(y[1:12, ], dup = y[5, ])
xd <- c(x[1:12], 9.5)
pd <- yd / rowSums(yd)
md <- MAT(pd, xd, k = 3, lean = FALSE)
cvd <- suppressWarnings(crossval(md, cv.method = "lgo", ngroups = seq_len(nrow(yd)), verbose = FALSE))
mat_cases[[4]] <- case("rioja-mat-duplicated-sample-inverse-distance", list(
  step("train", "counts", x = rows(yd), samples = rownames(yd), taxa = colnames(yd)),
  step("r", "mat", training = "@train", environment = vec(xd), k = 3, cutoff = 2.0, weighting = "inverse_distance", validation = "loo")),
  list(expect("r.training.predicted_cv", vec(cvd$predicted[, "N03.wm"]), rtol = 1e-12, reason = tol_reason)),
  operation = "mat")

# Bootstrap: palaeokit cannot reproduce R's random stream, so its bootstrap RMSEP (one run, n_boot = 1000) is compared
# with the mean of 20 rioja runs; the margin is four Monte Carlo standard deviations of the difference, measured here.
boot_case <- function(id, op, fit, column, args) {
  values <- sapply(1:20, function(s) {
    set.seed(1000 + s)
    cv <- suppressWarnings(crossval(fit, cv.method = "bootstrap", nboot = 1000, verbose = FALSE))
    cv$cv.summary$RMSE.boot[column]
  })
  margin <- 4 * sd(values) * sqrt(1 + 1 / 20)
  case(id, c(list(train_step), list(do.call(step, c(list("r", op, training = "@train", environment = vec(x)), args,
                                                  list(validation = "bootstrap", n_boot = 1000, seed = 20261205))))),
       list(expect("r.rmsep", mean(values), rtol = 0, atol = margin,
                   reason = sprintf("Monte Carlo: mean of 20 rioja runs (nboot = 1000), single-run SD %.4g; margin = 4 SD of the difference", sd(values)))),
       operation = op)
}
names_wa <- function(m) colnames(m$fitted.values)
mat_cases[[5]] <- boot_case("rioja-mat-bootstrap-rmsep", "mat", MAT(p, x, k = 5, lean = FALSE), 5,
                            list(k = 5, cutoff = 2.0, weighting = "mean"))
write_oracle("oracles/calibration/mat.r.json", mat_cases, c("rioja"), generator,
             note = paste("Training rows closed to proportions before MAT (rioja's paldist works on values as given).",
                          "Leave-one-out is crossval(cv.method = 'lgo', ngroups = 1:n), deterministic by identity; crossval.MAT has no 'loo'.",
                          "cutoff = 2 (the squared-chord maximum) because rioja has no cutoff."))

# WA ------------------------------------------------------------------------------------------------------------------
wa_model <- WA(p, x, tolDW = TRUE, lean = FALSE)
wa_cv <- crossval(wa_model, cv.method = "loo", verbose = FALSE)
wa_perf <- performance(wa_cv)
wa_pred <- predict(wa_model, pf)$fit
wa_case <- function(id, deshrink, tolerance, col, validation = "loo") {
  ex <- list(expect("r.training.fitted", vec(wa_model$fitted.values[, col]), reason = tol_reason),
             expect("r.fossil.predicted", vec(wa_pred[, col]), reason = tol_reason),
             expect("r.optima.optimum", vec(coef(wa_model)[, "Optima"]), reason = tol_reason),
             expect("r.optima.n2", vec(Hill.N2(p)), reason = tol_reason),
             expect("r.deshrink_coefficients.slope", wa_model$deshrink.coefficients[if (tolerance) 4 else 2, if (deshrink == "inverse") 1 else 2], reason = tol_reason))
  if (validation == "loo") {
    ex <- c(ex, list(
      expect("r.training.predicted_cv", vec(wa_cv$predicted[, col]), reason = tol_reason),
      expect("r.performance.rmse", vec(c(wa_perf$object[col, "RMSE"], wa_perf$crossval[col, "RMSE"])), reason = tol_reason),
      expect("r.performance.r2", vec(c(wa_perf$object[col, "R2"], wa_perf$crossval[col, "R2"])), reason = tol_reason),
      expect("r.performance.average_bias", vec(c(wa_perf$object[col, "Avg.Bias"], wa_perf$crossval[col, "Avg.Bias"])),
             rtol = 1e-9, atol = 1e-13, reason = paste(tol_reason, "(a mean of residuals near zero)")),
      expect("r.performance.maximum_bias", vec(c(wa_perf$object[col, "Max.Bias"], wa_perf$crossval[col, "Max.Bias"])), reason = tol_reason)))
  }
  if (tolerance) ex <- c(ex, list(expect("r.optima.tolerance", vec(coef(wa_model)[, "Tolerances"]), reason = tol_reason)))
  case(id, c(inputs, list(step("r", "wa", training = "@train", environment = vec(x), fossil = "@fossil",
                                deshrink = deshrink, tolerance = tolerance, validation = validation))), ex, operation = "wa")
}
wa_cases <- list(
  wa_case("rioja-wa-inverse-loo", "inverse", FALSE, "WA.inv"),
  wa_case("rioja-wa-classical-loo", "classical", FALSE, "WA.cla"),
  wa_case("rioja-wa-inverse-tolerance-loo", "inverse", TRUE, "WA.inv.tol"),
  wa_case("rioja-wa-classical-tolerance-none", "classical", TRUE, "WA.cla.tol", validation = "none"),
  boot_case("rioja-wa-bootstrap-rmsep", "wa", WA(p, x, lean = FALSE), 1, list(deshrink = "inverse"))
)
write_oracle("oracles/calibration/wa.r.json", wa_cases, c("rioja"), generator,
             note = paste("Training and fossil rows closed to proportions. rioja WA(tolDW = TRUE, use.N2 = TRUE, tol.cut = 0.01);",
                          "crossval(cv.method = 'loo'); predict() keeps the model's taxa (fossil-only F1 dropped)."))

# WA-PLS --------------------------------------------------------------------------------------------------------------
wp <- WAPLS(p, x, npls = 3)
wp_cv <- crossval(wp, cv.method = "loo", verbose = FALSE)
wp_perf <- performance(wp_cv)
wp_pred <- predict(wp, pf)$fit
wp_case <- function(id, components, validation) {
  col <- sprintf("Comp%02d", components)
  sel <- seq_len(components)
  ex <- list(expect("r.training.fitted", vec(wp$fitted.values[, col]), rtol = 1e-10, reason = tol_reason),
             expect("r.fossil.predicted", vec(wp_pred[, col]), rtol = 1e-10, reason = tol_reason),
             expect("r.component_performance.rmse_apparent", vec(wp_perf$object[sel, "RMSE"]), rtol = 1e-10, reason = tol_reason),
             expect("r.component_performance.r2_apparent", vec(wp_perf$object[sel, "R2"]), rtol = 1e-10, reason = tol_reason),
             expect("r.component_performance.maximum_bias_apparent", vec(wp_perf$object[sel, "Max.Bias"]), rtol = 1e-10, reason = tol_reason))
  if (validation == "loo") {
    ex <- c(ex, list(
      expect("r.training.predicted_cv", vec(wp_cv$predicted[, col]), rtol = 1e-10, reason = tol_reason),
      expect("r.component_performance.rmsep", vec(wp_perf$crossval[sel, "RMSE"]), rtol = 1e-10, reason = tol_reason),
      expect("r.component_performance.r2_cv", vec(wp_perf$crossval[sel, "R2"]), rtol = 1e-10, reason = tol_reason),
      expect("r.component_performance.average_bias_cv", vec(wp_perf$crossval[sel, "Avg.Bias"]), rtol = 1e-8, atol = 1e-12,
             reason = paste(tol_reason, "(a mean of residuals near zero)")),
      expect("r.component_performance.maximum_bias_cv", vec(wp_perf$crossval[sel, "Max.Bias"]), rtol = 1e-10, reason = tol_reason)))
  }
  case(id, c(inputs, list(step("r", "wapls", training = "@train", environment = vec(x), fossil = "@fossil",
                                components = components, validation = validation))), ex, operation = "wapls")
}
wp_cases <- list(
  wp_case("rioja-wapls-3-loo", 3, "loo"),
  wp_case("rioja-wapls-2-none", 2, "none"),
  boot_case("rioja-wapls-bootstrap-rmsep", "wapls", WAPLS(p, x, npls = 2), 2, list(components = 2))
)
write_oracle("oracles/calibration/wapls.r.json", wp_cases, c("rioja"), generator,
             note = "Training and fossil rows closed to proportions. rioja WAPLS(npls = 3), crossval(cv.method = 'loo'); predict() keeps the model's taxa.")
