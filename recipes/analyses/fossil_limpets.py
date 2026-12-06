"""Fossil Lottia edmitchelli: do AutoMorph and caliper measurements of the same 136 shells give different
width-length scaling exponents?

Core of analyses/fossil-limpets (amended report): RMA of log10 width on log10 length for each measurement
definition with the exact magnitude interval and test of magnitude 1, then the paired specimen bootstrap of the
slope difference (AutoMorph minus caliper; 9,999 resamples, seed 9112026) with its Monte Carlo endpoint bands.
Left out: figures and the descriptive raw ranges.
"""

import palaeokit as pk
from _data import analysis

CALIPER = ("Length_Caliper_mm", "Width_Caliper_mm")  # (x, y): length and width
AUTOMORPH = ("MajorAxisLength_AutoMorph_mm", "MinorAxisLength_AutoMorph_mm")


def main():
    m = pk.read_table(analysis("fossil-limpets", "source", "STable1_2DLimpets.csv"), kind="measurements",
                      id_column="ObjectID", columns=CALIPER + AUTOMORPH)  # the archived supplementary table
    fits = [pk.rma(*xy, data=m, transform="log10", confidence=0.95, null_magnitude=1.0) for xy in (CALIPER, AUTOMORPH)]
    paired = pk.rma_paired(*CALIPER, *AUTOMORPH, data=m, transform="log10", replicates=9999, seed=9112026)
    b = paired.bootstrap
    return {"n": paired.n, "slopes": [f.slope for f in fits], "correlations": [f.correlation for f in fits],
            "intervals": [list(f.inference["magnitude_interval"]) for f in fits],
            "p_magnitude_1": [f.inference["magnitude_test"]["p_value"] for f in fits],
            "difference": paired.difference, "interval": list(b.interval), "standard_error": b.standard_error,
            "endpoint_bands": [list(e["band"]) for e in b.endpoint_bands], "resolution": b.resolution,
            "sign_changes": [b.sign_changes["a"], b.sign_changes["b"]]}


if __name__ == "__main__":
    print(main())
