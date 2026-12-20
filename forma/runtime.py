"""Execute elaborated programs with lexical closures and transactional submissions."""

from dataclasses import dataclass, replace
from pathlib import Path

import sympy as sp

from . import linear
from .compiler import Compiler
from .library import EFFECTS, NEURAL, REDUCTIONS, SIGNATURES, SPECIAL
from .operators import binary, compare, fold, index, iterate, tensor
from .syntax import FormaError
from .types import ANY, SymDim, Type, bind_args, expect
from .values import (
    Builtin,
    Collection,
    Interval,
    Record,
    Scalar,
    checked_array,
    flatten,
    info,
    integer,
    map_values,
    optional_guard,
    rounded,
    scalar,
    shape,
    show,
    symbol,
    term,
    truth,
    typeof,
)


def _assumptions_contradictory(full):
    """Detect contradictory scalar assumptions using exact 1D and multivariate linear checks."""
    if full is sp.false:
        return True
    clauses = list(sp.And.make_args(full))
    if sp.false in clauses:
        return True
    syms = list(full.free_symbols)
    # reduce_inequalities expects a conjunction of relations. Passing a
    # disjunction as an individual relation can incorrectly return False.
    if len(syms) == 1 and all(c.is_Relational for c in clauses):
        try:
            if sp.reduce_inequalities(clauses, syms) is sp.false:
                return True
        except (NotImplementedError, ValueError, TypeError):
            pass
    # Extract linear rational clauses over real/ordered symbols for multivariate check.
    linear_clauses = []
    lin_syms = set()
    for clause in clauses:
        if not isinstance(
            clause,
            (
                sp.Equality,
                sp.Unequality,
                sp.LessThan,
                sp.GreaterThan,
                sp.StrictLessThan,
                sp.StrictGreaterThan,
            ),
        ):
            continue
        diff = clause.lhs - clause.rhs
        vs = list(diff.free_symbols)
        if any(v.is_real is False for v in vs):
            continue
        const = diff.xreplace(dict.fromkeys(vs, sp.S.Zero))
        coeffs = {v: diff.diff(v) for v in vs}
        if not all(t.is_Rational for t in (*coeffs.values(), const)):
            continue
        if sp.expand(diff - const - sum(c * v for v, c in coeffs.items())) != 0:
            continue
        linear_clauses.append((clause, coeffs, const))
        lin_syms.update(vs)
    if not linear_clauses or len(lin_syms) > 8:
        return False
    ordered = sorted(lin_syms, key=sp.default_sort_key)
    weak_rows, strict_rows, neqs = [], [], []
    for clause, coeffs, const in linear_clauses:
        vec = tuple(coeffs.get(v, sp.S.Zero) for v in ordered)
        rhs = -const
        if isinstance(clause, sp.Equality):
            weak_rows.append((*vec, rhs))
            weak_rows.append(linear.negate((*vec, rhs)))
        elif isinstance(clause, sp.LessThan):
            weak_rows.append((*vec, rhs))
        elif isinstance(clause, sp.GreaterThan):
            weak_rows.append(linear.negate((*vec, rhs)))
        elif isinstance(clause, sp.StrictLessThan):
            strict_rows.append((*vec, rhs))
        elif isinstance(clause, sp.StrictGreaterThan):
            strict_rows.append(linear.negate((*vec, rhs)))
        elif isinstance(clause, sp.Unequality):
            neqs.append((vec, rhs))
    if not ordered:
        return (
            any(r[-1] < 0 for r in weak_rows)
            or any(r[-1] <= 0 for r in strict_rows)
            or any(rhs == 0 for _, rhs in neqs)
        )
    try:
        return not linear.consistent(weak_rows, strict_rows, neqs)
    except linear.Capacity:
        return False


def _decide_under_assumptions(assumptions, prop):
    """Decide whether a scalar proposition is entailed or refuted by active assumptions."""
    if not assumptions or prop in (sp.true, sp.false):
        return None if prop not in (sp.true, sp.false) else (prop is sp.true)
    conj = sp.And(*assumptions)
    refined = sp.refine(prop, conj)
    if refined in (sp.true, sp.false):
        return refined is sp.true
    if isinstance(prop, sp.And):
        parts = [_decide_under_assumptions(assumptions, arg) for arg in prop.args]
        if all(p is True for p in parts):
            return True
        if any(p is False for p in parts):
            return False
        return None
    if isinstance(prop, sp.Or):
        parts = [_decide_under_assumptions(assumptions, arg) for arg in prop.args]
        if any(p is True for p in parts):
            return True
        if all(p is False for p in parts):
            return False
        return None
    if _assumptions_contradictory(sp.And(*assumptions, sp.Not(prop))):
        return True
    if _assumptions_contradictory(sp.And(*assumptions, prop)):
        return False
    return None


def _has_external_update(node, local_vars=frozenset()):
    """Return True if node mutates any var cell not declared inside node."""
    if not hasattr(node, "tag"):
        return False
    tag = node.tag
    if tag == "def":
        # Value initializers run now. A function body is deferred until a call.
        return node.args[0] is None and _has_external_update(node.args[2], local_vars)
    if tag in ("proc", "fn", "record", "model", "theorem"):
        return False
    if tag == "block":
        scoped = set(local_vars)
        for stmt in node.args:
            if getattr(stmt, "tag", None) == "var":
                if any(_has_external_update(arg, scoped) for arg in stmt.args):
                    return True
                scoped.add(stmt.value)
            elif _has_external_update(stmt, scoped):
                return True
        return False
    if tag == "update":
        return node.value not in local_vars or any(
            _has_external_update(arg, local_vars) for arg in node.args
        )
    return any(_has_external_update(arg, local_vars) for arg in node.args)


def _piecewise_merge(cond, test, yes, no, at):
    """Combine symbolic if branches elementwise while preserving guards and provenance."""
    if isinstance(yes, tuple) and isinstance(no, tuple):
        if len(yes) != len(no):
            raise FormaError(at, "E_SHAPE", "Symbolic branch shapes must match.")
        return checked_array((_piecewise_merge(cond, test, a, b, at) for a, b in zip(yes, no)), at)
    if isinstance(yes, Scalar) and isinstance(no, Scalar):
        guards = (
            *test.guards,
            sp.Implies(cond, sp.And(*yes.guards)),
            sp.Implies(~cond, sp.And(*no.guards)),
        )
        approx_trace = (
            {"kind": "approximate"}
            if any(s.approximate for s in (test, yes, no))
            else None
        )
        return scalar(
            sp.Piecewise((yes.term, cond), (no.term, True)),
            guards=guards,
            trace=approx_trace,
            at=at,
        )
    raise FormaError(at, "E_TYPE", "Symbolic branches must return scalars or equal-shape arrays.")


def _dedup_set(args):
    """Deduplicate exact set members including algebraically equivalent exact scalars."""
    out = []
    for item in args:
        dup = False
        for existing in out:
            if item == existing:
                dup = True
                break
            if (
                isinstance(item, Scalar)
                and isinstance(existing, Scalar)
                and not item.approximate
                and not existing.approximate
                and item.guards == existing.guards
                and isinstance(item.term, sp.Expr)
                and isinstance(existing.term, sp.Expr)
                and sp.simplify(item.term - existing.term) == 0
            ):
                dup = True
                break
        if not dup:
            out.append(item)
    return tuple(out)


def reduce_hyperbolic_logs(expr):
    """Evaluate closed hyperbolic terms when their exponential form is rational."""
    replacements = {}
    for node in expr.atoms(sp.sinh, sp.cosh, sp.tanh):
        argument = node.args[0]
        if argument.is_number and argument.has(sp.log) and not argument.has(sp.Float):
            value = node.rewrite(sp.exp)
            if value.is_Rational:
                replacements[node] = value
    return expr.xreplace(replacements)


@dataclass
class Closure:
    node: object
    env: dict
    typ: Type


@dataclass
class Cell:
    value: object
    typ: Type


@dataclass
class Native:
    fn: object
    label: str = "<function>"
    composed: tuple | None = None


def constants():
    return {
        **{n: Builtin(n) for n in SIGNATURES},
        "pi": scalar(sp.pi),
        "im": scalar(sp.I),
        "e": scalar(sp.E),
    }


def enforce(value, typ, at, env):
    if typ == ANY:
        return value
    if typ.dims:
        dims = tuple(
            integer(env[name], at) if isinstance(name, str) and name in env else d
            for d in typ.dims
            for name in (d.name if isinstance(d, SymDim) else d,)
        )
        if shape(value) != dims:
            raise FormaError(at, "E_SHAPE", f"Expected {dims}, got {shape(value)}.")
        for x in flatten(value):
            enforce(x, typ.element, at, env)
    elif typ.name == "Binary":
        if integer(value, at) not in (0, 1):
            raise FormaError(at, "E_TYPE", "Binary values must be 0 or 1.")
    elif typ.name == "Function":
        if not isinstance(value, (Closure, Builtin, Native)):
            raise FormaError(at, "E_TYPE", "Expected a function.")
    else:
        expect(typeof(value), typ, at)
    return value


class Session:
    def __init__(self, output=print, roots=(), budget=256, steps=1000000, output_dir="."):
        self.compiler = Compiler(roots)
        self.scope = self.compiler.base
        self.env = constants()
        self.modules = {}
        self.graph = {}
        self.programs = []
        self.output = output
        self.output_dir = Path(output_dir)
        self.budget, self.limit = budget, steps
        self.figure_count = 0

    def display_figure(self, path, summary):
        """Report a newly rendered SVG to the session host."""
        self.output(f"{path}  {summary}")

    def submit(self, source, file="<input>", mode="run"):
        program = self.compiler.compile(source, file, self.scope)
        if mode == "check":
            return program
        engine = Engine(self)
        if mode == "verify":
            try:
                from .proof import verify_program
            except ImportError as exc:
                raise FormaError(file, "E_UNSUPPORTED", "Proof checker is unavailable.") from exc

            return verify_program(program)
        env, result = engine.program(program, self.env)
        self.env, self.scope = env, program.scope
        self.programs.append(program)
        return result


class Engine:
    def __init__(self, session):
        self.session = session
        self.graph = session.graph
        self.mode, self.digits = "auto", 16
        self.remaining = session.limit
        self.assumptions = ()
        self.active = set()
        self.pure = False
        self.samples = None

    def tick(self, at):
        self.remaining -= 1
        if self.remaining < 0:
            raise FormaError(at, "E_LIMIT", "Evaluation step limit reached.")

    def program(self, p, outer):
        self.graph.update(p.graph)
        env = dict(outer)
        result = None
        for n in p.nodes:
            if n.tag == "import":
                path, module = p.imports[n.value]
                if path not in self.session.modules:
                    local, _ = self.program(module, constants())
                    self.session.modules[path] = {k: local[k] for k in module.exports}
                env[n.value] = self.session.modules[path]
            elif n.tag not in ("export", "module"):
                result = self.eval(n, env)
        return env, result

    def eval(self, n, env):
        self.tick(n.at)
        try:
            return self.evaluate(n, env)
        except FormaError:
            raise
        except RecursionError as exc:
            raise FormaError(n.at, "E_LIMIT", "Recursion limit reached.") from exc
        except (NotImplementedError, ImportError) as exc:
            raise FormaError(n.at, "E_UNSUPPORTED", "No compatible mathematical method.") from exc
        except (IndexError, KeyError, TypeError, AttributeError) as exc:
            raise FormaError(n.at, "E_TYPE", f"Invalid operands for {n.text.strip()}.") from exc
        except (ValueError, ArithmeticError) as exc:
            raise FormaError(n.at, "E_DOMAIN", f"Invalid value in {n.text.strip()}.") from exc

    def evaluate(self, n, env):
        at, k, a, name = n.at, n.tag, n.args, n.value
        if k == "number":
            return scalar(sp.Rational(name))
        if k == "string":
            return name
        if k in ("true", "false"):
            return scalar(k == "true")
        if k == "name":
            v = env[name]
            if (
                isinstance(v, Scalar)
                and v.term.is_Symbol
                and not v.domain
                and self.graph[id(n)].type.name == "Real"
            ):
                return replace(v, domain="Real")
            return v.value if isinstance(v, Cell) else v
        if k == "symbol":
            for p in a:
                typ = self.graph[id(p)].type
                env[p.value] = symbol(p.value, typ.name if typ != ANY else "")
            return None
        if k == "unknown":
            unknown = sp.Function(name, **({"real": True} if a[1] and a[1].value == "Real" else {}))

            def apply_unknown(*args):
                return scalar(unknown(*(term(v, at) for v in args)), *args, at=at)

            env[name] = Native(apply_unknown, name)
            return None
        if k == "def" and a[0] is None or k == "var":
            value = self.eval(a[-1], env)
            typ = self.graph[id(a[-1])].type
            if a[-2]:
                typ = self.graph[id(n)].declared
                enforce(value, typ, at, env)
            env[name] = Cell(value, typeof(value) if typ == ANY else typ) if k == "var" else value
            return None
        if k in ("def", "proc", "fn", "record", "theorem", "model"):
            fn = Closure(
                n, dict(env), self.graph[id(n)].declared if name else self.graph[id(n)].type
            )
            if not name:
                return fn
            fn.env[name] = fn
            env[name] = fn
            return None
        if k == "block":
            local = dict(env)
            result = None
            for stmt in a:
                result = self.eval(stmt, local)
            return result
        if k == "update":
            cell = env[name]
            cell.value = enforce(self.eval(a[0], env), cell.typ, at, env)
            return None
        if k in ("for", "collect"):
            binder, body = a if k == "for" else a[::-1]
            values = iterate(self.eval(binder.args[0], env), at)
            results = (self.eval(body, {**env, binder.value: i}) for i in values)
            if k == "collect":
                return checked_array(results, at)
            for _ in results:
                pass
            return None
        if k == "while":
            while True:
                cond_val = self.eval(a[0], env)
                choice = truth(cond_val, at, True)
                if choice is None and self.assumptions:
                    choice = _decide_under_assumptions(self.assumptions, cond_val.term)
                if choice is None:
                    truth(cond_val, at)
                if not choice:
                    break
                self.eval(a[1], env)
            return None
        if k == "if":
            test = self.eval(a[0], env)
            choice = truth(test, at, True)
            if choice is None and self.assumptions:
                choice = _decide_under_assumptions(self.assumptions, test.term)
            if choice is not None:
                result = self.eval(a[1] if choice else a[2], env)
                for g in getattr(test, "guards", ()):
                    result = optional_guard(result, g, at)
                return result
            if any(e != "update" for b in a[1:] for e in self.graph[id(b)].effects):
                raise FormaError(at, "E_UNDECIDED", "A symbolic condition cannot select effects.")
            if any(_has_external_update(b) for b in a[1:]):
                raise FormaError(
                    at, "E_UNDECIDED", "A symbolic condition cannot decide cell updates."
                )
            yes, no = (self.eval(b, env) for b in a[1:])
            cond = term(test, at)
            return _piecewise_merge(cond, test, yes, no, at)
        if k == "assuming":
            pred = self.eval(a[0], env)
            p = sp.And(*pred.guards, term(pred, at))
            prev = self.assumptions
            self.assumptions = (*prev, p)
            try:
                full = sp.And(*self.assumptions)
                if _assumptions_contradictory(full):
                    raise FormaError(at, "E_CONFLICT", "Contradictory assumptions.")
                body_val = self.eval(a[1], env)
                if isinstance(body_val, Interval):
                    return replace(
                        body_val,
                        guards=tuple(dict.fromkeys((*body_val.guards, p))),
                    )
                return optional_guard(body_val, p, at)
            finally:
                self.assumptions = prev
        if k == "unary":
            x = self.eval(a[0], env)
            if name == "not":
                return scalar(sp.Not(term(x, at)), x, at=at)
            return x if name == "+" else binary("*", scalar(-1), x, at)
        if k == "binary":
            x = self.eval(a[0], env)
            if name in ("and", "or"):
                test = truth(x, at, True)
                if test is (name == "or"):
                    return x
                if test is None and (
                    any(e != "update" for e in self.graph[id(a[1])].effects)
                    or _has_external_update(a[1])
                ):
                    raise FormaError(at, "E_UNDECIDED", "Symbolic logic must be pure.")
            return binary(name, x, self.eval(a[1], env), at)
        if k == "compare":
            x = self.eval(a[0], env)
            tests = []
            for op, item in zip(name.split(), a[1:]):
                y = self.eval(item, env)
                tests.append(compare(op, x, y, at))
                x = y
            if len(tests) == 1:
                return tests[0]
            return scalar(sp.And(*(t.term for t in tests)), *tests, at=at)
        if k == "array":
            return checked_array((self.eval(i, env) for i in a), at)
        if k == "index":
            return index(self.eval(a[0], env), [self.eval(i, env) for i in a[1:]], at)
        if k == "field":
            obj = self.eval(a[0], env)
            fields = obj.fields if isinstance(obj, Record) else obj
            if (
                not isinstance(fields, dict)
                or name not in fields
                or fields[name] is None
                and name == "point"
            ):
                raise FormaError(at, "E_FIELD", f"Field {name} is unavailable.")
            return fields[name]
        if k == "call":
            fn = self.eval(a[0], env)
            pos = [v for v in a[1:] if v.tag != "option"]
            kw = {v.value: v.args[0] for v in a[1:] if v.tag == "option"}
            if isinstance(fn, Builtin) and fn.name in SPECIAL:
                return self.special(fn.name, pos, kw, at, env)
            return self.apply(
                fn,
                [self.eval(v, env) for v in pos],
                {key: self.eval(v, env) for key, v in kw.items()},
                at,
            )
        raise FormaError(at, "E_UNSUPPORTED", f"Cannot execute {k}.")

    def apply(self, fn, pos, kw, at):
        if isinstance(fn, Native):
            return fn.fn(*pos, **kw)
        if isinstance(fn, Builtin):
            if self.pure and fn.name in EFFECTS:
                raise FormaError(at, "E_EFFECT", "Use a procedure for I/O.")
            return self.builtin(fn.name, pos, kw, at)
        if not isinstance(fn, Closure) or fn.node.tag == "theorem":
            raise FormaError(at, "E_CALL", "Expected a function. Use * to multiply.")
        n = fn.node
        if self.pure and n.tag == "proc":
            raise FormaError(at, "E_EFFECT", "A pure function cannot call a procedure.")
        params = dict(fn.typ.signature)
        fields = bind_args(list(params), pos, kw, at)
        local = {**fn.env, **fields}
        for key, t in params.items():
            enforce(fields[key], t, at, local)
        if n.tag == "record":
            inferred = tuple(typeof(fields[k]) for k, t in params.items() if t == ANY)
            return Record(Type(n.value, inferred), fields)
        if n.tag == "model":
            from .models import instantiate

            outer_samples, self.samples = self.samples, {}
            try:
                return instantiate(self, n, local)
            finally:
                self.samples = outer_samples
        if id(fn) in self.active and any(
            isinstance(x, Scalar) and x.term.free_symbols for x in fields.values()
        ):
            return scalar(
                sp.Function(n.value)(*(term(v, at) for v in fields.values())), *fields.values()
            )
        was_active = id(fn) in self.active
        self.active.add(id(fn))
        previous = self.pure
        self.pure = n.tag != "proc"
        try:
            result = self.eval(n.args[-1], local)
        finally:
            self.pure = previous
            if not was_active:
                self.active.discard(id(fn))
        if n.args[1]:
            enforce(result, fn.typ.args[-1], at, local)
        return result

    def domain(self, n, env):
        if n.tag != "compare" or n.value != "in":
            raise FormaError(n.at, "E_ARG", "Expected x in interval(a, b).")
        x, domain = (self.eval(v, env) for v in n.args)
        if not isinstance(domain, Interval) or not isinstance(term(x, n.at), sp.Symbol):
            raise FormaError(n.at, "E_TYPE", "Expected a symbol and a real interval.")
        return x, domain

    def special(self, name, pos, kw, at, env):
        first = pos[0]
        if name in ("typeOf", "check"):
            judgment = self.graph[id(first)]
            typ = judgment.type
            if name == "typeOf":
                return str(typ)
            return {"type": str(typ), "obligations": judgment.guards, "effects": judgment.effects}
        if name in ("exact", "numeric"):
            if self.mode not in ("auto", name):
                raise FormaError(at, "E_MODE", "Cannot mix exact and numeric contexts.")
            old = self.mode, self.digits
            if "digits" in kw:
                self.digits = integer(self.eval(kw["digits"], env), at)
                if not 1 <= self.digits <= 1000:
                    raise FormaError(at, "E_ARG", "Use 1 to 1000 significant digits.")
            self.mode = name
            try:
                v = self.eval(first, env)
                if name == "exact":
                    if any(isinstance(i, Scalar) and i.approximate for i in flatten(v)):
                        raise FormaError(at, "E_INEXACT", "An approximation cannot be made exact.")
                    return v
                return rounded(v, self.digits, at)
            finally:
                self.mode, self.digits = old
        if name in REDUCTIONS:
            idx, domain = first.args
            dom_val = self.eval(domain, env)
            items = list(iterate(dom_val, at, False))
            values = [self.eval(pos[1], {**env, idx.value: i}) for i in items]
            result = (
                fold("*", values, scalar(1), at)
                if name == "product"
                else fold("+", values, scalar(0), at)
            )
            if name == "mean":
                if not values:
                    raise FormaError(at, "E_DOMAIN", "The mean of an empty range is undefined.")
                result = binary("/", result, scalar(len(values)), at)
            if (
                isinstance(dom_val, Collection)
                and dom_val.name == "set"
                and isinstance(result, Scalar)
                and result.approximate
            ):
                result = replace(
                    result,
                    trace={**(result.trace or {}), "evaluationOrder": tuple(show(i) for i in items)},
                )
            if self.samples is not None and name in ("sum", "mean") and values:
                self.samples[id(result)] = (name, result, values)
            return result
        if name == "subst":
            value = self.eval(first, env)
            pairs = {}
            sources = []
            for pair in pos[1:]:
                x, y = (self.eval(v, env) for v in pair.args)
                key = term(x, at)
                if not key.is_Symbol or key in pairs:
                    raise FormaError(at, "E_ARG", "Each replacement needs a distinct symbol.")
                if x.domain:
                    enforce(y, Type(x.domain), at, env)
                pairs[key] = term(y, at)
                sources.append(y)

            def substitute(v):
                def sub(t):
                    return t.subs(pairs, simultaneous=True)

                conditions = [sub(p) for p in v.guards]
                for cond in conditions:
                    if cond is sp.false or (cond is not sp.true and sp.simplify(cond) is sp.false):
                        raise FormaError(at, "E_DOMAIN", "Substitution violates a domain condition.")
                    if (
                        self.assumptions
                        and cond is not sp.true
                        and _decide_under_assumptions(self.assumptions, cond) is False
                    ):
                        raise FormaError(at, "E_DOMAIN", "Substitution violates a domain condition.")
                result = reduce_hyperbolic_logs(sub(v.term))
                if result.has(sp.nan, sp.zoo, sp.oo, -sp.oo):
                    raise FormaError(at, "E_DOMAIN", "Substitution produced an undefined value.")
                out_trace = dict(v.trace) if v.trace else {}
                if v.approximate and out_trace.get("kind") != "approximate":
                    out_trace["kind"] = "approximate"
                return scalar(
                    result,
                    *sources,
                    guards=conditions,
                    trace=out_trace or None,
                    at=at,
                )

            return map_values(substitute, value)
        if name in ("plot", "parametric", "surface", "contour", "heatmap"):
            from .graphics import plot

            return plot(self, name, pos, kw, at, env)
        if name in ("ode", "pde"):
            from .differential import problem

            return problem(self, name, pos, at, env)
        v = self.eval(first, env)
        arg = None
        if len(pos) == 2:
            target = pos[1]
            arg = self.domain(target, env) if target.tag == "compare" else self.eval(target, env)
        options = {k: self.eval(x, env) for k, x in kw.items()}
        if hasattr(v, "solve"):
            if arg is not None or name == "root":
                raise FormaError(at, "E_ARG", "Use solve(problem) for a constructed problem.")
            return v.solve(self, options, at)
        from .calculus import equations

        return equations(self, name, v, arg, options, at)

    def builtin(self, name, args, kw, at):
        x = args[0] if args else None
        if name in NEURAL:
            from .neural import neural

            return neural(self, name, args, kw, at)
        if name == "print":
            self.session.output(" ".join(show(v) for v in args))
            return None
        if name in (
            "save",
            "beveledMesh",
            "networkDiagram",
            "display",
            "show",
            "table",
            "line",
            "points",
            "bars",
            "histogram",
            "band",
            "theme",
            "col",
            "labels",
            "facet",
            "scale",
        ):
            from .graphics import graphic

            return graphic(self, name, args, kw, at)
        if name == "verify":
            from .proof import verify

            refute = truth(kw["refute"], at) if "refute" in kw else False
            return verify(x, at, refute=refute)
        if name in ("lex", "point", "weighted", "pareto"):
            return {"policy": name, "args": tuple(args), "options": kw}
        if name == "info":
            return info(x)
        if name == "conditions":
            return scalar(sp.And(*(g for v in flatten(x) for g in v.guards)))
        if name == "range":
            a, b = (integer(v, at) for v in args)
            step = integer(kw.get("step", 1), at)
            if not step:
                raise FormaError(at, "E_DOMAIN", "A range step cannot be zero.")
            return range(a, b + (1 if step > 0 else -1), step)
        if name == "interval":
            a, b = (term(v, at) for v in args)
            ordered = (a <= b) is sp.true
            extra_guards = ()
            if (
                not ordered
                and a.is_real is not False
                and b.is_real is not False
                and self.assumptions
                and _decide_under_assumptions(self.assumptions, a <= b) is True
            ):
                ordered = True
                extra_guards = (a <= b,)
            if a.is_real is False or b.is_real is False or not ordered:
                raise FormaError(at, "E_DOMAIN", "Expected ordered real interval endpoints.")
            # Even a rounded zero can have an exact-looking SymPy term.
            return Interval(
                a,
                b,
                approximate=any(isinstance(v, Scalar) and v.approximate for v in args),
                guards=(
                    *(g for v in args if isinstance(v, Scalar) for g in v.guards),
                    *extra_guards,
                ),
            )
        if name in ("seq", "set"):
            return Collection(name, _dedup_set(args) if name == "set" else tuple(args))
        if name == "compose":
            return Native(
                lambda a: self.apply(x, [self.apply(args[1], [a], {}, at)], {}, at),
                composed=(x, args[1]),
            )
        if name == "map":
            if isinstance(args[1], Collection) and args[1].name == "seq":
                return Collection("seq", tuple(self.apply(x, [v], {}, at) for v in args[1].items))
            return checked_array((self.apply(x, [v], {}, at) for v in iterate(args[1], at)), at)
        if name in (
            "dot", "linearSolve", "det", "permanent", "transpose", "adjoint", "reshape", "contract"
        ):
            return tensor(name, args, at)
        if name in ("diff", "integrate", "grad", "jacobian", "hessian", "limit"):
            from .calculus import calculate

            return calculate(self, name, args, kw, at)
        if name in ("simplify", "factor", "expand"):
            fn = {"simplify": sp.simplify, "factor": sp.factor, "expand": sp.expand}[name]

            def rewrite(v):
                expr = term(v, at)
                if name == "simplify":
                    expr = reduce_hyperbolic_logs(expr)
                    if expr.has(sp.sin) and expr.has(sp.cos):
                        expr = sp.trigsimp(expr, method="fu")
                expr = fn(expr)
                if self.assumptions:
                    expr = sp.refine(expr, sp.And(*self.assumptions))
                return scalar(expr, v, domain=v.domain, trace=v.trace, at=at)

            return map_values(rewrite, x)
        if name == "near":
            absolute, relative = (
                term(kw.get(k, scalar(sp.Rational("1e-10"))), at) for k in ("atol", "rtol")
            )
            for tol in (absolute, relative):
                if (
                    tol.free_symbols
                    or tol.is_real is False
                    or tol.is_finite is not True
                    or (tol < 0) is not sp.false
                ):
                    raise FormaError(at, "E_ARG", "Tolerances must be nonnegative.")

            def near_pair(u, v):
                if isinstance(u, tuple) and isinstance(v, tuple):
                    if len(u) != len(v):
                        raise FormaError(at, "E_SHAPE", "Expected equal shapes for near.")
                    parts = [near_pair(ui, vi) for ui, vi in zip(u, v)]
                    return scalar(sp.And(*(p.term for p in parts)), *parts, at=at)
                if isinstance(u, Scalar) and isinstance(v, Scalar):
                    ua, ub = term(u, at), term(v, at)
                    return scalar(
                        abs(ua - ub) <= absolute + relative * sp.Max(abs(ua), abs(ub)),
                        u,
                        v,
                        at=at,
                    )
                raise FormaError(at, "E_TYPE", "Expected scalars or equal-shape arrays for near.")

            result = near_pair(args[0], args[1])
            return scalar(result.term, result, *kw.values(), at=at)
        t = term(x, at)
        if name == "asInt":
            if t.is_integer is not True or x.approximate:
                raise FormaError(at, "E_TYPE", "An exact integer is required.")
            return scalar(t, x, domain="Int")
        if name == "complex":
            return scalar(t, x, domain="Complex")
        guards = []
        complex_input = x.domain in ("Complex", "Imaginary") or t.is_real is False
        if name in ("floor", "ceil") and complex_input:
            raise FormaError(at, "E_TYPE", f"{name} requires a real scalar.")
        if not complex_input:
            if name == "sqrt":
                guards.append(t >= 0)
            if name == "log":
                guards.append(t > 0)
            if name in ("asin", "acos"):
                guards.extend((t >= -1, t <= 1))
        if name == "tan":
            guards.append(sp.Ne(sp.cos(t), 0))
        funcs = {
            "abs": sp.Abs,
            "real": sp.re,
            "imag": sp.im,
            "ceil": sp.ceiling,
            "sqrt": sp.sqrt,
            "floor": sp.floor,
            "sin": sp.sin,
            "cos": sp.cos,
            "tan": sp.tan,
            "log": sp.log,
            "exp": sp.exp,
            "conjugate": sp.conjugate,
            "asin": sp.asin,
            "acos": sp.acos,
            "atan": sp.atan,
            "sinh": sp.sinh,
            "cosh": sp.cosh,
            "tanh": sp.tanh,
        }
        if name not in funcs:
            raise FormaError(at, "E_UNSUPPORTED", f"No adapter for {name}.")
        return scalar(funcs[name](t), x, guards=guards, at=at)
