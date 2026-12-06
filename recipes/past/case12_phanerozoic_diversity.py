"""PAST case 12: are post-Permian family extinctions periodic, is diversity growth exponential, and does turnover hold?

Lomb periodogram of extinctions (EXT) from the Kazanian (Permian) to the Recent, with the mean removed, Press
normalisation and an 8-fold oversampled grid (the default grid is too coarse to resolve a peak as long as the
250 Myr record); an exponential fit as OLS of ln(diversity) on time (ols transforms only to log10 on both axes, so
numpy takes the log); and OLS of extinction on origination rate (E/DT on O/DT) over the whole file. PAST 1.x's
p(random) differs from this false-alarm probability. The logistic fit to the Palaeozoic has no palaeokit operation.
"""

import numpy as np
import palaeokit as pk
from _data import legacy


def main():
    fr2 = pk.read_past(legacy("fr2.dat"), kind="measurements")
    late = pk.select(fr2, list(fr2.samples[fr2.samples.index("KAZ"):]),
                     reason="Kazanian to Recent (Raup & Sepkoski 1984)")
    time = late.column("TIME")
    spectrum = pk.lomb_scargle(late.column("EXT"), t=time, detrend="mean", normalisation="press", oversampling=8)
    f, power = spectrum.frequency, spectrum.power
    band = (f > 0.03) & (f < 0.05)  # around the 26 Myr "period of doom"
    growth = pk.ols(time, np.log(late.column("DIV")))
    turnover = pk.ols("O/DT", "E/DT", data=fr2)
    return {"n_late": len(time), "peak_frequency": spectrum.peak_frequency, "peak_period": spectrum.peak_period,
            "peak_power": spectrum.peak_power, "peak_p": spectrum.p_value,
            "second_peak_frequency": float(f[band][power[band].argmax()]),
            "exp_intercept": growth.intercept, "exp_slope": growth.slope, "exp_r": float(np.sqrt(growth.r_squared)),
            "turnover_slope": turnover.slope, "turnover_r": float(np.sqrt(turnover.r_squared)),
            "turnover_p": turnover.slope_test["p_value"]}


if __name__ == "__main__":
    print(main())
