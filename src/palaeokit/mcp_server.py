"""Optional MCP stdio server, generated from the operation registry and confined to one root directory.

Seven tools cover every operation: `guide`, `catalog`, `find`, `describe` (documentation plus the
argument schema generated from the typed signature), `call` (run one operation; results are kept by
handle for later calls), `get` (page through a field of a stored result) and `bundle` (save, inspect
or replay). No per-operation schema is written by hand. File arguments must lie inside the root.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from ._errors import PalaeoError

INSTRUCTIONS = ("palaeokit: verified ecology and palaeontology statistics. Start with `guide`, then `find` or `catalog`, "
                "`describe` an operation to get its argument schema, and `call` it. Results are stored by handle; pass a "
                "handle to a later call as \"@handle\". Refusals carry a code, a reason and a hint.")


def tool_definitions():
    from ._index import INDEX
    names = sorted(INDEX)
    text = {"type": "string"}
    return [
        {"name": "guide", "description": "The short palaeokit guide: conventions, refusals and idioms.",
         "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
        {"name": "catalog", "description": "List operations with domain, maturity tier and summary.",
         "inputSchema": {"type": "object", "properties": {"domain": text}, "additionalProperties": False}},
        {"name": "find", "description": "Search operations by a free-text question.",
         "inputSchema": {"type": "object", "properties": {"query": text}, "required": ["query"], "additionalProperties": False}},
        {"name": "describe", "description": "Documentation, conventions, maturity and the generated argument schema of one operation.",
         "inputSchema": {"type": "object", "properties": {"operation": {"enum": names}}, "required": ["operation"],
                         "additionalProperties": False}},
        {"name": "call",
         "description": "Run one operation. In arguments, \"@handle\" (or \"@handle.field\") refers to a stored result and "
                        "{\"$file\": \"path\"} to a file inside the root. Returns a handle and a digest of the result.",
         "inputSchema": {"type": "object", "properties": {"operation": {"enum": names}, "arguments": {"type": "object"},
                                                          "name": {"type": "string", "description": "handle to store the result under"}},
                         "required": ["operation"], "additionalProperties": False}},
        {"name": "get", "description": "Read a field of a stored result by dotted path, with paging for long arrays.",
         "inputSchema": {"type": "object", "properties": {"handle": text, "field": text,
                                                          "offset": {"type": "integer", "minimum": 0, "default": 0},
                                                          "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100}},
                         "required": ["handle"], "additionalProperties": False}},
        {"name": "bundle", "description": "Save stored results as a replayable bundle, or inspect or replay a bundle inside the root.",
         "inputSchema": {"type": "object", "properties": {"action": {"enum": ["save", "inspect", "replay"]}, "path": text,
                                                          "handles": {"type": "array", "items": text}},
                         "required": ["action", "path"], "additionalProperties": False}},
    ]


class Session:
    """State of one server: the root directory and the results stored by handle."""

    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("The session root must be an existing directory")
        self.store, self.counter = {}, 0

    def dispatch(self, tool, arguments):
        import palaeokit as pk
        from ._pipeline import argument_schema, call, confine, digest, follow
        from ._result import plain
        arguments = arguments or {}
        try:
            if tool == "guide":
                return {"guide": pk.guide()}
            if tool == "catalog":
                return {"operations": pk.catalog(arguments.get("domain")).rows()}
            if tool == "find":
                return {"operations": pk.find(arguments["query"]).rows()}
            if tool == "describe":
                described = pk.describe(arguments["operation"]).to_dict()
                described.pop("record", None)
                return {**described, "arguments": argument_schema(arguments["operation"])}
            if tool == "call":
                value = call(arguments["operation"], arguments.get("arguments"), self.store, self.root)
                self.counter += 1
                handle = arguments.get("name") or f"r{self.counter}"
                self.store[handle] = value
                return {"handle": handle, "summary": value.summary(), "result": digest(value)}
            if tool == "get":
                if arguments["handle"] not in self.store:
                    raise PalaeoError("unknown_reference", f"No stored result {arguments['handle']!r}", available=sorted(self.store))
                value = follow(self.store[arguments["handle"]], [t for t in arguments.get("field", "").split(".") if t])
                body = plain(value.to_dict() if hasattr(value, "to_dict") else value)
                if isinstance(body, list):
                    offset, limit = arguments.get("offset", 0), arguments.get("limit", 100)
                    return {"length": len(body), "offset": offset, "items": body[offset:offset + limit]}
                return {"value": body}
            if tool == "bundle":
                path = confine(arguments["path"], self.root)
                if arguments["action"] == "save":
                    handles = arguments.get("handles") or list(self.store)
                    missing = [name for name in handles if name not in self.store]
                    if missing:
                        raise PalaeoError("unknown_reference", "Unknown handles", handles=missing)
                    return {"bundle": Path(pk.save([self.store[name] for name in handles], path)).relative_to(self.root).as_posix()}
                if arguments["action"] == "inspect":
                    report = pk.inspect_bundle(str(path))
                elif arguments["action"] == "replay":
                    report = pk.replay(str(path))
                else:
                    raise PalaeoError("invalid_call", f"Unknown bundle action {arguments['action']!r}")
                body = report.to_dict()
                body.pop("record", None)
                return body
            raise PalaeoError("unknown_tool", f"No tool {tool!r}")
        except PalaeoError as exc:
            return exc.as_dict()
        except KeyError as exc:
            return PalaeoError("invalid_call", f"Missing argument {exc.args[0]!r}").as_dict()
        except (TypeError, ValueError) as exc:
            return PalaeoError("invalid_argument", str(exc)).as_dict()


def create_server(root):
    from mcp import types
    from mcp.server import Server
    from ._result import VERSION

    session = Session(root)

    async def list_tools(context, params):
        return types.ListToolsResult(tools=[types.Tool.model_validate(item) for item in tool_definitions()])

    async def call_tool(context, params):
        text = json.dumps(session.dispatch(params.name, params.arguments or {}), default=str, allow_nan=False)
        value = json.loads(text)
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)], structured_content=value,
                                    is_error=value.get("status") == "error")

    return Server("palaeokit", version=VERSION, instructions=INSTRUCTIONS, on_list_tools=list_tools, on_call_tool=call_tool)


async def serve(root):
    from mcp.server.stdio import stdio_server
    server = create_server(root)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main(argv=None):
    parser = argparse.ArgumentParser(prog="palaeokit-mcp", description="Root-confined palaeokit MCP stdio server")
    parser.add_argument("--root", type=Path, required=True, help="existing directory that file arguments must stay inside")
    parser.add_argument("--call", help="run one tool with JSON arguments from stdin and exit (no MCP SDK needed)")
    args = parser.parse_args(argv)
    if args.call:
        json.dump(Session(args.root).dispatch(args.call, json.load(sys.stdin)), sys.stdout, default=str, allow_nan=False)
        return 0
    try:
        import mcp  # noqa: F401
    except ImportError:
        print("palaeokit-mcp needs the optional MCP SDK: pip install 'palaeokit[mcp]'", file=sys.stderr)
        return 2
    asyncio.run(serve(args.root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
