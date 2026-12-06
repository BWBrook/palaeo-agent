# Diversity and assemblage operations against vegan, divDyn and base R.
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages(library(vegan))
generator <- "references/r/diversity_oracles.R"
dir <- "oracles/diversity"

x <- matrix(c(12, 0, 3, 7, 0, 1, 2, 1,
               4, 9, 0, 0, 2, 5, 1, 1,
               0, 1, 15, 2, 6, 0, 0, 3,
               8, 8, 8, 0, 0, 3, 0, 0,
               1, 0, 0, 20, 4, 2, 1, 1,
               5, 2, 1, 1, 1, 9, 0, 2,
               0, 13, 4, 6, 0, 0, 0, 0), nrow = 7, byrow = TRUE,
            dimnames = list(paste0("s", 1:7), paste0("t", 1:8)))
counts_step <- function(m, id = "c") step(id, "counts", x = rows(m), samples = rownames(m), taxa = colnames(m))
N <- rowSums(x)
S <- specnumber(x)
f1 <- rowSums(x == 1)
f2 <- rowSums(x == 2)

index_case <- function(id, op, value, path = "r.values", rtol = 1e-12, atol = 0, reason = "double-precision arithmetic", ...) {
  case(id, list(counts_step(x), step("r", op, x = "@c", ...)), list(expect(path, vec(value), rtol = rtol, atol = atol, reason = reason)),
       operation = op)
}

# Alpha indices ------------------------------------------------------------------------------------------------------
alpha <- list(
  index_case("vegan-specnumber", "richness", specnumber(x)),
  index_case("vegan-shannon", "shannon", diversity(x, "shannon")),
  index_case("vegan-simpson", "simpson", diversity(x, "simpson"), form = "gini_simpson"),
  index_case("vegan-invsimpson", "simpson", diversity(x, "invsimpson"), form = "inverse"),
  index_case("vegan-simpson-dominance", "simpson", 1 - diversity(x, "simpson"), form = "dominance",
             reason = "1 - vegan simpson; one subtraction"),
  index_case("vegan-fisherfit", "fisher_alpha", apply(x, 1, function(r) fisherfit(r, tol = 1e-13)$estimate),
             rtol = 1e-11, reason = "uniroot absolute tolerance 1e-13 (fisher.alpha does not forward tol, so fisherfit is called)"),
  index_case("base-berger_parker", "berger_parker", apply(x, 1, max) / N, reason = "closed form max(x)/sum(x) in base R"),
  index_case("vegan-estimateR-chao1-bias_corrected", "chao1", S + (estimateR(x)["S.chao1", ] - S) * (N - 1) / N,
             form = "bias_corrected", reason = "vegan S.chao1 (no small-sample factor) times the stated (N-1)/N factor"),
  index_case("vegan-estimateR-chao1-native", "chao1", estimateR(x)["S.chao1", ], form = "bias_corrected", small_sample = FALSE),
  index_case("base-chao1-classic", "chao1", ifelse(f2 > 0, S + (N - 1) / N * f1^2 / (2 * f2), S + (N - 1) / N * f1 * (f1 - 1) / 2),
             form = "classic", reason = "closed form of the classic Chao1 in base R"),
  index_case("vegan-estimateR-ace", "ace", estimateR(x)["S.ACE", ])
)
write_oracle(file.path(dir, "alpha.r.json"), alpha, c("vegan"), generator,
             note = "specnumber, diversity(), fisherfit(tol = 1e-13), estimateR; Berger-Parker and classic Chao1 as base-R closed forms")

orders <- c(0, 1, 2, 0.5, 3, Inf)
hill_value <- renyi(x, scales = orders, hill = TRUE)
hill_cases <- list(
  case("vegan-renyi-hill-profile", list(counts_step(x), step("r", "hill", x = "@c", q = list("$array" = c(0, 1, 2, 0.5, 3, "inf")))),
       list(expect("r.profile", rows(hill_value), rtol = 1e-12)), operation = "hill"),
  index_case("vegan-renyi-hill-q1", "hill", renyi(x, scales = 1, hill = TRUE), q = 1)
)
write_oracle(file.path(dir, "hill.r.json"), hill_cases, c("vegan"), generator, note = "renyi(hill = TRUE)")

column <- function(path, value, rtol = 1e-12, reason = "double-precision arithmetic") expect(path, vec(value), rtol = rtol, reason = reason)
diversity_cases <- list(
  case("vegan-diversity-table", list(counts_step(x), step("r", "diversity", x = "@c",
       indices = c("richness", "shannon", "gini_simpson", "dominance", "inverse_simpson", "berger_parker", "hill_1", "hill_2",
                   "fisher_alpha", "chao1", "chao1_classic", "ace"))),
       list(column("r.table.richness", specnumber(x)), column("r.table.shannon", diversity(x, "shannon")),
            column("r.table.gini_simpson", diversity(x, "simpson")), column("r.table.dominance", 1 - diversity(x, "simpson")),
            column("r.table.inverse_simpson", diversity(x, "invsimpson")), column("r.table.berger_parker", apply(x, 1, max) / N),
            column("r.table.hill_1", exp(diversity(x, "shannon"))), column("r.table.hill_2", diversity(x, "invsimpson")),
            column("r.table.fisher_alpha", apply(x, 1, function(r) fisherfit(r, tol = 1e-13)$estimate), rtol = 1e-11,
                   reason = "uniroot absolute tolerance 1e-13"),
            column("r.table.chao1", S + (estimateR(x)["S.chao1", ] - S) * (N - 1) / N),
            column("r.table.chao1_classic", ifelse(f2 > 0, S + (N - 1) / N * f1^2 / (2 * f2), S + (N - 1) / N * f1 * (f1 - 1) / 2)),
            column("r.table.ace", estimateR(x)["S.ACE", ])), operation = "diversity")
)
write_oracle(file.path(dir, "diversity.r.json"), diversity_cases, c("vegan"), generator,
             note = "each column of the multi-index table against vegan or its base-R closed form")

# Individual rarefaction --------------------------------------------------------------------------------------------
rare_case <- function(id, sizes_arg, sizes_by_sample) {
  expected <- unlist(lapply(seq_len(nrow(x)), function(i) rarefy(x[i, ], sizes_by_sample[[i]])))
  se <- unlist(lapply(seq_len(nrow(x)), function(i) rarefy(x[i, ], sizes_by_sample[[i]], se = TRUE)[2, ]))
  case(id, list(counts_step(x), step("r", "rarefy", x = "@c", sizes = sizes_arg)),
       list(expect("r.estimates.expected_richness", vec(expected), rtol = 1e-12, reason = "vegan rarefy uses lchoose; double precision"),
            expect("r.estimates.variance", vec(se^2), rtol = 1e-9, atol = 1e-13,
                   reason = paste("vegan's se is the square root of a difference of lchoose-derived terms, so its variance",
                                  "carries absolute rounding error near 1e-14 (an SD of 9e-8 where the exact variance is 0);",
                                  "palaeokit uses 50-digit decimals"))),
       operation = "rarefy")
}
grid <- function(total, points = 20) unique(round(seq(1, total, length.out = min(points, total))))
rarefy_cases <- list(
  rare_case("vegan-rarefy-minimum_total", "minimum_total", rep(list(min(N)), nrow(x))),
  rare_case("vegan-rarefy-sizes", list(2, 5, 13), rep(list(c(2, 5, 13)), nrow(x))),
  rare_case("vegan-rarefy-curve", "curve", lapply(N, grid))
)
write_oracle(file.path(dir, "rarefy.r.json"), rarefy_cases, c("vegan"), generator,
             note = "rarefy(x, sample, se = TRUE): Hurlbert expectation and Heck et al. conditional SD; curve grid = round(seq(1, N, length = 20))")

chao_jost <- ifelse(f1 == 0, 1, 1 - f1 / N * ifelse(f2 > 0, (N - 1) * f1 / ((N - 1) * f1 + 2 * f2), (N - 1) * (f1 - 1) / ((N - 1) * (f1 - 1) + 2)))
write_oracle(file.path(dir, "coverage.r.json"), list(index_case("base-chao-jost-coverage", "coverage", chao_jost,
             reason = "closed form of iNEXT Chat.Ind in base R")), c("stats"), generator,
             note = "Chao & Jost (2012) coverage as coded in iNEXT 3.0.2 Chat.Ind (see benchmarks/past/references/assemblages-r.json for the executed upstream function)")

# Count homogeneity: statistic, Fisher tests and Holm against stats -------------------------------------------------
pair <- rbind(a = c(12, 0, 3, 7, 1), b = c(4, 9, 1, 2, 5))
present <- colSums(pair) > 0
chi <- suppressWarnings(chisq.test(pair, correct = FALSE))
fisher_p <- sapply(seq_len(ncol(pair)), function(j) {
  fisher.test(rbind(c(pair[1, j], sum(pair[1, ]) - pair[1, j]), c(pair[2, j], sum(pair[2, ]) - pair[2, j])))$p.value
})
homogeneity_cases <- list(case("stats-chisq-fisher-holm", list(
  step("c", "counts", x = rows(pair), samples = rownames(pair), taxa = paste0("t", 1:5)),
  step("r", "count_homogeneity", x = "@c", pairs = list(c("a", "b")), simulations = 999, seed = 1)),
  list(expect("r.omnibus.statistic", vec(chi$statistic), rtol = 1e-12),
       expect("r.pairs.0.expected_counts", rows(t(chi$expected)), rtol = 1e-12),
       expect("r.taxon_tests.p_value", vec(fisher_p), rtol = 1e-9, atol = 0,
              reason = "R's Fisher tie tolerance 1e-7 versus SciPy's 1e-14; no near-ties in this table"),
       expect("r.taxon_tests.p_value_holm", vec(p.adjust(fisher_p, "holm")), rtol = 1e-9, atol = 0,
              reason = "Holm of the Fisher p-values above")),
  operation = "count_homogeneity"))
write_oracle(file.path(dir, "count_homogeneity.r.json"), homogeneity_cases, c("stats"), generator,
             note = "chisq.test(correct = FALSE) statistic and expected cells, fisher.test per taxon, p.adjust(holm); Monte Carlo p-values are checked by exact enumeration instead")

# Sample-based accumulation -----------------------------------------------------------------------------------------
y <- matrix(c(1, 1, 0, 0, 0, 2, 0,
              1, 0, 1, 0, 0, 0, 0,
              3, 0, 1, 1, 0, 1, 0,
              1, 0, 0, 0, 0, 0, 0,
              2, 1, 1, 0, 4, 0, 0,
              1, 0, 0, 0, 1, 0, 0), nrow = 6, byrow = TRUE,
            dimnames = list(paste0("site", 1:6), paste0("t", 1:7)))
acc <- specaccum(y, method = "exact")
accumulation_cases <- list(
  case("vegan-specaccum-exact", list(counts_step(y), step("r", "accumulation", x = "@c", method = "exact")),
       list(expect("r.richness", vec(acc$richness), rtol = 1e-12, reason = "vegan uses exp(lchoose) differences"),
            expect("r.sd", vec(acc$sd), rtol = 1e-10, atol = 1e-12, reason = "vegan uses exp(lchoose) and cor(); sqrt of a sum near zero at k = N")),
       operation = "accumulation"),
  case("vegan-specaccum-exact-x", list(counts_step(x), step("r", "accumulation", x = "@c", method = "exact")),
       list(expect("r.richness", vec(specaccum(x, method = "exact")$richness), rtol = 1e-12),
            expect("r.sd", vec(specaccum(x, method = "exact")$sd), rtol = 1e-10, atol = 1e-12,
                   reason = "vegan uses exp(lchoose) and cor(); sqrt of a sum near zero at k = N")),
       operation = "accumulation")
)
write_oracle(file.path(dir, "accumulation.r.json"), accumulation_cases, c("vegan"), generator,
             note = "specaccum(method = 'exact', conditioned = TRUE); y has a ubiquitous taxon (undefined correlation) and an absent one")

# Beta diversity ----------------------------------------------------------------------------------------------------
codes <- c(whittaker = "w", cody = "c", routledge = "r", colwell_coddington = "cc", harrison = "-2", williams = "-3",
           lennon_sim = "sim", lennon_gl = "gl")
beta_cases <- lapply(names(codes), function(name) {
  case(paste0("vegan-betadiver-", name), list(counts_step(x), step("r", "beta_diversity", x = "@c", index = name)),
       list(expect("r.pairwise.values", square(betadiver(x, codes[[name]])), rtol = 1e-12, atol = 1e-15),
            expect("r.global_whittaker", ncol(x[, colSums(x) > 0]) / mean(specnumber(x)) - 1, rtol = 1e-12,
                   reason = "closed form gamma/mean(alpha) - 1 in base R")),
       operation = "beta_diversity")
})
write_oracle(file.path(dir, "beta_diversity.r.json"), beta_cases, c("vegan"), generator,
             note = "betadiver codes w, c, r, cc, -2, -3, sim, gl; global Whittaker as a base-R closed form")

# SQS against divDyn ------------------------------------------------------------------------------------------------
suppressPackageStartupMessages(library(divDyn))
sqs_counts <- list(a = c(20, 10, 5, 2, 2, 1, 1), b = c(6, 4, 3, 3, 2, 1))
quorums <- c(0.4, 0.7)
trials_r <- 40000
trials_pk <- 40000
set.seed(7112026)
sqs_trials <- function(counts, q, appr) {
  df <- data.frame(taxon = rep(paste0("t", seq_along(counts)), counts), bin = 1, stringsAsFactors = FALSE)
  replicate(trials_r, {
    rows <- subtrialSQS(df, tax = "taxon", q = q, bin = "bin", appr = appr)
    length(unique(df$taxon[rows]))
  })
}
sqs_matrix <- t(sapply(sqs_counts, function(v) c(v, rep(0, 7 - length(v)))))
dimnames(sqs_matrix) <- list(names(sqs_counts), paste0("t", 1:7))
sqs_cases <- lapply(c("under", "over"), function(appr) {
  expectations <- list()
  k <- 0
  for (s in names(sqs_counts)) for (q in quorums) {
    draws <- sqs_trials(sqs_counts[[s]], q, appr)
    se <- sqrt(var(draws) * (1 / trials_r + 1 / trials_pk))
    expectations[[length(expectations) + 1]] <- expect(paste0("r.curve.richness.", k), mean(draws), rtol = 0, atol = 6 * se,
      reason = sprintf("Monte Carlo against Monte Carlo: 6 standard errors of the difference (%d divDyn and %d palaeokit trials)",
                       trials_r, trials_pk))
    k <- k + 1
  }
  case(paste0("divDyn-subtrialSQS-", appr), list(counts_step(sqs_matrix),
       step("r", "sqs", x = "@c", quorum = quorums, approximation = appr, trials = trials_pk, seed = 2026)),
       expectations, operation = "sqs")
})
write_oracle(file.path(dir, "sqs.r.json"), sqs_cases, c("divDyn"), generator,
             note = "divDyn::subtrialSQS on one bin of occurrences (one row per specimen), singleton = 'occ', fcorr = 'good', excludeDominant = FALSE; subsampled richness = distinct taxa in the returned rows; seed 7112026")
