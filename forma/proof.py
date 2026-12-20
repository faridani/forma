"""Small exact polynomial proof checker.

The input is located Forma syntax. No runtime evaluation, symbolic simplifier,
numerical result, or solver status is accepted as a proof. Monomials are sorted
tuples of parameter names. Their coefficients are exact fractions.
"""

from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from itertools import pairwise, product
from math import ceil, floor, gcd, lcm

import sympy as sp

from . import linear
from .syntax import FormaError
from .types import bind_args
from .values import scalar

VERSION = "forma-polynomial-1"
REFUTATION_VERSION = "forma-counterexample-1"
MAPPING = "ordered-polynomial-3"
ORDERED_TYPES = ("Real", "Int", "Rat")
TRUSTED = ("ordered field laws", "exact rational arithmetic", "linear projection")
_REPORT_CACHE = {}
_CACHE_MAX = 512
_MAX_CASES = 64
_MAX_REDUCTION = 64


class Unsupported(Exception):
    pass


class Obligation(Exception):
    pass


@dataclass(frozen=True)
class Polynomial:
    terms: tuple
    op: str = ""
    children: tuple = ()

    @staticmethod
    def atom(value, monomial=()):
        return Polynomial(((monomial, Fraction(value)),) if value else ())

    def constant(self):
        return dict(self.terms).get((), Fraction(0))

    def combine(self, other, op):
        if op == "*":
            if len(self.terms) * len(other.terms) > 20000:
                raise Unsupported("polynomial expansion limit")
            result = {}
            for a, x in self.terms:
                for b, y in other.terms:
                    key = tuple(sorted(a + b))
                    result[key] = result.get(key, 0) + x * y
        else:
            result = dict(self.terms)
            for b, y in other.terms:
                result[b] = result.get(b, 0) + (y if op == "+" else -y)
        return Polynomial(tuple(sorted((k, v) for k, v in result.items() if v)), op, (self, other))

    def power(self, n):
        if n.denominator != 1 or not 1 <= n <= 64:
            raise Unsupported("only positive integer powers up to 64")
        value = Polynomial.atom(1)
        for _ in range(int(n)):
            value = value.combine(self, "*")
        return Polynomial(value.terms, "even" if n % 2 == 0 else "odd", (self,))


@dataclass(frozen=True)
class Claim:
    diff: Polynomial
    relation: str


def _tighten_int_ineq(coeffs, rhs, strict_flag, int_indices):
    """Tighten a linear inequality whose nonzero monomials are all integer-valued."""
    nz = [c for i, c in enumerate(coeffs) if c != 0 and i in int_indices]
    if not nz or any(c != 0 and i not in int_indices for i, c in enumerate(coeffs)):
        return coeffs, rhs, strict_flag
    den = lcm(*(int(c.q) for c in nz))
    ints = [int(c * den) for c in coeffs]
    g = gcd(*(abs(v) for v in ints if v != 0))
    norm_c = tuple(sp.Integer(v // g) for v in ints)
    r = sp.Rational(rhs * den, g)
    rq = Fraction(int(r.p), int(r.q))
    bound = sp.Integer(ceil(rq) - 1) if strict_flag else sp.Integer(floor(rq))
    return norm_c, bound, False


def _tighten_int_eq(coeffs, rhs, int_indices):
    """Normalize a pure-integer equality; return None if GCD divisibility is impossible."""
    nz = [c for i, c in enumerate(coeffs) if c != 0 and i in int_indices]
    if not nz or any(c != 0 and i not in int_indices for i, c in enumerate(coeffs)):
        return coeffs, rhs
    den = lcm(*(int(c.q) for c in nz))
    ints = [int(c * den) for c in coeffs]
    g = gcd(*(abs(v) for v in ints if v != 0))
    norm_c = tuple(sp.Integer(v // g) for v in ints)
    r = sp.Rational(rhs * den, g)
    if r.q != 1:
        return None
    return norm_c, r


def _mixed_int_consistent(rows, strict, neqs, int_neqs, int_indices, n_vars, depth=0):
    """Check exact rational + mixed-integer consistency for linear inequalities."""
    try:
        if not linear.consistent(rows, strict, [*neqs, *int_neqs]):
            return False
    except linear.Capacity:
        return True
    if not int_indices:
        return True
    if int_neqs and depth < 4:
        nc, r = int_neqs[0]
        rest = int_neqs[1:]
        left_rows = [*rows, (*nc, r - 1)]
        if _mixed_int_consistent(left_rows, strict, neqs, rest, int_indices, n_vars, depth + 1):
            return True
        right_rows = [*rows, (*linear.negate(nc), -(r + 1))]
        return _mixed_int_consistent(
            right_rows, strict, neqs, rest, int_indices, n_vars, depth + 1
        )
    if not strict and not neqs and not int_neqs:
        steps = 0

        def stop():
            nonlocal steps
            steps += 1
            return steps > 256

        try:
            res = linear.minimize(rows, (sp.S.Zero,) * n_vars, sorted(int_indices), stop)
        except linear.Infeasible:
            return False
        except linear.Capacity:
            return True
        return res.status != "infeasible"
    return True


def _claims_consistent(facts, int_vars=frozenset()):
    """Check whether a conjunction of claims is consistent (respecting Int monomials)."""
    if not facts:
        return True
    keys = sorted({k for f in facts for k, _ in f.diff.terms if k})
    if len(keys) > 24:
        return True
    int_indices = {i for i, k in enumerate(keys) if int_vars and all(v in int_vars for v in k)}

    def coefficients(p):
        amounts = dict(p.terms)
        return tuple(sp.Rational(amounts.get(k, 0)) for k in keys)

    rows, strict, neqs, int_neqs = [], [], [], []
    for fact in facts:
        if not keys:
            c = fact.diff.constant()
            if (
                (fact.relation == ">" and not c > 0)
                or (fact.relation == ">=" and not c >= 0)
                or (fact.relation == "=" and c != 0)
                or (fact.relation == "!=" and c == 0)
            ):
                return False
            continue
        coeffs = linear.negate(coefficients(fact.diff))
        rhs = sp.Rational(fact.diff.constant())
        if fact.relation == ">":
            tc, tr, still_strict = _tighten_int_ineq(coeffs, rhs, True, int_indices)
            (strict if still_strict else rows).append((*tc, tr))
        elif fact.relation == "!=":
            eq_norm = _tighten_int_eq(coeffs, rhs, int_indices)
            if eq_norm is None:
                continue
            nc, nr = eq_norm
            if any(c != 0 for c in nc) and all(
                i in int_indices for i, c in enumerate(nc) if c != 0
            ):
                int_neqs.append((nc, nr))
            else:
                neqs.append((nc, nr))
        elif fact.relation == "=":
            eq_norm = _tighten_int_eq(coeffs, rhs, int_indices)
            if eq_norm is None:
                return False
            nc, nr = eq_norm
            rows.append((*nc, nr))
            rows.append(linear.negate((*nc, nr)))
        else:
            tc, tr, _ = _tighten_int_ineq(coeffs, rhs, False, int_indices)
            rows.append((*tc, tr))
    if not keys:
        return True
    return _mixed_int_consistent(rows, strict, neqs, int_neqs, int_indices, len(keys))


def order_consequence(claim, facts, int_vars=frozenset()):
    """Verify linear consequence over relaxed monomials, with integer cuts for Int monomials."""
    if claim.relation == "=":
        return order_consequence(Claim(claim.diff, ">="), facts, int_vars) and order_consequence(
            Claim(Polynomial.atom(0).combine(claim.diff, "-"), ">="), facts, int_vars
        )
    if claim.relation not in (">=", ">", "!="):
        return False
    keys = sorted({k for f in [*facts, claim] for k, _ in f.diff.terms if k})
    if len(keys) > 24:
        raise Unsupported("order elimination limit")
    if not _claims_consistent(facts, int_vars):
        raise Unsupported("inconsistent hypotheses")
    negated = _negate_claim(claim)
    return not _claims_consistent([*facts, negated], int_vars)


def nonnegative(p, facts):
    if all(not k for k, _ in p.terms):
        return p.constant() >= 0
    if any(f.relation in (">=", ">", "=") and f.diff.terms == p.terms for f in facts):
        return True
    if p.op == "even":
        return True
    if p.op in ("*", "+"):
        return all(nonnegative(v, facts) for v in p.children)
    if p.op == "-" and not p.children[1].terms:
        return nonnegative(p.children[0], facts)
    return False


def is_sum_of_squares(p):
    if all(not k for k, _ in p.terms):
        return p.constant() >= 0
    if p.op == "even":
        return True
    if p.op in ("+", "*"):
        return all(is_sum_of_squares(v) for v in p.children)
    if p.op == "-" and not p.children[1].terms:
        return is_sum_of_squares(p.children[0])
    return False


def discharge(claim, hint, facts, int_vars=frozenset()):
    p = claim.diff
    if hint == "ring":
        return claim.relation == "=" and not p.terms
    if hint == "order":
        return order_consequence(claim, facts, int_vars)
    if hint == "squares":
        return (
            claim.relation == ">="
            and p.op == "-"
            and not p.children[1].terms
            and is_sum_of_squares(p.children[0])
        )
    if hint == "nonnegative":
        return claim.relation == ">=" and nonnegative(p, facts)
    return False


def discharge_dnf(dnf, hint, facts, int_vars=frozenset()):
    """Verify a DNF (disjunction of claim conjunctions) from facts using the requested hint."""
    if not dnf:
        return False
    for conj in dnf:
        if all(discharge(c, hint, facts, int_vars) for c in conj):
            return True
    if hint == "order" and all(len(conj) == 1 for conj in dnf):
        if not _claims_consistent(facts, int_vars):
            raise Unsupported("inconsistent hypotheses")
        negated = [_negate_claim(conj[0]) for conj in dnf]
        keys = sorted({k for f in [*facts, *negated] for k, _ in f.diff.terms if k})
        if len(keys) > 24:
            raise Unsupported("order elimination limit")
        return not _claims_consistent([*facts, *negated], int_vars)
    return False


def eval_polynomial(p: Polynomial, assignment: dict) -> Fraction:
    total = Fraction(0)
    for monomial, coeff in p.terms:
        term = coeff
        for var in monomial:
            term *= assignment[var]
        total += term
    return total


def claim_holds(claim: Claim, assignment: dict) -> bool:
    val = eval_polynomial(claim.diff, assignment)
    if claim.relation == ">":
        return val > 0
    if claim.relation == ">=":
        return val >= 0
    if claim.relation == "=":
        return val == 0
    if claim.relation == "!=":
        return val != 0
    return False


def _as_dnf(claims):
    if not claims:
        return ((),)
    if isinstance(claims[0], Claim):
        return (tuple(claims),)
    return tuple(tuple(c) for c in claims)


def _dnf_holds(dnf, assignment: dict) -> bool:
    return any(all(claim_holds(c, assignment) for c in conj) for conj in dnf)


def check_counterexample(param_types: dict, given_claims, target_claims, assignment: dict) -> bool:
    """Independently verify in pure Fraction arithmetic that assignment refutes the theorem."""
    if not isinstance(assignment, dict) or assignment.keys() != param_types.keys():
        return False
    for name, typ in param_types.items():
        val = assignment[name]
        if typ not in ORDERED_TYPES or not isinstance(val, Fraction):
            return False
        if typ == "Int" and val.denominator != 1:
            return False
    given_dnf = _as_dnf(given_claims) if given_claims else ((),)
    target_dnf = _as_dnf(target_claims) if target_claims else ()
    for conj in (*given_dnf, *target_dnf):
        if any(c.relation not in ("=", "!=", ">", ">=") for c in conj):
            return False
    if not _dnf_holds(given_dnf, assignment):
        return False
    return not _dnf_holds(target_dnf, assignment)


def _is_linear_claim(claim: Claim) -> bool:
    return all(len(mon) <= 1 for mon, _ in claim.diff.terms)


def _negate_claim(claim: Claim) -> Claim:
    if claim.relation == ">=":
        return Claim(Polynomial.atom(0).combine(claim.diff, "-"), ">")
    if claim.relation == ">":
        return Claim(Polynomial.atom(0).combine(claim.diff, "-"), ">=")
    if claim.relation == "=":
        return Claim(claim.diff, "!=")
    return Claim(claim.diff, "=")


def _claim_to_linear_rows(claim: Claim, names: list, rows: list, strict: list, neqs: list):
    amounts = dict(claim.diff.terms)
    coeffs = tuple(-sp.Rational(amounts.get((v,), 0)) for v in names)
    rhs = sp.Rational(claim.diff.constant())
    row = (*coeffs, rhs)
    if claim.relation == ">":
        strict.append(row)
    elif claim.relation == "!=":
        neqs.append((coeffs, rhs))
    else:
        rows.append(row)
        if claim.relation == "=":
            rows.append(linear.negate(row))


def _sp_to_fraction(val) -> Fraction | None:
    if isinstance(val, sp.Rational):
        return Fraction(int(val.p), int(val.q))
    return None


def _try_linear_witness_all(param_types: dict, all_claims):
    names = list(param_types)
    if not all(_is_linear_claim(c) for c in all_claims):
        return None
    rows, strict, neqs = [], [], []
    for c in all_claims:
        _claim_to_linear_rows(c, names, rows, strict, neqs)
    discrete = {i for i, n in enumerate(names) if param_types[n] == "Int"}
    try:
        pt = linear.witness(rows, strict, neqs)
    except linear.Capacity:
        return None
    if pt is None:
        return None
    if not discrete:
        cand = {n: _sp_to_fraction(v) for n, v in zip(names, pt)}
        if all(v is not None for v in cand.values()):
            return cand
        return None
    coord_opts = []
    for i, (n, v) in enumerate(zip(names, pt)):
        q = _sp_to_fraction(v)
        if q is None:
            return None
        if i in discrete:
            f = floor(q)
            c_int = ceil(q)
            coord_opts.append(
                tuple(dict.fromkeys(Fraction(k) for k in (f, c_int, f - 1, c_int + 1)))
            )
        else:
            coord_opts.append((q,))
    if len(names) <= 4:
        for combo in product(*coord_opts):
            cand = dict(zip(names, combo))
            if all(claim_holds(c, cand) for c in all_claims):
                return cand
    if len(discrete) == len(names) and not neqs:
        int_rows = list(rows)
        ok = True
        for srow in strict:
            if all(isinstance(q, sp.Rational) for q in srow):
                den = sp.ilcm(*(q.q for q in srow))
                scaled = tuple(q * den for q in srow)
                int_rows.append((*scaled[:-1], scaled[-1] - 1))
            else:
                ok = False
                break
        if ok:
            nodes = [0]

            def stop():
                nodes[0] += 1
                return nodes[0] > 256

            try:
                res = linear.minimize(int_rows, (sp.S.Zero,) * len(names), discrete, stop)
            except linear.Capacity:
                res = None
            if res and res.point is not None:
                cand = {n: _sp_to_fraction(v) for n, v in zip(names, res.point)}
                if all(v is not None for v in cand.values()):
                    return cand
    return None


def _try_linear_witness(param_types: dict, given_claims, target_claim: Claim):
    return _try_linear_witness_all(param_types, [*given_claims, _negate_claim(target_claim)])


def _univariate_candidates(poly: Polynomial, var: str, is_int: bool) -> list:
    out = []
    sym = sp.Symbol(var, real=True)
    expr = sp.S.Zero
    for mon, coeff in poly.terms:
        if len(mon) > 64 or any(v != var for v in mon):
            return out
        expr += sp.Rational(coeff.numerator, coeff.denominator) * sym ** len(mon)
    if expr == 0 or expr.is_number:
        return out
    try:
        p = sp.Poly(expr, sym, domain=sp.QQ)
        # Rational isolating intervals also cover radicals and RootOf objects.
        # The midpoint is a search hint only. Replay checks the exact candidate.
        intervals = p.intervals(eps=sp.Rational(1, 1024))
    except (sp.PolynomialError, ValueError, NotImplementedError):
        return out
    approx = []
    for (lo, hi), _multiplicity in intervals[:8]:
        approx.append((Fraction(lo) + Fraction(hi)) / 2)
    for q in approx:
        if is_int:
            out.extend(
                [
                    Fraction(floor(q)),
                    Fraction(ceil(q)),
                    Fraction(floor(q) - 1),
                    Fraction(ceil(q) + 1),
                ]
            )
        else:
            out.extend([q, q - 1, q + 1, q - Fraction(1, 2), q + Fraction(1, 2)])
    for a, b in pairwise(approx):
        mid = (a + b) / 2
        if is_int:
            out.extend([Fraction(floor(mid)), Fraction(ceil(mid))])
        else:
            out.append(mid)
    return out


def _substitute_poly(poly: Polynomial, fixed: dict) -> Polynomial:
    result = {}
    for mon, coeff in poly.terms:
        val = coeff
        rem = []
        for var in mon:
            if var in fixed:
                val *= fixed[var]
            else:
                rem.append(var)
        if val:
            key = tuple(rem)
            result[key] = result.get(key, Fraction(0)) + val
    return Polynomial(tuple(sorted((k, v) for k, v in result.items() if v)))


def find_counterexample(param_types: dict, given_claims, target_claims):
    """Search for an exact rational/integer counterexample and independently check it."""
    names = list(param_types)
    given_dnf = _as_dnf(given_claims) if given_claims else ((),)
    target_dnf = _as_dnf(target_claims) if target_claims else ()
    if not names:
        return {} if check_counterexample(param_types, given_dnf, target_dnf, {}) else None
    # 1. Exact linear witness search per given disjunct and falsified target choice.
    if target_dnf:
        for g_conj in given_dnf:
            if len(target_dnf) == 1:
                for c in target_dnf[0]:
                    cand = _try_linear_witness(param_types, g_conj, c)
                    if cand is not None and check_counterexample(
                        param_types, given_dnf, target_dnf, cand
                    ):
                        return cand
            else:
                combos = 1
                for conj in target_dnf:
                    combos *= len(conj)
                    if combos > 32:
                        break
                if combos <= 32:
                    for choice in product(*target_dnf):
                        neg_targets = [_negate_claim(c) for c in choice]
                        cand = _try_linear_witness_all(param_types, [*g_conj, *neg_targets])
                        if cand is not None and check_counterexample(
                            param_types, given_dnf, target_dnf, cand
                        ):
                            return cand
    # 2. Construct domain-respecting candidate values per variable from bounds, roots and defaults.
    all_flat = [c for conj in (*given_dnf, *target_dnf) for c in conj]
    per_var = {}
    base_ints = [Fraction(k) for k in (0, 1, -1, 2, -2, 3, -3, 5, -5, 10, -10)]
    base_rats = base_ints + [
        Fraction(1, 2),
        Fraction(-1, 2),
        Fraction(1, 3),
        Fraction(-1, 3),
        Fraction(2, 3),
        Fraction(3, 2),
        Fraction(-3, 2),
        Fraction(1, 4),
        Fraction(3, 4),
    ]
    for v in names:
        is_int = param_types[v] == "Int"
        vals = list(base_ints if is_int else base_rats)
        for cl in all_flat:
            vals.extend(_univariate_candidates(cl.diff, v, is_int))
        dedup = list(dict.fromkeys(vals))
        limit = 32 if len(names) == 1 else 14 if len(names) == 2 else 7 if len(names) == 3 else 4
        per_var[v] = dedup[:limit]
    # 3. Direct bounded grid evaluation.
    checks = 0
    if len(names) <= 4:
        for combo in product(*(per_var[v] for v in names)):
            checks += 1
            if checks > 2000:
                break
            cand = dict(zip(names, combo))
            if check_counterexample(param_types, given_dnf, target_dnf, cand):
                return cand
    # 4. Partial-substitution linear witness (fix 1 nonlinear variable, solve remaining linearly).
    if 2 <= len(names) <= 5 and len(given_dnf) == 1 and len(target_dnf) == 1:
        g0, t0 = given_dnf[0], target_dnf[0]
        for pivot in names:
            rem_types = {v: param_types[v] for v in names if v != pivot}
            for val in per_var[pivot][:10]:
                fixed = {pivot: val}
                sub_given = [Claim(_substitute_poly(h.diff, fixed), h.relation) for h in g0]
                for c in t0:
                    sub_c = Claim(_substitute_poly(c.diff, fixed), c.relation)
                    sub_cand = _try_linear_witness(rem_types, sub_given, sub_c)
                    if sub_cand is not None:
                        full = {**sub_cand, pivot: val}
                        if check_counterexample(param_types, given_dnf, target_dnf, full):
                            return full
    return None


def _is_shadowed(name, variables, context):
    if name in variables:
        return True
    if name not in context:
        return False
    val = context[name]
    return not (type(val).__name__ == "Builtin" and getattr(val, "name", None) == name)


class Kernel:
    def __init__(self, theorem, context, refute=False):
        self.node = theorem
        self.context = context
        self.refute = refute
        self.steps = 0
        self.sources = [theorem.text.strip()]
        self.facts = []
        self.hints = []
        self.counterexample = None

    def _const_int(self, n, variables, context, active):
        branches = self.expr_branches(n, variables, context, active)
        if len(branches) != 1 or branches[0][0]:
            raise Unsupported("range bounds must be constant integers")
        poly = branches[0][1]
        if any(k for k, _ in poly.terms) or poly.constant().denominator != 1:
            raise Unsupported("range bounds must be constant integers")
        return int(poly.constant())

    def _range_values(self, domain, variables, context, active):
        if domain.tag == "binary" and domain.value == "..":
            lo = self._const_int(domain.args[0], variables, context, active)
            hi = self._const_int(domain.args[1], variables, context, active)
            step = 1
        elif (
            domain.tag == "call"
            and domain.args[0].tag == "name"
            and domain.args[0].value == "range"
            and not _is_shadowed("range", variables, context)
        ):
            pos = [v for v in domain.args[1:] if v.tag != "option"]
            kw = {v.value: v.args[0] for v in domain.args[1:] if v.tag == "option"}
            if len(pos) != 2 or kw.keys() - {"step"}:
                raise Unsupported("reduction requires a finite literal integer range")
            lo = self._const_int(pos[0], variables, context, active)
            hi = self._const_int(pos[1], variables, context, active)
            step = self._const_int(kw["step"], variables, context, active) if "step" in kw else 1
        else:
            raise Unsupported("reduction requires a finite literal integer range")
        if step == 0:
            raise Unsupported("range step must be nonzero")
        count = max(0, (hi - lo) // step + 1)
        if count > _MAX_REDUCTION:
            raise Unsupported("reduction expansion limit")
        return [lo + k * step for k in range(count)]

    def _combine_branches(self, left_b, right_b, combine_fn):
        out = []
        for lc, lp in left_b:
            for rc, rp in right_b:
                conds = (*lc, *rc)
                if conds and not _claims_consistent(conds):
                    continue
                out.append((conds, combine_fn(lp, rp)))
                if len(out) > _MAX_CASES:
                    raise Unsupported("case-split limit")
        return out

    def expr_branches(self, n, variables, context, active=()):
        self.steps += 1
        if self.steps > 5000:
            raise Unsupported("translation limit")
        op, args = n.value, n.args

        def rec(node):
            return self.expr_branches(node, variables, context, active)

        if n.tag == "number":
            return [((), Polynomial.atom(Fraction(op)))]
        if n.tag == "name":
            if op in variables:
                val = variables[op]
                return [((), val)] if isinstance(val, Polynomial) else val
            if op in context:
                defn = context[op]
                if hasattr(defn, "node") and defn.node.tag == "def" and defn.node.args[0] is None:
                    if id(defn) in active:
                        raise Obligation(f"termination of {op}")
                    ann = defn.node.args[-2]
                    if ann and ann.value not in ORDERED_TYPES:
                        raise Unsupported("only real, int or rat polynomial definitions")
                    self.sources.append(defn.node.text.strip())
                    return self.expr_branches(defn.node.args[-1], {}, defn.env, (*active, id(defn)))
            raise Unsupported("outside the exact polynomial fragment")
        if n.tag == "block":
            if not args:
                raise Unsupported("empty block outside the exact polynomial fragment")
            local_vars = dict(variables)
            for item in args[:-1]:
                if item.tag != "def" or item.args[0] is not None:
                    raise Unsupported("only pure local bindings are supported in proofs")
                ann = item.args[-2]
                if ann and ann.value not in ORDERED_TYPES:
                    raise Unsupported("only real, int or rat local bindings")
                local_vars[item.value] = self.expr_branches(
                    item.args[-1], local_vars, context, active
                )
            return self.expr_branches(args[-1], local_vars, context, active)
        if n.tag == "if":
            cond, yes, no = args
            if cond.tag == "true":
                return rec(yes)
            if cond.tag == "false":
                return rec(no)
            pos_dnf = self.prop_to_dnf(cond, variables, context, active, negated=False)
            neg_dnf = self.prop_to_dnf(cond, variables, context, active, negated=True)
            yes_b = rec(yes)
            no_b = rec(no)
            out = []
            for branch_dnf, branch_vals in ((pos_dnf, yes_b), (neg_dnf, no_b)):
                for c_cond in branch_dnf:
                    for b_cond, poly in branch_vals:
                        conds = (*c_cond, *b_cond)
                        if conds and not _claims_consistent(conds):
                            continue
                        out.append((conds, poly))
                        if len(out) > _MAX_CASES:
                            raise Unsupported("case-split limit")
            return out
        if n.tag == "unary" and op in ("+", "-"):
            operand = rec(args[0])
            if op == "+":
                return operand
            return [(c, Polynomial.atom(-1).combine(p, "*")) for c, p in operand]
        if n.tag == "binary" and op in ("+", "-", "*", "/", "^"):
            left_b, right_b = rec(args[0]), rec(args[1])
            if op in ("+", "-", "*"):
                return self._combine_branches(left_b, right_b, lambda a, b: a.combine(b, op))
            if op == "/":

                def div_op(left, right):
                    if any(k for k, _ in right.terms) or not right.constant():
                        raise Obligation(args[1].text.strip() + " != 0")
                    return left.combine(Polynomial.atom(1 / right.constant()), "*")

                return self._combine_branches(left_b, right_b, div_op)

            def pow_op(left, right):
                if any(k for k, _ in right.terms):
                    raise Unsupported("nonconstant exponent")
                exp_val = right.constant()
                if exp_val <= 0:
                    if any(k for k, _ in left.terms) or not left.constant():
                        raise Obligation(args[0].text.strip() + " != 0")
                    if exp_val == 0:
                        return Polynomial.atom(1)
                    if exp_val.denominator != 1 or exp_val < -64:
                        raise Unsupported("only integer powers up to 64")
                    return Polynomial.atom(1 / left.constant()).power(-exp_val)
                return left.power(exp_val)

            return self._combine_branches(left_b, right_b, pow_op)
        if n.tag == "call" and args[0].tag == "name":
            name = args[0].value
            if name == "abs" and not _is_shadowed(name, variables, context):
                pos = [v for v in args[1:] if v.tag != "option"]
                if len(pos) != 1 or len(args) != 2:
                    raise Unsupported("abs expects one argument")
                inner = rec(pos[0])
                out = []
                for conds, poly in inner:
                    if all(not k for k, _ in poly.terms):
                        out.append((conds, Polynomial.atom(abs(poly.constant()))))
                        continue
                    neg_poly = Polynomial.atom(0).combine(poly, "-")
                    c_pos = (*conds, Claim(poly, ">="))
                    c_neg = (*conds, Claim(neg_poly, ">"))
                    if _claims_consistent(c_pos):
                        out.append((c_pos, poly))
                    if _claims_consistent(c_neg):
                        out.append((c_neg, neg_poly))
                    if len(out) > _MAX_CASES:
                        raise Unsupported("case-split limit")
                return out
            if name in ("sum", "product", "mean") and not _is_shadowed(name, variables, context):
                pos = [v for v in args[1:] if v.tag != "option"]
                if len(pos) != 2 or len(args) != 3:
                    raise Unsupported(f"{name} expects a binder and body")
                binder, body = pos
                if binder.tag != "compare" or binder.value != "in" or binder.args[0].tag != "name":
                    raise Unsupported(f"{name} expects an index such as i in 1..4")
                idx_name = binder.args[0].value
                vals = self._range_values(binder.args[1], variables, context, active)
                if not vals:
                    if name == "mean":
                        raise Obligation("nonempty mean range")
                    return [((), Polynomial.atom(0 if name == "sum" else 1))]
                acc = None
                comb_op = "*" if name == "product" else "+"
                for k in vals:
                    term_b = self.expr_branches(
                        body,
                        {**variables, idx_name: [((), Polynomial.atom(Fraction(k)))]},
                        context,
                        active,
                    )
                    acc = (
                        term_b
                        if acc is None
                        else self._combine_branches(acc, term_b, lambda a, b: a.combine(b, comb_op))
                    )
                if name == "mean":
                    scale = Polynomial.atom(Fraction(1, len(vals)))
                    acc = [(c, p.combine(scale, "*")) for c, p in acc]
                return acc
            if name in variables or name not in context:
                raise Unsupported(f"no checked polynomial definition of {name}")
            fn = context[name]
            if not hasattr(fn, "node") or fn.node.tag != "def" or fn.node.args[0] is None:
                raise Unsupported(f"unsupported function {name}")
            if id(fn) in active:
                raise Obligation(f"termination of {name}")
            params, returned, body = fn.node.args
            if any(
                t and t.value not in ORDERED_TYPES for t in [returned, *(p.args[0] for p in params)]
            ):
                raise Unsupported("only real, int or rat polynomial definitions")
            pos = [rec(v) for v in args[1:] if v.tag != "option"]
            kw = {v.value: rec(v.args[0]) for v in args[1:] if v.tag == "option"}
            bound = bind_args([p.value for p in params], pos, kw, n.at)
            self.sources.append(fn.node.text.strip())
            return self.expr_branches(body, bound, fn.env, (*active, id(fn)))
        raise Unsupported("outside the exact polynomial fragment")

    def prop_branches(self, n, variables, context=None, active=(), negated=False):
        """Elaborate a proposition to guarded expression branches [(guard_conds, pure_dnf)]."""
        ctx = self.context if context is None else context
        if n.tag in ("true", "false"):
            holds = (n.tag == "true") != negated
            return [((), [()])] if holds else [((), [])]
        if n.tag == "block":
            if not n.args:
                raise Unsupported("empty block outside the exact polynomial fragment")
            local_vars = dict(variables)
            for item in n.args[:-1]:
                if item.tag != "def" or item.args[0] is not None:
                    raise Unsupported("only pure local bindings are supported in proofs")
                ann = item.args[-2]
                if ann and ann.value not in ORDERED_TYPES:
                    raise Unsupported("only real, int or rat local bindings")
                local_vars[item.value] = self.expr_branches(item.args[-1], local_vars, ctx, active)
            return self.prop_branches(n.args[-1], local_vars, ctx, active, negated)
        if n.tag == "unary" and n.value == "not":
            return self.prop_branches(n.args[0], variables, ctx, active, not negated)
        if n.tag == "binary" and n.value in ("and", "or"):
            eff_or = (n.value == "or") != negated
            lb = self.prop_branches(n.args[0], variables, ctx, active, negated)
            rb = self.prop_branches(n.args[1], variables, ctx, active, negated)
            out = []
            for lc, ld in lb:
                for rc, rd in rb:
                    conds = (*lc, *rc)
                    if conds and not _claims_consistent(conds):
                        continue
                    if eff_or:
                        dnf = ld + rd
                    else:
                        dnf = [(*a, *b) for a in ld for b in rd]
                    if len(dnf) > _MAX_CASES:
                        raise Unsupported("case-split limit")
                    out.append((conds, dnf))
                    if len(out) > _MAX_CASES:
                        raise Unsupported("case-split limit")
            return out
        if n.tag != "compare":
            raise Unsupported("expected a polynomial comparison")
        operand_b = [self.expr_branches(v, variables, ctx, active) for v in n.args]
        ops = n.value.split()
        combos = [((), [])]
        for ob in operand_b:
            next_combos = []
            for c_acc, vals_acc in combos:
                for c_item, poly in ob:
                    conds = (*c_acc, *c_item)
                    if conds and not _claims_consistent(conds):
                        continue
                    next_combos.append((conds, [*vals_acc, poly]))
                    if len(next_combos) > _MAX_CASES:
                        raise Unsupported("case-split limit")
            combos = next_combos
        flip = {"<": ">=", "<=": ">", ">": "<=", ">=": "<", "=": "!=", "!=": "="}
        out = []
        for conds, values in combos:
            claims = []
            for op, x, y in zip(ops, values, values[1:]):
                if negated:
                    op = flip[op]
                if op in ("<", "<="):
                    x, y = y, x
                    op = ">" if op == "<" else ">="
                if op not in (">", ">=", "=", "!="):
                    raise Unsupported("unsupported relation")
                claims.append(Claim(x.combine(y, "-"), op))
            dnf = [(c,) for c in claims] if negated and len(claims) > 1 else [tuple(claims)]
            out.append((conds, dnf))
        return out

    def prop_to_dnf(self, n, variables, context=None, active=(), negated=False):
        branches = self.prop_branches(n, variables, context, active, negated)
        out = []
        for conds, dnf in branches:
            for conj in dnf:
                out.append((*conds, *conj))
                if len(out) > _MAX_CASES:
                    raise Unsupported("case-split limit")
        return out

    def statement(self):
        """Elaborate the original hypotheses and conclusion without using proof steps."""
        params, given, goal, _ = self.node.args
        if any(not p.args[0] or p.args[0].value not in ORDERED_TYPES for p in params):
            raise Unsupported("declare ordered scalar parameters")
        self.param_types = {p.value: p.args[0].value for p in params}
        variables = {p.value: [((), Polynomial.atom(1, (p.value,)))] for p in params}
        self.given_dnf = tuple(self.prop_to_dnf(given, variables)) if given else ((),)
        self.goal_branches = self.prop_branches(goal, variables)
        self.target_dnf = tuple(
            (*conds, *conj) for conds, dnf in self.goal_branches for conj in dnf
        )
        return variables

    def accepts_counterexample(self, assignment):
        return check_counterexample(
            self.param_types, self.given_dnf, self.target_dnf, assignment
        )

    def _int_vars(self):
        return frozenset(name for name, typ in self.param_types.items() if typ == "Int")

    def _verify_branches(self, step_branches, hint, worlds):
        int_vars = self._int_vars()
        for w in worlds:
            w_ok = _claims_consistent(w, int_vars)
            for guard_conds, pure_dnf in step_branches:
                if guard_conds and w_ok and not _claims_consistent((*w, *guard_conds), int_vars):
                    continue
                if not discharge_dnf(pure_dnf, hint, [*w, *guard_conds], int_vars):
                    return False
        return True

    def _extend_worlds(self, step_branches, worlds):
        int_vars = self._int_vars()
        next_worlds = []
        for w in worlds:
            w_ok = _claims_consistent(w, int_vars)
            for guard_conds, pure_dnf in step_branches:
                if guard_conds and w_ok and not _claims_consistent((*w, *guard_conds), int_vars):
                    continue
                for conj in pure_dnf:
                    nw = (*w, *guard_conds, *conj)
                    if not w_ok or _claims_consistent(nw, int_vars):
                        next_worlds.append(nw)
                        if len(next_worlds) > _MAX_CASES:
                            raise Unsupported("case-split limit")
        return next_worlds or worlds

    def check(self):
        _, _, goal, plan = self.node.args
        variables = self.statement()
        worlds = list(self.given_dnf)
        if not plan:
            return "open", [goal.text.strip()]
        for step in plan[:-1]:
            node, hint = step.args
            pending = self.prop_branches(node, variables)
            if not self._verify_branches(pending, hint.text, worlds):
                return "failed", [step.value + " failed: " + node.text.strip(), goal.text.strip()]
            self.hints.append(hint.text)
            worlds = self._extend_worlds(pending, worlds)
        hint = plan[-1].text
        if not self._verify_branches(self.goal_branches, hint, worlds):
            return "failed", [goal.text.strip()]
        self.hints.append(hint)
        return "verified", []

    def report(self):
        _, given, goal, _ = self.node.args
        source_loc = str(self.node.at)
        try:
            status, goals = self.check()
            if self.refute and status in ("open", "failed"):
                cex = find_counterexample(self.param_types, self.given_dnf, self.target_dnf)
                if cex is not None and self.accepts_counterexample(cex):
                    self.counterexample = cex
                    status, goals = "refuted", []
        except Obligation as exc:
            status, goals = "open", [str(exc), goal.text.strip()]
        except Unsupported as exc:
            status, goals = "unsupported", [str(exc), goal.text.strip()]
        payload = (
            VERSION,
            MAPPING,
            TRUSTED,
            sp.__version__,
            tuple(self.sources),
            tuple(self.hints),
            status,
            tuple(goals),
        )
        if self.counterexample is not None:
            cex_key = tuple((k, str(self.counterexample[k])) for k in self.param_types)
            payload += (REFUTATION_VERSION, cex_key)
        digest = sha256(repr(payload).encode()).hexdigest()
        cache_key = (digest, source_loc)
        cached = _REPORT_CACHE.get(cache_key)
        if cached is not None:
            return deepcopy(cached)
        result = {
            "status": status,
            "statement": goal.text.strip(),
            "given": given.text.strip() if given else (),
            "goals": tuple(goals),
            "source": source_loc,
            "checker": VERSION,
            "mapping": MAPPING,
            "sympy": sp.__version__,
            "hints": tuple(self.hints),
            "trusted": TRUSTED,
            "digest": digest,
        }
        if self.counterexample is not None:
            result["counterexample"] = {
                k: scalar(sp.Rational(v.numerator, v.denominator))
                for k, v in self.counterexample.items()
            }
            result["evidence"] = "checked_counterexample"
            result["counterexampleChecker"] = REFUTATION_VERSION
        if len(_REPORT_CACHE) >= _CACHE_MAX:
            _REPORT_CACHE.clear()
        _REPORT_CACHE[cache_key] = result
        return deepcopy(result)


def verify(value, at, refute=False):
    if not hasattr(value, "node") or value.node.tag != "theorem":
        raise FormaError(at, "E_TYPE", "verify expects a theorem.")
    return Kernel(value.node, value.env, refute=refute).report()


@dataclass
class Definition:
    node: object
    env: dict


def verify_program(program, refute=False):
    """Collect definitions, never executing imports, initializers or other effects."""
    context, reports = {}, {}
    for n in program.nodes:
        if n.tag == "def":
            fn = Definition(n, dict(context))
            fn.env[n.value] = fn
            context[n.value] = fn
        if n.tag == "theorem":
            reports[n.value] = Kernel(n, context, refute=refute).report()
    return reports
