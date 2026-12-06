"""The thin `palaeokit` command line: discovery, a step runner and bundle checks."""

import argparse
import json
import sys

from ._errors import PalaeoError


def _print(value, as_json):
    from ._pipeline import digest
    from ._result import Table
    if as_json:
        print(json.dumps(value.to_dict() if hasattr(value, "to_dict") else value, default=str, allow_nan=False))
    elif isinstance(value, Table):
        print(value.to_text(max_rows=10_000))
    elif hasattr(value, "summary"):
        print(value.summary())
    else:
        print(value if isinstance(value, str) else json.dumps(digest(value), indent=1, default=str, allow_nan=False))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="palaeokit", description="Ecology and palaeontology statistics; see `palaeokit guide`.")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("catalog", help="list operations")
    listing.add_argument("--domain")
    commands.add_parser("find", help="search operations by a question").add_argument("query", nargs="+")
    commands.add_parser("describe", help="signature, documentation and evidence of one operation").add_argument("name")
    commands.add_parser("guide", help="print the agent guide")
    runner = commands.add_parser("run", help="run a JSON list of steps (file or '-' for stdin)")
    runner.add_argument("steps")
    runner.add_argument("--save", help="write a replayable bundle of every step to this new directory")
    runner.add_argument("--show", help="name of the step to print (default: the last)")
    commands.add_parser("inspect", help="check a bundle's integrity offline").add_argument("bundle")
    commands.add_parser("replay", help="rerun a bundle and compare the numbers").add_argument("bundle")
    args = parser.parse_args(argv)
    try:
        import palaeokit as pk
        if args.command == "catalog":
            _print(pk.catalog(args.domain), args.json)
        elif args.command == "find":
            _print(pk.find(" ".join(args.query)), args.json)
        elif args.command == "describe":
            described = pk.describe(args.name)
            print(json.dumps(described.to_dict(), default=str, allow_nan=False) if args.json else
                  f"{described.signature}\n[{described.maturity}; evidence: {', '.join(described.evidence) or 'none'}]\n\n{described.doc}"
                  + ("\n\nConventions:\n- " + "\n- ".join(described.conventions) if described.conventions else ""))
        elif args.command == "guide":
            print(pk.guide())
        elif args.command == "run":
            from ._pipeline import run_steps
            text = sys.stdin.read() if args.steps == "-" else open(args.steps, encoding="utf-8").read()
            steps = json.loads(text)
            steps = steps["steps"] if isinstance(steps, dict) else steps
            store = run_steps(steps)
            if args.save:
                pk.save([value for value in store.values() if getattr(value, "record", None) is not None], args.save)
            name = args.show or list(store)[-1]
            _print(store[name], args.json)
        elif args.command == "inspect":
            report = pk.inspect_bundle(args.bundle)
            _print(report, args.json)
            return 0 if report.intact else 1
        elif args.command == "replay":
            report = pk.replay(args.bundle)
            _print(report, args.json)
            return 0 if report.ok else 1
    except PalaeoError as exc:
        print(json.dumps(exc.as_dict(), default=str, allow_nan=False) if args.json else f"error [{exc.code}]: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
