"""Write oracles/diversity/*.exact.json and *.edge.json from closed forms and exact enumeration.

    uv run python oracles/diversity/exact_generator.py

Expected values come from rational arithmetic (fractions.Fraction), brute-force enumeration of subsets
and orderings, or 60-digit decimal bisection, written here independently of palaeokit (which this
script never imports).
"""

import itertools
import json
import math
from decimal import Decimal, getcontext
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
GENERATOR = "oracles/diversity/exact_generator.py"


def step(id_, op, **args):
    return {"id": id_, "op": op, "args": args}


def counts(rows, id_="c", **extra):
    return step(id_, "counts", x=rows, **extra)


def close(path, value, rtol=1e-12, atol=0.0, reason="exact rational value rounded once to double"):
    return {"path": path, "value": value, "rtol": rtol, "atol": atol, "reason": reason}


def case(id_, steps, expect, operation):
    return {"id": id_, "operation": operation, "steps": steps, "expect": expect}


def refusal(id_, steps, code, operation):
    return {"id": id_, "operation": operation, "steps": steps, "raises": code}


def write(name, kind, cases, note):
    source = {"generator": GENERATOR, "kind": "closed forms and exact enumeration" if kind == "exact" else
              "adversarial inputs with the refusal or caution each must produce", "note": note}
    path = HERE / f"{name}.{kind}.json"
    path.write_text(json.dumps({"class": kind, "source": source, "cases": cases}, indent=1) + "\n")
    print("wrote", path.relative_to(HERE.parents[1]), len(cases), "cases")


def fl(x):
    return float(x)


# ---------------------------------------------------------------------------------------------------------------------
# Closed forms

def proportions(row):
    n = sum(row)
    return [F(v, n) for v in row if v]


def chao1(row, form, small_sample=True):
    pos = [v for v in row if v]
    n, s, f1, f2 = sum(pos), len(pos), pos.count(1), pos.count(2)
    factor = F(n - 1, n) if small_sample else 1
    if form == "bias_corrected":
        return s + factor * F(f1 * (f1 - 1), 2 * (f2 + 1))
    return s + factor * (F(f1 * f1, 2 * f2) if f2 else F(f1 * (f1 - 1), 2))


def ace(row):
    pos = [v for v in row if v]
    rare = [v for v in pos if v <= 10]
    s_abund = len(pos) - len(rare)
    n_rare, f1 = sum(rare), rare.count(1)
    c = 1 - F(f1, n_rare)
    weighted = sum(k * (k - 1) * rare.count(k) for k in range(1, 11))
    gamma = F(weighted) * len(rare) / (c * n_rare * (n_rare - 1)) - 1
    return s_abund + len(rare) / c + max(gamma, F(0)) * f1 / c


def chao_jost(row):
    pos = [v for v in row if v]
    n, f1, f2 = sum(pos), pos.count(1), pos.count(2)
    if f1 == 0:
        return F(1)
    numerator = (n - 1) * (f1 if f2 else f1 - 1)
    return 1 - F(f1, n) * F(numerator, numerator + (2 * f2 if f2 else 2))


def fisher_alpha(n, s):
    """Root of S = a ln(1 + N/a) by 60-digit decimal bisection."""
    getcontext().prec = 60
    n, s = Decimal(n), Decimal(s)
    low, high = Decimal("1e-12"), Decimal(1)
    g = lambda a: a * (1 + n / a).ln() - s  # noqa: E731
    while g(high) <= 0:
        high *= 2
    for _ in range(400):
        mid = (low + high) / 2
        if g(mid) > 0:
            high = mid
        else:
            low = mid
    return float((low + high) / 2)


# ---------------------------------------------------------------------------------------------------------------------
# Enumerations

def rarefaction_moments(row, m):
    population = [taxon for taxon, count in enumerate(row) for _ in range(count)]
    richness = [len({population[i] for i in draw}) for draw in itertools.combinations(range(len(population)), m)]
    mean = F(sum(richness), len(richness))
    variance = sum((value - mean) ** 2 for value in richness) / len(richness)
    return mean, variance


def rarefied_coverage(row, m):
    n = sum(row)
    return 1 - sum(F(x, n) * F(math.comb(n - x, m), math.comb(n - 1, m)) for x in row if x and n - x >= m)


def accumulation_mean(present, k):
    sites = range(len(present))
    values = [sum(any(present[i][j] for i in subset) for j in range(len(present[0])))
              for subset in itertools.combinations(sites, k)]
    return F(sum(values), len(values))


def sqs_moments(row, quorum, approximation):
    """Mean and variance of divDyn-rule SQS richness over every ordering of the labelled specimens."""
    pos = [v for v in row if v]
    n, f1 = sum(pos), pos.count(1)
    u = 1 - F(f1, n)
    shares = [F(v, n) * u for v in pos]
    q = F(quorum)
    specimens = [t for t, v in enumerate(pos) for _ in range(v)]
    values = []
    for order in itertools.permutations(specimens):
        first = list(dict.fromkeys(order))
        cumulative, taken = F(0), 0
        for taxon in first:
            cumulative += shares[taxon]
            if cumulative <= q:
                taken += 1
            else:
                break
        values.append(max(taken, 1) if approximation == "under" else taken + 1)
    mean = F(sum(values), len(values))
    return mean, sum((v - mean) ** 2 for v in values) / len(values)


def fixed_margin_tail(a, b):
    """Exact conditional tail P(X2 >= observed) over 2 x k tables with both margins fixed (hypergeometric weights)."""
    totals = [sum(a), sum(b)]
    margins = [x + y for x, y in zip(a, b)]
    n = sum(margins)
    expected = [[F(m * t, n) for t in totals] for m in margins]

    def statistic(column_a):
        cells = [[x, m - x] for x, m in zip(column_a, margins)]
        return sum((cells[i][j] - expected[i][j]) ** 2 / expected[i][j] for i in range(len(margins)) for j in range(2))

    observed = statistic(a)
    tail = total = F(0)
    for column_a in itertools.product(*[range(m + 1) for m in margins]):
        if sum(column_a) != totals[0]:
            continue
        weight = F(math.prod(math.comb(m, x) for m, x in zip(margins, column_a)), math.comb(n, totals[0]))
        total += weight
        if statistic(column_a) >= observed:
            tail += weight
    assert total == 1
    return observed, tail


# ---------------------------------------------------------------------------------------------------------------------

def alpha_exact():
    cases = []
    shannon = [1.5 * math.log(2), math.log(2), math.log(4), 0.0]
    cases.append(case("hand-richness", [counts([[3, 0, 1], [2, 2, 4], [0, 0, 9]]), step("r", "richness", x="@c")],
                      [close("r.values", [2, 3, 1], reason="count of positive cells")], "richness"))
    cases.append(case("hand-shannon", [counts([[2, 1, 1, 0], [5, 5, 0, 0], [1, 1, 1, 1], [7, 0, 0, 0]]),
                                       step("r", "shannon", x="@c")],
                      [close("r.values", shannon, atol=1e-16, reason="1.5 ln 2, ln 2, ln 4, 0 from the definition")], "shannon"))
    cases.append(case("hand-shannon-abundance", [step("a", "abundance", x=[[0.5, 0.25, 0.25]], basis="proportion"),
                                                 step("r", "shannon", x="@a")],
                      [close("r.values", [1.5 * math.log(2)], reason="1.5 ln 2")], "shannon"))
    for form, value in (("gini_simpson", F(5, 8)), ("dominance", F(3, 8)), ("inverse", F(8, 3))):
        cases.append(case(f"hand-simpson-{form}", [counts([[2, 1, 1]]), step("r", "simpson", x="@c", form=form)],
                          [close("r.value", fl(value), reason="D = 1/4 + 1/16 + 1/16 = 3/8")], "simpson"))
    cases.append(case("hand-berger_parker", [counts([[6, 3, 1], [1, 1, 0]]), step("r", "berger_parker", x="@c")],
                      [close("r.values", [0.6, 0.5])], "berger_parker"))
    cases.append(case("hand-berger_parker-abundance", [step("a", "abundance", x=[[20, 50, 30]], basis="percent"),
                                                       step("r", "berger_parker", x="@a")], [close("r.value", 0.5)], "berger_parker"))
    chao_rows = [[1, 1, 2, 5, 9], [1, 1, 1, 1], [5], [3, 2, 2, 1], [4, 4, 3]]
    for form, small_sample in itertools.product(("bias_corrected", "classic"), (True, False)):
        suffix = "" if small_sample else "-uncorrected"
        cases.append(case(f"rational-chao1-{form}{suffix}", [counts([r + [0] * (5 - len(r)) for r in chao_rows]),
                                                            step("r", "chao1", x="@c", form=form, small_sample=small_sample)],
                          [close("r.values", [fl(chao1(r, form, small_sample)) for r in chao_rows],
                                 reason="rational closed form rounded once; all-singleton, one-taxon and f1 = 0 rows included")],
                          "chao1"))
    ace_rows = [[1, 2, 0, 0, 0], [1, 1, 2, 3, 15], [2, 2, 3, 1, 12], [1, 4, 6, 11, 30]]
    cases.append(case("rational-ace", [counts(ace_rows), step("r", "ace", x="@c")],
                      [close("r.values", [fl(ace(r)) for r in ace_rows], rtol=1e-14,
                             reason="rational closed form; a few float operations in the implementation")], "ace"))
    fisher_rows = [[20, 30, 15, 12], [1, 2, 0, 0], [5, 0, 0, 0], [3, 1, 1, 1]]
    cases.append(case("decimal-bisection-fisher_alpha", [counts(fisher_rows), step("r", "fisher_alpha", x="@c")],
                      [close("r.values", [fisher_alpha(sum(r), sum(1 for v in r if v)) for r in fisher_rows], rtol=1e-13,
                             reason="root of S = a ln(1 + N/a) by 60-digit bisection; Brent's method stops near 4 ulp")],
                      "fisher_alpha"))
    write("alpha", "exact", cases, "Hand truth tables and rational closed forms for richness, Shannon, every Simpson form, "
          "Berger-Parker, both Chao1 forms and ACE; Fisher's alpha by high-precision bisection")


def hill_exact():
    p = [F(1, 2), F(1, 4), F(1, 4)]
    q05 = (math.sqrt(0.5) + 2 * 0.5) ** 2
    expected = [3.0, 2 ** 1.5, fl(1 / sum(v * v for v in p)), q05, 2.0]
    cases = [case("hand-hill-q2", [counts([[2, 1, 1]]), step("r", "hill", x="@c", q=2)], [close("r.value", 8 / 3)], "hill"),
             case("hand-hill-profile", [counts([[2, 1, 1], [1, 1, 1]]),
                                        step("r", "hill", x="@c", q={"$array": [0, 1, 2, 0.5, "inf"]})],
                  [close("r.profile", [expected, [3.0, 3.0, 3.0, 3.0, 3.0]], rtol=1e-14,
                         reason="D0 = 3, D1 = 2^1.5, D2 = 8/3, D0.5 = (sqrt(1/2) + 1)^2, Dinf = 2; even sample gives 3")], "hill")]
    write("hill", "exact", cases, "Hill numbers of a 1/2, 1/4, 1/4 sample and an even sample, from the definition")


def diversity_exact():
    h = -(2 / 3 * math.log(2 / 3) + 1 / 3 * math.log(1 / 3))
    cases = [case("enumerated-bootstrap-percentiles", [counts([[2, 1]]),
                                                       step("r", "diversity", x="@c", indices=["richness", "shannon"], ci=0.95,
                                                            n_boot=4000, seed=11)],
                  [close("r.table.shannon", [h]), close("r.table.shannon_lower", [0.0], atol=1e-15),
                   close("r.table.shannon_upper", [h], reason="the multinomial(3; 2/3, 1/3) replicate distribution puts mass "
                         "1/3 on H = 0 and 2/3 on H(2,1); the 2.5% and 97.5% quantiles are these atoms"),
                   close("r.table.richness_lower", [1.0], reason="richness is 1 with probability 1/3, 2 with probability 2/3"),
                   close("r.table.richness_upper", [2.0])], "diversity"),
             case("hand-diversity-abundance", [step("a", "abundance", x=[[0.5, 0.25, 0.25]], basis="proportion"),
                                               step("r", "diversity", x="@a", indices=["richness", "gini_simpson", "hill_2"])],
                  [close("r.table.richness", [3.0]), close("r.table.gini_simpson", [0.625]),
                   close("r.table.hill_2", [8 / 3])], "diversity")]
    write("diversity", "exact", cases, "Point values by hand; bootstrap percentile limits from the exact replicate distribution "
          "of a 2-taxon, 3-specimen sample (enumerated: 4 outcomes)")


def rarefy_exact():
    rows = [[3, 2, 1, 1], [4, 3, 2, 0]]
    expected, sd, cover = [], [], []
    for r in rows:
        for m in [1, 2, 3, 5, 7]:
            mean, variance = rarefaction_moments(r, m)
            expected.append(fl(mean))
            sd.append(math.sqrt(fl(variance)))
            cover.append(fl(rarefied_coverage(r, m)) if m < sum(r) else fl(chao_jost(r)))
    cases = [case("enumerated-rarefaction", [counts(rows), step("r", "rarefy", x="@c", sizes=[1, 2, 3, 5, 7])],
                  [close("r.estimates.expected_richness", expected, rtol=1e-14, reason="mean over all C(n, m) subsets"),
                   close("r.estimates.conditional_sd", sd, rtol=1e-12, atol=1e-15, reason="SD over all C(n, m) subsets"),
                   close("r.estimates.coverage", cover, rtol=1e-14, atol=1e-15,
                         reason="exact rational Chao-Jost coverage at m, and full-sample coverage at m = n")], "rarefy"),
             case("hand-rarefaction-minimum_total", [counts([[3, 2, 1, 1], [4, 1, 0, 0]]), step("r", "rarefy", x="@c",
                                                                                                 sizes="minimum_total")],
                  [close("r.values", [fl(rarefaction_moments([3, 2, 1, 1], 5)[0]), 2.0], rtol=1e-14,
                         reason="minimum total 5: enumerated mean, and all taxa of the 5-specimen sample")], "rarefy"),
             case("hand-rarefaction-curve", [counts([[2, 1], [3, 0]]), step("r", "rarefy", x="@c", sizes="curve")],
                  [close("r.estimates.size", [1, 2, 3, 1, 2, 3]),
                   close("r.estimates.expected_richness", [1.0, fl(rarefaction_moments([2, 1], 2)[0]), 2.0, 1.0, 1.0, 1.0],
                         rtol=1e-14, reason="per-sample grid 1..N; enumerated")], "rarefy")]
    write("rarefy", "exact", cases, "Expectation and conditional SD by enumerating every subsample; coverage as exact rationals")
    cov_rows = [[1, 1, 1, 1], [5, 1, 1, 0], [3, 2, 1, 1], [5, 1, 0, 0], [6, 0, 0, 0]]
    write("coverage", "exact", [case("rational-coverage", [counts(cov_rows), step("r", "coverage", x="@c")],
                                     [close("r.values", [fl(chao_jost(r)) for r in cov_rows], rtol=1e-15,
                                            reason="2/11, 11/14, 37/49 and boundary values 1 as exact rationals")], "coverage")],
          "Chao-Jost coverage as exact rationals, including f2 = 0 and f1 = 0 boundaries")


def accumulation_exact():
    present = [[1, 1, 0, 0, 0, 1], [1, 0, 1, 0, 0, 0], [1, 0, 1, 1, 0, 1], [1, 0, 0, 0, 0, 0], [1, 1, 1, 0, 1, 0],
               [1, 0, 0, 0, 1, 0]]
    means = [fl(accumulation_mean(present, k)) for k in range(1, 7)]
    cases = [case("enumerated-mao-tau", [step("o", "occurrences", x=present), step("r", "accumulation", x="@o", method="exact")],
                  [close("r.richness", means, rtol=1e-14, reason="mean richness over all C(6, k) site subsets")], "accumulation"),
             case("identical-sites-random", [step("o", "occurrences", x=[[1, 1, 0], [1, 1, 0], [1, 1, 0]]),
                                             step("r", "accumulation", x="@o", method="random", permutations=20, seed=4)],
                  [close("r.richness", [2.0, 2.0, 2.0]), close("r.sd", [0.0, 0.0, 0.0], atol=0,
                                                               reason="every order gives 2 taxa at every k")], "accumulation")]
    write("accumulation", "exact", cases, "Mao Tau expectation by enumerating site subsets; a design where every random order agrees")


def beta_exact():
    rows = [[1, 1, 1, 0, 0], [0, 1, 1, 1, 1], [0, 0, 0, 0, 1]]
    formulas = {"whittaker": lambda a, b, c: F(b + c, 2 * a + b + c), "cody": lambda a, b, c: F(b + c, 2),
                "routledge": lambda a, b, c: F(2 * b * c, (a + b + c) ** 2 - 2 * b * c),
                "colwell_coddington": lambda a, b, c: F(b + c, a + b + c),
                "harrison": lambda a, b, c: F(min(b, c), max(b, c) + a), "williams": lambda a, b, c: F(min(b, c), a + b + c),
                "lennon_sim": lambda a, b, c: F(min(b, c), min(b, c) + a), "lennon_gl": lambda a, b, c: F(2 * abs(b - c), 2 * a + b + c)}
    cases = []
    for name, formula in formulas.items():
        matrix = [[0.0] * 3 for _ in range(3)]
        for i, j in itertools.combinations(range(3), 2):
            a = sum(x and y for x, y in zip(rows[i], rows[j]))
            b, c = sum(rows[i]) - a, sum(rows[j]) - a
            matrix[i][j] = matrix[j][i] = fl(formula(a, b, c))
        cases.append(case(f"hand-beta-{name}", [step("o", "occurrences", x=rows), step("r", "beta_diversity", x="@o", index=name)],
                          [close("r.pairwise.values", matrix, atol=0, reason="a, b, c counted by hand; rational formula"),
                           close("r.global_whittaker", fl(F(5) / F(8, 3) - 1), reason="gamma 5, mean alpha 8/3")],
                          "beta_diversity"))
    write("beta_diversity", "exact", cases, "Koleff et al. (2003) indices from hand-counted a, b, c; global Whittaker 5/(8/3) - 1")


def sqs_exact():
    trials = 40000
    cases = []
    for approximation in ("under", "over"):
        expect = []
        k = 0
        for row in ([3, 2, 1, 1], [2, 2, 1]):
            for quorum in ("0.25", "0.45"):
                mean, variance = sqs_moments(row, quorum, approximation)
                se = math.sqrt(fl(variance) / trials)
                expect.append(close(f"r.curve.richness.{k}", fl(mean), rtol=0, atol=6 * se + 1e-12,
                                    reason=f"exact mean over all orderings of the specimens; 6 Monte Carlo standard errors at "
                                           f"{trials} trials (exact variance {fl(variance):.6g})"))
                k += 1
        cases.append(case(f"enumerated-sqs-{approximation}", [counts([[3, 2, 1, 1], [2, 2, 1, 0]]),
                                                               step("r", "sqs", x="@c", quorum=[0.25, 0.45],
                                                                    approximation=approximation, trials=trials, seed=99)],
                          expect, "sqs"))
    for approximation, value in (("under", 3.0), ("over", 4.0)):
        cases.append(case(f"tie-at-quorum-{approximation}", [counts([[2, 2, 2, 2, 2]]),
                                                             step("r", "sqs", x="@c", quorum=0.6, approximation=approximation,
                                                                  trials=50, seed=1)],
                          [close("r.value", value, atol=0, reason="five equal shares of 1/5 (u = 1): the third taxon brings the "
                                 "cumulative share exactly to 3/5, which is within the quorum, in every ordering")], "sqs"))
    write("sqs", "exact", cases, "Exact SQS richness distribution by enumerating every ordering of the labelled specimens "
          "(7! and 5!) under the divDyn rule with Good's u; quorums avoid ties with partial share sums")


def homogeneity_exact():
    observed, tail = fixed_margin_tail([2, 1, 0], [0, 1, 2])
    simulations = 19999
    se = math.sqrt(fl(tail) * (1 - fl(tail)) / simulations)
    cases = [case("weighted-enumeration-tiny-table", [step("c", "counts", x=[[2, 1, 0], [0, 1, 2]], samples=["a", "b"]),
                                                      step("r", "count_homogeneity", x="@c", pairs=[["a", "b"]],
                                                           simulations=simulations, seed=2026)],
                  [close("r.omnibus.statistic", [fl(observed)], reason="Pearson X2 = 4 by hand"),
                   close("r.pairs.0.expected_counts", [[1, 1], [1, 1], [1, 1]], atol=0),
                   close("r.p_value", [fl(tail)], rtol=0, atol=6 * se + 1 / (simulations + 1),
                         reason="exact conditional tail 3/5 over the 7 fixed-margin tables; 6 Monte Carlo standard errors "
                                "plus the (b + 1)/(m + 1) offset"),
                   close("r.taxon_tests.p_value", [0.4, 1.0, 0.4], rtol=1e-12,
                         reason="Fisher two-sided by hand: tables [[2,1],[0,3]] and [[1,2],[1,2]] of 3 + 3 specimens")],
                  "count_homogeneity")]
    write("count_homogeneity", "exact", cases, "Exact conditional tail by enumerating fixed-margin tables with hypergeometric weights")


def edges():
    cases = []
    abundance = step("a", "abundance", x=[[0.5, 0.3, 0.2]], basis="proportion")
    for op in ("fisher_alpha", "chao1", "ace", "rarefy", "coverage", "sqs", "count_homogeneity"):
        args = {"x": "@a"}
        if op == "sqs":
            args["quorum"] = 0.5
        if op == "count_homogeneity":
            args["pairs"] = "adjacent"
        cases.append(refusal(f"{op}-proportions", [abundance, step("r", op, **args)], "requires_counts", op))
        cases.append(refusal(f"{op}-raw-floats", [step("r", op, **{**args, "x": [[0.5, 0.3, 0.2]]})], "requires_counts", op))
    cases.append(refusal("diversity-bootstrap-proportions", [abundance, step("r", "diversity", x="@a", ci=0.95)],
                         "requires_counts", "diversity"))
    cases.append(refusal("diversity-chao1-proportions", [abundance, step("r", "diversity", x="@a", indices=["chao1"])],
                         "requires_counts", "diversity"))
    empty = counts([[3, 1, 0], [0, 0, 0]])
    for op in ("richness", "shannon", "simpson", "fisher_alpha", "berger_parker", "chao1", "ace", "hill", "diversity", "rarefy",
               "coverage", "sqs", "beta_diversity"):
        args = {"x": "@c"}
        if op == "sqs":
            args["quorum"] = 0.5
        cases.append(refusal(f"{op}-empty-sample", [empty, step("r", op, **args)], "empty_samples", op))
    cases.append(refusal("shannon-undeclared-floats", [step("r", "shannon", x=[[0.5, 0.5]])], "undeclared_kind", "shannon"))
    cases.append(refusal("simpson-unknown-form", [counts([[1, 2]]), step("r", "simpson", x="@c", form="simpsons")],
                         "invalid_option", "simpson"))
    cases.append(refusal("chao1-unknown-form", [counts([[1, 2]]), step("r", "chao1", x="@c", form="improved")],
                         "invalid_option", "chao1"))
    cases.append(refusal("hill-negative-q", [counts([[1, 2]]), step("r", "hill", x="@c", q=-1)], "invalid_option", "hill"))
    cases.append(refusal("diversity-unknown-index", [counts([[1, 2]]), step("r", "diversity", x="@c", indices=["margalef"])],
                         "invalid_option", "diversity"))
    single = counts([[4, 0, 1]])
    cases.append(refusal("rarefy-size-above-total", [single, step("r", "rarefy", x="@c", sizes=[6])], "size_exceeds_total", "rarefy"))
    cases.append(refusal("rarefy-size-zero", [single, step("r", "rarefy", x="@c", sizes=[0])], "invalid_sizes", "rarefy"))
    cases.append(refusal("rarefy-duplicate-sizes", [single, step("r", "rarefy", x="@c", sizes=[2, 2])], "invalid_sizes", "rarefy"))
    cases.append(refusal("rarefy-unbounded-products", [counts([[1000000000, 1000000000]]),
                                                      step("r", "rarefy", x="@c", sizes=[1000000000])], "resource_limit", "rarefy"))
    cases.append(case("rarefy-single-specimen", [counts([[1]]), step("r", "rarefy", x="@c")],
                      [{"path": "r.diagnostics", "compare": "contains_code", "value": "coverage_unavailable_single_specimen"},
                       close("r.values", [1.0], reason="one specimen, one taxon")], "rarefy"))
    cases.append(case("coverage-boundary", [counts([[5, 3, 0]]), step("r", "coverage", x="@c")],
                      [{"path": "r.diagnostics", "compare": "contains_code", "value": "coverage_boundary"}], "coverage"))
    cases.append(case("fisher_alpha-all-singletons", [counts([[1, 1, 1]]), step("r", "fisher_alpha", x="@c")],
                      [{"path": "r.warnings", "compare": "contains_code", "value": "fisher_alpha_unbounded"}], "fisher_alpha"))
    cases.append(case("ace-all-singletons", [counts([[1, 1, 1, 1]]), step("r", "ace", x="@c")],
                      [{"path": "r.warnings", "compare": "contains_code", "value": "ace_undefined"}], "ace"))
    cases.append(case("ace-no-rare-taxa", [counts([[20, 30, 15]]), step("r", "ace", x="@c")],
                      [{"path": "r.diagnostics", "compare": "contains_code", "value": "no_rare_taxa"},
                       close("r.values", [3.0], reason="no rare part: ACE = S_abund")], "ace"))
    cases.append(case("chao1-all-singletons-finite", [counts([[1, 1, 1, 1, 1]]), step("r", "chao1", x="@c", form="classic")],
                      [close("r.values", [5 + 4 / 5 * 10], reason="f2 = 0 fallback: S + (n-1)/n f1 (f1-1)/2")], "chao1"))
    cases.append(case("one-taxon-sample", [counts([[9, 0, 0]]), step("r", "diversity", x="@c",
                                                                       indices=["richness", "shannon", "gini_simpson", "chao1", "ace"])],
                      [close("r.table.richness", [1.0]), close("r.table.shannon", [0.0], atol=0),
                       close("r.table.gini_simpson", [0.0], atol=0), close("r.table.chao1", [1.0]), close("r.table.ace", [1.0])],
                      "diversity"))
    cases.append(case("sqs-quorum-not-reached", [counts([[3, 1, 1, 1]]), step("r", "sqs", x="@c", quorum=0.6, trials=50, seed=1)],
                      [{"path": "r.warnings", "compare": "contains_code", "value": "quorum_not_reached"}], "sqs"))
    cases.append(refusal("sqs-quorum-out-of-range", [counts([[3, 1]]), step("r", "sqs", x="@c", quorum=1.2)], "invalid_option", "sqs"))
    cases.append(refusal("beta-single-sample", [counts([[3, 1]]), step("r", "beta_diversity", x="@c")], "insufficient_samples",
                         "beta_diversity"))
    cases.append(refusal("accumulation-distance", [counts([[3, 1], [1, 1]]), step("d", "distance", x="@c", method="bray_curtis"),
                                                   step("r", "accumulation", x="@d")], "wrong_kind", "accumulation"))
    cases.append(case("accumulation-single-sample", [counts([[3, 1, 0]]), step("r", "accumulation", x="@c")],
                      [close("r.richness", [2.0]), {"path": "r.diagnostics", "compare": "contains_code", "value": "single_sample"}],
                      "accumulation"))
    pair_table = step("c", "counts", x=[[30, 5, 2, 0], [28, 9, 1, 3], [0, 0, 0, 0], [12, 18, 6, 2]], samples=["S1", "S2", "S3", "S4"])
    ch = "count_homogeneity"
    cases.append(refusal("homogeneity-empty-sample", [pair_table, step("r", ch, x="@c", pairs=[["S1", "S2"]], simulations=999)],
                         "empty_samples", ch))
    pair_table = step("c", "counts", x=[[30, 5, 2, 0], [28, 9, 1, 3], [10, 20, 5, 1], [12, 18, 6, 2]], samples=["S1", "S2", "S3", "S4"])
    cases.append(refusal("homogeneity-unknown-sample", [pair_table, step("r", ch, x="@c", pairs=[["S1", "Z"]], simulations=999)],
                         "unknown_pair_sample", ch))
    cases.append(refusal("homogeneity-reversed-duplicate", [pair_table, step("r", ch, x="@c", pairs=[["S1", "S2"], ["S2", "S1"]],
                                                                             simulations=999)], "invalid_pairs", ch))
    cases.append(refusal("homogeneity-extra-repeats-adjacent", [pair_table, step("r", ch, x="@c", pairs="adjacent",
                                                                                 extra_pairs=[["S2", "S1"]], simulations=999)],
                         "duplicate_pair", ch))
    cases.append(refusal("homogeneity-one-shared-taxon", [counts([[4, 0], [2, 0]], samples=["a", "b"]),
                                                          step("r", ch, x="@c", pairs=[["a", "b"]], simulations=999)],
                         "insufficient_pair_taxa", ch))
    cases.append(refusal("homogeneity-too-few-simulations", [pair_table, step("r", ch, x="@c", pairs=[["S1", "S2"]], simulations=99)],
                         "invalid_option", ch))
    write("diversity", "edge", cases, "Refusal codes and coded cautions are part of the public contract")


if __name__ == "__main__":
    alpha_exact()
    hill_exact()
    diversity_exact()
    rarefy_exact()
    accumulation_exact()
    beta_exact()
    sqs_exact()
    homogeneity_exact()
    edges()
