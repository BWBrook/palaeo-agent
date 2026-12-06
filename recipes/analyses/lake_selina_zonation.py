"""Lake Selina zonation: which CONISS zones emerge, and are the boundaries sensitive to count repair or weighting?

Core of analyses/lake-selina-zonation: Neotoma extraction with depths, dryland sum, proportions, CONISS (Hellinger
primary; relative abundance; each on archived and count-repaired counts) with broken-stick retention, and the
stratigraphic diagram. No ordination. Left out: the forced common-k comparison and boundary-offset bookkeeping.
"""
import importlib.util

import palaeokit as pk
from _data import analysis


def main():
    c = pk.neotoma_extract(analysis("lake-selina", "source", "neotoma-52767-download.json"), datasets=[52767],
                           units="NISP", elements=["pollen"], ecological_groups=["TRSH", "UPHE"],
                           absent_taxa="zero", row_order="depth", positions="depth")
    c = c.exclude_taxa(["Cyperaceae", "Gymnoschoenus sphaerocephalus", "Restionaceae", "Xyridaceae", "Portulacaceae",
                        "Ranunculus"], reason="dryland sum: sedges and aquatics excluded (lake-selina amendment 1)")
    fixed = pk.read_table(analysis("lake-selina", "data", "counts-final.tsv"), kind="counts", delimiter="tab")
    fixed = fixed.set_positions(c.positions.values, name="depth", unit="cm")  # + 72 imputed Lagarostrobos at 531331
    runs = {f"{n}_{t}": pk.coniss(pk.relative(x), transform=t) for n, x in (("archive", c), ("repaired", fixed))
            for t in ("hellinger", "relative_abundance")}
    gaps = lambda z: [f"{a}/{b}" for a, b in zip(z.zones["last_id"][:-1], z.zones["first_id"][1:])]
    out = {f"{k}_{f}": v for k, z in runs.items() for f, v in (("zones", z.selected_zones), ("gaps", gaps(z)))}
    out |= {f"{k}_rank4": [runs[k].broken_stick.row("4")[f] for f in ("gain", "expected")] for k in runs if "hell" in k}
    z = runs["archive_hellinger"]  # primary; its broken-stick stop at split rank 4 is narrow
    out |= {"zone_sizes": z.zones["size"].tolist(), "total_dispersion": z.total_dispersion}
    if importlib.util.find_spec("matplotlib"):  # the diagram needs palaeokit[plot]; the zonation does not
        import matplotlib.pyplot
        matplotlib.use("Agg")
        matplotlib.pyplot.close(z.plot()[0])  # proportions by depth with the retained zone boundaries
    return out


if __name__ == "__main__":
    print(main())
