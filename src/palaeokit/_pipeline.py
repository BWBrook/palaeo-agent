"""A tiny step runner shared by the CLI and the MCP server: named palaeokit calls with references.

A step is {"id": "d", "op": "distance", "args": {"x": "@c", "method": "bray_curtis"}}. In arguments,
"@name" (optionally "@name.field.path") refers to an earlier step or stored value, {"$file": "path"}
passes a file to an operation's file parameter, and {"$array": [...]} passes a float array.
"""

import inspect
import os
import types
import typing
from pathlib import Path

import numpy as np

from ._errors import PalaeoError
from ._registry import FileBytes, get
from ._result import Provenanced, Result, Table, plain


def confine(path, root):
    """Resolve `path` inside `root` (when a root is set) and refuse anything outside it."""
    target = Path(path)
    if root is None:
        return target
    base = Path(root).resolve()
    resolved = (base / target).resolve() if not target.is_absolute() else target.resolve()
    if resolved != base and base not in resolved.parents:
        raise PalaeoError("path_outside_root", "Path is outside the session root", path=str(path))
    return resolved


def read_confined(path, root):
    """Snapshot a file under the root. Check the opened file before reading its bytes."""
    target = confine(path, root)
    try:
        with target.open("rb") as handle:
            checked = confine(target, root)
            if not os.path.samestat(os.fstat(handle.fileno()), checked.stat()):
                raise PalaeoError("path_outside_root", "The file changed while opening it")
            data = FileBytes(handle.read())
    except OSError as exc:
        raise PalaeoError("unreadable_file", f"Cannot read {path!s}: {exc.strerror}") from exc
    data.name = target.name
    return data


def follow(value, path):
    """Follow a dotted path through results, tables, containers, mappings and sequences."""
    for token in path:
        if isinstance(value, (dict, Result)) and token in value:
            value = value[token]
        elif isinstance(value, Table) and token in value.columns:
            value = value[token]
        elif token.lstrip("-").isdigit() and isinstance(value, (list, tuple, np.ndarray)):
            value = value[int(token)]
        elif not token.startswith("_") and hasattr(value, token) and not callable(getattr(value, token)):
            value = getattr(value, token)
        else:
            raise PalaeoError("unknown_field", f"No field {token!r} on that value")
    return value


def resolve(value, store, root=None):
    if isinstance(value, str) and value.startswith("@"):
        name, *rest = value[1:].split(".")
        if name not in store:
            raise PalaeoError("unknown_reference", f"No earlier result named {name!r}", available=sorted(store))
        return follow(store[name], rest)
    if isinstance(value, dict):
        if set(value) == {"$file"}:
            return confine(value["$file"], root)
        if set(value) == {"$array"}:
            return np.asarray(value["$array"], dtype=float)
        return {key: resolve(item, store, root) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, store, root) for item in value]
    return value


def call(op, args, store, root=None):
    info = get(op)
    arguments = resolve(dict(args or {}), store, root)
    for name, value in arguments.items():
        if root is not None and name in info.files and isinstance(value, (str, os.PathLike)):
            arguments[name] = read_confined(value, root)
        elif isinstance(value, Path) and name not in info.files:
            raise PalaeoError("invalid_argument", f"{op}({name}=...) does not take a file",
                              hint="Read the file first with read_past or read_table and pass the result by reference.")
    return info.function(**arguments)


def run_steps(steps, store=None, root=None):
    """Run steps in order; returns the store of named results."""
    store = {} if store is None else store
    for index, step in enumerate(steps):
        if not isinstance(step, dict) or "op" not in step:
            raise PalaeoError("invalid_step", f"Step {index + 1} needs an 'op'")
        store[step.get("id", f"step{index + 1}")] = call(step["op"], step.get("args"), store, root)
    return store


def digest(value, limit=40):
    """A compact JSON-ready view of a result or container for transports with small messages."""
    def shrink(item):
        if isinstance(item, list) and len(item) > limit:
            return {"truncated": True, "length": len(item), "head": [shrink(v) for v in item[:limit]]}
        if isinstance(item, list):
            return [shrink(v) for v in item]
        if isinstance(item, dict):
            return {key: shrink(v) for key, v in item.items()}
        return item
    body = value.to_dict() if isinstance(value, Provenanced) else plain(value)
    return shrink(body)


def json_type(annotation):
    """JSON Schema fragment for a parameter annotation (Literal -> enum, unions -> anyOf)."""
    if annotation is inspect.Parameter.empty:
        return {"description": "data: nested arrays, an '@reference' to an earlier result, or a table"}
    origin = typing.get_origin(annotation)
    if origin is typing.Literal:
        return {"enum": list(typing.get_args(annotation))}
    if origin in (typing.Union, types.UnionType):
        parts = [json_type(arg) for arg in typing.get_args(annotation)]
        return parts[0] if len(parts) == 1 else {"anyOf": parts}
    simple = {int: "integer", float: "number", bool: "boolean", str: "string", type(None): "null",
              tuple: "array", list: "array", dict: "object"}
    if annotation in simple:
        return {"type": simple[annotation]}
    if origin in (tuple, list):
        return {"type": "array"}
    if origin is dict:
        return {"type": "object"}
    return {}


def argument_schema(name):
    """JSON Schema of an operation's arguments, generated from its typed signature."""
    info = get(name)
    hints = typing.get_type_hints(info.kernel)
    properties, required = {}, []
    for parameter, item in inspect.signature(info.kernel).parameters.items():
        schema = dict(json_type(hints.get(parameter, inspect.Parameter.empty)))
        if parameter in info.files:
            schema = {"description": "file: {\"$file\": \"path inside the root\"}"}
        if item.default is inspect.Parameter.empty:
            required.append(parameter)
        elif item.default is None or isinstance(item.default, (bool, int, float, str)):
            schema["default"] = item.default
        properties[parameter] = schema
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}
