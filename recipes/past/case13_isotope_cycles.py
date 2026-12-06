"""PAST case 13: do benthic d18O values of the last million years carry the Milankovitch periods?

Lomb periodogram of the composite V19-30/ODP 677 series (3 kyr spacing) with the mean removed, Press
normalisation and an 8-fold oversampled grid up to 50 cycles/Myr. PAST 1.x reported the highest peak at 322.6,
consistent with its mirror image (1/0.003 - 10.7 cycles/Myr) on a grid running to the sampling rate. Peaks near 24
and 42 cycles/Myr are obliquity (41 kyr) and precession (23 kyr). The autocorrelation here (stats::acf convention)
does not show the page's peaks at lags 35, 80 and 110, whose plotted values exceed 1, so PAST 1.x used another
estimator.
The four-sinusoid fit has no palaeokit operation (no harmonic regression).
"""

import palaeokit as pk
from _data import legacy


def main():
    core = pk.read_past(legacy("composite.dat"), kind="measurements")
    myr, d18o = core.column("MYR"), core.column("d18O")
    spectrum = pk.lomb_scargle(d18o, t=myr, detrend="mean", normalisation="press", oversampling=8, max_frequency=50)
    f, power = spectrum.frequency, spectrum.power
    bands = {"obliquity_frequency": (f > 20) & (f < 30), "precession_frequency": (f > 35) & (f < 50)}
    acf = pk.acf(d18o, t=myr, max_lag=166).acf
    return {"n": len(myr), "peak_frequency": spectrum.peak_frequency, "peak_period_kyr": 1000 * spectrum.peak_period,
            "peak_power": spectrum.peak_power, "peak_p": spectrum.p_value,
            **{name: float(f[band][power[band].argmax()]) for name, band in bands.items()},
            "acf_35_80_110": [float(acf[k]) for k in (35, 80, 110)],
            "acf_max_lag_after_20": int(acf[20:].argmax()) + 20}


if __name__ == "__main__":
    print(main())
