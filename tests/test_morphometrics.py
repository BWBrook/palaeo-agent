"""Containers, Procrustes and elliptic Fourier properties beyond the declarative oracles."""

import pickle
import warnings

import numpy as np
import pytest

import palaeokit as pk

warnings.simplefilter("ignore", pk.PalaeoWarning)

BASE = np.array([[0, 0], [3, 0.2], [4, 2], [2, 3.5], [-0.5, 2.2]])


def similar(shape, scale, angle, shift, mirror=False):
    rotation = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
    out = scale * shape @ rotation + shift
    return out * [-1, 1] if mirror else out


def specimens(n=6, seed=1):
    rng = np.random.default_rng(seed)
    return np.stack([similar(BASE + rng.normal(0, 0.15, BASE.shape), rng.uniform(0.5, 3), rng.uniform(-3, 3),
                             rng.normal(0, 5, 2)) for _ in range(n)])


def test_landmark_container_is_immutable_hashable_and_picklable():
    lm = pk.landmarks(specimens(), specimens=list("abcdef"))
    assert lm.record.operation == "landmarks" and lm.shape == (6, 5, 2)
    with pytest.raises(ValueError):
        lm.values[0, 0, 0] = 1
    with pytest.raises(TypeError):
        lm.samples = ()
    clone = pickle.loads(pickle.dumps(lm))
    assert clone.hash == lm.hash and clone.to_table().values.shape == (6, 10)
    assert pk.landmarks(specimens(), specimens=list("abcdef")).hash == lm.hash
    subset = pk.select(lm, ["b", "d"], reason="complete specimens")
    assert subset.specimens == ("b", "d") and subset.values.shape == (2, 5, 2)
    with pytest.raises(pk.PalaeoError):
        lm.map_taxa({"L1": "L2"}, reason="x")
    r = pk.procrustes(lm)
    assert r.record.parents["x"].id == lm.record.id


def test_procrustes_invariant_to_similarity_transforms_of_each_specimen():
    raw = specimens()
    rng = np.random.default_rng(3)
    moved = np.stack([similar(s, rng.uniform(0.2, 5), rng.uniform(-3, 3), rng.normal(0, 9, 2)) for s in raw])
    a, b = pk.procrustes(raw), pk.procrustes(moved)
    assert np.allclose(a.distances["rho"], b.distances["rho"], atol=1e-10)
    assert np.allclose(a.eigenvalues, b.eigenvalues, rtol=1e-8, atol=1e-14)
    flat_a, flat_b = a.coordinates.values, b.coordinates.values
    assert np.allclose(flat_a @ flat_a.T, flat_b @ flat_b.T, atol=1e-10)


def test_procrustes_reflection_option():
    pair = np.stack([BASE, similar(BASE, 2.0, 0.7, [1, 1], mirror=True)])
    assert pk.procrustes(pair, reflection=True).distances["procrustes_distance"].max() < 1e-12
    assert pk.procrustes(pair).distances["procrustes_distance"].min() > 0.1


def test_procrustes_permutation_equivariance_and_unit_size():
    raw = specimens()
    order = [3, 0, 5, 1, 4, 2]
    a, b = pk.procrustes(raw), pk.procrustes(raw[order])
    assert np.allclose(np.asarray(a.distances["rho"])[order], b.distances["rho"], atol=1e-9)
    assert np.allclose((np.asarray(a.aligned) ** 2).sum(axis=(1, 2)), 1)
    assert np.isclose((np.asarray(a.consensus) ** 2).sum(), 1) and a.converged
    assert np.isclose(a.explained.sum(), 1) and len(a.eigenvalues) <= min(6 - 1, 2 * 5 - 4)


def test_procrustes_similarity_copies_share_one_shape():
    scales = np.array([1, 2.5, 0.4])
    copies = [BASE, similar(BASE, scales[1], 1.1, [10, -3]), similar(BASE, scales[2], -2, [-1, 7])]
    centred = BASE - BASE.mean(axis=0)
    size = np.linalg.norm(centred)
    result = pk.procrustes(copies)
    np.testing.assert_allclose(result.distances["procrustes_distance"], 0, atol=1e-12)
    np.testing.assert_allclose(result.centroid_sizes["centroid_size"], size * scales)
    np.testing.assert_allclose(result.consensus @ result.consensus.T, centred @ centred.T / size**2, atol=1e-12)


def ellipse_outline(m=48, a=2.0, b=1.0, wobble=0.15):
    t = np.arange(m) / m * 2 * np.pi
    r = 1 + wobble * np.cos(3 * t + 0.4)
    return np.column_stack([a * r * np.cos(t), b * r * np.sin(t)])


def test_efa_normalisation_invariances():
    shape = ellipse_outline()
    base = pk.efa([shape], harmonics=8, normalise="kuhl_giardina")
    moved = similar(shape, 3.7, 1.1, [10, -4])
    for variant in (moved, np.roll(shape, 5, axis=0), np.roll(moved, -7, axis=0)):
        other = pk.efa([variant], harmonics=8, normalise="kuhl_giardina")
        assert np.allclose(other.coefficients.values, base.coefficients.values, atol=1e-10)
    first = base.coefficients.values[0, :4]
    assert np.allclose(first[:3], [1, 0, 0], atol=1e-12) and 0 < first[3] < 1


def test_efa_reconstruction_converges_and_size_option():
    shape = ellipse_outline(m=64, wobble=0.25)
    errors = [float(pk.efa([shape], harmonics=h, normalise="none").reconstruction_error["max"][0]) for h in (2, 4, 8, 16, 32)]
    assert all(later < earlier for earlier, later in zip(errors, errors[1:]))
    assert errors[-1] < errors[0] / 20
    raw, sized = pk.efa([shape], harmonics=4, normalise="none"), pk.efa([shape], harmonics=4, normalise="size")
    assert np.allclose(np.asarray(raw.a) / raw.normalisation["size"][0], sized.a)
    assert np.allclose(raw.cumulative_power[0, -1], 1)


def test_efa_normalised_tracing_direction_preserves_chirality():
    shape = ellipse_outline(wobble=0.28)
    reverse = np.roll(shape[::-1], 1, axis=0)
    forward = pk.efa([shape], harmonics=8, normalise="kuhl_giardina")
    back = pk.efa([reverse], harmonics=8, normalise="kuhl_giardina")
    mirror = pk.efa([shape * [-1, 1]], harmonics=8, normalise="kuhl_giardina")
    np.testing.assert_allclose(back.coefficients.values, forward.coefficients.values, atol=1e-12)
    assert forward.d[0, 0] > 0 and mirror.d[0, 0] > 0
    assert back.normalisation["tracing_reversed"][0] and mirror.normalisation["tracing_reversed"][0]
    assert not np.allclose(mirror.coefficients.values, forward.coefficients.values)


def test_efa_null_and_circular_first_harmonics(monkeypatch):
    import palaeokit._morphometrics as morph
    circle = ellipse_outline(a=1, b=1 + 1e-10, wobble=0)
    doubled = np.tile(ellipse_outline(), (2, 1))
    for shape, mode, code in [(circle, "kuhl_giardina", "unidentified_phase"),
                               (doubled, "size", "zero_first_harmonic"),
                               (doubled, "kuhl_giardina", "zero_first_harmonic")]:
        with pytest.raises(pk.PalaeoError) as exc:
            pk.efa([shape], harmonics=4, normalise=mode)
        assert exc.value.code == code
    monkeypatch.setattr(morph, "efa_normalise", lambda *args: pytest.fail("raw EFA used the normalisation"))
    assert np.isfinite(pk.efa([doubled], harmonics=4, normalise="none").coefficients.values).all()
    assert np.isfinite(pk.efa([circle], harmonics=4, normalise="size").coefficients.values).all()


def test_outlines_from_past_file_bytes_with_repeated_labels():
    text = (".\tsp1\ty\tsp2\ty\n1\t0\t0\t5\t5\n2\t2\t0\t6\t5\n3\t2\t1\t6\t7\n4\t0\t1\t.\t.\n").encode()
    o = pk.outlines(text, layout="points_by_specimens")
    assert o.specimens == ("sp1", "sp2") and o.lengths == (4, 3)
    assert o.record.inputs["x"]
    with pytest.raises(pk.PalaeoError) as error:
        pk.outlines(b".\ta\ty\n1\t0\t0\n2\t.\t1\n3\t1\t1\n4\t0\t2\n", layout="points_by_specimens")
    assert error.value.code == "invalid_numeric"


def test_outline_container_select_and_pickle():
    o = pk.outlines([ellipse_outline(20), ellipse_outline(30, 1, 2)], specimens=["p", "q"])
    assert o.shape == (2, 30, 2) and pickle.loads(pickle.dumps(o)).hash == o.hash
    q = pk.select(o, ["q"], reason="larger")
    assert q.lengths == (30,) and len(q.values) == 30


def test_plots():
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = pk.procrustes(specimens()).plot()
    assert ax.get_aspect() == 1.0
    o = pk.outlines([ellipse_outline(40)], specimens=["e"])
    fig, ax = pk.efa(o, harmonics=6, normalise="size").plot(specimen="e")
    assert len(ax.lines) == 2
    plt.close("all")


def test_efa_normalisation_is_a_declared_choice_and_warns_of_the_even_harmonic_flip():
    t = np.arange(40) / 40 * 2 * np.pi
    shapes = [np.column_stack([(2 + 0.3 * np.cos(2 * t + k)) * np.cos(t), (1 + 0.2 * np.sin(3 * t)) * np.sin(t)]) for k in (0.0, 0.4)]
    with pytest.raises(pk.PalaeoError) as caught:
        pk.efa(shapes, harmonics=4)
    assert caught.value.code == "missing_argument" and "kuhl_giardina" in str(caught.value)
    assert [w.code for w in pk.efa(shapes, harmonics=4, normalise="kuhl_giardina").warnings] == ["orientation_ambiguity"]
    assert not pk.efa(shapes, harmonics=4, normalise="size").warnings
    assert not pk.efa(shapes[:1], harmonics=4, normalise="kuhl_giardina").warnings
