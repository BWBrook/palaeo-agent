"""PAST case 11: are Eochonetes hinge lines on one bedding plane randomly oriented, unidirectional or bidirectional?

Facing directions (FDAC, 0-360 degrees, geographic convention) get the Rayleigh test against one preferred
direction, the same test on doubled angles (axial: a bidirectional alternative) and Rao's spacing test against any
departure from uniformity (seeded Monte Carlo). Hinge-line orientations (OBHL, 0-180), which PAST 1.x could not
analyse, get the axial Rayleigh test. PAST's chi-square test on 10 bins has no palaeokit operation. The file holds
93 specimens (the page says 94); its repeated (OBHL, FDAC) pairs, which read_past flags, are expected for
whole-degree readings.
"""

import palaeokit as pk
from _data import legacy


def main():
    shells = pk.read_past(legacy("directions.dat"), kind="measurements")
    facing = shells.column("FDAC")
    uni = pk.rayleigh(facing)
    axial = pk.rayleigh(facing, axial=True)
    rao = pk.rao_spacing(facing, simulations=9999, seed=20011)
    hinge = pk.rayleigh(shells.column("OBHL"), axial=True)
    return {"n": uni.n, "mean_direction": uni.mean_direction, "rbar": uni.mean_resultant_length,
            "rayleigh_p": uni.p_value, "axial_rbar": axial.mean_resultant_length, "axial_p": axial.p_value,
            "axial_mean_direction": axial.mean_direction, "rao_U": rao.statistic, "rao_p": rao.p_value,
            "hinge_axial_p": hinge.p_value}


if __name__ == "__main__":
    print(main())
