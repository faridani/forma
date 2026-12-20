"""Name resolution and type, shape, effect and definedness analysis."""

from dataclasses import dataclass, replace
from fractions import Fraction
from math import prod

from .library import EFFECTS, NEURAL, REDUCTIONS, SIGNATURES, SPECIAL
from .syntax import FormaError, Node
from .types import (
    ANY,
    ARRAY_RANK,
    BOOL,
    INT,
    NUMBERS,
    PRIMITIVES,
    PROP,
    REAL,
    STR,
    UNIT,
    SymDim,
    Type,
    arithmetic,
    array,
    bind_args,
    bind_shape_dims,
    common,
    compatible_shape,
    expect,
    number_type,
    substitute_dims,
    unlift,
)


def _norm_text(text):
    return " ".join(text.split())


def _literal(node):
    """Use the same exact decimal semantics as Forma without running user code."""
    if node.tag == "number":
        return Fraction(node.value)
    if node.tag == "unary" and node.value in ("+", "-"):
        value = _literal(node.args[0])
        if value is not None:
            return -value if node.value == "-" else value
    if node.tag == "binary" and node.value == "/":
        numerator, denominator = map(_literal, node.args)
        if numerator is not None and denominator:
            return numerator / denominator
    return None


def _static_int(node):
    value = _literal(node)
    return int(value) if value is not None and value.denominator == 1 else None


_FLIP = {"=": "!=", "!=": "=", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}
_SWAP = {"=": "=", "!=": "!=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}


def _fact_implies(fact, target):
    """Compare bounds on the same expression, allowing reversal of an inequality."""
    a, op, b = fact
    x, required, limit = target
    if b == x:
        a, op, b = b, _SWAP[op], a
    if a != x:
        return False
    if b == limit:
        return (
            op == required
            or op == ">"
            and required in (">=", "!=")
            or op == "<"
            and required in ("<=", "!=")
            or op == "="
            and required in ("<=", ">=")
        )
    if not isinstance(b, (int, Fraction)) or not isinstance(limit, (int, Fraction)):
        return False
    if b > limit:
        return op in ("=", ">", ">=") and required in (">", ">=", "!=")
    return op in ("=", "<", "<=") and required in ("<", "<=", "!=")


def _discharged(target, facts):
    x, _, _ = target
    if isinstance(x, (int, Fraction)) and _fact_implies((x, "=", x), target):
        return True
    return any(_fact_implies(fact, target) for fact in facts)


def _eval_cmp(a, op, b):
    if op == "=":
        return a == b
    if op == "!=":
        return a != b
    if op == "<":
        return a < b
    if op == "<=":
        return a <= b
    if op == ">":
        return a > b
    if op == ">=":
        return a >= b
    return True


def _unreachable(facts):
    return any(
        isinstance(a, (int, Fraction))
        and isinstance(b, (int, Fraction))
        and not _eval_cmp(a, op, b)
        for a, op, b in facts
    )


def _collect_sym_dims(typ, out):
    for d in typ.dims:
        if isinstance(d, SymDim):
            out.add(d)
    for arg in typ.args:
        _collect_sym_dims(arg, out)
    if typ.fields:
        for val in typ.fields.values():
            _collect_sym_dims(val, out)


def _item_type(collection):
    if collection.dims:
        return array(collection.dims[1:], collection.element)
    if collection.name == "Range":
        return INT
    if collection.name in ("Seq", "Set") and collection.args:
        return collection.args[0]
    return ANY


@dataclass
class Judgment:
    type: Type
    guards: tuple = ()
    effects: tuple = ()
    cell: int | None = None
    at: object = None
    declared: Type = ANY
    symbolic: bool = False
    int_value: int | None = None


def prelude():
    names = {n: Judgment(Type("Builtin", builtin=n)) for n in SIGNATURES}
    names.update(pi=Judgment(REAL), e=Judgment(REAL), im=Judgment(Type("Imaginary")))
    return names


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.names = {}

    def lookup(self, t, name):
        current = self
        while current is not None:
            if name in current.names:
                return current.names[name]
            current = current.parent
        raise FormaError(t, "E_NAME", f"Unknown name {name}. Declare symbol {name} for an unknown.")

    def add(self, t, name, binding):
        if name in self.names:
            raise FormaError(t, "E_NAME", f"{name} was already declared at {self.names[name].at}.")
        self.names[name] = replace(binding, at=t)


def signature_params(params, types):
    return tuple((p.value, t) for p, t in zip(params, types))


class Checker:
    def __init__(self, graph, load):
        self.graph = graph
        self.load = load
        self.guards = []
        self.hypotheses = []
        self.writes = {}
        self.effects = []
        self.pure = False
        self.depth = 0
        self.mode = "auto"
        self.refined = {}
        self.specializing = set()

    def program(self, nodes, outer, requested=None):
        scope = Scope(outer)
        exports = {}
        module = nodes[0].value if nodes and nodes[0].tag == "module" else None
        if requested and module != requested:
            raise FormaError(
                nodes[0].at if nodes else requested, "E_MODULE", f"Expected module {requested}."
            )
        body = False
        for i, n in enumerate(nodes):
            if n.tag == "module":
                if i:
                    raise FormaError(n.at, "E_MODULE", "A module declaration must come first.")
            elif n.tag == "import":
                if body:
                    raise FormaError(n.at, "E_MODULE", "Imports must precede the program body.")
                interface = self.load(n)
                scope.add(n.at, n.value, Judgment(Type("Module", fields=interface)))
            elif n.tag == "export":
                if not module:
                    raise FormaError(n.at, "E_MODULE", "Only a module can export names.")
                for name in n.args:
                    if name.text in exports or name.text not in scope.names:
                        raise FormaError(
                            name, "E_MODULE", f"Invalid or repeated export {name.text}."
                        )
                    exports[name.text] = scope.names[name.text].type
            else:
                body = True
                self.visit(n, scope)
        # Keep refinements transactional across REPL submissions.
        for name, binding in self.refined.values():
            home = scope
            while home and name not in home.names:
                home = home.parent
            if home and home.names[name] is binding:
                scope.names[name] = replace(binding, type=REAL)
        return scope, exports

    def annotation(self, node, scope):
        if not node:
            return ANY
        name, parts = node.value, node.args

        def invalid():
            raise FormaError(node.at, "E_TYPE", f"Invalid type {node.text.strip()}.")

        if node.tag == "dim":
            invalid()
        if name in ARRAY_RANK:
            rank = ARRAY_RANK[name]
            if len(parts) < 2 or (rank and len(parts) != rank + 1):
                invalid()
            dims = []
            for d in parts[:-1]:
                if d.tag == "dim" and d.value.isdecimal():
                    dims.append(int(d.value))
                elif d.tag == "type" and not d.args:
                    binding = scope.lookup(d.at, d.value)
                    expect(binding.type, INT, d.at)
                    if binding.cell is None and binding.int_value is not None:
                        if binding.int_value < 0:
                            raise FormaError(
                                d.at, "E_SHAPE", "Array dimensions must be nonnegative integers."
                            )
                        dims.append(binding.int_value)
                    else:
                        dims.append(SymDim(d.value, self.binding_key(binding)))
                else:
                    invalid()
            return array(dims, self.annotation(parts[-1], scope))
        args = tuple(self.annotation(a, scope) for a in parts)
        if name in PRIMITIVES and not parts:
            return Type(name)
        if (
            name in ("Seq", "Set", "Approx")
            and len(parts) == 1
            or name == "Function"
            and len(parts) >= 2
        ):
            return Type(name, args)
        if name not in (*PRIMITIVES, "Seq", "Set", "Approx", "Function"):
            rec = scope.lookup(node.at, name).type
            if rec.name == "Constructor":
                base = rec.args[-1]
                if not args or len(args) == len(base.args):
                    return replace(base, args=args)
        invalid()

    def parameters(self, params, inner):
        types, keys = [], []
        for p in params:
            typ = self.annotation(p.args[0], inner)
            inner.add(p.at, p.value, Judgment(typ))
            types.append(typ)
            keys.append(self.binding_key(inner.names[p.value]))
        return signature_params(params, types), tuple(keys)

    def param_dim_facts(self, params):
        dims = set()
        for _, typ in params:
            _collect_sym_dims(typ, dims)
        return [(d.key, ">=", 0) for d in dims]

    def static_int(self, node, scope):
        value = _literal(node)
        if value is not None:
            return int(value) if value.denominator == 1 else None
        if node.tag == "name":
            binding = scope.lookup(node.at, node.value)
            if binding.cell is None and binding.int_value is not None:
                return binding.int_value
            return None
        if node.tag == "unary" and node.value in ("+", "-"):
            inner = self.static_int(node.args[0], scope)
            if inner is not None:
                return -inner if node.value == "-" else inner
            return None
        if node.tag == "binary" and node.value in ("+", "-", "*"):
            left = self.static_int(node.args[0], scope)
            right = self.static_int(node.args[1], scope)
            if left is not None and right is not None:
                if node.value == "+":
                    return left + right
                if node.value == "-":
                    return left - right
                return left * right
        return None

    def visit(self, n, s):
        g, e = len(self.guards), len(self.effects)
        result = self.infer(n, s)
        self.graph[id(n)] = Judgment(
            result, tuple(dict.fromkeys(self.guards[g:])), tuple(dict.fromkeys(self.effects[e:]))
        )
        if n.tag in ("def", "proc", "model", "record", "theorem", "var"):
            self.graph[id(n)].declared = s.names[n.value].type
        return result

    def binding_key(self, binding):
        return ("binding", id(binding), self.writes.get(id(binding), 0))

    def invalidate_loop_writes(self, body, scope):
        # A write at the end of one iteration can invalidate a fact used at
        # the start of the next. A while condition can establish it again.
        if not self.hypotheses:
            return
        pending = [body]
        while pending:
            node = pending.pop()
            if node.tag == "update":
                current = scope
                while current and node.value not in current.names:
                    current = current.parent
                if current and (cell := current.names[node.value]).cell is not None:
                    self.writes[id(cell)] = self.writes.get(id(cell), 0) + 1
            pending.extend(arg for arg in node.args if isinstance(arg, Node))

    def key(self, n, scope):
        # Text is only for display. Binding identity handles shadowing and
        # a write invalidates previous comparisons with the same mutable cell.
        value = _literal(n)
        if value is not None:
            return value
        if n.tag == "name":
            binding = scope.lookup(n.at, n.value)
            if binding.cell is None and binding.int_value is not None:
                return Fraction(binding.int_value)
            return self.binding_key(binding)
        if n.tag in ("unary", "binary", "index"):
            return (n.tag, n.value, tuple(self.key(a, scope) for a in n.args))
        if n.tag == "call" and len(n.args) == 2:
            builtin = self.graph[id(n.args[0])].type.builtin
            if builtin and builtin not in SPECIAL and builtin not in EFFECTS:
                return ("call", builtin, self.key(n.args[1], scope))
        return ("node", id(n))

    def facts(self, node, scope, negated=False):
        if self.graph[id(node)].effects:
            # A later operand may update a cell read by an earlier one.
            return []
        if node.tag == "unary" and node.value == "not":
            return self.facts(node.args[0], scope, not negated)
        if node.tag == "binary" and node.value == ("or" if negated else "and"):
            return self.facts(node.args[0], scope, negated) + self.facts(
                node.args[1], scope, negated
            )
        if node.tag != "compare" or (negated and len(node.args) != 2):
            return []
        return [
            (self.key(a, scope), _FLIP[op] if negated else op, self.key(b, scope))
            for op, a, b in zip(node.value.split(), node.args, node.args[1:])
            if op in _FLIP
        ]

    def add_guard(self, text, targets):
        if not all(_discharged(target, self.hypotheses) for target in targets):
            self.guards.append(text)

    def visit_under(self, body, scope, facts):
        count = len(self.hypotheses)
        self.hypotheses.extend(facts)
        try:
            return self.visit(body, scope)
        finally:
            del self.hypotheses[count:]

    def branch(self, condition, body, scope, negated=False):
        start = len(self.guards)
        result = self.visit_under(body, scope, self.facts(condition, scope, negated))
        if condition.tag in ("true", "false"):
            if (condition.tag == "true") == negated:
                del self.guards[start:]
        else:
            prefix = ("not " if negated else "") + f"({_norm_text(condition.text)}) => "
            self.guards[start:] = [prefix + g for g in self.guards[start:]]
        return result

    def isolated(self, fn, pure=True, facts=()):
        context = self.pure, self.depth, self.guards, self.hypotheses, self.effects
        self.pure, self.depth, self.guards, self.hypotheses, self.effects = (
            pure,
            self.depth + 1,
            [],
            list(facts),
            [],
        )
        try:
            return fn()
        finally:
            self.pure, self.depth, self.guards, self.hypotheses, self.effects = context

    def infer(self, n, s):
        at, k, a, name = n.at, n.tag, n.args, n.value
        if k == "name":
            binding = s.lookup(at, name)
            if binding.cell is not None and binding.cell != self.depth:
                raise FormaError(at, "E_EFFECT", "A function cannot capture a mutable cell.")
            self.guards.extend(binding.guards)
            return REAL if id(binding) in self.refined else binding.type
        if k == "number":
            return number_type(name)
        if k == "string":
            return STR
        if k in ("true", "false"):
            return BOOL
        if k == "symbol":
            for p in a:
                typ = self.annotation(p.args[0], s)
                if typ != ANY and typ.name not in NUMBERS:
                    raise FormaError(p.at, "E_TYPE", "Only scalar numeric symbols are supported.")
                s.add(p.at, p.value, Judgment(typ, symbolic=True))
                self.graph[id(p)] = s.names[p.value]
            return UNIT
        if k == "record":
            params, param_keys = self.parameters(a, Scope(s))
            fields = dict(params)
            result = Type(name, tuple(ANY for t in fields.values() if t == ANY), fields=fields)
            s.add(
                at,
                name,
                Judgment(
                    Type(
                        "Constructor",
                        (result,),
                        signature=tuple(fields.items()),
                        param_keys=param_keys,
                    )
                ),
            )
            return UNIT
        if k in ("def", "var") and (k == "var" or a[0] is None):
            typ = self.annotation(a[-2], s)
            actual = self.visit(a[-1], s)
            if actual.builtin in SPECIAL:
                raise FormaError(at, "E_TYPE", "A special form requires its argument syntax.")
            expect(actual, typ, at)
            bound = actual if typ == ANY else typ
            expr_judgment = self.graph[id(a[-1])]
            int_value = None
            if (
                k == "def"
                and bound.name in ("Int", "Binary")
                and not expr_judgment.guards
                and not expr_judgment.effects
            ):
                int_value = self.static_int(a[-1], s)
            s.add(
                at,
                name,
                Judgment(
                    bound,
                    expr_judgment.guards,
                    cell=self.depth if k == "var" else None,
                    int_value=int_value,
                ),
            )
            return UNIT
        if k in ("def", "fn", "proc", "unknown", "model", "theorem"):
            inner = Scope(s)
            params, param_keys = self.parameters(a[0], inner)
            dim_facts = self.param_dim_facts(params)
            if k == "theorem":
                self.isolated(lambda: self.proof(n, inner), facts=dim_facts)
                s.add(at, name, Judgment(Type("Theorem")))
                return UNIT
            result = self.annotation(a[1], inner)
            if k == "model":
                result = Type("Model")
            kind = "Procedure" if k == "proc" else "Function"
            typ = Type(
                kind,
                tuple(t for _, t in params) + (result,),
                signature=params,
                param_keys=param_keys,
            )
            if name:
                s.add(at, name, Judgment(typ))
            if k == "model":
                self.isolated(lambda: self.model(a[2], inner), facts=dim_facts)
            elif k != "unknown":
                body = self.isolated(
                    lambda: self.visit(a[2], inner), k != "proc", facts=dim_facts
                )
                expect(body, result, at)
                if result == ANY:
                    template = (
                        (a[2], s)
                        if k != "proc" and (body.element == ANY or "?" in body.dims)
                        else None
                    )
                    typ = replace(typ, args=(*typ.args[:-1], body), template=template)
                    if name:
                        s.names[name].type = typ
            return UNIT if name else typ
        if k == "block":
            inner = Scope(s)
            result = UNIT
            for item in a:
                result = self.visit(item, inner)
            return result
        if k == "update":
            var = s.lookup(at, name)
            if var.cell != self.depth:
                raise FormaError(at, "E_EFFECT", f"{name} must be a local var for an update.")
            expect(self.visit(a[0], s), var.type, at)
            self.writes[id(var)] = self.writes.get(id(var), 0) + 1
            self.effects.append("update")
            return UNIT
        if k in ("for", "collect"):
            binder, body = a if k == "for" else a[::-1]
            inner = Scope(s)
            domain_type = self.binder(binder, inner)
            if domain_type.name == "Set":
                raise FormaError(at, "E_TYPE", "An ordered iteration needs a sequence.")
            facts = self.range_facts(inner.names[binder.value], binder.args[0], s)
            outer = self.static_length(binder.args[0], domain_type, s) if k == "collect" else "?"
            self.invalidate_loop_writes(body, inner)
            result = self.visit_under(body, inner, facts)
            if k == "for":
                return UNIT
            return array((outer, *result.dims), result.element)
        if k in ("if", "while", "assuming"):
            if k == "while":
                self.invalidate_loop_writes(n, s)
            expect(self.visit(a[0], s), PROP, at)
            if k == "if":
                yes = self.branch(a[0], a[1], s)
                no = self.branch(a[0], a[2], s, negated=True)
                return common(yes, no, at)
            if k == "while":
                self.branch(a[0], a[1], s)
                return UNIT
            return self.visit_under(a[1], s, self.facts(a[0], s))
        if k == "array":
            ts = [self.visit(v, s) for v in a]
            t = ts[0] if ts else ANY
            for item in ts[1:]:
                t = common(t, item, at)
            return array((len(ts), *t.dims), t.element)
        if k == "index":
            base = self.visit(a[0], s)
            for i in a[1:]:
                t = self.visit(i, s)
                if base.dims:
                    expect(t, INT, i.at)
            if base == ANY or base.name == "Family":
                return ANY
            if base.name == "Seq" and len(a) == 2:
                return base.args[0] if base.args else ANY
            if not base.dims or len(base.dims) != len(a) - 1:
                raise FormaError(at, "E_INDEX", f"Expected one index per axis of {base}.")
            for i, d in zip(a[1:], base.dims):
                lit_val = _static_int(i)
                idx_val = self.static_int(i, s)
                if isinstance(d, int) and lit_val is not None:
                    if not 1 <= lit_val <= d:
                        raise FormaError(i.at, "E_INDEX", f"Expected an index from 1 through {d}.")
                elif isinstance(d, int):
                    if idx_val is not None and 1 <= idx_val <= d:
                        continue
                    idx = self.key(i, s)
                    self.add_guard(
                        f"1 <= {i.text.strip()} <= {d}", [(idx, ">=", 1), (idx, "<=", d)]
                    )
                elif isinstance(d, SymDim):
                    if lit_val is not None and lit_val < 1:
                        raise FormaError(
                            i.at, "E_INDEX", f"Expected an index from 1 through {d.name}."
                        )
                    idx = self.key(i, s)
                    self.add_guard(
                        f"1 <= {i.text.strip()} <= {d.name}",
                        [(idx, ">=", 1), (idx, "<=", d.key)],
                    )
            return base.element
        if k == "field":
            t = self.visit(a[0], s)
            if t.fields is not None:
                if name not in t.fields:
                    raise FormaError(at, "E_NAME", f"{t.name} has no field {name}.")
                return t.fields[name]
            if t.name in (*NUMBERS, "String", "Bool", "Prop"):
                raise FormaError(at, "E_TYPE", f"{t} has no fields.")
            return ANY
        if k == "unary":
            t = self.visit(a[0], s)
            if name == "not":
                expect(t, PROP, at)
            elif t != ANY and unlift(t.element).name not in (*NUMBERS, "Trace"):
                raise FormaError(at, "E_TYPE", f"Expected a numeric operand, got {t}.")
            return t
        if k == "compare":
            if any(op in ("<", "<=", ">", ">=") for op in name.split()):
                for operand in a:
                    self.constrain_real(operand, s)
            ts = [self.visit(x, s) for x in a]
            for op, x, y in zip(name.split(), ts, ts[1:]):
                if op in (">", "<", ">=", "<="):
                    for t in (x, y):
                        if t != ANY and unlift(t).name not in ("Real", "Int", "Rat", "Binary"):
                            raise FormaError(
                                at, "E_TYPE", f"Ordering requires an ordered domain, got {t}."
                            )
            return PROP
        if k == "binary":
            left = self.visit(a[0], s)
            # An undecided symbolic left operand still evaluates the right.
            if name in ("and", "or") and a[0].tag in ("true", "false"):
                right = self.branch(a[0], a[1], s, negated=name == "or")
                return arithmetic(name, left, right, at)
            right = self.visit(a[1], s)
            if name in ("/", "./") and not right.dims:
                self.add_guard(a[1].text.strip() + " != 0", [(self.key(a[1], s), "!=", 0)])
            if name == "^" and not left.dims and not right.dims:
                exponent = _literal(a[1])
                if exponent is not None:
                    op = None
                    if exponent.denominator % 2 == 0 and left.name not in ("Complex", "Imaginary"):
                        op = ">" if exponent < 0 else ">="
                    elif exponent <= 0:
                        op = "!="
                    if op:
                        self.add_guard(f"{a[0].text.strip()} {op} 0", [(self.key(a[0], s), op, 0)])
            if name == "^" and a[1].tag == "unary" and a[1].value == "-" and left == INT:
                left = Type("Rat")
            if (
                name == "^"
                and left.name == "Imaginary"
                and a[1].tag == "number"
                and a[1].value.isdigit()
            ):
                return REAL if int(a[1].value) % 2 == 0 else left
            return arithmetic(name, left, right, at)
        if k == "call":
            return self.call(n, s)
        raise FormaError(at, "E_UNSUPPORTED", f"Cannot check {k}.")

    def literal_range(self, node, scope):
        if node.tag == "binary" and node.value == "..":
            return self.static_int(node.args[0], scope), self.static_int(node.args[1], scope), 1
        if node.tag == "call" and self.graph[id(node.args[0])].type.builtin == "range":
            pos = [v for v in node.args[1:] if v.tag != "option"]
            kw = {v.value: v.args[0] for v in node.args[1:] if v.tag == "option"}
            if len(pos) == 2:
                step = self.static_int(kw["step"], scope) if "step" in kw else 1
                return self.static_int(pos[0], scope), self.static_int(pos[1], scope), step
        return None, None, None

    def symbolic_range(self, node, scope):
        if self.graph[id(node)].effects:
            return None, None, None
        if node.tag == "binary" and node.value == "..":
            return node.args[0], node.args[1], 1
        if node.tag == "call" and self.graph[id(node.args[0])].type.builtin == "range":
            pos = [v for v in node.args[1:] if v.tag != "option"]
            kw = {v.value: v.args[0] for v in node.args[1:] if v.tag == "option"}
            if len(pos) == 2:
                step = self.static_int(kw["step"], scope) if "step" in kw else 1
                if step in (1, -1):
                    return pos[0], pos[1], step
        return None, None, None

    def range_facts(self, binding, domain, scope):
        lo, hi, step = self.literal_range(domain, scope)
        if lo is not None and hi is not None:
            if not step or (hi - lo) // step < 0:
                return []
            last = lo + ((hi - lo) // step) * step
            key = self.binding_key(binding)
            return [(key, ">=", min(lo, last)), (key, "<=", max(lo, last))]
        lo_node, hi_node, sym_step = self.symbolic_range(domain, scope)
        if lo_node is not None and hi_node is not None:
            key = self.binding_key(binding)
            if sym_step == -1:
                lo_node, hi_node = hi_node, lo_node
            return [
                (key, ">=", self.key(lo_node, scope)),
                (key, "<=", self.key(hi_node, scope)),
            ]
        return []

    def binder(self, b, scope):
        t = self.visit(b.args[0], scope)
        if t.name == "Interval":
            raise FormaError(b.at, "E_TYPE", "Use a finite range for iteration.")
        scope.add(b.at, b.value, Judgment(_item_type(t)))
        return t

    def static_length(self, node, typ, scope):
        lo, hi, step = self.literal_range(node, scope)
        if lo is not None and hi is not None and step:
            return max(0, (hi - lo) // step + 1)
        lo_node, hi_node, sym_step = self.symbolic_range(node, scope)
        if lo_node is not None and hi_node is not None:
            if sym_step == -1:
                lo_node, hi_node = hi_node, lo_node
            if self.static_int(lo_node, scope) == 1 and hi_node.tag == "name":
                hi_binding = scope.lookup(hi_node.at, hi_node.value)
                hi_key = self.binding_key(hi_binding)
                if hi_binding.type.name in ("Int", "Binary") and _discharged(
                    (hi_key, ">=", 0), self.hypotheses
                ):
                    return SymDim(hi_node.value, hi_key)
        if typ.dims:
            return typ.dims[0]
        if node.tag == "call" and self.graph[id(node.args[0])].type.builtin == "seq":
            return len(node.args) - 1
        return "?"

    def builtin_unary_return(self, name, elem, at):
        if name in ("det", "permanent"):
            if elem == ANY:
                return ANY
            dims = elem.dims
            if len(dims) != 2 or not compatible_shape(dims[:1], dims[1:]):
                raise FormaError(at, "E_SHAPE", f"{name} requires a square matrix, got {elem}.")
            item = elem.element
            if item != ANY and unlift(item).name not in NUMBERS:
                raise FormaError(at, "E_TYPE", f"{name} requires numeric entries.")
            return common(item, INT, at)
        if name in ("transpose", "adjoint"):
            if elem != ANY and len(elem.dims) != 2:
                raise FormaError(at, "E_SHAPE", f"{name} requires a rank-2 matrix, got {elem}.")
            return array(elem.dims[::-1], elem.element)
        if name in ("simplify", "factor", "expand", "conjugate"):
            return elem
        if name in (
            "sqrt",
            "log",
            "exp",
            "sin",
            "cos",
            "tan",
            "sinh",
            "cosh",
            "tanh",
            "asin",
            "acos",
            "atan",
            "abs",
            "real",
            "imag",
            "floor",
            "ceil",
            "asInt",
            "complex",
        ):
            if elem != ANY and unlift(elem).name not in NUMBERS:
                raise FormaError(at, "E_TYPE", f"{name} expects a scalar.")
            if name in ("asInt", "floor", "ceil"):
                result = INT
            elif name in ("abs", "real", "imag"):
                result = REAL
            elif name == "complex" or unlift(elem).name in ("Complex", "Imaginary"):
                result = Type("Complex")
            else:
                result = REAL
            return Type("Approx", (result,)) if elem.name == "Approx" else result
        return ANY

    def model(self, body, s):
        seen = set()
        for n in body.args:
            if n.tag == "require":
                expect(self.visit(n.args[0], s), PROP, n.at)
                continue
            if n.value in seen or n.value in s.names:
                raise FormaError(n.at, "E_NAME", f"Duplicate member {n.value}.")
            seen.add(n.value)
            if n.tag == "def":
                self.visit(n, s)
                continue
            indices, expr = n.args
            local = Scope(s)
            for i in indices:
                self.binder(i, local)
            if n.tag == "decision":
                typ = self.annotation(expr, local) if expr else REAL
                if typ.name not in ("Binary", "Int", "Real"):
                    raise FormaError(n.at, "E_TYPE", "A decision must be Binary, Int or Real.")
                s.add(n.at, n.value, Judgment(Type("Family") if indices else typ))
            else:
                expect(self.visit(expr, local), PROP if n.tag == "constraint" else REAL, n.at)

    def proof(self, n, s):
        _, given, goal, steps = n.args
        for stmt in (given, goal):
            if stmt:
                expect(self.visit(stmt, s), PROP, stmt.at)
        for step in steps:
            if step == steps[-1]:
                hint = step
            else:
                fact, hint = step.args
                expect(self.visit(fact, s), PROP, fact.at)
                s.add(step.at, step.value, Judgment(PROP))
            if hint.text not in ("ring", "squares", "order", "nonnegative"):
                raise FormaError(hint, "E_NAME", f"Unknown proof hint {hint.text}.")

    def constrain_real(self, n, s):
        if n.tag == "name":
            binding = s.lookup(n.at, n.value)
            if binding.symbolic and binding.type == ANY:
                self.refined[id(binding)] = (n.value, binding)
                # Update declarations in this graph only, never a previous submission.
                if any(node is binding for node in self.graph.values()):
                    binding.type = REAL

    def specialize(self, t, bindings, int_values=None):
        body, captured = t.template
        if id(body) in self.specializing or len(self.specializing) >= 16:
            return ANY
        # Each call gets fresh parameter types and a separate graph. The closure's
        # own graph remains generic, so calls at other types stay independent.
        inner = Scope(captured)
        int_values = int_values or {}
        inner.names = {
            k: Judgment(v, int_value=int_values.get(k)) for k, v in bindings.items()
        }
        checker = Checker({}, self.load)
        checker.specializing = self.specializing | {id(body)}
        checker.pure = True
        checker.mode = self.mode
        checker.hypotheses = self.param_dim_facts(bindings.items())
        return checker.visit(body, inner)

    def call(self, n, s):
        callee, *args = n.args
        at = n.at
        t = self.visit(callee, s)
        name = t.builtin
        if not name and t.name not in ("?", "Function", "Procedure", "Constructor"):
            label = callee.text.strip()
            raise FormaError(
                at,
                "E_CALL",
                f"{label} is a {t}. Write {label}*({', '.join(v.text.strip() for v in args)}) to multiply.",
            )
        pos, kw = [], {}
        for arg in args:
            if arg.tag == "option":
                if arg.value in kw:
                    raise FormaError(arg.at, "E_ARG", f"Repeated option {arg.value}.")
                kw[arg.value] = arg.args[0]
            elif kw:
                raise FormaError(
                    arg.at, "E_ARG", "Put positional arguments before named arguments."
                )
            else:
                pos.append(arg)
        if name:
            lo, hi, options = SIGNATURES[name]
            if (
                len(pos) < lo
                or (hi is not None and len(pos) > hi)
                or name == "integrate"
                and len(pos) == 3
            ):
                raise FormaError(at, "E_ARG", f"Wrong number of arguments to {name}.")
            if "*" not in options and kw.keys() - options:
                raise FormaError(
                    at, "E_ARG", f"Unknown option for {name}: {min(kw.keys() - options)}."
                )
        if name in EFFECTS or t.name == "Procedure" or name == "solve" and "seconds" in kw:
            if self.pure:
                raise FormaError(
                    at, "E_EFFECT", "Effects require a procedure (proc) or top-level code."
                )
            self.effects.append(name or "proc")
        if name in ("typeOf", "check"):
            g, e = len(self.guards), len(self.effects)
            old = self.pure, self.writes
            self.pure, self.writes = False, self.writes.copy()
            try:
                self.visit(pos[0], s)
            finally:
                self.pure, self.writes = old
                del self.guards[g:], self.effects[e:]
            return STR if name == "typeOf" else Type("Judgment")
        if name in REDUCTIONS:
            b, body = pos
            if b.tag != "compare" or b.value != "in" or b.args[0].tag != "name":
                raise FormaError(b.at, "E_ARG", "Expected an index such as i in 1..n.")
            inner = Scope(s)
            self.binder(replace(b, args=b.args[1:], value=b.args[0].value), inner)
            facts = self.range_facts(inner.names[b.args[0].value], b.args[1], s)
            self.invalidate_loop_writes(body, inner)
            body_type = self.visit_under(body, inner, facts)
            if name == "mean" and body_type.element.name in ("Int", "Binary"):
                return array(body_type.dims, Type("Rat"))
            return body_type
        if name == "subst":
            for pair in pos[1:]:
                if pair.tag != "compare" or pair.value != "=":
                    raise FormaError(pair.at, "E_ARG", "Expected a substitution such as x = 2.")
        if name in ("diff", "integrate", "limit"):
            self.constrain_real(pos[1], s)
        elif name in ("grad", "jacobian", "hessian") and pos[1].tag == "array":
            for variable in pos[1].args:
                self.constrain_real(variable, s)
        prev = self.mode
        if name in ("numeric", "exact"):
            if prev not in ("auto", name):
                raise FormaError(at, "E_MODE", "Cannot mix exact and numeric contexts.")
            self.mode = name
        old_pure = self.pure
        if name in ("plot", "parametric", "heatmap", "surface", "contour", "ode", "pde"):
            self.pure = True
        vals = [self.visit(x, s) for x in pos]
        opts = {k: self.visit(v, s) for k, v in kw.items()}
        self.mode = prev
        self.pure = old_pure
        if name == "verify" and "refute" in opts:
            expect(opts["refute"], PROP, kw["refute"].at)
        if any(v.builtin in EFFECTS or v.name == "Procedure" for v in [*vals, *opts.values()]):
            raise FormaError(at, "E_EFFECT", "Call an effectful operation directly in a procedure.")
        if any(v.builtin in SPECIAL for v in [*vals, *opts.values()]):
            raise FormaError(at, "E_TYPE", "Special forms cannot be passed as values.")
        if not name:
            if t.signature is not None:
                param_names = [key for key, _ in t.signature]
                bindings = bind_args(param_names, vals, opts, at)
                arg_nodes = bind_args(param_names, pos, kw, at)
                param_syms = {SymDim(k, pk) for (k, _), pk in zip(t.signature, t.param_keys)}
                dim_map = {}
                int_values = {}
                for (key, typ), pk in zip(t.signature, t.param_keys):
                    if typ.name in ("Int", "Binary", "?"):
                        iv = self.static_int(arg_nodes[key], s)
                        if iv is not None:
                            int_values[key] = iv
                            dim_map[SymDim(key, pk)] = iv
                        elif (
                            arg_nodes[key].tag == "name"
                            and bindings[key].name in ("Int", "Binary")
                        ):
                            b = s.lookup(arg_nodes[key].at, arg_nodes[key].value)
                            dim_map[SymDim(key, pk)] = SymDim(
                                arg_nodes[key].value, self.binding_key(b)
                            )
                for key, typ in t.signature:
                    bind_shape_dims(bindings[key], typ, dim_map, at, param_syms)
                check_map = {
                    k: v for k, v in dim_map.items() if not isinstance(v, int) or v >= 0
                }
                for key, typ in t.signature:
                    expect(bindings[key], substitute_dims(typ, check_map), at)
                return_map = dict(check_map)
                for ps in param_syms:
                    if ps not in return_map:
                        return_map[ps] = "?"
                fallback = substitute_dims(t.args[-1], return_map) if t.args else ANY
                if (
                    t.template
                    and bindings
                    and (
                        int_values
                        or any(orig == ANY and bindings[k] != ANY for k, orig in t.signature)
                    )
                ):
                    spec = self.specialize(t, bindings, int_values)
                    if spec != ANY:
                        return spec
                    return fallback
                if t.name == "Constructor":
                    fields = {
                        k: bindings[k] if typ == ANY else substitute_dims(typ, return_map)
                        for k, typ in t.signature
                    }
                    return replace(
                        t.args[-1],
                        fields=fields,
                        args=tuple(fields[k] for k, v in t.signature if v == ANY),
                    )
                return fallback
            return t.args[-1] if t.args else ANY
        x = vals[0] if vals else ANY
        if name in NEURAL:
            from .neural import result_type

            return result_type(name, vals, opts, at)
        if name in ("sqrt", "log") and x.name not in ("Complex", "Imaginary"):
            arg_txt = pos[0].text.strip()
            op = ">=" if name == "sqrt" else ">"
            self.add_guard(f"{arg_txt} {op} 0", [(self.key(pos[0], s), op, 0)])
        if name == "tan":
            arg_txt = pos[0].text.strip()
            self.add_guard(
                f"cos({arg_txt}) != 0", [(("call", "cos", self.key(pos[0], s)), "!=", 0)]
            )
        if name in ("asin", "acos") and x.name not in ("Complex", "Imaginary"):
            arg_txt = pos[0].text.strip()
            arg_key = self.key(pos[0], s)
            self.add_guard(
                f"-1 <= {arg_txt} <= 1",
                [(arg_key, ">=", -1), (arg_key, "<=", 1)],
            )
        callable_diff = name == "diff" and (
            x.signature is not None or bool(x.builtin) or x.name == "Function"
        )
        if (
            name in ("diff", "integrate", "limit", "root")
            and not callable_diff
            and vals[1].name in ("Binary", "Int", "Rat", "Complex", "Imaginary")
        ):
            raise FormaError(at, "E_TYPE", f"{name} needs a continuous real variable.")
        if callable_diff and vals[1].name in ("Complex", "Imaginary"):
            raise FormaError(at, "E_TYPE", "diff on a function needs a real evaluation point.")
        method = kw.get("method")
        sampled = (
            name in ("diff", "grad", "jacobian", "hessian")
            and method is not None
            and method.tag == "string"
            and method.value == "finite_difference"
        )
        if sampled and self.mode == "exact":
            raise FormaError(at, "E_MODE", "Finite difference conflicts with exact.")
        derivative_type = Type("Approx", (REAL,)) if sampled else REAL
        if name in ("diff", "integrate", "limit"):
            if callable_diff and "convention" in kw:
                return ANY
            if callable_diff:
                return derivative_type
            if x.dims and name in ("diff", "limit"):
                elem = Type("Complex") if unlift(x.element).name in ("Complex", "Imaginary") else REAL
                if x.element.name == "Approx":
                    elem = Type("Approx", (elem,))
                return array(x.dims, elem)
            return Type("Complex") if x.name in ("Complex", "Imaginary") else REAL
        if name == "grad" and vals[1].dims:
            return array(vals[1].dims, derivative_type)
        if name in ("jacobian", "hessian") and vals[1].dims:
            if name == "hessian":
                rows = vals[1].dims
            elif x.signature is not None or x.name == "Function":
                rows = x.args[-1].dims if x.args and x.args[-1].dims else None
                if rows is None:
                    return ANY
            else:
                rows = x.dims
            return array((*rows, *vals[1].dims), derivative_type)
        if name == "exact" and x.name == "Approx":
            raise FormaError(at, "E_INEXACT", "An approximation cannot be made exact.")
        if name == "numeric":
            return Type("Approx", (unlift(x),)) if x.name in NUMBERS else ANY
        if name in EFFECTS:
            return UNIT
        if name == "exact":
            return x
        if name in ("range", "interval"):
            return Type(name.title())
        if name in ("set", "seq"):
            item = x
            for other in vals[1:]:
                try:
                    item = common(item, other, at)
                except FormaError:
                    # A sequence may contain rows of differing lengths.
                    item = ANY
                    break
            return Type(name.title(), (item,))
        if name == "networkDiagram":
            for key, typ in opts.items():
                if key in ("title", "detail", "palette"):
                    expect(typ, STR, at)
                elif key == "classes":
                    expect(typ, INT, at)
            return Type("Figure")
        if name == "beveledMesh":
            for value, cols in zip(vals, (3, 2)):
                if value != ANY and (
                    len(value.dims) != 3 or not compatible_shape(value.dims[1:], (3, cols))
                ):
                    raise FormaError(at, "E_SHAPE", f"Expected a stack of 3 by {cols} matrices.")
            for key, typ in opts.items():
                expect(typ, REAL if key in ("rise", "inset") else array((3,), REAL), at)
            return Type("Figure")
        if name in ("plot", "parametric", "heatmap", "contour", "surface"):
            return Type("Figure")
        if name in (
            "line",
            "points",
            "labels",
            "facet",
            "scale",
            "theme",
            "band",
            "bars",
            "histogram",
        ):
            return Type("Layer")
        if name == "near":
            return BOOL
        if name == "compose":
            return Type("Function")
        if name == "map":
            fn_t, seq_t = vals[0], vals[1]
            if not seq_t.dims and seq_t.name not in ("?", "Seq", "Range"):
                raise FormaError(at, "E_TYPE", "Map requires a finite ordered collection.")
            dim = self.static_length(pos[1], seq_t, s)
            elem_in = _item_type(seq_t)
            if fn_t.builtin:
                lo, hi, _ = SIGNATURES[fn_t.builtin]
                if lo > 1 or hi == 0:
                    raise FormaError(at, "E_ARG", "Map requires a unary function.")
            elif fn_t.name not in ("?", "Function", "Constructor"):
                raise FormaError(at, "E_CALL", "Map requires a function.")
            elif fn_t.signature is not None:
                if len(fn_t.signature) != 1:
                    raise FormaError(at, "E_ARG", "Map requires a unary function.")
                expect(elem_in, fn_t.signature[0][1], at)
            if fn_t.template and fn_t.signature and elem_in != ANY:
                elem_out = self.specialize(fn_t, {fn_t.signature[0][0]: elem_in})
            elif fn_t.builtin:
                elem_out = self.builtin_unary_return(fn_t.builtin, elem_in, at)
            elif fn_t.args:
                param_syms = {
                    SymDim(k, pk)
                    for (k, _), pk in zip(fn_t.signature or (), fn_t.param_keys)
                }
                elem_out = substitute_dims(fn_t.args[-1], {ps: "?" for ps in param_syms})
            else:
                elem_out = ANY
            if seq_t != ANY:
                return array((dim, *elem_out.dims), elem_out.element)
            return ANY
        if name == "dot":
            u, v = vals[0], vals[1]
            if u != ANY and len(u.dims) != 1 or v != ANY and len(v.dims) != 1:
                raise FormaError(at, "E_SHAPE", "dot needs equal-length vectors.")
            if u.dims and v.dims and not compatible_shape(u.dims, v.dims):
                raise FormaError(at, "E_SHAPE", "dot needs equal-length vectors.")
            return arithmetic("*", u.element, v.element, at)
        if name == "linearSolve":
            mat, rhs = vals[0], vals[1]
            if mat != ANY and len(mat.dims) != 2:
                raise FormaError(at, "E_SHAPE", "Expected a matrix.")
            if rhs != ANY and len(rhs.dims) != 1:
                raise FormaError(
                    at, "E_SHAPE", "One right-hand side entry per equation is required."
                )
            if mat.dims and rhs.dims and not compatible_shape(mat.dims[:1], rhs.dims):
                raise FormaError(
                    at, "E_SHAPE", "One right-hand side entry per equation is required."
                )
            return ANY
        if name == "reshape":
            dim_nodes = pos[1].args if len(pos) == 2 and pos[1].tag == "array" else pos[1:]
            dead = _unreachable(self.hypotheses)
            dims = []
            for d in dim_nodes:
                lit = _static_int(d)
                iv = self.static_int(d, s)
                if lit is not None:
                    dims.append(lit)
                elif iv is not None and not dead:
                    dims.append(iv)
                elif d.tag == "name":
                    b = s.lookup(d.at, d.value)
                    bk = self.binding_key(b)
                    if b.type.name in ("Int", "Binary") and _discharged(
                        (bk, ">=", 0), self.hypotheses
                    ):
                        dims.append(SymDim(d.value, bk))
                    else:
                        dims.append(None)
                else:
                    dims.append(None)
            if not dims or any(isinstance(d, int) and d < 0 for d in dims):
                raise FormaError(at, "E_SHAPE", "reshape must preserve the element count.")
            if all(d is not None for d in dims):
                if x != ANY and all(isinstance(d, (int, SymDim)) for d in x.dims):
                    t_ints = prod(d for d in dims if isinstance(d, int))
                    x_ints = prod(d for d in x.dims if isinstance(d, int))
                    t_syms = sorted(
                        (d for d in dims if isinstance(d, SymDim)), key=lambda d: (d.name, d.key)
                    )
                    x_syms = sorted(
                        (d for d in x.dims if isinstance(d, SymDim)), key=lambda d: (d.name, d.key)
                    )
                    if not t_syms and not x_syms:
                        if t_ints != x_ints:
                            raise FormaError(
                                at, "E_SHAPE", "reshape must preserve the element count."
                            )
                    elif (
                        t_syms == x_syms
                        and t_ints != x_ints
                        and all(_discharged((d.key, ">", 0), self.hypotheses) for d in t_syms)
                    ):
                        raise FormaError(at, "E_SHAPE", "reshape must preserve the element count.")
                return array(dims, x.element)
            return ANY
        if name == "contract":
            a_t, b_t = vals[0], vals[1]
            if pos[2].tag == "array" and pos[3].tag == "array":
                ax_raw = [self.static_int(d, s) for d in pos[2].args]
                ay_raw = [self.static_int(d, s) for d in pos[3].args]
                if all(d is not None for d in ax_raw) and all(d is not None for d in ay_raw):
                    ax = [d - 1 for d in ax_raw]
                    ay = [d - 1 for d in ay_raw]
                    if len(ax) != len(ay):
                        raise FormaError(at, "E_SHAPE", "Contraction extents differ.")
                    if len(set(ax)) != len(ax) or len(set(ay)) != len(ay):
                        raise FormaError(at, "E_SHAPE", "Invalid contraction axes.")
                    if a_t.dims and any(i < 0 or i >= len(a_t.dims) for i in ax):
                        raise FormaError(at, "E_SHAPE", "Invalid contraction axes.")
                    if b_t.dims and any(i < 0 or i >= len(b_t.dims) for i in ay):
                        raise FormaError(at, "E_SHAPE", "Invalid contraction axes.")
                    if a_t.dims and b_t.dims:
                        for ia, ib in zip(ax, ay):
                            da, db = a_t.dims[ia], b_t.dims[ib]
                            if isinstance(da, int) and isinstance(db, int) and da != db:
                                raise FormaError(at, "E_SHAPE", "Contraction extents differ.")
                        rem = [d for i, d in enumerate(a_t.dims) if i not in ax] + [
                            d for i, d in enumerate(b_t.dims) if i not in ay
                        ]
                        elem = arithmetic("*", a_t.element, b_t.element, at)
                        return array(rem, elem)
            return ANY
        return self.builtin_unary_return(name, x, at)
