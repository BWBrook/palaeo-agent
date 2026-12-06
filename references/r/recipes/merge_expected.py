# Builds recipes/past/expected.json from values transcribed from the 2001 case-study pages (with their sources)
# and from references/r/recipes/recipes_past_reference.json. Run from the repository root after the R script.
import json
R = json.load(open("references/r/recipes/recipes_past_reference.json"))
RS = "R reference (references/r/recipes_past_reference.R -> references/r/recipes/recipes_past_reference.json)"
def page(key, value, atol=0, rtol=0, src=""):
    return {"key": key, "value": value, "rtol": rtol, "atol": atol, "source": src}
def r(key, value, rtol=1e-9, what=""):
    return {"key": key, "value": value, "rtol": rtol, "atol": 0, "source": f"{RS}: {what}"}
def eq(key, value, src):
    return {"key": key, "equals": value, "source": src}
HALF = "; tolerance is half a unit in the last printed digit"
FIVE = "; rtol 5e-5 is half a unit in the fifth significant figure printed by PAST 1.x"
E = {}
c = R["case01"]
E["case01_dielasma_growth.py"] = [
    page("slope", [0.84, 0.82, 0.91], atol=0.005, src="study1tips.html: 'L1, L2 and L3 have slopes of 0.84, 0.82 and 0.91'" + HALF),
    page("slope_L1", 0.84276, atol=5e-6, src="study1.html image dielaslinfit.GIF (L1, RMA, untransformed): a = 0,84276" + HALF),
    page("intercept_L1", -0.054237, atol=5e-7, src="study1.html image dielaslinfit.GIF: b = -0,054237" + HALF),
    page("r_L1", 0.98329, atol=5e-6, src="study1.html image dielaslinfit.GIF: r = 0,98329" + HALF),
    eq("n", c["n"], f"{RS}: complete X1/X2 pairs per site"),
    r("log10_slope", c["log10_slope"], 1e-10, "smatr::sma(log = 'xy')"),
    r("isometry_p", c["isometry_p"], 1e-8, "smatr::sma(slope.test = 1) Pitman-Morgan p"),
    r("mann_whitney_p", c["mann_whitney_p"], 1e-9, "stats::wilcox.test (normal approximation, continuity correction) on X1 for L1-L2, L1-L3, L2-L3"),
    r("common_slope_p", c["common_slope_p"], 1e-6, "smatr::slope.com(method = 'SMA') p; smatr iterates the common slope only to 1e-6"),
    r("slope_L2_without_64_70", c["l2_slope_without_64_70"], 1e-12, "sd(y)/sd(x) of L2 without rows 64-70"),
    eq("check_table", ["repeated_pairs", "repeated_block"], "benchmarks/past/legacy-cases.json known_data_issues: L2 rows 57-63 recur exactly as rows 64-70"),
]
c = R["case02"]
E["case02_paradoxides_tubercles.py"] = [
    eq("n", 136, "study2.html image pointdistrib.gif: Number of points 136"),
    page("hull_area", 134740.0, atol=5.0, src="study2.html image pointdistrib.gif: Area of convex hull 1,3474E5" + HALF),
    page("mean_distance", 22.8, atol=0.05, src="study2.html image pointdistrib.gif: Mean distance 22,8" + HALF),
    r("R", c["R"], 1e-12, "spatstat clarkevans.test(correction = 'none') in the convex hull; PAST 1.x printed R = 1,2839 with expected distance 17,759 = 1/sqrt(pi * density), not Clark & Evans's 1/(2 sqrt(density))"),
    r("expected_distance", c["expected_distance"], 1e-12, "0.5/sqrt(n/A) with spatstat area.owin of the convex hull"),
]
c = R["case03"]
E["case03_illaenid_morphometrics.py"] = [
    page("pc1_explained", 0.988, atol=0.0005, src="study3tips.html: '98.8 percent of the variation ... accounted for by the first component'" + HALF),
    r("explained", c["explained"], 1e-10, "stats::prcomp variance proportions"),
    r("pc1_loadings", c["pc1_loadings"], 1e-9, "stats::prcomp rotation, PC1 (all positive, as the page's loadings plot)"),
    r("lda_eigenvalue", c["lda_eigenvalue"], 1e-9, "MASS::lda svd^2 (g - 1)/(N - g)"),
    r("loo_accuracy", c["loo_accuracy"], 1e-12, "MASS::lda(CV = TRUE) leave-one-out accuracy"),
    eq("cluster_sizes_k2", c["cluster_sizes_k2"], f"{RS}: cutree(hclust(dist(x), 'average'), 2) sizes"),
    eq("n", 60, "study3.html: 43 S. glaber rows (glaber.dat) plus linnars1.dat (10) and linnars2.dat (7)"),
]
c = R["case04"]
E["case04_trilobite_outlines.py"] = [
    eq("n", 51, "study4.html: 'Fourier coefficients for all 51 cephala'"),
    eq("coefficients", 40, "study4.html: 'we now have 40 Fourier coefficients'"),
    eq("stage_sizes", [7, 16, 18, 9, 1], "study4.html: stage sizes printed as A 7, B 16, C 18, D 9, E 1"),
    r("explained", c["explained"], 1e-8, "Momocs 1.4.1 efourier (10 harmonics, start shifted to the first listed point) divided by efourier_norm size, then stats::prcomp"),
]
c = R["case05"]
E["case05_rhynchosaur_allometry.py"] = [
    page("slope_FRONW", 1.1302, atol=5e-5, src="study5.html image rhynchlinmod.GIF (SKULL vs FRONW, log-log RMA): a = 1,1302" + HALF),
    page("intercept_FRONW", -0.88579, atol=5e-6, src="study5.html image rhynchlinmod.GIF: b = -0,88579" + HALF),
    page("r_FRONW", 0.8379, atol=5e-5, src="study5.html image rhynchlinmod.GIF: r = 0,8379" + HALF),
    r("slope", c["slope"], 1e-10, "smatr::sma(log = 'xy') slopes for FRONW, PARW, UTWID on SKULL"),
    r("isometry_p", c["isometry_p"], 1e-8, "smatr::sma(slope.test = 1) Pitman-Morgan p"),
    eq("n", 13, "study5.html: 'a small sample (N=13)'"),
]
c = R["case07"]
E["case07_hirnantian_biogeography.py"] = [
    page("jaccard_similarity", [0.142857, 0.461538, 0.619048, 0.36], atol=5e-7, src="study7.html image hirnantdice.gif, upper triangle (Jaccard) for sites 1-2, 6-7, 7-8, 6-8" + HALF),
    page("dice_similarity", [0.25, 0.631579, 0.764706, 0.529412], atol=5e-7, src="study7.html image hirnantdice.gif, lower triangle (Dice) for sites 1-2, 6-7, 7-8, 6-8" + HALF),
    r("cophenetic_correlation", c["cophenetic_correlation"], 1e-9, "cor(cophenetic(hclust(vegdist(binary bray), 'average')), d)"),
    eq("edgewood_cluster_k8", ["33", "34", "35"], f"{RS}: cutree k = {c['edgewood_k']} is the first cut isolating 33-35; study7tips.html: 'Samples from the Edgewood province (33-34-35) cluster together'"),
    eq("seriation_initial", c["embedded_absences_initial"], f"{RS}: embedded absences of the unordered table"),
    eq("n_sites", 35, "hirnanti.dat header: localities 1-35"),
]
J = [[1, 0.555556, 0.4, 0.444444, 0.166667], [0.555556, 1, 0.636364, 0.545455, 0.384615], [0.4, 0.636364, 1, 0.7, 0.384615],
     [0.444444, 0.545455, 0.7, 1, 0.416667], [0.166667, 0.384615, 0.384615, 0.416667, 1]]
Dc = [[1, 0.714286, 0.571429, 0.615385, 0.285714], [0.714286, 1, 0.777778, 0.705882, 0.555556], [0.571429, 0.777778, 1, 0.823529, 0.555556],
      [0.615385, 0.705882, 0.823529, 1, 0.588235], [0.285714, 0.555556, 0.555556, 0.588235, 1]]
c = R["case09"]
order = ["LINGU", "EOCOE", "PENTA", "STRIC", "CLORI"]
E["case09_llandovery_communities.py"] = [
    page("jaccard_similarity", J, atol=5e-7, src="study9.html image lowsildice.gif, upper triangle (Jaccard), mirrored; diagonal 1 by definition (blank on the page)" + HALF),
    page("dice_similarity", Dc, atol=5e-7, src="study9.html image lowsildice.gif, lower triangle (Dice), mirrored; diagonal 1 by definition" + HALF),
    eq("ca_axis1_order", order, "study9tips.html: DCA axis 1 order 'Lingula, Eocoelia, Pentamerus, Stricklandia and Clorinda'; vegan::cca site scores give the same order (R reference)"),
    r("ca_eigenvalues", c["eigenvalues"], 1e-9, "vegan::cca(x) unconstrained eigenvalues"),
    r("raup_crick_similarity", c["raup_crick_similarity"], 1e-9, "1 - vegan::vegdist(binary = TRUE, 'raup') (analytic hypergeometric Raup-Crick)"),
    eq("seriation_order", order, "study9tips.html: 'The seriation method also gives the correct ordering of samples'"),
    eq("clusters_k3", c["clusters_k3"], f"{RS}: cutree(hclust(vegdist(binary bray), 'average'), 3)"),
]
c = R["case08"] if "case08" in R else None
E["case08_llanvirn_diversity.py"] = [
    eq("richness", [6, 9, 9, 12, 14, 15, 8, 11, 7, 6], "study8.html image llandivers1.gif: Taxa"),
    eq("individuals", [321, 243, 304, 156, 473, 702, 26, 68, 57, 13], "study8.html image llandivers1.gif: Individuals"),
    page("dominance", [0.90932, 0.85842, 0.89798, 0.55843, 0.79756, 0.30375, 0.26627, 0.2128, 0.43183, 0.33728], rtol=5e-5, src="study8.html image llandivers1.gif: Dominance (sum p^2)" + FIVE),
    page("gini_simpson", [0.090682, 0.14158, 0.10202, 0.44157, 0.20244, 0.69625, 0.73373, 0.7872, 0.56817, 0.66272], rtol=5e-5, src="study8.html image llandivers1.gif: Simpson indx (1 - D)" + FIVE),
    page("shannon", [0.25591, 0.39968, 0.30652, 1.0662, 0.58356, 1.6165, 1.6645, 1.8642, 1.2403, 1.4105], rtol=5e-5, src="study8.html image llandivers1.gif: Shannon indx" + FIVE),
    page("fisher_alpha", [1.0474, 1.8402, 1.7415, 3.0299, 2.7088, 2.6947, 3.9483, 3.7162, 2.0965, 4.3219], rtol=5e-5, src="study8.html image llandivers1.gif: Fisher alpha" + FIVE),
]
c = R["case10"]
E["case10_corallian_associations.py"] = [
    eq("richness", [9, 10, 4, 17, 18, 14], "study10.html image jurdivers.GIF: Taxa"),
    eq("individuals", [1760, 2723, 439, 428, 720, 1748], "study10.html image jurdivers.GIF: Individuals"),
    page("dominance", [0.30886, 0.30037, 0.63574, 0.13938, 0.11261, 0.35756], rtol=5e-5, src="study10.html image jurdivers.GIF: Dominance" + FIVE),
    page("gini_simpson", [0.69114, 0.69963, 0.36426, 0.86062, 0.88739, 0.64244], rtol=5e-5, src="study10.html image jurdivers.GIF: Simpson indx" + FIVE),
    page("shannon", [1.4677, 1.5886, 0.68798, 2.3397, 2.4564, 1.5834], rtol=5e-5, src="study10.html image jurdivers.GIF: Shannon indx" + FIVE),
    page("fisher_alpha", [1.2399, 1.3087, 0.6075, 3.5391, 3.3486, 2.0784], rtol=5e-5, src="study10.html image jurdivers.GIF: Fisher alpha" + FIVE),
    r("pleuromya_rarefied", c["rarefied_pleuromya"], 1e-9, "vegan::rarefy of PLEUR at 428, 439, 720, 1748, 1760"),
    r("ca_eigenvalues", c["eigenvalues"], 1e-9, "vegan::cca(x) unconstrained eigenvalues (all-zero taxon Nucleo excluded)"),
]
c = R["case11"]
E["case11_brachiopod_directions.py"] = [
    page("mean_direction", 36.876, atol=5e-4, src="study11.html image directional.GIF: Mean 36,876" + HALF),
    page("rbar", 0.1245, atol=5e-5, src="study11.html image directional.GIF: R 0,1245" + HALF),
    eq("n", c["n"], f"{RS}: rows of directions.dat (the page says 94 specimens)"),
    r("rayleigh_p", c["rayleigh_p_mardia"], 1e-9, "Mardia (1972) second-order p at n = 93 from circular's Rbar (circular itself prints the first-order p for n >= 50); page: p(rand) > 0,1"),
    r("axial_rbar", c["axial_rbar"], 1e-12, "circular::rayleigh.test on doubled angles"),
    r("axial_p", c["axial_p_mardia"], 1e-9, "Mardia (1972) second-order p for doubled angles"),
    r("rao_U", c["rao_U"], 1e-9, "circular::rao.spacing.test statistic"),
    r("hinge_axial_p", c["obhl_axial_p_mardia"], 1e-9, "Mardia (1972) second-order p for doubled OBHL angles"),
]
c = R["case12"]
E["case12_phanerozoic_diversity.py"] = [
    page("peak_frequency", 0.005446, atol=0.000495, src="study12.html image periodogram.gif: Peak f 0,005446; tolerance one step of the 8-fold oversampled grid, 1/(252.5 x 8)"),
    page("peak_power", 4.745, atol=5e-4, src="study12.html image periodogram.gif: Peak pow 4,745" + HALF + "; the grid maximum depends on the grid: it is 4.745 at 8- and 16-fold oversampling but 4.765 at 32-fold"),
    page("peak_period", 184.0, atol=0.5, src="study12.html: 'a period of 184 million years'" + HALF),
    page("second_peak_frequency", 0.039, atol=0.0005, src="study12.html: 'the next highest peak is found at approximately f=0.039'" + HALF),
    r("peak_frequency", c["peak_frequency"], 1e-12, "lomb::lsp(ofac = 8) grid, least-squares power (lsp's own tau is not Scargle's)"),
    r("peak_power", c["peak_power"], 1e-9, "least-squares fit on cos/sin divided by 2 var(y) on lsp's grid"),
    r("peak_p", c["peak_p"], 1e-9, "Press et al. false-alarm probability with lsp's effective frequencies 2 n.out/ofac; PAST 1.x printed 0,5443"),
    r("second_peak_frequency", c["second_peak_frequency"], 1e-12, "highest power in 0.03-0.05 on the same grid"),
    page("exp_intercept", 7.6911, atol=5e-5, src="study12.html image exponential.gif: 7,6911" + HALF),
    page("exp_slope", 0.0071938, atol=5e-8, src="study12.html image exponential.gif: 0,0071938" + HALF),
    page("exp_r", 0.9894, atol=5e-5, src="study12.html image exponential.gif: r = 0,9894" + HALF),
    r("turnover_slope", c["turnover_slope"], 1e-10, "lm(E/DT ~ O/DT) over all 79 rows"),
    r("turnover_r", c["turnover_r"], 1e-10, "cor(O/DT, E/DT)"),
    eq("n_late", 45, "study12.html: cut the first 34 rows (PRE to UFI) of the 79 in fr2.dat"),
]
c = R["case13"]
E["case13_isotope_cycles.py"] = [
    page("peak_frequency", 1 / 0.003 - 322.6, atol=0.125, src="study13.html image milperiod.GIF: Peak f 322,6, the mirror of 1/0.003 - 322.6 = 10.73 cycles/Myr; tolerance one step of the 8-fold grid, 1/(1.002 x 8)"),
    page("peak_power", 27.54, atol=0.005, src="study13.html image milperiod.GIF: Peak pow 27,54" + HALF + "; the grid maximum depends on the grid: it is 27.54 at 4- and 8-fold oversampling but 27.59 at 16-fold"),
    page("obliquity_frequency", 24.0, atol=0.5, src="study13.html: the page puts the obliquity (41 kyr) peak at 24 cycles/Myr" + HALF),
    r("peak_frequency", c["peak_frequency"], 1e-12, "lomb::lsp(ofac = 8, to = 50) grid, least-squares power"),
    r("peak_power", c["peak_power"], 1e-9, "least-squares fit on cos/sin divided by 2 var(y)"),
    r("peak_p", c["peak_p"], 1e-8, "Press et al. false-alarm probability, effective frequencies 2 n.out/ofac"),
    r("obliquity_frequency", c["obliquity_frequency"], 1e-12, "highest power in 20-30 cycles/Myr"),
    r("precession_frequency", c["precession_frequency"], 1e-12, "highest power in 35-50 cycles/Myr (the page reads it as 43)"),
    r("acf_35_80_110", c["acf_35_80_110"], 1e-10, "stats::acf at lags 35, 80, 110 (the page's plotted peaks; PAST 1.x's estimator differs)"),
    eq("acf_max_lag_after_20", c["acf_max_lag_after_20"], f"{RS}: stats::acf lag of the largest value beyond lag 20"),
    eq("n", 335, "composite.dat: 335 samples over the last 1 Myr at 3 kyr spacing"),
]
out = {k: {"checks": E[k]} for k in sorted(E)}
open("recipes/past/expected.json", "w").write(json.dumps(out, indent=1) + "\n")
