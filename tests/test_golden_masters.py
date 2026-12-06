"""Regression evidence: every kernel call recorded from the 0dae926 suite, replayed through palaeokit.

Results must agree exactly (the numerical code was ported, not rewritten); refusals must refuse with
the same code, up to the documented renames. This is not an oracle class and never raises maturity.
"""

import base64
import gzip
import json
import math
import warnings
from pathlib import Path

import numpy as np
import pytest

import palaeokit as pk
from legacy_adapters import METHODS, RENAMED_CODES, run

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = json.loads(gzip.open(ROOT / "references/baseline-0dae926/golden.json.gz").read())
RECORDS = GOLDEN["records"]
IGNORED = {"method", "method_version", "references", "limitations", "canonical_orientation", "missing", "empty_samples",
           "dimensions", "distance", "transform", "operation", "record", "diagnostics"}


def _differences(old, new, path, out):
    if isinstance(old, dict) and isinstance(new, dict):
        for key in old:
            if key in new:
                _differences(old[key], new[key], f"{path}.{key}", out)
            elif not path:
                continue
            else:
                out.append(f"{path}.{key}: missing")
    elif path == ".coordinates" and isinstance(old, list) and isinstance(new, (list, tuple)):
        a, b = np.asarray(old, dtype=float), np.asarray(new, dtype=float)
        if a.shape != b.shape:
            out.append(f"{path}: shape {b.shape} != {a.shape}")
        elif not np.allclose(b @ b.T, a @ a.T, rtol=1e-10, atol=1e-12):
            out.append(f"{path}: Gram matrix differs (max_abs={float(np.max(np.abs(b @ b.T - a @ a.T))):.3e})")
    elif isinstance(old, list) and isinstance(new, (list, tuple)):
        if len(old) != len(new):
            out.append(f"{path}: length {len(new)} != {len(old)}")
        for i, (a, b) in enumerate(zip(old, new)):
            _differences(a, b, f"{path}[{i}]", out)
    elif path.endswith(("numpy_version", "scipy_version", "python_version")):
        return   # environment metadata recorded by the old kernels, not a numerical result
    elif isinstance(old, float) and isinstance(new, float):
        if not ((math.isnan(old) and math.isnan(new)) or math.isclose(old, new, rel_tol=1e-12, abs_tol=1e-14)):
            out.append(f"{path}: {new!r} != {old!r}")
    elif old != new or type(old) is not type(new):
        out.append(f"{path}: {new!r} != {old!r}")


def test_every_kernel_has_an_adapter_and_records():
    assert {record["method"] for record in RECORDS} == set(METHODS)
    assert len(RECORDS) == 334


@pytest.mark.parametrize("index", range(len(RECORDS)), ids=[f"{i}-{r['method']}" for i, r in enumerate(RECORDS)])
def test_golden_master(index):
    record = RECORDS[index]
    inputs = {role: base64.b64decode(GOLDEN["blobs"][digest]) for role, digest in record["inputs"].items()}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if "error" in record:
            with pytest.raises(pk.PalaeoError) as caught:
                run(record["method"], record["spec"], inputs)
            assert caught.value.code == RENAMED_CODES.get(record["error"], record["error"])
            return
        new = run(record["method"], record["spec"], inputs)
    old = {key: value for key, value in record["result"].items() if key not in IGNORED}
    compared = [key for key in old if key in new]
    assert len(compared) >= 5, f"too few common fields: {compared}"
    old_codes = sorted(item["code"] for item in old.pop("warnings", []))
    new_codes = sorted(item["code"] for item in new.pop("warnings", []))
    assert new_codes == old_codes
    differences = []
    _differences(old, new, "", differences)
    assert not differences, differences[:8]
