"""PAST case 5: is skull growth in the rhynchosaur Scaphonyx isometric, or allometric (a peramorphic broadening)?

Log10 reduced major axis of frontal width, parietal width and upper tooth-plate width on skull length, each with
the exact (Pitman-Morgan) test of slope 1. PAST 1.x printed p(a=1) = 1.3E-8 for FRONW, which its own slope and
standard error do not support; the exact test does not reject isometry there. Isometry of UTWID is rejected, but
with slope > 1 (UTWID outgrows SKULL), the reverse of the page's suggested answer. Univariate statistics and the
correlation matrix are left out (no palaeokit operation for skewness or a correlation matrix).
"""

import palaeokit as pk
from _data import legacy


def main():
    skulls = pk.read_past(legacy("rhynch.dat"), kind="measurements")
    fits = {v: pk.rma("SKULL", v, data=skulls, transform="log10", confidence=0.95, null_magnitude=1.0)
            for v in ("FRONW", "PARW", "UTWID")}
    return {"n": fits["FRONW"].n, "slope": [f.slope for f in fits.values()],
            "slope_FRONW": fits["FRONW"].slope, "intercept_FRONW": fits["FRONW"].intercept,
            "r_FRONW": fits["FRONW"].correlation,
            "slope_interval": [list(f.inference["magnitude_interval"]) for f in fits.values()],
            "isometry_p": [f.inference["magnitude_test"]["p_value"] for f in fits.values()]}


if __name__ == "__main__":
    print(main())
