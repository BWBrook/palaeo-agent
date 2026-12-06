# Transforms and dissimilarities against vegan, cluster and base R.
source(file.path("references", "r", "oracle_helpers.R"))
suppressPackageStartupMessages({library(vegan); library(cluster)})
generator <- "references/r/data_oracles.R"

x <- matrix(c(12, 0, 3, 7, 0, 1,
               4, 9, 0, 0, 2, 5,
               0, 1, 15, 2, 6, 0,
               8, 8, 8, 0, 0, 3,
               1, 0, 0, 20, 4, 2,
               5, 2, 1, 1, 1, 9,
               0, 13, 4, 6, 0, 0), nrow = 7, byrow = TRUE,
            dimnames = list(paste0("s", 1:7), paste0("t", 1:6)))
pos <- x + 1
counts_step <- function(m) step("c", "counts", x = rows(m), samples = rownames(m), taxa = colnames(m))

transform_case <- function(name, value, m = x, ...) {
  case(paste0("vegan-", name), list(counts_step(m), step("out", name, x = "@c", ...)),
       list(expect("out.values", rows(value))), operation = name)
}
cases <- list(
  transform_case("relative", decostand(x, "total")),
  transform_case("hellinger", decostand(x, "hellinger")),
  transform_case("chord", decostand(x, "normalize")),
  transform_case("sqrt", sqrt(x)),
  transform_case("log1p", log1p(x)),
  transform_case("wisconsin", wisconsin(x)),
  transform_case("clr", decostand(pos, "clr"), m = pos, zeros = "error"),
  case("vegan-clr-pseudocount", list(counts_step(x), step("out", "clr", x = "@c", zeros = "pseudocount", pseudocount = 0.5)),
       list(expect("out.values", rows(decostand(x, "clr", pseudocount = 0.5)))), operation = "clr")
)
write_oracle("oracles/data/transforms.r.json", cases, c("vegan"), generator,
             note = "decostand total/hellinger/normalize/clr, wisconsin; sqrt and log1p from base R")

cosine <- function(m) {
  n <- sqrt(rowSums(m^2))
  1 - (m %*% t(m)) / outer(n, n)
}
p <- decostand(x, "total")
distance_case <- function(method, value, input = "@c", pre = list(), rtol = 1e-12, atol = 1e-15) {
  case(paste0("vegan-", method), c(list(counts_step(x)), pre, list(step("d", "distance", x = input, method = method))),
       list(expect("d.values", square(value), rtol = rtol, atol = atol)), operation = "distance")
}
dcases <- list(
  distance_case("bray_curtis", vegdist(x, "bray")),
  distance_case("jaccard", vegdist(x, "jaccard", binary = TRUE)),
  distance_case("ruzicka", vegdist(x, "jaccard")),
  distance_case("sorensen", vegdist(x, "bray", binary = TRUE)),
  distance_case("kulczynski", vegdist(x, "kulczynski")),
  distance_case("chord", vegdist(x, "chord")),
  distance_case("hellinger", vegdist(x, "hellinger")),
  distance_case("squared_chord", as.matrix(dist(sqrt(p)))^2),
  distance_case("chi_square", vegdist(x, "chisq")),
  distance_case("euclidean", vegdist(x, "euclidean")),
  distance_case("manhattan", vegdist(x, "manhattan")),
  distance_case("cosine", cosine(x)),
  distance_case("canberra", vegdist(x, "canberra")),
  distance_case("gower", vegdist(x, "gower")),
  distance_case("morisita_horn", vegdist(x, "horn")),
  distance_case("raup_crick", vegdist(x, "raup")),
  case("vegan-bray-relative", list(counts_step(x), step("p", "relative", x = "@c"),
                                   step("d", "distance", x = "@p", method = "bray_curtis")),
       list(expect("d.values", square(vegdist(p, "bray")), atol = 1e-15)), operation = "distance")
)

# Gower on mixed data with a missing cell and a constant column, against cluster::daisy.
m <- data.frame(len = c(1.0, 2.5, 4.0, NA, 3.0), wid = c(0.5, 0.5, 2.0, 1.0, 1.5), k = c(2, 2, 2, 2, 2),
                site = factor(c("a", "b", "a", "c", "b")))
daisy_d <- as.matrix(daisy(m, metric = "gower"))
dcases[[length(dcases) + 1]] <- case("daisy-gower-mixed", list(
  step("m", "measurements", x = list(list(1.0, 0.5, 2), list(2.5, 0.5, 2), list(4.0, 2.0, 2), list(NULL, 1.0, 2), list(3.0, 1.5, 2)),
       variables = c("len", "wid", "k"), metadata = list(site = c("a", "b", "a", "c", "b"))),
  step("d", "distance", x = "@m", method = "gower", categorical = list("site"))),
  list(expect("d.values", square(daisy_d), atol = 1e-15)), operation = "distance")
write_oracle("oracles/data/distance.r.json", dcases, c("vegan", "cluster"), generator,
             note = "vegdist for 14 indices; cosine and squared-chord from their closed forms in base R; mixed Gower from cluster::daisy")
