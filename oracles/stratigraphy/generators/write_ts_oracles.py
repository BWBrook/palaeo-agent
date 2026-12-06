# Writes the hand-derived oracle files it names; run from the repository root: uv run python oracles/stratigraphy/generators/write_ts_oracles.py
"""Hand-derived exact and edge oracle files for the time-series operations."""
import json, math
from pathlib import Path
OUT = Path("oracles/stratigraphy")

def dump(name, spec):
    (OUT / name).write_text(json.dumps(spec, indent=1) + "\n")

def case(cid, op, args, expect):
    return {"id": cid, "operation": op, "steps": [{"id": "r", "op": op, "args": args}], "expect": expect}

def close(path, value, rtol, atol, reason, **kw):
    return {"path": path, "value": value, "rtol": rtol, "atol": atol, "reason": reason, **kw}

tu = [0, 0.7, 1.9, 3.1, 4.0, 5.6, 6.2, 7.5, 8.9, 10.0]
ys = [3 * math.sin(2 * math.pi * 0.2 * t + 0.4) for t in tu]
mean = math.fsum(ys) / len(ys)
var = math.fsum((y - mean) ** 2 for y in ys) / (len(ys) - 1)
press_peak = math.fsum(y * y for y in ys) / (2 * var)
quarter = [0, 1, 0, -1, 0]
lomb = [
    case("pure-sinusoid-none-standard", "lomb_scargle", {"x": ys, "t": tu, "detrend": "none", "normalisation": "standard"},
         [close("r.frequency", [0.1, 0.2, 0.3, 0.4, 0.5], 1e-14, 0, "grid 1/span to floor(n/2)/span in steps of 1/span"),
          close("r.peak_frequency", 0.2, 1e-14, 0, "the sinusoid's frequency is on the grid"),
          close("r.peak_power", 1.0, 1e-12, 0, "y lies in span{cos wt, sin wt}, so the no-intercept fit explains all of sum y^2")]),
    case("pure-sinusoid-none-press", "lomb_scargle", {"x": ys, "t": tu, "detrend": "none", "normalisation": "press"},
         [close("r.peak_power", press_peak, 1e-12, 0, "perfect fit: power = sum y^2 / (2 var y), evaluated from the data")]),
    case("even-quarter-wave-mean-standard", "lomb_scargle", {"x": quarter, "t": [0, 1, 2, 3, 4], "detrend": "mean", "normalisation": "standard"},
         [close("r.power", [1.0, 0.0], 0, 1e-12, "sin(pi t / 2) at f = 1/4 is fitted exactly; at the Nyquist frequency 1/2 the "
                "sine term vanishes at every sample and the cosine term is orthogonal to y")]),
    case("even-quarter-wave-mean-press", "lomb_scargle", {"x": quarter, "t": [0, 1, 2, 3, 4], "detrend": "mean", "normalisation": "press"},
         [close("r.power", [2.0, 0.0], 0, 1e-12, "sum y^2 = 2, var y = 1/2: (N - 1)/2 = 2 at f = 1/4")]),
    case("press-false-alarm-closed-form", "lomb_scargle", {"x": quarter, "t": [0, 1, 2, 3, 4], "detrend": "mean", "normalisation": "press",
                                                         "alpha": 0.5},
         [close("r.p_value", 1 - (1 - math.exp(-2.0)) ** 4, 1e-12, 0, "1 - (1 - e^-2)^M with M = 2 * 2 frequencies / 1"),
          close("r.significance_level", -math.log(1 - 0.5 ** 0.25), 1e-12, 0, "-ln(1 - (1 - alpha)^(1/M)), alpha = 1/2, M = 4")]),
]
alt = [1, -1, 1, -1, 1, -1]
acf_cases = [
    case("alternating-acf", "acf", {"x": alt, "max_lag": 3},
         [close("r.acf", [1, -5 / 6, 4 / 6, -3 / 6], 1e-15, 0, "r_k = (-1)^k (n - k)/n for an alternating zero-mean series"),
          close("r.band", 1.959963984540054 / math.sqrt(6), 1e-12, 0, "z_0.975 / sqrt(6), z to 16 digits")]),
    case("alternating-ccf", "ccf", {"x": alt, "y": alt, "max_lag": 2},
         [{"path": "r.lags", "compare": "exact", "value": [-2, -1, 0, 1, 2]},
          close("r.ccf", [4 / 6, -5 / 6, 1, -5 / 6, 4 / 6], 1e-15, 0, "the cross-correlation of a series with itself is its acf, symmetric in lag")]),
]
z1 = 14 / math.sqrt(6 * 5 * 17 / 18)
z2 = 3 / math.sqrt(120 / 18)
mk = [
    case("increasing-line", "mann_kendall", {"x": [3, 5, 7, 9, 11, 13], "t": [1, 2, 3, 4, 5, 6]},
         [{"path": "r.statistic", "compare": "exact", "value": 15},
          close("r.variance", 6 * 5 * 17 / 18, 1e-15, 0, "n(n-1)(2n+5)/18 with no ties"),
          close("r.p_value", math.erfc(z1 / math.sqrt(2)), 1e-12, 0, "two-sided normal tail of (S - 1)/sqrt(var S), by erfc"),
          close("r.tau", 1.0, 1e-15, 0, "every pair concordant"),
          close("r.sen_slope", 2.0, 1e-15, 0, "y = 2t + 1"), close("r.sen_intercept", 1.0, 1e-15, 0, "y = 2t + 1")]),
    case("ties", "mann_kendall", {"x": [1, 1, 2, 2], "t": [1, 2, 3, 4]},
         [{"path": "r.statistic", "compare": "exact", "value": 4},
          close("r.variance", 120 / 18, 1e-15, 0, "(4*3*13 - 2*(2*1*9))/18 for two tied pairs"),
          close("r.z", z2, 1e-15, 0, "(S - 1)/sqrt(var S)"),
          close("r.tau", 4 / math.sqrt(24), 1e-15, 0, "S / sqrt((n0 - n1) n0) with n0 = 6, n1 = 2"),
          close("r.sen_slope", 5 / 12, 1e-15, 0, "median of pairwise slopes 0, 0, 1/3, 1/2, 1/2, 1")]),
]
tl = [0.0, 0.4, 1.5, 2.1, 3.7, 4.2, 5.9, 7.0, 7.3, 9.1]
lo = [
    case("line-degree-1", "loess", {"x": [3 + 2 * t for t in tl], "t": tl, "span": 0.5, "degree": 1},
         [close("r.smooth", [3 + 2 * t for t in tl], 1e-12, 0, "local linear fits reproduce a straight line", scale="max")]),
    case("parabola-degree-2-robust", "loess", {"x": [1 - t + 0.5 * t * t for t in tl], "t": tl, "span": 0.6, "degree": 2,
                                                "robustness_iterations": 2},
         [close("r.smooth", [1 - t + 0.5 * t * t for t in tl], 1e-11, 0,
                "local quadratic fits reproduce a parabola; zero residuals leave robustness weights at 1", scale="max")]),
    case("constant-degree-0", "loess", {"x": [4.0] * 10, "t": tl, "span": 0.3, "degree": 0},
         [close("r.smooth", [4.0] * 10, 1e-15, 0, "a weighted mean of a constant")]),
]
y5 = [1, 5, 2, 8, 3]
rs = lambda cid, stat, w, edges, value, reason: case(cid, "running_smooth", {"x": y5, "statistic": stat, "window": w, "edges": edges},
                                                     [close("r.smooth", value, 1e-15, 0, reason)])
running = [
    rs("median-keep", "median", 3, "keep", [1, 2, 5, 3, 3], "medians of (1,5,2), (5,2,8), (2,8,3); ends copied"),
    rs("median-constant", "median", 3, "constant", [2, 2, 5, 3, 3], "ends repeat the nearest full-window median"),
    rs("median-tukey", "median", 3, "tukey", [1, 2, 5, 3, 3], "median(1, 2, 2 - 2(5 - 2)) = 1; median(3, 3, 3 - 2(5 - 3)) = 3"),
    rs("mean-nan", "mean", 3, "nan", [None, 8 / 3, 5, 13 / 3, None], "means of three; half-window ends undefined"),
    rs("mean-shrink", "mean", 3, "shrink", [3, 8 / 3, 5, 13 / 3, 5.5], "ends average the two samples available"),
]
dump("timeseries.exact.json", {"class": "exact", "source": {"kind": "closed forms and hand derivations",
      "note": "pure sinusoids on the grid, alternating series, monotone lines and hand-computed windows; each formula is stated "
              "in its case's reason"}, "cases": lomb + acf_cases + mk + lo + running})

def raises(cid, op, args, code, steps=()):
    return {"id": cid, "operation": op, "steps": [*steps, {"id": "r", "op": op, "args": args}], "raises": code}

uneven = [0, 1, 2, 4, 5, 6]
y6 = [1.0, 3.0, 2.0, 5.0, 4.0, 6.0]
edge = [
    raises("acf-uneven", "acf", {"x": y6, "t": uneven}, "uneven_spacing"),
    raises("ccf-uneven", "ccf", {"x": y6, "y": y6[::-1], "t": uneven}, "uneven_spacing"),
    raises("acf-constant", "acf", {"x": [2.0] * 6}, "constant_series"),
    raises("acf-nan", "acf", {"x": {"$array": [1, 2, "nan", 4, 5]}}, "invalid_numeric"),
    raises("acf-lag-too-large", "acf", {"x": y6, "max_lag": 6}, "invalid_lag"),
    raises("acf-counts", "acf", {"x": "@c"}, "wrong_kind", [{"id": "c", "op": "counts", "args": {"x": [[1], [2], [3]]}}]),
    raises("acf-missing", "acf", {"x": "@m"}, "missing_values",
           [{"id": "m", "op": "measurements", "args": {"x": [[1.0], [None], [3.0], [2.0]], "positions": [1, 2, 3, 4]}}]),
    raises("mann-kendall-all-tied", "mann_kendall", {"x": [3.0] * 7}, "constant_series"),
    raises("mann-kendall-inf", "mann_kendall", {"x": {"$array": [1, 2, "inf", 4]}}, "invalid_numeric"),
    raises("mann-kendall-two", "mann_kendall", {"x": [1.0, 2.0]}, "insufficient_samples"),
    raises("mann-kendall-duplicated-t", "mann_kendall", {"x": y6, "t": [0, 1, 1, 2, 3, 4]}, "order_mismatch"),
    raises("mann-kendall-unaligned-t", "mann_kendall", {"x": y6, "t": [0, 1, 2]}, "pair_alignment"),
    raises("lomb-constant", "lomb_scargle", {"x": [1.0] * 8, "t": uneven + [7, 9], "detrend": "mean", "normalisation": "standard"}, "constant_series"),
    raises("lomb-nonmonotonic-t", "lomb_scargle", {"x": y6, "t": [0, 2, 1, 3, 4, 5], "detrend": "mean", "normalisation": "press"}, "order_mismatch"),
    raises("lomb-oversampling", "lomb_scargle", {"x": y6, "t": uneven, "detrend": "mean", "normalisation": "press", "oversampling": 0}, "invalid_option"),
    raises("lomb-detrend", "lomb_scargle", {"x": y6, "t": uneven, "detrend": "quadratic", "normalisation": "press"}, "invalid_option"),
    raises("lomb-empty-band", "lomb_scargle", {"x": y6, "t": uneven, "detrend": "mean", "normalisation": "press", "min_frequency": 10.0}, "empty_frequency_grid"),
    raises("loess-span-zero", "loess", {"x": y6, "span": 0.0}, "invalid_span"),
    raises("loess-span-above-one", "loess", {"x": y6, "span": 1.5}, "invalid_span"),
    raises("loess-span-too-few", "loess", {"x": y6, "span": 0.3, "degree": 2}, "invalid_span"),
    raises("loess-span-degree-plus-one", "loess", {"x": [float(v) for v in range(10)], "span": 0.2, "degree": 1}, "invalid_span"),
    raises("lomb-exactly-linear", "lomb_scargle", {"x": [0.5 + 0.25 * t for t in uneven], "t": uneven, "detrend": "linear",
                                                   "normalisation": "standard"}, "constant_series"),
    raises("loess-nan", "loess", {"x": {"$array": [1, "nan", 2, 3]}, "span": 0.9}, "invalid_numeric"),
    raises("running-even-window", "running_smooth", {"x": y6, "statistic": "mean", "window": 4, "edges": "nan"}, "invalid_window"),
    raises("running-window-too-long", "running_smooth", {"x": y6, "statistic": "median", "window": 7, "edges": "keep"}, "invalid_window"),
    raises("running-tukey-mean", "running_smooth", {"x": y6, "statistic": "mean", "window": 3, "edges": "tukey"}, "invalid_option"),
]
dump("timeseries.edge.json", {"class": "edge", "source": {"kind": "adversarial inputs with the refusal each must produce"},
                              "cases": edge})
