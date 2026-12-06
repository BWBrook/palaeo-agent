"""Generate analytical morphometrics fixtures using only Python's standard library."""

import json
from itertools import product
from math import comb, cos, pi, radians, sqrt
from pathlib import Path


def case(name, op, args, expected, derivation):
    checks = []
    for path, value in expected.items():
        check = {"path": "r." + path, "value": value}
        if path in {"columns", "lengths", "values", "df"}:
            check["compare"] = "exact"
        else:
            check.update(rtol=1e-12, atol=1e-12, reason=derivation)
        checks.append(check)
    return {"id": name, "operation": op, "steps": [{"id": "r", "op": op, "args": args}], "expect": checks}


rectangle = [[0, 0], [2, 0], [2, 1], [0, 1]]
shifted = [[5, 5], [7, 5], [7, 6], [5, 6]]
layouts = []
for layout, table in (
    ("specimens_by_coordinates", [[0, 0, 2, 0, 2, 1, 0, 1, 0, 0], [5, 5, 7, 5, 7, 6, 5, 6, 5, 5]]),
    ("points_by_specimens", [[0, 0, 5, 5], [2, 0, 7, 5], [2, 1, 7, 6], [0, 1, 5, 6]]),
):
    layouts.append(case("rectangles-" + layout, "outlines", {"x": table, "layout": layout},
                        {"values": rectangle + shifted, "lengths": [4, 4]}, "Two four-vertex rectangles"))

# A diamond of circumradius 3 traced at constant speed has triangular x and y waves,
# one quarter-cycle apart. Their first amplitude is 3*8/pi^2, and even harmonics vanish.
diamond = [[5, -2], [2, 1], [-1, -2], [2, -5]]
amplitude = 24 / pi**2
raw = {"a": [[amplitude, 0]], "b": [[0, 0]], "c": [[0, 0]], "d": [[amplitude, 0]],
       "centre.x": [2], "centre.y": [-2], "reconstruction_error.max": [3 - amplitude]}
sized = {"normalisation.size": [amplitude], "a": [[1, 0]], "b": [[0, 0]], "c": [[0, 0]], "d": [[1, 0]]}

grid = list(product(range(4), range(3)))
window = [-0.5, 3.5, -0.5, 2.5]
nn_se = sqrt((4 - pi) / (4 * pi * len(grid)))
cos10 = cos(radians(10))
cases = [
    case("diamond-triangle-waves", "efa", {"x": [diamond], "harmonics": 2, "normalise": "none"}, raw,
         "Fourier series of orthogonal triangular waves of amplitude 3"),
    case("diamond-size", "efa", {"x": [diamond], "harmonics": 2, "normalise": "size"}, sized,
         "Division by the first triangular-wave amplitude gives a unit circle"),
    case("rayleigh-four-quadrants", "rayleigh", {"angles": [0, 90, 180, 270], "unit": "degrees"},
         {"statistic": 0, "p_value": 1}, "Opposite unit vectors cancel"),
    case("summary-symmetric-pair", "circular_summary", {"angles": [30, 90], "unit": "degrees"},
         {"mean_direction": 60, "mean_resultant_length": sqrt(3) / 2}, "Projection of both unit vectors on 60 degrees"),
    case("rao-equal-spacing", "rao_spacing", {"angles": list(range(0, 360, 45)), "unit": "degrees", "simulations": 99, "seed": 1},
         {"statistic": 0, "p_value": 1}, "All spacings equal 45 degrees, the minimum statistic"),
    case("rao-identical", "rao_spacing", {"angles": [25] * 6, "unit": "degrees", "simulations": 99, "seed": 1},
         {"statistic": 300, "p_value": 1 / 100}, "Five zero spacings and one 360-degree spacing attain the maximum"),
    case("watson-two-separated-arcs", "watson_u2", {"x": [0, 10, 30, 60], "y": [180, 200, 225, 250], "unit": "degrees"},
         {"p_value": 8 / comb(8, 4)}, "Eight cyclic contiguous four-point arcs maximise U2 among the 70 allocations"),
    case("watson-williams-pairs", "watson_williams", {"angles": [20, 40, 80, 100], "groups": ["a", "a", "b", "b"], "unit": "degrees"},
         {"df": [1, 2], "mean_direction": 60, "uncorrected_statistic": 2 * cos10 * (1 - cos(radians(30))) / (1 - cos10)},
         "Two equal resultant vectors of length 2 cos(10 degrees) separated by 60 degrees"),
    case("summary-radians-axial", "circular_summary", {"angles": [pi / 12, pi / 4], "unit": "radians", "axial": True},
         {"mean_direction": pi / 6, "mean_resultant_length": sqrt(3) / 2},
         "Doubled angles pi/6 and pi/2 average to pi/3 (halved back to pi/6) with resultant length cos(pi/6)"),
    case("rayleigh-radians-axial", "rayleigh", {"angles": [0, pi / 4, pi / 2, 3 * pi / 4], "unit": "radians", "axial": True},
         {"statistic": 0, "p_value": 1}, "Doubled angles lie at the four quadrants and cancel"),
    case("rao-radians-axial", "rao_spacing", {"angles": [k * pi / 4 for k in range(4)], "unit": "radians", "axial": True, "simulations": 99, "seed": 1},
         {"statistic": 0, "p_value": 1}, "Doubled angles are equally spaced at pi/2"),
    case("watson-williams-radians-axial", "watson_williams",
         {"angles": [radians(10), radians(20), radians(40), radians(50)], "groups": ["a", "a", "b", "b"], "unit": "radians", "axial": True},
         {"df": [1, 2], "mean_direction": pi / 6, "uncorrected_statistic": 2 * cos10 * (1 - cos(radians(30))) / (1 - cos10)},
         "Doubled axial angles match the 20/40 vs 80/100 degree pair; mean direction halves back to pi/6 radians"),
    case("landmark-row-order", "landmarks", {"x": [[0, 0, 4, 0, 1, 3], [1, 1, 2, 5, 0, 2]]},
         {"values": [[[0, 0], [4, 0], [1, 3]], [[1, 1], [2, 5], [0, 2]]], "columns": ["L1", "L2", "L3"]},
         "Landmarks are consecutive x,y pairs"),
    *layouts,
    case("clark-evans-unit-lattice", "clark_evans", {"points": grid, "window": window, "correction": "none"},
         {"statistic": 2, "z": 0.5 / nn_se}, "Observed nearest-neighbour distances are 1, Poisson expectation 1/2"),
    case("clark-evans-default-square", "clark_evans", {"points": [[0, 0], [0, 1], [1, 0], [1, 1]]},
         {"area": 1, "mean_distance": 1, "expected_distance": 0.25, "statistic": 4},
         "Four unit-square corners enclose area 1 and each has a neighbour one unit away. The Poisson mean is 1/(2 sqrt(4))."),
    case("ripley-unit-lattice-none", "ripley_k", {"points": grid, "window": window, "radii": [0, 0.5, 1, 1.5],
                                                   "correction": "none", "simulations": 0},
         {"K": [0, 0, 34 / 11, 58 / 11]}, "The 4 by 3 lattice has 17 undirected unit edges and 12 diagonals"),
]

if __name__ == "__main__":
    here = Path(__file__).parent
    source = {"generator": "oracles/morphometrics/closed_forms.py", "kind": "closed forms and hand-counted truth tables"}
    (here / "morphometrics.exact.json").write_text(json.dumps({"class": "exact", "source": source, "cases": cases}, indent=1) + "\n")
