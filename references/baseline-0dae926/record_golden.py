"""Record every kernel call the 0dae926 test suite makes (spec, input bytes, result or refusal)."""
import base64, hashlib, json, os
from pathlib import Path

RECORDS, BLOBS, SEEN = [], {}, set()
OUT = Path(os.environ["GM_OUT"])


def _sha(data):
    digest = hashlib.sha256(data).hexdigest()
    BLOBS.setdefault(digest, base64.b64encode(data).decode())
    return digest


def _spec(spec):
    return spec.model_dump(mode="json") if hasattr(spec, "model_dump") else json.loads(json.dumps(spec, default=str))


def _wrap(method, fn, roles):
    def recorded(spec, *blobs, **kw):
        try:
            entry = {"method": method, "spec": _spec(spec),
                     "inputs": {role: _sha(blob) for role, blob in zip(roles, blobs) if isinstance(blob, (bytes, bytearray))}}
            for role, blob in kw.items():
                if isinstance(blob, (bytes, bytearray)):
                    entry["inputs"][role] = _sha(blob)
        except Exception:
            return fn(spec, *blobs, **kw)
        key = json.dumps([entry["method"], entry["spec"], entry["inputs"]], sort_keys=True, default=str)
        try:
            result = fn(spec, *blobs, **kw)
        except Exception as exc:
            if key not in SEEN and hasattr(exc, "code"):
                SEEN.add(key)
                RECORDS.append({**entry, "error": exc.code})
            raise
        if key not in SEEN:
            SEEN.add(key)
            try:
                RECORDS.append({**entry, "result": json.loads(json.dumps(result))})
            except Exception:
                pass
        return result
    return recorded


def pytest_configure(config):
    import palaeo_agent.core as core, palaeo_agent.rma_paired as rp, palaeo_agent.permanova as pm
    import palaeo_agent.rarefaction as ra, palaeo_agent.count_homogeneity as ch, palaeo_agent.coniss as co
    import palaeo_agent.community as cm, palaeo_agent.methods as methods
    table = [(core, "calculate", "rma", ("input",)), (rp, "calculate_rma_paired", "rma_paired", ("input",)),
             (pm, "calculate_permanova", "permanova", ("input", "metadata")),
             (ra, "calculate_rarefaction", "rarefaction", ("input", "metadata")),
             (ch, "calculate_count_homogeneity", "count_homogeneity", ("input", "metadata")),
             (co, "calculate_coniss", "coniss", ("input", "metadata")),
             (cm, "calculate_community", "community", ("input", "metadata"))]
    for module, name, method, roles in table:
        wrapped = _wrap(method, getattr(module, name), roles)
        setattr(module, name, wrapped)
        for other in (methods,):
            for attr, value in list(vars(other).items()):
                if value is getattr(wrapped, "__wrapped_original__", None):
                    pass
        if name == "calculate":
            methods.calculate = wrapped if hasattr(methods, "calculate") else None
        if hasattr(methods, name):
            setattr(methods, name, wrapped)


def pytest_sessionfinish(session, exitstatus):
    OUT.write_text(json.dumps({"records": RECORDS, "blobs": BLOBS}))
