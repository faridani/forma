"""Small exact LPs via Fourier-Motzkin elimination and integer branching.

Each row stores coefficients followed by an upper bound. Project one variable at
a time, keep the stages, then lift an optimal objective value to a primal point.
All coefficients must be rational. Size limits give an open result.
"""

from dataclasses import dataclass
from math import floor

import sympy as sp


class Capacity(Exception):
    pass


class Infeasible(Exception):
    pass


@dataclass
class Result:
    status: str
    point: tuple | None = None
    bound: object = None


def canonical(rows):
    tight = {}
    for row in rows:
        scale = next((abs(q) for q in row[:-1] if q), None)
        if scale is None:
            if row[-1] < 0:
                raise Infeasible()
            continue
        key = tuple(q / scale for q in row[:-1])
        rhs = row[-1] / scale
        if key not in tight or rhs < tight[key]:
            tight[key] = rhs
    return [(*key, rhs) for key, rhs in tight.items()]


def negate(row):
    return tuple(-q for q in row)


def project(rows, i):
    plus, minus, out = [], [], []
    for row in rows:
        coeff = row[i]
        rest = row[:i] + row[i + 1 :]
        if not coeff:
            out.append(rest)
        elif coeff > 0:
            plus.append(tuple(v / coeff for v in rest))
        else:
            minus.append(tuple(-v / coeff for v in rest))
    if len(plus) * len(minus) > 25000:
        raise Capacity()
    out.extend(tuple(x + y for x, y in zip(p, m)) for p in plus for m in minus)
    return canonical(out)


def limits(rows, i, values):
    lower, upper = None, None
    for row in rows:
        if not row[i]:
            continue
        rest = row[:i] + row[i + 1 : -1]
        value = (row[-1] - sum(a * x for a, x in zip(rest, values))) / row[i]
        if row[i] > 0:
            upper = value if upper is None else min(upper, value)
        else:
            lower = value if lower is None else max(lower, value)
    if lower is not None and upper is not None and lower > upper:
        raise Infeasible()
    return lower, upper


def relaxation(rows, c):
    """Minimize c.x subject to rows, with no implicit lower bounds."""
    zero, one = sp.S.Zero, sp.S.One
    equality = (*c, -one, zero)
    work = canonical([(*r[:-1], zero, r[-1]) for r in rows] + [equality, negate(equality)])
    history = []

    def cost(i):
        return sum(1 for r in work if r[i] > 0) * sum(1 for r in work if r[i] < 0)

    for n in range(len(c), 0, -1):
        i = min(range(n), key=cost)
        history.append((i, work))
        work = project(work, i)
    lower, _ = limits(work, 0, [])
    if lower is None:
        return Result("unbounded")
    values = [lower]
    for i, stage in reversed(history):
        lo, hi = limits(stage, i, values)
        values.insert(i, lo if lo is not None else hi if hi is not None else zero)
    return Result("optimal", tuple(values[:-1]), lower)


def _integer_split(point, discrete):
    """Return the two closed half-spaces covering all integral alternatives."""
    branch = next((j for j in discrete if point[j].is_integer is not True), None)
    if branch is None:
        return None
    row = tuple(sp.S.One if i == branch else sp.S.Zero for i in range(len(point)))
    cut = sp.Integer(floor(point[branch]))
    return (*negate(row), -cut - 1), (*row, cut)


def minimize(rows, c, discrete, stop, discrete_neqs=()):
    todo = [rows]
    best = None
    while todo:
        if stop():
            return Result("limit", best.point if best else None)
        current = todo.pop()
        try:
            r = relaxation(current, c)
        except Infeasible:
            continue
        if r.status == "unbounded":
            return Result("unsupported" if discrete else "unbounded")
        if best and r.bound >= best.bound:
            continue
        split = _integer_split(r.point, discrete)
        if split is None:
            violated = next(
                (
                    (cs, rhs)
                    for cs, rhs in discrete_neqs
                    if sum(a * x for a, x in zip(cs, r.point)) == rhs
                ),
                None,
            )
            if violated is None:
                best = r
                continue
            cs, rhs = violated
            todo.append([*current, (*negate(cs), -rhs - 1)])
            todo.append([*current, (*cs, rhs - 1)])
            continue
        todo.extend([*current, row] for row in split)
    return best or Result("infeasible")


def _find_point(weak_rows, strict_rows, nvars):
    zero, one = sp.S.Zero, sp.S.One
    if nvars == 0:
        if all(r[-1] >= 0 for r in weak_rows) and all(r[-1] > 0 for r in strict_rows):
            return ()
        return None
    if not strict_rows:
        if not weak_rows:
            return (zero,) * nvars
        try:
            res = relaxation(weak_rows, (zero,) * nvars)
        except Infeasible:
            return None
        return res.point if res.status == "optimal" else None
    aug = [(*r[:-1], zero, r[-1]) for r in weak_rows]
    aug.extend((*r[:-1], one, r[-1]) for r in strict_rows)
    aug.append((*(zero,) * nvars, one, one))
    try:
        res = relaxation(aug, (*(zero,) * nvars, -one))
    except Infeasible:
        return None
    if res.status == "optimal" and res.bound < 0:
        return res.point[:-1]
    return None


def _has_solution(weak_rows, strict_rows, nvars):
    return _find_point(weak_rows, strict_rows, nvars) is not None


def witness(weak_rows, strict_rows, neqs=()):
    """Return an exact rational point satisfying weak, strict and != rows, or None."""
    weak_rows = [tuple(map(sp.Rational, r)) for r in weak_rows]
    strict_rows = [tuple(map(sp.Rational, r)) for r in strict_rows]
    neqs = [(tuple(map(sp.Rational, cs)), sp.Rational(b)) for cs, b in neqs]
    sample = next(iter(weak_rows), None) or next(iter(strict_rows), None)
    if sample is None:
        if not neqs:
            return ()
        nvars = len(neqs[0][0])
    else:
        nvars = len(sample) - 1
    if any(len(row) != nvars + 1 for row in (*weak_rows, *strict_rows)) or any(
        len(cs) != nvars for cs, _ in neqs
    ):
        raise ValueError("inconsistent linear witness dimensions")
    point = _find_point(weak_rows, strict_rows, nvars)
    if point is None:
        return None
    if not neqs:
        return point
    if nvars == 0:
        return () if all(rhs != 0 for _, rhs in neqs) else None
    checked = []
    for coeffs, rhs in neqs:
        if sum(c * x for c, x in zip(coeffs, point)) != rhs:
            checked.append((coeffs, rhs))
            continue
        alt = _find_point(weak_rows, [*strict_rows, (*coeffs, rhs)], nvars)
        if alt is None:
            alt = _find_point(weak_rows, [*strict_rows, (*negate(coeffs), -rhs)], nvars)
        if alt is None:
            return None
        chosen = None
        for denom in range(2, len(checked) + 4):
            t = sp.Rational(1, denom)
            cand = tuple((1 - t) * a + t * b for a, b in zip(point, alt))
            if all(sum(c * x for c, x in zip(cs, cand)) != r for cs, r in checked):
                chosen = cand
                break
        if chosen is None:
            return None
        point = chosen
        checked.append((coeffs, rhs))
    return point


def mixed_consistent(weak_rows, strict_rows, neqs, discrete, node_limit):
    """Branch on fractional coordinates while preserving open faces and exclusions."""
    if not discrete:
        return consistent(weak_rows, strict_rows, neqs)
    if not (weak_rows or strict_rows or neqs):
        return True
    todo = [weak_rows]
    while todo:
        if node_limit <= 0:
            raise Capacity()
        node_limit -= 1
        rows = todo.pop()
        point = witness(rows, strict_rows, neqs)
        if point is None:
            continue
        split = _integer_split(point, discrete)
        if split is None:
            return True
        todo.extend([*rows, row] for row in split)
    return False


def consistent(weak_rows, strict_rows, neqs=()):
    """Decide exact rational feasibility of a linear system over R^n."""
    sample = next(iter(weak_rows), None) or next(iter(strict_rows), None)
    if sample is None:
        if not neqs:
            return True
        nvars = len(neqs[0][0])
    else:
        nvars = len(sample) - 1
    if not _has_solution(weak_rows, strict_rows, nvars):
        return False
    for coeffs, rhs in neqs:
        lt_row = (*coeffs, rhs)
        gt_row = (*negate(coeffs), -rhs)
        if not _has_solution(weak_rows, [*strict_rows, lt_row], nvars) and not _has_solution(
            weak_rows, [*strict_rows, gt_row], nvars
        ):
            return False
    return True
