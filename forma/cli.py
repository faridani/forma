"""The Forma command line."""

import argparse
import json
import sys
from pathlib import Path

from .runtime import Session
from .syntax import FormaError, parse
from .values import show


def positive(text):
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def parser():
    p = argparse.ArgumentParser(prog="forma", description="Compile and run Forma mathematics.")
    p.add_argument("--version", action="version", version="Forma 0.1.0")
    commands = p.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("run", "execute a script and show its final expression"),
        ("check", "check a program without performing effects"),
        ("verify", "check theorems without executing a script"),
        ("repl", "start an interactive session"),
    ]:
        sub = commands.add_parser(name, help=help_text)
        if name != "repl":
            inputs = sub.add_mutually_exclusive_group(required=True)
            inputs.add_argument("file", nargs="?", help="UTF-8 script or - for standard input")
            inputs.add_argument("-e", "--eval", metavar="SOURCE", help="inline source")
        sub.add_argument("-I", "--module-path", action="append", default=[], metavar="DIR")
        if name in ("check", "verify"):
            sub.add_argument(
                "--json",
                action="store_true",
                help="emit machine-readable JSON output",
            )
        if name == "check":
            sub.add_argument(
                "--obligations",
                action="store_true",
                help="print open static obligations and effects",
            )
        if name == "verify":
            sub.add_argument(
                "--emit-lean",
                metavar="FILE",
                help="export Lean 4 source to FILE (or - for stdout)",
            )
            sub.add_argument(
                "--refute",
                action="store_true",
                help="search for checked rational/integer counterexamples for unverified theorems",
            )
        if name in ("run", "repl"):
            sub.add_argument(
                "--budget", type=int, default=256, help="exact work units per request (default 256)"
            )
            sub.add_argument(
                "--steps", type=positive, default=1000000, help="evaluation steps per submission"
            )
            sub.add_argument(
                "--output-dir", default=".", help="directory for display() and viewer previews"
            )
    return p


def _to_json(val):
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, dict):
        return {str(k): _to_json(v) for k, v in val.items()}
    if isinstance(val, (tuple, list)):
        return [_to_json(v) for v in val]
    return show(val)


def _error_json(exc):
    tok = exc.token
    payload = {"status": "error", "code": exc.code, "message": exc.message}
    if hasattr(tok, "line"):
        payload["file"] = tok.file
        payload["line"] = tok.line
        payload["column"] = tok.column
    else:
        payload["file"] = str(tok)
    return payload


def _check_summary(program, file):
    items = []
    obligations = []
    effects = []
    for node in program.nodes:
        j = program.graph.get(id(node))
        guards = list(j.guards) if j else []
        effs = list(j.effects) if j else []
        item = {
            "kind": node.tag,
            "line": node.at.line,
            "column": node.at.column,
            "type": str(j.type) if j else "?",
            "obligations": guards,
            "effects": effs,
        }
        if node.value:
            item["name"] = node.value
        items.append(item)
        obligations.extend(guards)
        effects.extend(effs)
    return {
        "status": "ok",
        "file": file,
        "items": items,
        "obligations": list(dict.fromkeys(obligations)),
        "effects": list(dict.fromkeys(effects)),
    }


def _user_bindings(session):
    seen = {}
    current = session.scope
    base = session.compiler.base
    while current is not None and current is not base:
        for name, binding in current.names.items():
            if name not in seen:
                seen[name] = binding
        current = current.parent
    return seen


def _repl_command(session, line):
    """Handle a single-line REPL meta-command. Return (done, session)."""
    parts = line.split(None, 1)
    cmd = parts[0]
    arg = parts[1].strip() if len(parts) > 1 else ""
    if cmd in (":q", ":quit", ":exit"):
        return True, session
    if cmd in (":help", ":?"):
        print(
            "Commands:\n"
            "  :help, :?                  show this help\n"
            "  :type EXPR, :t EXPR        show static type without executing\n"
            "  :check EXPR, :c EXPR       show type, obligations, and effects\n"
            "  :verify [--refute] [NAME]  verify one theorem or all session theorems\n"
            "  :refute [NAME]             verify with counterexample search\n"
            "  :env                       list user bindings in this session\n"
            "  :reset                     reset session bindings\n"
            "  :quit, :q, :exit           exit the REPL"
        )
        return False, session
    if cmd == ":reset":
        fresh = Session(
            roots=session.compiler.roots,
            budget=session.budget,
            steps=session.limit,
            output_dir=session.output_dir,
        )
        print("Session reset.")
        return False, fresh
    if cmd == ":env":
        bindings = _user_bindings(session)
        if not bindings:
            print("No user bindings.")
        else:
            for name in sorted(bindings):
                b = bindings[name]
                print(f"{name}: {b.type}")
        return False, session
    if cmd in (":type", ":t", ":check", ":c"):
        if not arg:
            print(f"Usage: {cmd} <expression>", file=sys.stderr)
            return False, session
        prog = session.submit(arg, "<repl>", mode="check")
        if prog.nodes:
            j = prog.graph[id(prog.nodes[-1])]
            if cmd in (":type", ":t"):
                print(j.type)
            else:
                print(show({"type": str(j.type), "obligations": j.guards, "effects": j.effects}))
        return False, session
    if cmd in (":verify", ":v", ":refute"):
        from .proof import verify

        do_refute = cmd == ":refute"
        tokens = arg.split()
        if "--refute" in tokens:
            do_refute = True
            tokens = [t for t in tokens if t != "--refute"]
        if len(tokens) > 1:
            print(f"Usage: {cmd} [--refute] [theorem]", file=sys.stderr)
            return False, session
        if tokens:
            target = tokens[0]
            val = session.env.get(target)
            if getattr(getattr(val, "node", None), "tag", None) != "theorem":
                print(f"E_NAME: No theorem named {target}.", file=sys.stderr)
                return False, session
            report = verify(val, val.node.at, refute=do_refute)
            print(target, show(report))
            return False, session
        theorems = [
            (k, v)
            for k, v in session.env.items()
            if getattr(getattr(v, "node", None), "tag", None) == "theorem"
        ]
        if not theorems:
            print("No theorems.")
            return False, session
        for name, val in theorems:
            print(name, show(verify(val, val.node.at, refute=do_refute)))
        return False, session
    print(f"Unknown command {cmd}. Use :help for available commands.", file=sys.stderr)
    return False, session


def repl(session):
    tty = sys.stdin.isatty()
    if tty:
        print("Forma 0.1.0     :help for commands, :quit to exit")
    buf = ""
    while True:
        try:
            line = input(("... " if buf else ">>> ") if tty else "")
        except EOFError:
            if buf:
                print("E_PARSE: Incomplete submission.", file=sys.stderr)
                return 1
            return 0
        except KeyboardInterrupt:
            buf = ""
            print()
            continue
        stripped = line.strip()
        if not buf and stripped.startswith(":"):
            try:
                done, session = _repl_command(session, stripped)
                if done:
                    return 0
            except FormaError as exc:
                print(exc, file=sys.stderr)
            continue
        buf += line + "\n"
        try:
            try:
                parse(buf, "<repl>")
            except FormaError as exc:
                if exc.token.kind == "end" and exc.message.startswith("Unclosed"):
                    continue
                raise
            result = session.submit(buf, "<repl>")
            if result is not None:
                print(show(result))
        except FormaError as exc:
            print(exc, file=sys.stderr)
        except KeyboardInterrupt:
            print("Interrupted.", file=sys.stderr)
        buf = ""


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    p = parser()
    args = p.parse_args(argv)
    if getattr(args, "budget", 0) < 0:
        p.error("--budget must be nonnegative")
    session = Session(
        roots=args.module_path,
        budget=getattr(args, "budget", 256),
        steps=getattr(args, "steps", 1000000),
        output_dir=getattr(args, "output_dir", "."),
    )
    try:
        if args.command == "repl":
            return repl(session)
        file = args.file or "<expression>"
        try:
            if file == "-":
                source = sys.stdin.buffer.read().decode("utf-8-sig")
            elif args.eval is not None:
                source = args.eval
            else:
                source = Path(file).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            if getattr(args, "json", False):
                raise FormaError(file, "E_IO", str(exc)) from exc
            raise
        if args.command == "verify":
            from .proof import verify_program

            program = session.submit(source, file, mode="check")
            result = verify_program(program, refute=args.refute)
        else:
            result = session.submit(source, file, args.command)
        if args.command == "check":
            if args.json:
                print(json.dumps(_check_summary(result, file), indent=2, ensure_ascii=False))
            else:
                print(f"{file}: OK")
                if args.obligations:
                    summary = _check_summary(result, file)
                    for ob in summary["obligations"]:
                        print(f"obligation: {ob}")
                    for eff in summary["effects"]:
                        print(f"effect: {eff}")
        elif args.command == "verify":
            reports = sys.stderr if args.emit_lean == "-" else sys.stdout
            if args.json:
                payload = {
                    "file": file,
                    "ok": all(r["status"] == "verified" for r in result.values()),
                    "theorems": _to_json(result),
                }
                print(json.dumps(payload, indent=2, ensure_ascii=False), file=reports)
            else:
                for label, report in result.items():
                    print(label, show(report), file=reports)
                if not result:
                    print("No theorems.", file=reports)
            if args.emit_lean:
                from fractions import Fraction

                from .lean import translate_program

                cex_map = {}
                if args.refute:
                    for name, rep in result.items():
                        if rep.get("status") == "refuted" and "counterexample" in rep:
                            cex_map[name] = {
                                k: Fraction(int(v.term.p), int(v.term.q))
                                for k, v in rep["counterexample"].items()
                            }
                lean_text, artifacts = translate_program(program, file, counterexamples=cex_map)
                if args.emit_lean == "-":
                    print(lean_text, end="")
                else:
                    target = Path(args.emit_lean)
                    if args.file and args.file != "-" and target.exists() and target.samefile(file):
                        print("E_IO: Lean output would overwrite the input file.", file=sys.stderr)
                        return 1
                    target.write_text(lean_text, encoding="utf-8")
                incomplete = [a for a in artifacts.values() if a.status != "translated"]
                for artifact in incomplete:
                    print(f"Lean export {artifact.name}: {artifact.reason}", file=sys.stderr)
                if incomplete:
                    return 1
            if any(report["status"] != "verified" for report in result.values()):
                return 1
        elif result is not None:
            print(show(result))
        return 0
    except FormaError as exc:
        if getattr(args, "json", False):
            stream = sys.stderr if getattr(args, "emit_lean", None) == "-" else sys.stdout
            print(json.dumps(_error_json(exc), indent=2, ensure_ascii=False), file=stream)
        else:
            print(exc, file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as exc:
        print(f"E_IO: {exc}", file=sys.stderr)
        return 1
    except RecursionError:
        print("E_LIMIT: Expression nesting is too deep.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
