"""PAST case 2: are the 136 tubercles on a Paradoxides cranidium random, clustered or overdispersed?

Clark-Evans nearest-neighbour test with the convex hull as the window, as in PAST 1.x. The hull area and mean
nearest-neighbour distance agree with the page; PAST 1.x took the expected distance as 1/sqrt(pi * density)
(17.759, R = 1.2839) where Clark & Evans (1954) give 1/(2 sqrt(density)), so R and z here are larger. Either way
R > 1: the tubercles are overdispersed, as lateral inhibition would produce. No edge correction (as in the page).
"""

import palaeokit as pk
from _data import legacy


def main():
    tubercles = pk.read_past(legacy("paradox.dat"), kind="measurements")
    test = pk.clark_evans(tubercles.values, window="convex_hull", alternative="two_sided")
    return {"n": test.n, "hull_area": test.area, "mean_distance": test.mean_distance,
            "expected_distance": test.expected_distance, "R": test.statistic, "z": test.z, "p_value": test.p_value}


if __name__ == "__main__":
    print(main())
