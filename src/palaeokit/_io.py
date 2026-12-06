"""Readers for classic PAST tables and delimited text. Nothing is inferred from file names or repaired."""

import csv
import io
import math
from decimal import Decimal, InvalidOperation
from typing import Literal

from ._data import MAX_EXACT_COUNT, abundance, counts, labels, measurements, occurrences
from ._errors import Diagnostic, PalaeoError, option
from ._registry import operation
from ._result import freeze

KIND = Literal["counts", "abundance", "occurrences", "measurements"]


def _unique_ids(names, axis, changes, start=1):
    reserved, next_suffix = set(names), {}
    result = []
    for position, name in enumerate(names, start):
        suffix = next_suffix.get(name, 1)
        assigned = name
        if suffix > 1:
            while f"{name}__{suffix}" in reserved:
                suffix += 1
            assigned = f"{name}__{suffix}"
            reserved.add(assigned)
            changes.append({"axis": axis, "position": position, "original": name, "assigned": assigned})
        result.append(assigned)
        next_suffix[name] = suffix + 1
    return result


def parse_rows(text, delimiter=None, id_column=None, columns=None, renamed=None):
    """Header and token rows. `delimiter=None` is the classic PAST layout; missing cells become '.'."""
    if delimiter is not None:
        try:
            rows = [row for row in csv.reader(io.StringIO(text), delimiter="\t" if delimiter == "tab" else ",",
                                             strict=True) if row]
        except csv.Error as exc:
            raise PalaeoError("invalid_delimited", "Malformed delimited table", reason=str(exc)) from exc
        if id_column is not None or columns is not None:
            if renamed is not None and rows:
                rows[0] = _unique_ids(rows[0], "column", renamed)
            rows = _project(rows, id_column, columns)
        if len(rows) < 2 or not rows[0][0].strip():
            raise PalaeoError("invalid_header", "A delimited table needs a header whose first cell names the ID column")
        if any(not cell.strip() for cell in rows[0][1:]):
            raise PalaeoError("invalid_id", "Column labels must be nonblank strings", role="column")
        if any(not row[0].strip() for row in rows[1:]):
            raise PalaeoError("invalid_id", "Row labels must be nonblank strings", role="row")
        rows = [rows[0]] + [[row[0]] + ["." if cell.strip() in ("", "NA") else cell.strip() for cell in row[1:]]
                            for row in rows[1:]]
    else:
        lines = [line for line in text.splitlines() if line.strip()]
        tabbed = bool(lines) and "\t" in lines[0]
        rows = [line.split("\t") if tabbed else line.split() for line in lines]
        if len(rows) < 2 or not rows[0] or rows[0][0] != ".":
            raise PalaeoError("invalid_past_header", "Expected a classic PAST header beginning with '.'",
                              hint="For comma- or tab-separated files with a named ID column use read_table().")
    if renamed is not None:
        rows[0][1:] = _unique_ids(rows[0][1:], "column", renamed, start=2)
        for row, name in zip(rows[1:], _unique_ids([row[0] for row in rows[1:]], "row", renamed)):
            row[0] = name
    return rows


def _project(rows, id_column, columns):
    if not rows:
        raise PalaeoError("invalid_header", "A delimited table needs a header")
    header = rows[0]
    if any(len(row) != len(header) for row in rows[1:]):
        raise PalaeoError("row_width", "Row width differs from the header")
    wanted = [id_column or header[0], *(columns if columns is not None else
                                         [name for name in header if name != (id_column or header[0])])]
    unknown = [name for name in wanted if name not in header]
    if unknown:
        raise PalaeoError("unknown_column", "Declared columns do not exist", columns=unknown, available=header)
    repeated = sorted({name for name in header if header.count(name) > 1} | {name for name in wanted if wanted.count(name) > 1})
    if repeated:
        raise PalaeoError("duplicate_id", "Declared columns must name unique header labels, once each", ids=repeated)
    index = [header.index(name) for name in wanted]
    return [[row[i] for i in index] for row in rows]


def _count_tokens(tokens, line):
    try:
        parsed = [Decimal(token) for token in tokens]
        if any(not value.is_finite() or value < 0 or value > MAX_EXACT_COUNT or value != value.to_integral_value()
               for value in parsed):
            raise ValueError("Count token is not a finite nonnegative exact integer")
        return [int(value) for value in parsed]
    except (ValueError, InvalidOperation, OverflowError) as exc:
        raise PalaeoError("invalid_count", "Invalid count token; proportions are unsupported and must not be rescaled or "
                          "rounded into counts", hint="Read fractional data with kind='abundance' and a basis.", line=line) from exc


def _abundance_tokens(tokens, line):
    parsed = []
    for token in tokens:
        try:
            value = Decimal(token)
        except InvalidOperation as exc:
            raise PalaeoError("invalid_abundance", "Invalid abundance token", line=line) from exc
        number = float(value) if value.is_finite() else math.nan
        if not value.is_finite() or value < 0 or not math.isfinite(number) or (value > 0 and number == 0):
            raise PalaeoError("invalid_abundance", "Abundance weights must be finite nonnegative values representable in float64",
                              line=line)
        parsed.append(number)
    return parsed


def _measurement_rows(names, rows):
    if len(names) != len(set(names)):
        raise PalaeoError("duplicate_column_id", "Column labels must be unique")
    ids, values = [], []
    for line_number, row in enumerate(rows, 2):
        if len(row) > len(names) + 1 and all(not cell.strip() for cell in row[len(names) + 1:]):
            row = row[:len(names) + 1]
        if len(row) != len(names) + 1:
            raise PalaeoError("row_width", "Row width differs from the header", line=line_number)
        ids.append(row[0])
        parsed = []
        for column, token in zip(names, row[1:], strict=True):
            try:
                value = None if token == "." else float(token)
            except ValueError as exc:
                raise PalaeoError("invalid_numeric", "Invalid measurement token", sample_id=row[0], column=column) from exc
            if value is not None and not math.isfinite(value):
                raise PalaeoError("invalid_numeric", "Nonfinite measurement token", sample_id=row[0], column=column)
            parsed.append(value)
        values.append(parsed)
    return ids, values


def _read(source, kind, basis, partial, orientation, delimiter, id_column, columns, metadata, positions, duplicate_ids):
    option(kind, ("counts", "abundance", "occurrences", "measurements"), "kind")
    option(duplicate_ids, ("error", "disambiguate"), "duplicate_ids")
    if isinstance(source, str):
        source = source.encode()
    try:
        text = bytes(source).decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PalaeoError("invalid_encoding", "The table must be UTF-8 text") from exc
    changes = [] if duplicate_ids == "disambiguate" else None
    rows = parse_rows(text, delimiter, id_column, columns, renamed=changes)
    table = _from_rows(rows, kind, basis, partial, orientation, metadata, positions)
    if changes:
        warning = Diagnostic("disambiguated_ids", f"Assigned unique labels to {len(changes)} duplicate IDs",
                             freeze({"changes": changes}))
        return table._with(attrs=freeze({**table.attrs, "disambiguated_ids": changes}), warnings=(*table.warnings, warning))
    return table


def _from_rows(rows, kind, basis, partial, orientation, metadata, positions):
    flip = orientation in {"taxa_by_samples", "variables_by_samples"}
    if kind == "measurements":
        names = rows[0][1:]
        ids, values = _measurement_rows(names, rows[1:])
        if flip:
            values, ids, names = list(map(list, zip(*values))), names, ids
        return measurements.operation.kernel(values, ids, names, metadata=metadata, positions=positions)
    names = labels(rows[0][1:], "column")
    ids = labels([row[0] for row in rows[1:]], "row")
    values = []
    for line, row in enumerate(rows[1:], 2):
        if len(row) != len(names) + 1:
            raise PalaeoError("row_width", "Row width differs from the header", line=line)
        if "." in row[1:]:
            raise PalaeoError("missing_counts", "Missing values cannot be converted to absences", line=line,
                              hint="Decide what a missing cell means and edit the source, or exclude the row or taxon.")
        values.append(_abundance_tokens(row[1:], line) if kind == "abundance" else _count_tokens(row[1:], line))
    if flip:
        values, ids, names = list(map(list, zip(*values))), names, ids
    if kind == "abundance":
        if basis is None:
            raise PalaeoError("invalid_option", "kind='abundance' needs basis='proportion', 'percent' or 'quantity'")
        return abundance.operation.kernel(values, ids, names, basis=basis, partial=partial, metadata=metadata, positions=positions)
    builder = counts if kind == "counts" else occurrences
    return builder.operation.kernel(values, ids, names, metadata=metadata, positions=positions)


@operation(domain="data", summary="Read a classic PAST .dat table into a declared container", files=("source",),
           keywords=("past", "dat", "file", "load", "import", "open"), variants=("kind", "duplicate_ids"))
def read_past(source, *, kind: KIND, basis: Literal["proportion", "percent", "quantity"] | None = None,
              partial: bool = False,
              orientation: Literal["samples_by_taxa", "taxa_by_samples", "samples_by_variables", "variables_by_samples"] = "samples_by_taxa",
              metadata=None, positions=None, duplicate_ids: Literal["error", "disambiguate"] = "error"):
    """Read a classic PAST table (first header cell '.', tab- or whitespace-separated).

    `source` is a path or bytes. `kind` declares what the cells are; counts are parsed as exact
    integers and any other token is refused, never rounded. '.' marks a missing measurement; in
    assemblage tables it is refused because absence must not be invented. `orientation` says whether
    rows are samples or taxa. With `duplicate_ids="disambiguate"`, repeated IDs gain the next
    unused suffix (`__2`, `__3`, ...); `attrs["disambiguated_ids"]` records each original and replacement.

    >>> import palaeokit as pk
    >>> c = pk.read_past(b".\\tA\\tB\\ns1\\t3\\t0\\ns2\\t1\\t4\\n", kind="counts")
    >>> c.samples, c.taxa
    (('s1', 's2'), ('A', 'B'))
    """
    return _read(source, kind, basis, partial, orientation, None, None, None, metadata, positions, duplicate_ids)


@operation(domain="data", summary="Read a comma- or tab-delimited table into a declared container", files=("source",),
           keywords=("csv", "tsv", "delimited", "file", "load", "import", "open", "spreadsheet"),
           variants=("kind", "delimiter", "duplicate_ids"))
def read_table(source, *, kind: KIND, delimiter: Literal["comma", "tab"] = "comma",
               basis: Literal["proportion", "percent", "quantity"] | None = None, partial: bool = False,
               orientation: Literal["samples_by_taxa", "taxa_by_samples", "samples_by_variables", "variables_by_samples"] = "samples_by_taxa",
               id_column: str | None = None, columns: tuple | None = None, metadata=None, positions=None,
               duplicate_ids: Literal["error", "disambiguate"] = "error"):
    """Read a delimited table whose first header cell names the ID column.

    `source` is a path or bytes; `delimiter` is "comma" or "tab". `id_column` and `columns` select
    by exact header names before any value is read. Empty and `NA` cells are missing. As with
    `read_past`, `duplicate_ids="disambiguate"` suffixes duplicate IDs and records the assignments.

    >>> import palaeokit as pk
    >>> m = pk.read_table(b"id,length,width\\na,1.5,0.7\\nb,2.5,NA\\n", kind="measurements")
    >>> m.missing.tolist()
    [[False, False], [False, True]]
    """
    option(delimiter, ("comma", "tab"), "delimiter")
    return _read(source, kind, basis, partial, orientation, delimiter, id_column,
                 None if columns is None else list(columns), metadata, positions, duplicate_ids)


def read_metadata_csv(data):
    """Rows of a metadata CSV with a `sample_id` column, as a list of string records."""
    try:
        material = list(csv.reader(io.StringIO(bytes(data).decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise PalaeoError("invalid_metadata", "Metadata must be UTF-8 CSV") from exc
    if not material or not material[0] or "sample_id" not in material[0]:
        raise PalaeoError("invalid_metadata", "Metadata CSV requires a sample_id column")
    names = labels(material[0], "metadata_column")
    if any(len(row) != len(names) for row in material[1:]):
        raise PalaeoError("invalid_metadata", "Metadata row width differs from its header")
    return [dict(zip(names, row)) for row in material[1:]]
