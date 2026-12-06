"""Adapters that run a `palaeo-agent 0.2` specification through the palaeokit API.

They exist only so frozen evidence written against the old specification format (golden masters,
the blind archives, PAST captures) can keep checking the ported kernels. Each module exposes
`run(spec, inputs) -> dict` returning the old result field names.
"""

import importlib

METHODS = ("rma", "rma_paired", "community", "permanova", "rarefaction", "count_homogeneity", "coniss")

# Refusal codes renamed by the rebase; numerical behaviour is unchanged.
RENAMED_CODES = {"duplicate_sample_id": "duplicate_id", "invalid_sample_id": "invalid_id"}


def adapter(method):
    return importlib.import_module(f"legacy_adapters.{method}")


def run(method, spec, inputs):
    return adapter(method).run(spec, inputs)


def warning_codes(*sources):
    return [item.code for source in sources for item in source]


def metadata_rows(table):
    if table.metadata is None:
        return None
    return [{"sample_id": name, **{key: column[i] for key, column in table.metadata.items()}}
            for i, name in enumerate(table.samples)]
