"""Guarded scalar operations and rectangular array algebra."""

from itertools import product
from math import prod

import mpmath as mp
import sympy as sp

from .syntax import FormaError
from .tape import Trace, operation
from .values import (
    Collection,
    Family,
    Interval,
    Scalar,
    flatten,
    integer,
    map_values,
    scalar,
    shape,
    term,
)


def iterate(value, at, ordered=True):
    if isinstance(value, range):
        return (scalar(i) for i in value)
    if isinstance(value, Collection):
        if ordered and value.name == "set":
            raise FormaError(at, "E_TYPE", "An ordered iteration needs a sequence.")
        return iter(value.items)
    if isinstance(value, tuple):
        return iter(value)
    raise FormaError(at, "E_TYPE", "Expected a finite iterable.")


def index(base, indices, at):
    if isinstance(base, Family):
        try:
            return base.entries[tuple(indices)]
        except KeyError:
            raise FormaError(at, "E_INDEX", "No such index in this family.") from None
    if isinstance(base, Collection) and base.name == "seq":
        base = base.items
    elif len(shape(base)) != len(indices):
        raise FormaError(at, "E_INDEX", "Supply one integer index per axis.")
    for idx in indices:
        i = integer(idx, at)
        if not 1 <= i <= len(base):
            raise FormaError(at, "E_INDEX", f"Expected an index from 1 through {len(base)}.")
        base = base[i - 1]
    return base


def compare(op, x, y, at):
    if op == "in":
        if isinstance(y, Interval):
            a = term(x, at)
            tr = {"kind": "approximate"} if y.approximate else {}
            return scalar(
                sp.And(a >= y.lo, a <= y.hi),
                x,
                guards=y.guards,
                trace=tr,
                at=at,
            )
        if isinstance(y, range):
            a = term(x, at)
            if not a.free_symbols:
                if a.is_integer is True:
                    return scalar(int(a) in y, x, at=at)
                if a.is_integer is False:
                    return scalar(sp.false, x, at=at)
                return scalar(integer(x, at) in y, x, at=at)
            if not y:
                return scalar(sp.false, x, at=at)
            if a.is_integer is True and abs(y.step) == 1:
                lo, hi = (y[0], y[-1]) if y.step > 0 else (y[-1], y[0])
                return scalar(sp.And(a >= lo, a <= hi), x, at=at)
            if len(y) <= 32:
                return scalar(sp.Or(*(sp.Eq(a, i) for i in y)), x, at=at)
            raise FormaError(at, "E_UNDECIDED", "Symbolic membership in this range is undecided.")
        pairs = [compare("=", x, v, at) for v in iterate(y, at, False)]
        return scalar(sp.Or(*(p.term for p in pairs)), x, *pairs, at=at)
    if op in ("=", "!=") and not (isinstance(x, (Scalar, int)) and isinstance(y, (Scalar, int))):
        if isinstance(x, tuple) and isinstance(y, tuple) and len(x) == len(y):
            pairs = [compare("=", a, b, at) for a, b in zip(x, y)]
            eq = sp.And(*(p.term for p in pairs))
            return scalar(eq if op == "=" else ~eq, *pairs, at=at)
        if isinstance(x, Collection) and isinstance(y, Collection) and x.name == y.name == "set":
            return scalar((set(x.items) == set(y.items)) == (op == "="))
        return scalar((x == y) == (op == "="))
    a, b = term(x, at), term(y, at)
    if op in ("=", "!=") and any(isinstance(v, Scalar) and v.approximate for v in (x, y)):
        return scalar((sp.Eq if op == "=" else sp.Ne)(a, b, evaluate=False), x, y)
    rel = {"=": sp.Eq, "!=": sp.Ne, ">": sp.Gt, "<": sp.Lt, ">=": sp.Ge, "<=": sp.Le}
    try:
        return scalar(rel[op](a, b), x, y, at=at)
    except TypeError as exc:
        raise FormaError(at, "E_TYPE", "An ordered domain is required.") from exc


def binary(op, x, y, at):
    if isinstance(x, Trace) or isinstance(y, Trace):
        return operation(op, x, y, at)
    if op == "+" and hasattr(x, "add_layer"):
        return x.add_layer(y, at)
    if isinstance(x, tuple) or isinstance(y, tuple):
        return arrays(op, x, y, at)
    if op == "..":
        return range(integer(x, at), integer(y, at) + 1)
    a, b = term(x, at), term(y, at)
    guards = []
    domain = "Complex" if any(getattr(v, "domain", "") == "Complex" for v in (x, y)) else ""
    op = op.lstrip(".")
    if op == "+":
        c = a + b
    elif op == "-":
        c = a - b
    elif op == "*":
        c = a * b
    elif op == "/":
        guards.append(sp.Ne(b, 0))
        c = a / b
    elif op == "^":
        if b.is_nonpositive:
            guards.append(sp.Ne(a, 0))
        elif not b.is_positive:
            guards.append(sp.Or(sp.Ne(a, 0), b > 0))
        if b.is_integer or domain or a.is_real is False:
            c = a**b
        elif b.is_Rational and b.q % 2:
            c = sp.real_root(a, b.q) ** b.p
        else:
            guards.append(a >= 0)
            c = a**b
    elif op in ("and", "or"):
        c = (sp.And if op == "and" else sp.Or)(a, b)
    else:
        raise FormaError(at, "E_UNSUPPORTED", f"Unknown operator {op}.")
    return scalar(c, x, y, guards=guards, domain=domain, at=at)


def total(items, at):
    return fold("+", items, scalar(0), at)


def fold(op, items, empty, at):
    iterator = iter(items)
    acc = next(iterator, empty)
    for item in iterator:
        acc = binary(op, acc, item, at)
    return acc


def dot(x, y, at, conjugate=True):
    if len(shape(x)) != 1 or shape(x) != shape(y):
        raise FormaError(at, "E_SHAPE", "dot needs equal-length vectors.")
    return total(
        (
            binary("*", scalar(sp.conjugate(term(a, at)), a) if conjugate else a, b, at)
            for a, b in zip(x, y)
        ),
        at,
    )


def arrays(op, x, y, at):
    left, right = shape(x), shape(y)
    if left and right:
        if op == "*":
            if len(left) != 2 or len(right) not in (1, 2) or left[1] != right[0]:
                raise FormaError(at, "E_SHAPE", "Incompatible matrix product. Use dot for vectors.")
            if len(right) == 1:
                return tuple(dot(row, y, at, False) for row in x)
            return tuple(tuple(dot(row, col, at, False) for col in zip(*y)) for row in x)
        if left != right or op not in ("+", "-", ".*", "./", ".^"):
            raise FormaError(at, "E_SHAPE", "Elementwise operands need identical shapes.")
        return tuple(binary(op, a, b, at) for a, b in zip(x, y))
    if op == "^" and len(left) == 2 and left[0] == left[1]:
        n = integer(y, at)
        m = matrix(x, at)
        det = sp.simplify(m.det()) if n < 0 else sp.S.One
        guards = [sp.Ne(det, 0)] if n < 0 else []
        if sp.false in guards or (n < 0 and det.is_zero is True):
            raise FormaError(at, "E_DOMAIN", "A negative matrix power needs an inverse.")
        try:
            powered = m**n
        except (ValueError, ZeroDivisionError) as exc:
            raise FormaError(at, "E_DOMAIN", "A negative matrix power needs an inverse.") from exc
        return tuple(
            tuple(scalar(v, *flatten(x), guards=guards, at=at) for v in row)
            for row in powered.tolist()
        )
    if op not in ("*", ".*", "./", ".^") and not (left and op == "/"):
        raise FormaError(
            at, "E_SHAPE", "Use explicit elementwise operators for scalar broadcasting."
        )
    if left:
        return map_values(lambda a: binary(op, a, y, at), x)
    return map_values(lambda b: binary(op, x, b, at), y)


def matrix(x, at):
    if len(shape(x)) != 2:
        raise FormaError(at, "E_SHAPE", "Expected a matrix.")
    return sp.Matrix([[term(v, at) for v in row] for row in x])


def build(dims, fn, prefix=()):
    if not dims:
        return fn(prefix)
    return tuple(build(dims[1:], fn, (*prefix, i)) for i in range(dims[0]))


def _implies_nonzero(expr, guards) -> bool:
    if expr.is_zero is False:
        return True
    if not expr.free_symbols and sp.simplify(expr).is_zero is False:
        return True
    if not guards:
        return False
    from .runtime import _assumptions_contradictory

    full = sp.And(*guards)
    if sp.refine(sp.Ne(expr, 0), full) is sp.true:
        return True
    return _assumptions_contradictory(sp.And(full, sp.Eq(expr, 0)))


def _implies_zero(expr, guards) -> bool:
    if expr.is_zero is True:
        return True
    if not expr.free_symbols and sp.simplify(expr) == 0:
        return True
    if not guards:
        return False
    from .runtime import _assumptions_contradictory

    full = sp.And(*guards)
    if sp.refine(sp.Eq(expr, 0), full) is sp.true:
        return True
    return _assumptions_contradictory(sp.And(full, sp.Ne(expr, 0)))


def _approx_linear_solve(m, b_vec, sources, all_guards, is_complex, at):
    if m.free_symbols or b_vec.free_symbols:
        return {"status": "unresolved", "reason": "symbolic_approximate_system"}
    if m.rows != m.cols or m.rows == 0:
        return {"status": "unresolved", "reason": "approximate_rank_test"}
    n = m.rows
    precisions = [v.trace.get("precision", 16) for v in sources if v.approximate]
    out_digits = min(precisions) if precisions else 16
    dps = max(32, max(precisions, default=16) + 16)
    domain = "Complex" if is_complex else ""
    with mp.workdps(dps):
        def to_mp(expr):
            val = expr.evalf(dps)
            if is_complex:
                re_v, im_v = val.as_real_imag()
                return mp.mpc(mp.mpf(str(re_v)), mp.mpf(str(im_v)))
            return mp.mpf(str(val))

        a_mp = mp.matrix([[to_mp(m[i, j]) for j in range(n)] for i in range(n)])
        b_mp = mp.matrix([to_mp(b_vec[i, 0]) for i in range(n)])
        a_norm = max(sum(abs(a_mp[i, j]) for j in range(n)) for i in range(n))
        if not mp.isfinite(a_norm) or a_norm == 0:
            return {"status": "unresolved", "reason": "ill_conditioned_approximate_rank"}
        try:
            a_inv = a_mp**-1
        except (ZeroDivisionError, ValueError):
            return {"status": "unresolved", "reason": "ill_conditioned_approximate_rank"}
        if any(not mp.isfinite(abs(a_inv[i, j])) for i in range(n) for j in range(n)):
            return {"status": "unresolved", "reason": "ill_conditioned_approximate_rank"}
        inv_norm = max(sum(abs(a_inv[i, j]) for j in range(n)) for i in range(n))
        cond = a_norm * inv_norm
        eps = mp.mpf(10) ** (-out_digits)
        if not mp.isfinite(cond) or cond * eps >= mp.mpf("1e-2"):
            return {
                "status": "unresolved",
                "reason": "ill_conditioned_approximate_rank",
                "trace": {
                    "kind": "unresolved",
                    "method": "mpmath_lu",
                    "conditionNumber": mp.nstr(cond, 6) if mp.isfinite(cond) else "inf",
                },
            }
        x_mp = a_inv * b_mp
        # One iterative refinement step at elevated working precision.
        x_mp = x_mp + a_inv * (b_mp - a_mp * x_mp)
        res = a_mp * x_mp - b_mp
        res_norm = max(abs(res[i]) for i in range(n))
        x_norm = max(abs(x_mp[i]) for i in range(n))
        b_norm = max(abs(b_mp[i]) for i in range(n))
        denom = a_norm * x_norm + b_norm
        rel_res = res_norm / denom if denom > 0 else res_norm
        if not mp.isfinite(rel_res) or rel_res > mp.mpf("1e-4"):
            return {
                "status": "unresolved",
                "reason": "ill_conditioned_approximate_rank",
                "trace": {
                    "kind": "unresolved",
                    "method": "mpmath_lu",
                    "conditionNumber": mp.nstr(cond, 6),
                    "residual": mp.nstr(rel_res, 6) if mp.isfinite(rel_res) else "inf",
                },
            }
        tr = {
            "kind": "approximate",
            "method": "mpmath_lu",
            "precision": out_digits,
            "conditionNumber": mp.nstr(cond, 6),
            "residual": mp.nstr(rel_res, 6),
        }

        def wrap_entry(val):
            if is_complex:
                re_f = sp.Float(str(val.real), out_digits)
                im_f = sp.Float(str(val.imag), out_digits)
                return scalar(re_f + im_f * sp.I, guards=all_guards, domain=domain, trace=tr, at=at)
            return scalar(
                sp.Float(str(val), out_digits), guards=all_guards, domain=domain, trace=tr, at=at
            )

        sol_tuple = tuple(wrap_entry(x_mp[i]) for i in range(n))
        return {
            "status": "unique",
            "rank": scalar(n),
            "solution": sol_tuple,
            "trace": tr,
        }


def _linear_solve(a, b, at):
    m = matrix(a, at)
    if shape(b) != (m.rows,):
        raise FormaError(at, "E_SHAPE", "One right-hand side entry per equation is required.")
    sources = tuple(flatten((a, b)))
    all_guards = tuple(dict.fromkeys(g for v in sources for g in v.guards))
    is_complex = any(
        v.domain in ("Complex", "Imaginary") or v.term.is_real is False for v in sources
    )
    domain = "Complex" if is_complex else ""
    b_vec = sp.Matrix([v.term for v in b])

    if any(v.approximate for v in sources):
        return _approx_linear_solve(m, b_vec, sources, all_guards, is_complex, at)

    # Exact symbolic matrix A.
    if m.free_symbols:
        if all(sp.simplify(e) == 0 for e in m):
            unresolved = []
            for i in range(m.rows):
                val = sp.simplify(b_vec[i, 0])
                if _implies_zero(val, all_guards):
                    continue
                if _implies_nonzero(val, all_guards):
                    out = {"status": "inconsistent", "rank": scalar(0)}
                    if all_guards:
                        out["conditions"] = scalar(sp.And(*all_guards))
                    return out
                unresolved.append(sp.Eq(val, 0))
            if unresolved:
                return {
                    "status": "unresolved",
                    "reason": "unresolved_consistency_test",
                    "rank": scalar(0),
                    "conditions": tuple(scalar(c, *sources, at=at) for c in unresolved),
                }
            vs = [sp.Dummy(f"t{i + 1}") for i in range(m.cols)]
            eye = tuple(
                tuple(
                    scalar(1 if i == j else 0, *sources, domain=domain, at=at)
                    for i in range(m.cols)
                )
                for j in range(m.cols)
            )
            return {
                "status": "affine",
                "rank": scalar(0),
                "solution": tuple(scalar(v, *sources, domain=domain, at=at) for v in vs),
                "particular": tuple(
                    scalar(0, *sources, domain=domain, at=at) for _ in range(m.cols)
                ),
                "nullspace": Collection("seq", eye),
                "parameters": tuple(scalar(v) for v in vs),
            }
        if m.rows == m.cols:
            det = sp.simplify(m.det())
            if _implies_nonzero(det, all_guards):
                sol_vec = m.LUsolve(b_vec)
                return {
                    "status": "unique",
                    "rank": scalar(m.rows),
                    "solution": tuple(
                        scalar(sp.simplify(v), *sources, domain=domain, at=at) for v in sol_vec
                    ),
                }
            if _implies_zero(det, all_guards):
                return {"status": "unresolved", "reason": "unresolved_rank_test"}
            return {
                "status": "unresolved",
                "reason": "unresolved_rank_test",
                "condition": scalar(sp.Ne(det, 0), *sources, at=at),
            }
        return {"status": "unresolved", "reason": "unresolved_rank_test"}

    # Exact constant matrix A (b may still be symbolic and entries may carry guards).
    _, pivots = m.rref()
    rank = len(pivots)
    left_null = m.T.nullspace()
    unresolved_conds = []
    for w in left_null:
        val = sp.simplify(w.dot(b_vec))
        if _implies_zero(val, all_guards):
            continue
        if _implies_nonzero(val, all_guards):
            out = {"status": "inconsistent", "rank": scalar(rank)}
            if all_guards:
                out["conditions"] = scalar(sp.And(*all_guards))
            return out
        unresolved_conds.append(sp.Eq(val, 0))
    if unresolved_conds:
        return {
            "status": "unresolved",
            "reason": "unresolved_consistency_test",
            "rank": scalar(rank),
            "conditions": tuple(scalar(c, *sources, at=at) for c in unresolved_conds),
        }

    vs = [sp.Dummy(f"t{i + 1}") for i in range(m.cols)]
    # The left-nullspace checks above can depend on guards. Passing the redundant
    # equations to linsolve would test them again without those assumptions.
    if left_null and rank:
        _, independent = m.T.rref()
        sol = sp.linsolve((m[list(independent), :], b_vec[list(independent), :]), vs)
    else:
        sol = sp.linsolve((m, b_vec if rank else sp.zeros(m.rows, 1)), vs)
    if sol is sp.EmptySet:
        return {"status": "unresolved", "reason": "unresolved_rank_test"}
    row = next(iter(sol))
    free_params = [v for v in vs if v in row.free_symbols]
    sol_tuple = tuple(scalar(sp.simplify(expr), *sources, domain=domain, at=at) for expr in row)
    if not free_params:
        return {"status": "unique", "rank": scalar(rank), "solution": sol_tuple}
    zeros = dict.fromkeys(free_params, sp.S.Zero)
    particular = tuple(
        scalar(sp.simplify(expr.subs(zeros)), *sources, domain=domain, at=at) for expr in row
    )
    nullspace = tuple(
        tuple(scalar(sp.simplify(c), *sources, domain=domain, at=at) for c in vec)
        for vec in m.nullspace()
    )
    return {
        "status": "affine",
        "rank": scalar(rank),
        "solution": sol_tuple,
        "particular": particular,
        "nullspace": Collection("seq", nullspace),
        "parameters": tuple(scalar(v) for v in free_params),
    }


def _permanent(m):
    """dp[mask] sums matchings of the first popcount(mask) rows to mask."""
    dp = [sp.S.Zero] * (1 << m.rows)
    dp[0] = sp.S.One
    for mask in range(1, len(dp)):
        row = mask.bit_count() - 1
        remaining = mask
        while remaining:
            bit = remaining & -remaining
            dp[mask] += m[row, bit.bit_length() - 1] * dp[mask ^ bit]
            remaining ^= bit
    return dp[-1]


def tensor(name, args, at):
    a = args[0]
    if name == "reshape":
        dims = [integer(i, at) for i in flatten(tuple(args[1:]))]
        if not dims or min(dims) < 0 or prod(dims) != prod(shape(a)):
            raise FormaError(at, "E_SHAPE", "reshape must preserve the element count.")
        it = flatten(a)
        return build(dims, lambda _: next(it))
    if name in ("det", "permanent"):
        dims = shape(a)
        if len(dims) != 2 or dims[0] != dims[1]:
            raise FormaError(at, "E_SHAPE", f"{name} requires a square matrix.")
        if name == "permanent" and dims[0] > 12:
            raise FormaError(at, "E_LIMIT", "permanent supports matrices up to 12 by 12.")
        entries = tuple(flatten(a))
        # Boolean values and propositions are Scalars too. Untyped procedures
        # can supply them even when the checker could not see the element type.
        if not all(isinstance(v, Scalar) and isinstance(v.term, sp.Expr) for v in entries):
            raise FormaError(at, "E_TYPE", f"{name} requires numeric entries.")
        m = matrix(a, at)
        result = m.det(method="berkowitz") if name == "det" else _permanent(m)
        return scalar(result, *entries, at=at)
    if name in ("transpose", "adjoint"):
        matrix(a, at)
        result = tuple(zip(*a))
        return (
            result
            if name == "transpose"
            else map_values(lambda v: scalar(sp.conjugate(v.term), v), result)
        )
    b = args[1]
    if name == "dot":
        return dot(a, b, at)
    if name == "linearSolve":
        return _linear_solve(a, b, at)
    xs, ys = shape(a), shape(b)

    def axes(dims, indices):
        result = [integer(i, at) - 1 for i in indices]
        if len(set(result)) != len(result) or any(i < 0 or i >= len(dims) for i in result):
            raise FormaError(at, "E_SHAPE", "Invalid contraction axes.")
        return result

    ax, ay = axes(xs, args[2]), axes(ys, args[3])
    ext = [xs[i] for i in ax]
    if ext != [ys[i] for i in ay]:
        raise FormaError(at, "E_SHAPE", "Contraction extents differ.")
    remaining = [d for ds, axis in ((xs, ax), (ys, ay)) for i, d in enumerate(ds) if i not in axis]

    def element(free):
        def summand(keys):
            it = iter(free)

            def get(v, dims, axis):
                for i in range(len(dims)):
                    v = v[keys[axis.index(i)] if i in axis else next(it)]
                return v

            return binary("*", get(a, xs, ax), get(b, ys, ay), at)

        return total((summand(k) for k in product(*(range(d) for d in ext))), at)

    return build(remaining, element)
