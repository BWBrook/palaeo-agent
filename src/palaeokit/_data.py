"""Semantic data containers: what a table is decides what may be done with it.

Counts, Abundance, Occurrences, Measurements, Transformed and Distance are immutable, validated at
intake and never coerced to pass a check. Each carries labels, optional ordered positions, optional
metadata, table-hygiene diagnostics and a provenance record.
"""

import hashlib
import json
import math
import unicodedata
from collections import Counter, defaultdict
from numbers import Real
from typing import Literal

import numpy as np

from ._errors import Diagnostic, PalaeoError, guard_bytes, option
from ._registry import frame_index, operation
from ._result import FrozenDict, Provenanced, Result, Table, freeze, plain, reject_masked

MAX_EXACT_COUNT = 2**53 - 1
MAX_ABUNDANCE_ROW_SUM = float(np.finfo(np.float64).max) / 4
MIN_REPEATED_BLOCK = 3
MAX_REPORTED_BLOCKS = 20
CLOSURE_TOLERANCE = 1e-6


class Positions:
    """Ordered stratigraphic or temporal positions (depth, age, sequence index) of the samples."""

    __slots__ = ("values", "name", "unit")

    def __init__(self, values, name="position", unit=None):
        self.__post_init__(values, name, unit)

    def __post_init__(self, values, name, unit):
        reject_masked(values)
        if not isinstance(name, str) or not name.strip() or (unit is not None and not isinstance(unit, str)):
            raise PalaeoError("order_mismatch", "Position name and units must be text")
        try:
            values = tuple(values)
            if any(isinstance(value, (bool, np.bool_, np.datetime64, np.timedelta64))
                   or isinstance(value, str) and "_" in value for value in values):
                raise ValueError("expected numeric positions")
            numbers = tuple(float(value) for value in values)
        except (TypeError, ValueError) as exc:
            raise PalaeoError("order_mismatch", "Positions must be finite numbers", position=name) from exc
        if any(not math.isfinite(value) for value in numbers):
            raise PalaeoError("order_mismatch", "Positions must be finite numbers", position=name)
        steps = [b - a for a, b in zip(numbers, numbers[1:])]
        if steps and not (all(step > 0 for step in steps) or all(step < 0 for step in steps)):
            raise PalaeoError("order_mismatch", "Positions must strictly increase or strictly decrease in table order",
                              hint="Sort the table by position first, or keep an unordered covariate in metadata instead.",
                              position=name)
        object.__setattr__(self, "values", numbers)
        object.__setattr__(self, "name", str(name))
        object.__setattr__(self, "unit", unit)

    def __setattr__(self, name, value):
        raise TypeError("palaeokit containers are immutable")

    def __reduce__(self):
        return (Positions, (self.values, self.name, self.unit))

    @property
    def increasing(self):
        return len(self.values) < 2 or self.values[1] > self.values[0]

    def to_dict(self):
        return {"values": list(self.values), "name": self.name, "unit": self.unit}

    def __len__(self):
        return len(self.values)

    def __repr__(self):
        unit = "" if self.unit is None else f" {self.unit}"
        return f"Positions({self.name}: {self.values[0]:g}..{self.values[-1]:g}{unit}, n={len(self)})" if self.values else "Positions(empty)"


class Container(Provenanced):
    """Base of every labelled table: read-only values, sample and column labels, positions, metadata."""

    __slots__ = ("values", "samples", "columns", "positions", "metadata", "attrs", "warnings", "diagnostics",
                 "record", "_digest")
    kind = "table"
    column_role = "column"

    def __init__(self, values, samples, columns, positions=None, metadata=None, attrs=None, warnings=(), *, missing="none"):
        object.__setattr__(self, "samples", tuple(labels(samples, "sample")))
        object.__setattr__(self, "columns", tuple(labels(columns, self.column_role)))
        if not self.samples:
            raise PalaeoError("insufficient_samples", "The table has no sample rows")
        if not self.columns:
            raise PalaeoError("empty_taxa", f"At least one {self.column_role} column is required")
        meta = metadata_columns(metadata, self.samples)
        object.__setattr__(self, "metadata", freeze(meta))
        object.__setattr__(self, "positions", _positions_argument(positions, meta, len(self.samples)))
        object.__setattr__(self, "attrs", freeze(dict(attrs or {})))
        object.__setattr__(self, "warnings", tuple(Diagnostic.of(item) for item in warnings))
        reject_masked(values)
        try:
            matrix = np.asarray(values) if isinstance(values, np.ndarray) else np.asarray(values, dtype=object)
        except (ValueError, TypeError) as exc:
            raise PalaeoError("invalid_matrix", "Expected a rectangular numeric array") from exc
        validated = self.__post_init__(matrix, missing)
        object.__setattr__(self, "values", freeze(np.ascontiguousarray(validated)))
        object.__setattr__(self, "diagnostics", ())
        object.__setattr__(self, "record", None)
        object.__setattr__(self, "_digest", None)

    def __post_init__(self, values, missing):
        if values.shape != (len(self.samples), len(self.columns)):
            raise PalaeoError("matrix_alignment", "Matrix dimensions must match sample and column IDs",
                              shape=list(values.shape), samples=len(self.samples), columns=len(self.columns))
        return self._validate_values(values, missing)

    def _validate_values(self, values, missing):
        return _measurement_values(values, self.samples, self.columns, missing)

    def __setattr__(self, name, value):
        raise TypeError("palaeokit containers are immutable")

    def __reduce__(self):
        return (_rebuild, (type(self), self.to_dict()))

    @property
    def shape(self):
        return self.values.shape

    @property
    def taxa(self):
        return self.columns

    @property
    def variables(self):
        return self.columns

    @property
    def operation(self):
        return None if self.record is None else self.record.operation

    def __len__(self):
        return len(self.samples)

    def __array__(self, dtype=None, copy=None):
        return np.asarray(self.values, dtype=dtype)

    @property
    def hash(self):
        """SHA-256 of kind, values, labels, positions, metadata and attributes."""
        if self._digest is None:
            digest = hashlib.sha256(self.kind.encode())
            digest.update(f"{self.values.dtype.str}|{self.values.shape}|".encode())
            digest.update(self.values.tobytes())
            digest.update(json.dumps([self.samples, self.columns, None if self.positions is None else self.positions.to_dict(),
                                      plain(self.metadata), plain(self.attrs)], sort_keys=True, default=str).encode())
            object.__setattr__(self, "_digest", digest.hexdigest())
        return self._digest

    def to_dict(self):
        return {"kind": self.kind, "values": plain(self.values), "samples": list(self.samples),
                "columns": list(self.columns), "positions": None if self.positions is None else self.positions.to_dict(),
                "metadata": plain(self.metadata), "attrs": plain(self.attrs),
                "warnings": [item.as_dict() for item in self.warnings]}

    def to_table(self):
        return Table({name: self.values[:, j] for j, name in enumerate(self.columns)}, index=self.samples,
                     index_name="sample")

    def to_frame(self):
        """A pandas DataFrame (samples by columns) when pandas is installed."""
        return self.to_table().to_frame()

    def column(self, name):
        """One column by exact label."""
        if name not in self.columns:
            raise PalaeoError("unknown_column", f"No {self.column_role} {name!r}", columns=[name],
                              available=list(self.columns))
        return self.values[:, self.columns.index(name)]

    def meta(self, name):
        """One metadata column aligned to the samples."""
        if self.metadata is None or name not in self.metadata:
            raise PalaeoError("missing_metadata_column", f"No metadata column {name!r}",
                              hint="Attach metadata with join_metadata(x, metadata).",
                              available=[] if self.metadata is None else list(self.metadata))
        return self.metadata[name]

    def summary(self):
        lines = [f"{self.kind}: {self.shape[0]} samples x {self.shape[1]} {'taxa' if self.column_role == 'taxon' else self.column_role + 's'}"
                 + ("" if self.record is None else f"  [{self.record.operation}]")]
        if self.attrs:
            lines.append("  " + ", ".join(f"{key}={value!r}" for key, value in self.attrs.items()
                                         if not isinstance(value, (tuple, dict))))
        if self.positions is not None:
            lines.append(f"  {self.positions!r}")
        if self.metadata is not None:
            lines.append(f"  metadata: {', '.join(self.metadata)}")
        for item in self.warnings:
            lines.append(f"  warning [{item.code}]: {item.message}")
        return "\n".join(lines)

    def __repr__(self):
        return self.summary()

    def _subset(self, rows=None, cols=None, **changes):
        rows = range(len(self.samples)) if rows is None else rows
        values = self.values[list(rows)] if cols is None else self.values[np.ix_(list(rows), list(cols))]
        fields = {"values": freeze(np.ascontiguousarray(values)), "samples": tuple(self.samples[i] for i in rows),
                  "columns": self.columns if cols is None else tuple(self.columns[j] for j in cols),
                  "positions": None if self.positions is None else
                  Positions([self.positions.values[i] for i in rows], self.positions.name, self.positions.unit),
                  "metadata": None if self.metadata is None else
                  FrozenDict((key, tuple(column[i] for i in rows)) for key, column in self.metadata.items()),
                  "record": None, "_digest": None, **changes}
        return self._with(**fields)

    # Preparation and plotting shortcuts; each delegates to the registered operation of the same name.
    def select(self, samples, *, reason):
        return select(self, samples, reason=reason)

    def exclude(self, samples=None, *, empty=False, reason):
        return exclude(self, samples, empty=empty, reason=reason)

    def exclude_taxa(self, taxa, *, reason):
        return exclude_taxa(self, taxa, reason=reason)

    def map_taxa(self, mapping, *, reason):
        return map_taxa(self, mapping, reason=reason)

    def join_metadata(self, metadata, *, id_column="sample_id"):
        return join_metadata(self, metadata, id_column=id_column)

    def set_positions(self, positions, *, name="position", unit=None):
        return set_positions(self, positions, name=name, unit=unit)


def _rebuild(cls, state):
    positions = None if state["positions"] is None else Positions(**state["positions"])
    return cls(state["values"], state["samples"], state["columns"], positions, state["metadata"],
               state["attrs"], state["warnings"])



class Counts(Container):
    """Exact non-negative integer specimen counts, samples by taxa."""

    __slots__ = ()
    kind = "counts"
    column_role = "taxon"

    def _validate_values(self, values, missing):
        return _count_values(values, self.samples, self.columns)

    @property
    def totals(self):
        return self.values.sum(axis=1)


class Abundance(Container):
    """Non-negative fractional abundances with a declared basis: proportion, percent or open quantity."""

    __slots__ = ()
    kind = "abundance"
    column_role = "taxon"

    def _validate_values(self, values, missing):
        return _abundance_values(values, self.samples, self.columns, self.attrs.get("basis"), self.attrs.get("partial", False))

    @property
    def basis(self):
        return self.attrs["basis"]


class Occurrences(Container):
    """Binary presence or absence, samples by taxa."""

    __slots__ = ()
    kind = "occurrences"
    column_role = "taxon"


    def _validate_values(self, values, missing):
        return _occurrence_values(values, self.samples, self.columns)


class Measurements(Container):
    """Continuous measurements, specimens (or samples) by variables. Missing cells are NaN and listed in `.missing`."""

    __slots__ = ()
    kind = "measurements"
    column_role = "variable"

    @property
    def missing(self):
        return np.isnan(self.values)


class Transformed(Container):
    """A transformed assemblage table (for example Hellinger or clr); no longer counts or closed abundances."""

    __slots__ = ()
    kind = "transformed"
    column_role = "taxon"


class Distance(Container):
    """A labelled symmetric dissimilarity matrix with zero diagonal."""

    __slots__ = ()
    kind = "distance"
    column_role = "sample"

    def _validate_values(self, values, missing):
        if self.samples != self.columns:
            raise PalaeoError("invalid_distance", "Distance row and column IDs must match in the same order")
        return _distance_values(values)

    @property
    def metric(self):
        return self.attrs.get("metric", "precomputed")

    def condensed(self):
        """The upper triangle in SciPy's condensed order."""
        return self.values[np.triu_indices(len(self.samples), k=1)]

    def _subset(self, rows=None, cols=None, **changes):
        rows = list(range(len(self.samples)) if rows is None else rows)
        out = Container._subset(self, rows, rows, **changes)
        return out

    def summary(self):
        return Container.summary(self).replace(f"x {self.shape[1]} samples", "pairwise").replace("distance:", f"distance ({self.metric}):")


ASSEMBLAGE = (Counts, Abundance, Occurrences)
KINDS = {cls.kind: cls for cls in (Counts, Abundance, Occurrences, Measurements, Transformed, Distance)}


# ---------------------------------------------------------------------------------------------------------------------
# Intake

def labels(values, role):
    """Validated unique, non-blank string labels."""
    try:
        items = list(values)
    except TypeError as exc:
        raise PalaeoError("invalid_id", "IDs must be an iterable of nonblank strings", role=role) from exc
    items = [item if isinstance(item, str) else str(item) if isinstance(item, (int, np.integer)) and not isinstance(item, (bool, np.bool_)) else item
             for item in items]
    if any(not isinstance(item, str) or not item.strip() for item in items):
        raise PalaeoError("invalid_id", "IDs must be nonblank strings", role=role)
    duplicate = sorted(item for item, count in Counter(items).items() if count > 1)
    if duplicate:
        raise PalaeoError("duplicate_id", "IDs must be unique", role=role, ids=duplicate)
    return items


def is_frame(value):
    return hasattr(value, "columns") and hasattr(value, "to_numpy")


def frame_parts(frame, id_column=None, drop=()):
    """(rows, sample labels or None, column labels, {dropped name: values}) from a pandas- or polars-like DataFrame."""
    names = [str(name) for name in frame.columns]
    originals = dict(zip(names, frame.columns))
    extra = {}
    for name in drop:
        if name not in names:
            raise PalaeoError("unknown_column", f"No column {name!r} in the table", columns=[name], available=names)
        extra[name] = _to_list(frame[originals[name]])
    samples = None
    if id_column is not None:
        if id_column not in names:
            raise PalaeoError("unknown_column", f"No ID column {id_column!r} in the table", columns=[id_column], available=names)
        samples = [str(item) for item in _to_list(frame[originals[id_column]])]
    else:
        samples = frame_index(frame)
    keep = [name for name in names if name != id_column and name not in drop]
    block = frame[[originals[name] for name in keep]].to_numpy() if keep else np.empty((len(_to_list(frame[originals[names[0]]])), 0))
    reject_masked(block)
    return np.asarray(block), samples, keep, extra


def _to_list(column):
    return column.to_list() if hasattr(column, "to_list") else list(column)


def raw_table(x, samples, columns, orientation, id_column=None, metadata_columns=()):
    """Normalise any accepted input to (2-D array or nested rows, sample labels, column labels, extra columns)."""
    extra = {}
    if isinstance(x, Container):
        values, row_ids, col_ids = x.values, list(x.samples), list(x.columns)
    elif isinstance(x, Table):
        col_ids = list(x.columns)
        columns_in = list(x.columns.values())
        if len({col.dtype.kind for col in columns_in}) > 1:
            values = np.empty((len(x), len(col_ids)), dtype=object)
            for j, col in enumerate(columns_in):
                values[:, j] = list(col)
        else:
            values = np.column_stack(columns_in) if columns_in else np.empty((len(x), 0))
        row_ids = list(x.index)
    elif is_frame(x):
        values, row_ids, col_ids, extra = frame_parts(x, id_column, metadata_columns)
    elif isinstance(x, dict):
        keys = list(x)
        if x and all(isinstance(item, dict) for item in x.values()):
            fields = list(x[keys[0]])
            if any(set(row) != set(fields) for row in x.values()):
                raise PalaeoError("matrix_alignment", "Nested sample mappings must specify the same columns",
                                  hint="Declare observed absences as zero, or missing measurements as None.")
            col_ids = [str(name) for name in fields]
            row_ids = [str(key) for key in keys]
            values = [[x[key][name] for name in fields] for key in keys]
        else:
            col_ids = [str(key) for key in keys]
            try:
                values = list(map(list, zip(*(list(x[key]) for key in keys), strict=True)))
            except (TypeError, ValueError) as exc:
                raise PalaeoError("matrix_alignment", "Columns of a mapping must be equal-length sequences") from exc
            row_ids = None
    else:
        values, row_ids, col_ids = x, None, None
    if not isinstance(values, np.ndarray):
        try:
            values = [list(row) if not isinstance(row, (str, bytes)) and hasattr(row, "__iter__") else row for row in values]
        except TypeError as exc:
            raise PalaeoError("invalid_matrix", "Expected a table: nested sequences, an array, a mapping or a DataFrame") from exc
        if values and not any(isinstance(row, list) for row in values):
            values = [values]
        if any(not isinstance(row, list) for row in values) or len({len(row) for row in values}) > 1:
            raise PalaeoError("matrix_alignment", "Rows must be sequences of one common length")
        width = len(values[0]) if values else 0
        try:
            array = (np.asarray(values, dtype=object) if any(isinstance(cell, (bool, np.bool_)) for row in values for cell in row)
                     else np.asarray(values))
        except ValueError:
            array = np.asarray(values, dtype=object)
        values = array.reshape(len(values), width)
    elif values.ndim == 1:
        values = values[None, :]
    if values.ndim != 2:
        raise PalaeoError("invalid_matrix", "Expected a two-dimensional table", shape=list(values.shape))
    if orientation not in {None, "samples_by_columns", "samples_by_taxa", "samples_by_variables"}:
        if orientation not in {"columns_by_samples", "taxa_by_samples", "variables_by_samples"}:
            raise PalaeoError("invalid_option", "orientation must be 'samples_by_taxa' or 'taxa_by_samples'")
        values, row_ids, col_ids = values.T, col_ids, row_ids
    row_ids = samples if samples is not None else row_ids
    col_ids = columns if columns is not None else col_ids
    row_ids = [str(i + 1) for i in range(values.shape[0])] if row_ids is None else row_ids
    col_ids = [f"c{j + 1}" for j in range(values.shape[1])] if col_ids is None else col_ids
    return values, row_ids, col_ids, extra


def _numeric_block(values, check, error):
    """Float64 copy of a validated block; `check(cell)` validates object cells, `error(i, j)` raises."""
    if values.dtype.kind in "mMc":
        error(0, 0)
    if values.dtype.kind not in "iuf":
        out = np.empty(values.shape, dtype=np.float64)
        for i, row in enumerate(values.tolist()):
            for j, cell in enumerate(row):
                try:
                    number = None if isinstance(cell, (np.datetime64, np.timedelta64)) else check(cell)
                except (TypeError, ValueError, OverflowError):
                    number = None
                if number is None:
                    error(i, j)
                out[i, j] = number
        return out
    return values.astype(np.float64)


def _real(cell):
    if isinstance(cell, (bool, np.bool_, np.datetime64, np.timedelta64)) or not isinstance(cell, Real):
        return None
    try:
        number = float(cell)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _count_values(values, row_ids, col_ids):
    def bad(i, j):
        raise PalaeoError("invalid_count", "Counts must be finite nonnegative exactly representable integers; proportions are "
                          "unsupported and must not be rescaled or rounded into counts",
                          hint="Declare fractional data with abundance(x, basis=...).",
                          sample_id=str(row_ids[i]), taxon_id=str(col_ids[j]))

    def check(cell):
        number = _real(cell)
        return number if number is not None and 0 <= cell <= MAX_EXACT_COUNT and int(cell) == cell else None

    block = _numeric_block(values, check, bad)
    invalid = ~np.isfinite(block) | (block < 0) | (block > MAX_EXACT_COUNT) | (block != np.floor(block))
    if invalid.any():
        bad(*map(int, np.argwhere(invalid)[0]))
    integers = block.astype(np.int64)
    largest = int(integers.max())
    if largest * integers.shape[1] > MAX_EXACT_COUNT:
        if any(sum(map(int, row)) > MAX_EXACT_COUNT for row in integers):
            raise PalaeoError("count_range", "Sample totals exceed exact float64 integer range")
    if largest * integers.size > np.iinfo(np.int64).max:
        if sum(map(int, integers.sum(axis=1))) > np.iinfo(np.int64).max:
            raise PalaeoError("count_range", "The total specimen count exceeds int64 range")
    return integers

def _abundance_values(values, row_ids, col_ids, basis, partial):
    option(basis, ("proportion", "percent", "quantity"), "basis")
    if type(partial) is not bool:
        raise PalaeoError("invalid_option", "partial must be True or False")

    def bad(i, j):
        raise PalaeoError("invalid_abundance", "Abundance weights must be finite nonnegative numbers representable in float64; "
                          "a positive weight may not underflow to zero", sample_id=str(row_ids[i]), taxon_id=str(col_ids[j]))

    def check(cell):
        number = _real(cell)
        return number if number is not None and cell >= 0 and not (cell > 0 and number == 0) else None

    block = _numeric_block(values, check, bad)
    invalid = ~np.isfinite(block) | (block < 0)
    if invalid.any():
        bad(*map(int, np.argwhere(invalid)[0]))
    try:
        totals = [math.fsum(row) for row in block.tolist()]
    except OverflowError:
        totals = [math.inf]
    if any(not total <= MAX_ABUNDANCE_ROW_SUM for total in totals):
        raise PalaeoError("abundance_range", "Abundance row sums must be finite and at most a quarter of the float64 maximum, "
                          "so pairwise sums cannot overflow; rescale the table by a common factor", limit=MAX_ABUNDANCE_ROW_SUM)
    if basis != "quantity":
        whole = 1.0 if basis == "proportion" else 100.0
        for name, total in zip(row_ids, totals):
            off = abs(total - whole) > CLOSURE_TOLERANCE * whole
            if total != 0 and off and not (partial and total < whole):
                raise PalaeoError("closure_mismatch", f"Sample {name!s} sums to {total:g}, not {whole:g}, on the declared {basis} basis",
                                  hint="Declare basis='quantity' for open data, partial=True for a subset of a closed "
                                       "composition, or apply relative() to re-close it explicitly.", sample_id=str(name), total=total)
    return block

def _occurrence_values(values, row_ids, col_ids):
    def bad(i, j):
        raise PalaeoError("invalid_occurrence", "Occurrences must be 0/1 or booleans",
                          hint="Reduce counts explicitly with occurrences(counts(x)).",
                          sample_id=str(row_ids[i]), taxon_id=str(col_ids[j]))

    def check(cell):
        return float(cell) if isinstance(cell, (bool, np.bool_)) or (isinstance(cell, Real) and cell in (0, 1)) else None

    block = _numeric_block(values, check, bad) if values.dtype != bool else values.astype(np.float64)
    invalid = ~np.isin(block, (0.0, 1.0))
    if invalid.any():
        bad(*map(int, np.argwhere(invalid)[0]))
    return block.astype(bool)

def _measurement_values(values, row_ids, col_ids, missing):
    option(missing, ("none", "nan"), "missing")

    def bad(i, j):
        raise PalaeoError("invalid_numeric", "Measurements must be finite real numbers within float64 range or declared missing",
                          hint="Mark missing cells as None, or declare missing='nan'.",
                          sample_id=str(row_ids[i]), column=str(col_ids[j]))

    def check(cell):
        if cell is None:
            return math.nan
        if isinstance(cell, (float, np.floating)) and math.isnan(cell):
            return math.nan if missing == "nan" else None
        return _real(cell)

    if values.dtype.kind in "iu":
        block = values.astype(np.float64)
    elif values.dtype.kind == "f":
        block = values.astype(np.float64)
        invalid = np.isinf(block) | (np.isnan(block) if missing == "none" else False)
        if invalid.any():
            bad(*map(int, np.argwhere(invalid)[0]))
    else:
        block = _numeric_block(values, check, bad)
    return block

def _distance_values(values):
    if values.dtype.kind in "bmMcSU" or (values.dtype.hasobject and any(
            isinstance(v, (bool, np.bool_, str, bytes, complex, np.complexfloating, np.datetime64, np.timedelta64))
            for v in values.flat)):
        raise PalaeoError("invalid_distance", "Dissimilarities must be real numbers in a declared numeric scale")
    try:
        matrix = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise PalaeoError("invalid_distance", "A dissimilarity matrix must be numeric") from exc
    if matrix.ndim != 2 or matrix.shape[0] != matrix.shape[1] or matrix.shape[0] < 2:
        raise PalaeoError("invalid_distance", "A dissimilarity matrix must be square with at least two samples",
                          shape=list(matrix.shape))
    if not np.isfinite(matrix).all() or matrix.min() < 0:
        raise PalaeoError("invalid_distance", "Dissimilarities must be finite and non-negative")
    if np.any(matrix.diagonal()) or not np.array_equal(matrix, matrix.T):
        tol = max(1.0, float(matrix.max())) * 1e-12
        if matrix.diagonal().max() > tol or np.abs(matrix - matrix.T).max() > tol:
            raise PalaeoError("invalid_distance", "Dissimilarities must be symmetric with a zero diagonal")
        matrix = matrix * 0.5 + matrix.T * 0.5
        np.fill_diagonal(matrix, 0.0)
    return matrix


def _positions_argument(positions, metadata, n, name=None, unit=None):
    if positions is None:
        return None
    if isinstance(positions, Positions):
        out = positions
    elif isinstance(positions, str):
        if metadata is None or positions not in metadata:
            raise PalaeoError("missing_position_column", f"No metadata column {positions!r} to use as positions",
                              position_column=positions)
        out = Positions(metadata[positions], name or positions, unit)
    else:
        out = Positions(positions, name or "position", unit)
    if len(out) != n:
        raise PalaeoError("matrix_alignment", "Positions must have one value per sample", positions=len(out), samples=n)
    return out


def metadata_columns(metadata, samples, id_column="sample_id"):
    """Metadata as {column: tuple aligned to samples}; sample ID sets must match exactly."""
    if metadata is None:
        return None
    if is_frame(metadata):
        names = [str(name) for name in metadata.columns]
        columns = {name: _to_list(metadata[original]) for name, original in zip(names, metadata.columns)}
        if id_column not in columns and hasattr(metadata, "index") and type(metadata.index).__name__ != "RangeIndex":
            columns = {id_column: [str(item) for item in metadata.index], **columns}
    elif isinstance(metadata, dict):
        columns = {str(name): list(column) for name, column in metadata.items()}
    else:
        rows = list(metadata)
        if any(not isinstance(row, dict) for row in rows):
            raise PalaeoError("invalid_metadata", "Metadata must be a DataFrame, a mapping of columns, or a list of records")
        names = list(dict.fromkeys(name for row in rows for name in row))
        if any(set(row) != set(names) for row in rows):
            raise PalaeoError("invalid_metadata", "Every metadata record must have the same fields")
        columns = {str(name): [row[name] for row in rows] for name in names}
    if id_column not in columns:
        if len({len(column) for column in columns.values()}) == 1 and all(len(column) == len(samples) for column in columns.values()):
            return FrozenDict((name, tuple(column)) for name, column in columns.items())
        raise PalaeoError("invalid_metadata", f"Metadata needs a {id_column!r} column naming each sample",
                          hint="Or pass columns already aligned to the table's sample order.")
    ids = labels([str(item) for item in columns[id_column]], "metadata_sample")
    if set(ids) != set(samples):
        raise PalaeoError("metadata_alignment", "Metadata and table sample ID sets must match exactly",
                          missing=sorted(set(samples) - set(ids)), extra=sorted(set(ids) - set(samples)))
    order = [ids.index(name) for name in samples]
    return FrozenDict((name, tuple(column[i] for i in order)) for name, column in columns.items() if name != id_column)


# ---------------------------------------------------------------------------------------------------------------------
# Table hygiene

def repeated_records(records, ids):
    """Repeated groups, the first 20 maximal block pairs, and the omitted-block count.

    Blocks contain at least three consecutive records, with no overlap within each pair. Diagnostics only:
    recurring runs warrant checking the source for duplicated data entry."""
    positions = defaultdict(list)
    for index, record in enumerate(records):
        positions[record].append(index)
    groups = [[ids[i] for i in where] for where in positions.values() if len(where) > 1]
    blocks = []
    omitted = 0
    for where in positions.values():
        for a, i in enumerate(where):
            for j in where[a + 1:]:
                if i > 0 and records[i - 1] == records[j - 1]:
                    continue
                length = 0
                while j + length < len(records) and i + length < j and records[i + length] == records[j + length]:
                    length += 1
                if length >= MIN_REPEATED_BLOCK:
                    if len(blocks) < MAX_REPORTED_BLOCKS:
                        blocks.append({"first": ids[i:i + length], "repeat": ids[j:j + length]})
                    else:
                        omitted += 1
    return groups, blocks, omitted


def repeated_warnings(records, ids, what):
    groups, blocks, omitted = repeated_records(records, ids)
    warnings = []
    if groups:
        noun = {"pairs": "measurement pairs", "records": "measurement records"}.get(what, "count profiles")
        warnings.append({"code": {"pairs": "repeated_pairs", "records": "repeated_records"}.get(what, "identical_samples"),
                         "message": f"{len(groups)} distinct {noun} "
                                    f"occur in more than one record ({sum(map(len, groups))} records); check for duplicated "
                                    "entries (repeats can also be coincidences of rounding or of small counts)",
                         "details": {"groups": groups}})
    for block in blocks:
        warnings.append({"code": "repeated_block",
                         "message": f"{len(block['first'])} consecutive retained records {block['first'][0]}..{block['first'][-1]} "
                                    f"recur exactly as {block['repeat'][0]}..{block['repeat'][-1]}; "
                                    "check the source for a duplicated data-entry block",
                         "details": block})
    if omitted:
        warnings[-1]["message"] += f"; {omitted} additional block pairs omitted (first {len(blocks)} reported)"
        warnings[-1]["details"]["omitted_blocks"] = omitted
        warnings[-1]["details"]["reported_blocks"] = len(blocks)
    return warnings


def near_duplicates(names, role):
    groups = defaultdict(list)
    for label in names:
        groups[unicodedata.normalize("NFKC", label).strip().casefold()].append(label)
    repeated = [items for items in groups.values() if len(items) > 1]
    if not repeated:
        return []
    return [{"code": "near_duplicate_labels", "message": "Similar labels retained as distinct exact strings",
             "details": {"role": role, "groups": repeated}}]


def table_warnings(values, samples, columns, what="samples"):
    """Near-duplicate labels and repeated records of a table (rows compared exactly)."""
    rows = [tuple(row) for row in values.tolist()]
    if values.dtype.kind == "f" and np.isnan(values).any():
        rows = [row if not any(v != v for v in row) else (i,) for i, row in enumerate(rows)]
    return (near_duplicates(samples, "sample") + near_duplicates(columns, "taxon" if what == "samples" else "variable")
            + repeated_warnings(rows, list(samples), what))


def empty_sample_ids(table):
    return [name for name, total in zip(table.samples, table.values.sum(axis=1)) if total == 0]


def require_nonempty(table, op):
    """Refuse empty samples for methods that divide by sample totals."""
    empty = empty_sample_ids(table)
    if empty:
        raise PalaeoError("empty_samples", f"{op} is undefined for samples with no specimens or zero total",
                          hint="Remove them explicitly: exclude(x, empty=True, reason='...').",
                          excluded=[{"sample_id": name, "reason": "empty_sample"} for name in empty])


# ---------------------------------------------------------------------------------------------------------------------
# Constructors

def _build(cls, values, row_ids, col_ids, positions, metadata, extra, attrs, hygiene, *, missing="none"):
    if extra:
        row_ids = labels(row_ids, "sample")
        metadata = {**(metadata_columns(metadata, row_ids) or {}), **extra}
    table = cls(values, row_ids, col_ids, positions, metadata, attrs, missing=missing)
    diagnostics = table_warnings(table.values, table.samples, table.columns, hygiene) if hygiene else []
    return table._with(warnings=tuple(Diagnostic.of(d) for d in diagnostics))


@operation(domain="data", summary="Declare exact non-negative integer specimen counts (samples by taxa)",
           keywords=("count", "specimens", "individuals", "assemblage", "matrix", "table", "census"))
def counts(x, samples=None, taxa=None, *, positions=None, metadata=None,
           orientation: Literal["samples_by_taxa", "taxa_by_samples"] = "samples_by_taxa",
           id_column: str | None = None, metadata_columns: tuple = ()):
    """Declare a table of exact integer specimen counts.

    `x` is a nested sequence, NumPy array, mapping, or pandas/polars DataFrame; a single sequence is one
    sample. Every cell must be a finite non-negative exact integer (integer-valued floats are accepted
    here because this call is the declaration). Nothing is rounded or rescaled: percentages and
    proportions are refused; declare them with `abundance()`.

    `positions` (a sequence, or the name of a metadata column) attaches strictly monotonic depths or
    ages. `metadata` is joined by exact sample ID. Returns a `Counts` container.

    >>> import palaeokit as pk
    >>> c = pk.counts([[10, 5, 0], [3, 3, 3]], samples=["a", "b"], taxa=["x", "y", "z"])
    >>> c.totals.tolist()
    [15, 9]
    """
    values, row_ids, col_ids, extra = raw_table(x, samples, taxa, orientation, id_column, metadata_columns)
    if isinstance(x, Container) and not isinstance(x, Counts):
        raise PalaeoError("invalid_count", f"A {x.kind} table cannot be redeclared as counts",
                          hint="Counts are observed specimens; they cannot be recovered from proportions or transforms.")

    return _build(Counts, values, row_ids, col_ids, positions, metadata, extra, {}, "samples")


@operation(domain="data", summary="Declare fractional abundances with an explicit basis (proportion, percent or quantity)",
           keywords=("percent", "proportion", "relative", "cover", "weight", "biomass", "pollen", "percentage"),
           variants=("basis",))
def abundance(x, samples=None, taxa=None, *, basis: Literal["proportion", "percent", "quantity"],
              partial: bool = False, positions=None, metadata=None,
              orientation: Literal["samples_by_taxa", "taxa_by_samples"] = "samples_by_taxa",
              id_column: str | None = None, metadata_columns: tuple = ()):
    """Declare a table of non-negative fractional abundances.

    `basis` states the denominator: "proportion" (each sample sums to 1), "percent" (sums to 100) or
    "quantity" (open weights, cover, concentrations or biomass with no closure). For closed bases every
    non-empty sample must sum to the stated total within 1e-6 relative, unless `partial=True` declares
    a subset of a larger closed composition (sums at most the total). Abundances are never converted
    to counts, so count-only methods (rarefaction, Chao1, count homogeneity) refuse them.

    >>> import palaeokit as pk
    >>> a = pk.abundance([[50.0, 30.0, 20.0]], basis="percent")
    >>> a.basis
    'percent'
    """
    option(basis, ("proportion", "percent", "quantity"), "basis")
    values, row_ids, col_ids, extra = raw_table(x, samples, taxa, orientation, id_column, metadata_columns)

    return _build(Abundance, values, row_ids, col_ids, positions, metadata, extra,
                  {"basis": basis, "partial": partial}, "samples")


@operation(domain="data", summary="Declare binary presence/absence, or reduce counts or abundances to incidence",
           keywords=("presence", "absence", "incidence", "binary"))
def occurrences(x, samples=None, taxa=None, *, positions=None, metadata=None,
                orientation: Literal["samples_by_taxa", "taxa_by_samples"] = "samples_by_taxa",
                id_column: str | None = None, metadata_columns: tuple = ()):
    """Declare a presence/absence table, or reduce a Counts or Abundance container to incidence.

    Raw input must contain only 0/1 or booleans. Passing a `Counts` or `Abundance` container records
    every positive cell as a presence; that explicit call is the declaration that abundance is being
    discarded.

    >>> import palaeokit as pk
    >>> pk.occurrences(pk.counts([[4, 0, 1]])).values.astype(int).tolist()
    [[1, 0, 1]]
    """
    if isinstance(x, Container):
        if not isinstance(x, ASSEMBLAGE):
            raise PalaeoError("wrong_kind", f"Cannot reduce a {x.kind} table to occurrences")
        return Occurrences(x.values > 0, x.samples, x.columns, x.positions, x.metadata, {"source_kind": x.kind}, x.warnings)
    values, row_ids, col_ids, extra = raw_table(x, samples, taxa, orientation, id_column, metadata_columns)

    return _build(Occurrences, values, row_ids, col_ids, positions, metadata, extra, {}, None)


@operation(domain="data", summary="Declare continuous measurements (specimens by variables) with explicit missing-value handling",
           keywords=("morphometric", "length", "width", "biometric", "continuous", "variables", "isotope"))
def measurements(x, samples=None, variables=None, *, missing: Literal["none", "nan"] = "none", positions=None,
                 metadata=None, orientation: Literal["samples_by_variables", "variables_by_samples"] = "samples_by_variables",
                 id_column: str | None = None, metadata_columns: tuple = ()):
    """Declare a table of continuous measurements.

    Cells must be finite real numbers. `None` always marks a declared missing value; NaN is refused
    unless `missing="nan"` declares that NaN means missing. Infinite values are always refused.
    Missing cells are stored as NaN and reported by `.missing`; analyses then require an explicit
    missing-value policy.

    >>> import palaeokit as pk
    >>> m = pk.measurements({"length": [1.0, 2.0, 4.0], "width": [0.5, 1.1, 2.0]})
    >>> m.variables
    ('length', 'width')
    """
    option(missing, ("none", "nan"), "missing")
    values, row_ids, col_ids, extra = raw_table(x, samples, variables, orientation, id_column, metadata_columns)

    return _build(Measurements, values, row_ids, col_ids, positions, metadata, extra, {},
                  "pairs" if values.shape[1] == 2 else "records", missing=missing)


@operation(domain="data", summary="Declare a precomputed symmetric dissimilarity matrix",
           keywords=("distance", "dissimilarity", "matrix", "precomputed"))
def as_distance(x, samples=None, *, metric: str = "precomputed"):
    """Validate and label a precomputed dissimilarity matrix.

    The matrix must be square, finite, non-negative and symmetric with a zero diagonal (to 1e-12
    relative). Returns a `Distance` container usable by ordination, clustering and distance-based tests.

    >>> import palaeokit as pk
    >>> d = pk.as_distance([[0, 1, 2], [1, 0, 1.5], [2, 1.5, 0]], samples=["a", "b", "c"])
    >>> d.condensed().tolist()
    [1.0, 2.0, 1.5]
    """
    if isinstance(x, Distance):
        if samples is not None and tuple(labels(samples, "sample")) != x.samples:
            raise PalaeoError("matrix_alignment", "Declared sample IDs must match both distance matrix axes")
        return x._with(record=None)
    values, row_ids, col_ids, _ = raw_table(x, None, None, None)
    if values.shape[0] != values.shape[1] or len(values) < 2:
        raise PalaeoError("invalid_distance", "A dissimilarity matrix must be square with at least two samples")
    if isinstance(x, (Container, Table, dict)) or is_frame(x):
        labelled_rows = (isinstance(x, (Container, Table)) or is_frame(x) and frame_index(x) is not None
                         or isinstance(x, dict) and all(isinstance(row, dict) for row in x.values()))
        col_ids = labels(col_ids, "sample")
        if ((labelled_rows and labels(row_ids, "sample") != col_ids)
                or (samples is not None and labels(samples, "sample") != col_ids)):
            raise PalaeoError("matrix_alignment", "Labelled distance rows and columns must identify the same samples in order",
                              hint="Align both axes by sample ID before declaring distances.")
        ids = col_ids
    else:
        ids = row_ids if samples is None else samples
    return Distance(values, ids, ids, attrs={"metric": metric})


# ---------------------------------------------------------------------------------------------------------------------
# Accepting data inside operations

COUNT_ONLY_HINT = ("Use the original specimen counts; counts cannot be recovered from proportions, percentages or "
                   "transformed values.")


def as_container(x, allowed, op, why=None):
    """Return `x` as a container of an allowed kind, without coercion.

    Raw integer arrays are validated as counts; raw data are taken as measurements only when that is the
    sole allowed kind. Anything else must be declared, and a wrong kind is refused with the reason."""
    kinds = tuple(cls.kind for cls in allowed)
    if isinstance(x, Container):
        if not isinstance(x, allowed):
            if allowed == (Counts,):
                raise PalaeoError("requires_counts", f"{op} needs exact integer specimen counts; got {x.kind} data"
                                  + (f" ({x.attrs.get('basis') or x.attrs.get('transform')})" if x.attrs.get("basis") or x.attrs.get("transform") else "")
                                  + (f". {why}" if why else ""), hint=COUNT_ONLY_HINT, kind=x.kind)
            raise PalaeoError("wrong_kind", f"{op} accepts {' or '.join(kinds)} data; got {x.kind}" + (f". {why}" if why else ""),
                              kind=x.kind, accepted=list(kinds))
        return x
    if allowed == (Measurements,):
        return measurements.operation.kernel(x)
    if allowed == (Distance,):
        return as_distance.operation.kernel(x)
    if Counts in allowed:
        probe = x.to_numpy() if is_frame(x) else x
        try:
            array = np.asarray(probe)
        except ValueError:
            array = np.empty(0, dtype=object)
        if array.dtype.kind in "iu":
            return counts.operation.kernel(x)
        if allowed == (Counts,):
            raise PalaeoError("requires_counts", f"{op} needs exact integer specimen counts, and this input is not integer-typed"
                              + (f". {why}" if why else ""),
                              hint="If these are specimen counts, declare them with counts(x); otherwise " + COUNT_ONLY_HINT)
    raise PalaeoError("undeclared_kind", f"{op} needs to know what this table holds",
                      hint="Declare it first with counts(x), abundance(x, basis=...), occurrences(x) or measurements(x).",
                      accepted=list(kinds))


def vector(x, name="x", allow_missing=False):
    """A finite float vector from a sequence, array or one-column container (None marks missing)."""
    if isinstance(x, Container):
        if x.values.shape[1] != 1 and x.values.shape[0] != 1:
            raise PalaeoError("invalid_vector", f"{name} must be one-dimensional; got a {x.shape[0]} x {x.shape[1]} table",
                              hint="Select a variable with data=..., x='name'.")
        x = x.values.ravel()
    items = _to_list(x)
    out = np.empty(len(items))
    for i, cell in enumerate(items):
        if cell is None and allow_missing:
            out[i] = math.nan
            continue
        number = _real(cell)
        if number is None:
            raise PalaeoError("invalid_numeric", f"{name} must contain finite real numbers" +
                              (" or None for missing" if allow_missing else ""), index=i)
        out[i] = number
    return out


def group_labels(groups, table=None, n=None, name="groups"):
    """Group labels as a list of strings, from a sequence or the name of a metadata column."""
    if isinstance(groups, str) and table is not None and isinstance(table, Container):
        if table.metadata is None or groups not in table.metadata:
            raise PalaeoError("missing_group_column", f"No metadata column {groups!r} to group by",
                              hint="Pass the labels as a sequence, or attach metadata with join_metadata().",
                              group_column=groups)
        values = list(table.metadata[groups])
    else:
        values = _to_list(groups) if not isinstance(groups, np.ndarray) else groups.tolist()
    if n is not None and len(values) != n:
        raise PalaeoError("matrix_alignment", f"{name} must have one label per sample", labels=len(values), samples=n)
    if any(value is None or (isinstance(value, float) and math.isnan(value)) or not str(value).strip() for value in values):
        raise PalaeoError("missing_group_label", f"{name} contains missing or blank labels")
    return [str(value) for value in values]


# ---------------------------------------------------------------------------------------------------------------------
# Preparation with recorded reasons

def _reason(reason):
    if not isinstance(reason, str) or not reason.strip():
        raise PalaeoError("missing_reason", "State why in reason='...'; exclusions and mappings are recorded with their reasons")
    return reason.strip()


def _log(table, key, entries):
    return FrozenDict({**table.attrs, key: (*table.attrs.get(key, ()), *freeze(entries))})


def _positions_of(names, universe, role):
    names = [names] if isinstance(names, str) else list(names)
    unknown = [name for name in names if name not in universe]
    if unknown:
        raise PalaeoError("unknown_id", f"Unknown {role} IDs", ids=unknown)
    if len(set(names)) != len(names):
        raise PalaeoError("duplicate_id", f"Each {role} may be listed once", role=role)
    return names


@operation(domain="data", summary="Keep only the listed samples, recording the reason",
           keywords=("subset", "filter", "keep", "rows"))
def select(x, samples, *, reason: str):
    """Keep the listed samples (in table order) and record why.

    >>> import palaeokit as pk
    >>> c = pk.counts([[1, 2], [3, 4], [5, 6]], samples=["a", "b", "c"])
    >>> pk.select(c, ["c", "a"], reason="same facies").samples
    ('a', 'c')
    """
    table = _require_container(x, "select")
    keep = set(_positions_of(samples, table.samples, "sample"))
    why = _reason(reason)
    rows = [i for i, name in enumerate(table.samples) if name in keep]
    if not rows:
        raise PalaeoError("insufficient_samples", "No sample remains")
    dropped = [{"sample_id": name, "reason": why} for name in table.samples if name not in keep]
    return table._subset(rows, attrs=_log(table, "excluded_samples", dropped))


@operation(domain="data", summary="Drop listed or empty samples, recording the reason",
           keywords=("remove", "drop", "filter", "outlier", "empty", "rows"))
def exclude(x, samples=None, *, empty: bool = False, reason: str):
    """Drop the listed samples, and with `empty=True` every sample whose total is zero; record why.

    >>> import palaeokit as pk
    >>> c = pk.counts([[1, 2], [0, 0], [5, 6]], samples=["a", "b", "c"])
    >>> pk.exclude(c, empty=True, reason="barren level").samples
    ('a', 'c')
    """
    table = _require_container(x, "exclude")
    why = _reason(reason)
    drop = {} if samples is None else dict.fromkeys(_positions_of(samples, table.samples, "sample"), why)
    if empty:
        if isinstance(table, (Measurements, Distance)):
            raise PalaeoError("wrong_kind", "empty=True applies to assemblage tables")
        for name in empty_sample_ids(table):
            drop.setdefault(name, "empty_sample")
    if samples is None and not empty:
        raise PalaeoError("invalid_call", "Name the samples to exclude, or pass empty=True")
    rows = [i for i, name in enumerate(table.samples) if name not in drop]
    if not rows:
        raise PalaeoError("insufficient_samples", "No nonempty sample remains after declared exclusions")
    dropped = [{"sample_id": name, "reason": drop[name]} for name in table.samples if name in drop]
    return table._subset(rows, attrs=_log(table, "excluded_samples", dropped))


@operation(domain="data", summary="Drop listed taxa (columns), recording the reason",
           keywords=("remove", "drop", "taxon", "columns", "indeterminate", "exotic", "spike"))
def exclude_taxa(x, taxa, *, reason: str):
    """Drop the listed taxa or variables and record why. Samples and remaining cells are unchanged.

    Removing taxa from a closed Abundance table leaves a partial composition (`partial=True`).

    >>> import palaeokit as pk
    >>> c = pk.counts([[1, 2, 9]], taxa=["a", "b", "Lycopodium"])
    >>> pk.exclude_taxa(c, "Lycopodium", reason="exotic marker").taxa
    ('a', 'b')
    """
    table = _require_container(x, "exclude_taxa")
    if isinstance(table, Distance):
        raise PalaeoError("wrong_kind", "A distance matrix has no taxa to exclude")
    drop = set(_positions_of(taxa, table.columns, table.column_role))
    why = _reason(reason)
    cols = [j for j, name in enumerate(table.columns) if name not in drop]
    if not cols:
        raise PalaeoError("empty_taxa", "No column remains")
    attrs = dict(_log(table, "excluded_taxa", [{"taxon_id": name, "reason": why} for name in table.columns if name in drop]))
    if isinstance(table, Abundance) and table.basis != "quantity":
        attrs["partial"] = True
    return table._subset(None, cols, attrs=FrozenDict(attrs))


@operation(domain="data", summary="Merge or rename taxa by an explicit mapping, recording the reason",
           keywords=("lump", "merge", "rename", "synonym", "harmonise", "taxonomy", "group"))
def map_taxa(x, mapping: dict, *, reason: str):
    """Rename taxa, and merge those mapped to one name, by an explicit mapping; record why.

    Counts and abundances of merged taxa are summed; occurrences are combined with OR. Taxa absent
    from the mapping keep their names. Column order follows first appearance.

    >>> import palaeokit as pk
    >>> c = pk.counts([[1, 2, 4]], taxa=["Pinus a", "Pinus b", "Betula"])
    >>> m = pk.map_taxa(c, {"Pinus a": "Pinus", "Pinus b": "Pinus"}, reason="genus level")
    >>> m.taxa, m.values.tolist()
    (('Pinus', 'Betula'), [[3, 4]])
    """
    table = _require_container(x, "map_taxa")
    if not isinstance(table, ASSEMBLAGE):
        raise PalaeoError("wrong_kind", f"map_taxa merges counts, abundances or occurrences; got {table.kind}")
    why = _reason(reason)
    if not isinstance(mapping, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip() for k, v in mapping.items()):
        raise PalaeoError("invalid_mapping", "mapping must be a dict of existing taxon name -> new nonblank name")
    _positions_of(list(mapping), table.columns, "taxon")
    targets = [mapping.get(name, name) for name in table.columns]
    names = list(dict.fromkeys(targets))
    merged = np.zeros((len(table.samples), len(names)), dtype=table.values.dtype)
    for j, target in enumerate(targets):
        if table.values.dtype == bool:
            merged[:, names.index(target)] |= table.values[:, j]
        else:
            merged[:, names.index(target)] += table.values[:, j]
    log = [{"taxon_id": name, "mapped_to": target, "reason": why} for name, target in zip(table.columns, targets) if name != target]
    return table._with(values=freeze(merged), columns=tuple(names), attrs=_log(table, "mapped_taxa", log), record=None, _digest=None)


@operation(domain="data", summary="Join sample metadata by exact sample ID",
           keywords=("metadata", "groups", "covariates", "environment", "merge", "depth", "age"))
def join_metadata(x, metadata, *, id_column: str = "sample_id"):
    """Attach metadata columns, joined by exact sample ID (the ID sets must match exactly).

    `metadata` is a DataFrame, a mapping of columns, or a list of records with an `id_column`.
    Columns already aligned to the table's sample order may omit the ID column.

    >>> import palaeokit as pk
    >>> c = pk.counts([[1, 2], [3, 4]], samples=["a", "b"])
    >>> pk.join_metadata(c, {"sample_id": ["b", "a"], "site": ["north", "south"]}).meta("site")
    ('south', 'north')
    """
    table = _require_container(x, "join_metadata")
    joined = metadata_columns(metadata, list(table.samples), id_column)
    return table._with(metadata=FrozenDict({**(table.metadata or {}), **joined}), record=None, _digest=None)


@operation(domain="data", summary="Attach ordered stratigraphic or temporal positions (depth, age) to the samples",
           keywords=("depth", "age", "stratigraphic", "order", "time", "level", "core"))
def set_positions(x, positions, *, name: str = "position", unit: str | None = None):
    """Attach strictly monotonic positions (depths, ages, sequence indices) in table order.

    `positions` is a sequence of numbers or the name of a metadata column. Order-dependent methods
    (CONISS, time series) use them; free-permutation tests require strata or an explicit exchangeability declaration.

    >>> import palaeokit as pk
    >>> c = pk.counts([[1, 2], [3, 4]]).set_positions([10.0, 20.5], name="depth", unit="cm")
    >>> c.positions.values
    (10.0, 20.5)
    """
    table = _require_container(x, "set_positions")
    return table._with(positions=_positions_argument(positions, table.metadata, len(table.samples),
                                                     name if not isinstance(positions, str) or name != "position" else positions, unit),
                       record=None, _digest=None)


@operation(domain="data", summary="Table-hygiene report: duplicated records and blocks, near-duplicate labels, empty rows and columns",
           keywords=("duplicate", "repeated", "data entry", "quality", "hygiene", "validate", "check", "empty"))
def check_table(x, columns: tuple | None = None):
    """Report table-hygiene diagnostics without changing the data.

    Finds records that occur more than once, runs of three or more consecutive records that recur as
    a block (a signature of duplicated data entry), labels that differ only by case or padding, empty
    samples and all-zero columns. These are prompts to check the source, not corrections.

    Records are compared across all columns. A block duplicated in only some variables (for example
    one locality's length and width columns in a wide measurement table) is found by naming them:
    `check_table(m, columns=("L2", "W2"))`; rows with a missing value in those columns are skipped.

    >>> import palaeokit as pk
    >>> m = pk.measurements([[1, 2], [3, 4], [5, 6], [1, 2], [3, 4], [5, 6]])
    >>> [w.code for w in pk.check_table(m).findings]
    ['repeated_pairs', 'repeated_block']
    """
    table = _require_container(x, "check_table")
    if columns is not None:
        cols, _ = pick_columns(table, list(columns), ["column"] * len(columns))
        complete = [i for i, row in enumerate(table.values[:, cols].tolist()) if not any(v != v for v in row)]
        table = table._subset(complete, cols)
    what = ("pairs" if table.shape[1] == 2 else "records") if isinstance(table, Measurements) else "samples"
    findings = table_warnings(table.values, table.samples, table.columns, what)
    empty_rows, empty_cols = [], []
    if isinstance(table, ASSEMBLAGE):
        empty_rows = empty_sample_ids(table)
        empty_cols = [name for name, total in zip(table.columns, table.values.sum(axis=0)) if total == 0]
        if empty_rows:
            findings.append({"code": "empty_samples", "message": f"{len(empty_rows)} samples have zero total",
                             "details": {"sample_ids": empty_rows}})
        if empty_cols:
            findings.append({"code": "empty_taxa", "message": f"{len(empty_cols)} taxa are absent from every sample",
                             "details": {"taxon_ids": empty_cols}})
    findings = tuple(Diagnostic.of(item) for item in findings)
    return Result("check_table", {"clean": not findings, "n_samples": len(table.samples), "n_columns": len(table.columns),
                                  "findings": findings, "empty_samples": tuple(empty_rows), "empty_taxa": tuple(empty_cols)},
                  diagnostics=findings, headline=("clean",))


def _require_container(x, op):
    if not isinstance(x, Container):
        raise PalaeoError("undeclared_kind", f"{op} works on a palaeokit table",
                          hint="Declare it first with counts(x), abundance(x, basis=...), occurrences(x) or measurements(x).")
    return x


def square_guard(n, copies, what):
    guard_bytes(copies * n * n * 8, what)


def pick_columns(table, names, roles):
    """Column indices by exact label, else the single label equal to it after stripping padding; plus warnings."""
    selected, absent, warnings = [], [], []
    for role, name in zip(roles, names):
        matches = [i for i, label in enumerate(table.columns) if label == name]
        if not matches and isinstance(name, str) and name == name.strip():
            matches = [i for i, label in enumerate(table.columns) if label.strip() == name]
        if len(matches) > 1:
            raise PalaeoError("ambiguous_column", "Selected column matches multiple whitespace-padded labels", column=name)
        if not matches:
            absent.append(name)
            continue
        selected.append(matches[0])
        if table.columns[matches[0]] != name:
            warnings.append({"code": "padded_column_label",
                             "message": f"{role} selector {name!r} uses PAST header label {table.columns[matches[0]]!r} "
                                        f"at data column {matches[0] + 1}"})
    if absent:
        raise PalaeoError("unknown_column", "Selected columns do not exist", columns=absent, available=list(table.columns))
    return selected, warnings
