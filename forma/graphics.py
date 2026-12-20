"""Pure figure descriptions and an optional headless Matplotlib renderer."""

from dataclasses import dataclass, replace
from itertools import pairwise
from math import ceil, floor, isfinite
from pathlib import Path

import sympy as sp

from .syntax import FormaError
from .values import Scalar, fmt, integer, show, term

THEMES = ("paper", "minimal", "classic", "matlab")
_MAX_CHUNKS = 256


@dataclass(frozen=True)
class Table:
    columns: dict


@dataclass(frozen=True)
class Layer:
    name: str
    options: dict
    arg: object = None


@dataclass(frozen=True)
class Figure:
    kind: str
    data: object
    domains: tuple
    options: dict
    layers: tuple = ()

    def add_layer(self, layer, at):
        if self.kind in ("mesh", "image", "network"):
            raise FormaError(at, "E_TYPE", "Plot layers require a chart.")
        if not isinstance(layer, Layer):
            raise FormaError(at, "E_TYPE", "Append a geometry, mapping or style to a plot.")
        for previous in self.layers:
            if previous.name == layer.name == "facet":
                raise FormaError(at, "E_ARG", "Use one facet per plot.")
            if (
                previous.name == layer.name == "scale"
                and previous.options.keys() & layer.options.keys()
            ):
                raise FormaError(at, "E_ARG", "Use one scale per axis.")
        if layer.name == "facet" or layer.name == "band":
            if self.kind != "table":
                raise FormaError(at, "E_TYPE", "This layer needs a table.")
            for col in [layer.arg] if layer.name == "facet" else layer.options.values():
                self.column(col, at)
        if layer.name == "scale" and any(
            v not in ("linear", "log") for v in layer.options.values()
        ):
            raise FormaError(at, "E_UNSUPPORTED", "Available scales are linear and log.")
        if layer.name == "theme" and layer.arg not in THEMES:
            raise FormaError(at, "E_UNSUPPORTED", f"Available themes are {', '.join(THEMES)}.")
        if layer.name == "theme" and layer.arg == "matlab" and self.kind != "surface":
            raise FormaError(at, "E_TYPE", 'The "matlab" theme requires a surface.')
        return replace(self, layers=(*self.layers, layer))

    def column(self, name, at):
        if name not in self.data.columns:
            raise FormaError(at, "E_NAME", f"No table column named {name}.")
        return self.data.columns[name]


def plot(engine, name, pos, kw, at, env):
    data = engine.eval(pos[0], env)
    opts = {k: engine.eval(v, env) for k, v in kw.items()}
    if isinstance(data, Table):
        if name != "plot" or len(pos) != 1 or "x" not in opts:
            raise FormaError(
                at, "E_ARG", "A table plot needs x and y mappings (or x for histogram)."
            )
        fig = Figure("table", data, (), opts)
        fig.column(opts["x"], at)
        if "y" in opts:
            fig.column(opts["y"], at)
        color = opts.get("color")
        if isinstance(color, Layer) and color.name == "col":
            fig.column(color.arg, at)
        elif "color" in opts and not isinstance(color, str):
            raise FormaError(at, "E_TYPE", "Use a color string or a column mapping.")
        return fig
    if len(pos) < 2 or (opts.keys() - {"color"}):
        raise FormaError(at, "E_ARG", "Supply a variable and interval for a formula plot.")
    if "color" in opts and not isinstance(opts["color"], str):
        raise FormaError(at, "E_TYPE", "Formula plot color must be a constant color string.")
    domains = tuple(engine.domain(p, env) for p in pos[1:])
    series = data if isinstance(data, tuple) else (data,)
    if name == "parametric" and len(series) != 2 or len(domains) == 2 and len(series) != 1:
        raise FormaError(at, "E_SHAPE", "Wrong number of components for this plot.")
    if not series or not all(isinstance(x, Scalar) for x in series):
        raise FormaError(at, "E_TYPE", "Plot scalar expressions or a vector of expressions.")
    return Figure(name, series, domains, opts)


def graphic(engine, name, args, kw, at):
    if name == "networkDiagram":
        from .architecture import diagram

        return diagram(engine, args[0], kw, at)
    if name == "beveledMesh":
        from .facets import mesh

        return mesh(*args, kw, at)
    if name == "histogram" and integer(kw.get("bins", 10), at) < 1:
        raise FormaError(at, "E_ARG", "A histogram needs a positive number of bins.")
    if name == "table":
        if (
            not kw
            or any(not isinstance(v, tuple) for v in kw.values())
            or len({len(v) for v in kw.values()}) != 1
        ):
            raise FormaError(at, "E_SHAPE", "A table needs equal-length vector columns.")
        return Table(kw)
    if name not in ("display", "save", "show"):
        return Layer(name, kw, args[0] if args else None)
    fig = args[0]
    if not isinstance(fig, Figure):
        raise FormaError(at, "E_TYPE", "Expected a figure.")
    size = [integer(kw.get(k, d), at) for k, d in (("width", 860), ("height", 480))]
    if fig.kind == "network":
        w, h = fig.data.size
        if "width" not in kw:
            size[0] = min(8192, max(100, round(w * (300 if name == "save" else 180) / 72)))
        if "height" not in kw:
            size[1] = min(8192, max(100, round(size[0] * h / w)))
    if min(size) < 100 or max(size) > 8192:
        raise FormaError(at, "E_ARG", "Use dimensions between 100 and 8192 pixels.")
    if name == "show":
        from .preview import preview

        return preview(engine.session, fig, kw.get("target", "auto"), size, at)
    if name == "save":
        if not isinstance(args[1], str):
            raise FormaError(at, "E_ARG", "Supply an output filename.")
        path = Path(args[1])
    else:
        engine.session.output_dir.mkdir(parents=True, exist_ok=True)
        while True:
            engine.session.figure_count += 1
            path = engine.session.output_dir / f"forma-{engine.session.figure_count}.svg"
            if not path.exists():
                break
    if path.suffix.lower() not in (".svg", ".png", ".pdf"):
        raise FormaError(at, "E_ARG", "Choose SVG, PNG or PDF output.")
    try:
        summary = render(fig, path, size, at)
    except ImportError as exc:
        raise FormaError(at, "E_UNSUPPORTED", "Install the plots extra for rendering.") from exc
    if name == "display":
        engine.session.display_figure(path, summary)
    return None


def _as_intervals(domain_set):
    """Extract sorted nondegenerate sp.Interval pieces, or None if unisolated sets remain."""
    if domain_set is sp.EmptySet:
        return []
    if isinstance(domain_set, sp.Interval):
        return [domain_set] if domain_set.start < domain_set.end else []
    if isinstance(domain_set, sp.FiniteSet):
        return []
    if isinstance(domain_set, sp.Union):
        out = []
        for arg in domain_set.args:
            if isinstance(arg, sp.Interval):
                if arg.start < arg.end:
                    out.append(arg)
            elif isinstance(arg, sp.FiniteSet):
                continue
            else:
                return None
        out.sort(key=lambda iv: (float(iv.start), float(iv.end)))
        return out
    return None


def _split_chunk_at_points(chunk, points, *, open_holes=True, left_closed=True):
    """Split an Interval at sorted interior points."""
    pts = [p for p in points if (p > chunk.start) is sp.true and (p < chunk.end) is sp.true]
    if not pts:
        if open_holes:
            lo_open = chunk.left_open or any(sp.simplify(p - chunk.start) == 0 for p in points)
            hi_open = chunk.right_open or any(sp.simplify(p - chunk.end) == 0 for p in points)
            return [sp.Interval(chunk.start, chunk.end, lo_open, hi_open)]
        return [chunk]
    pts.sort(key=float)
    bounds = [chunk.start, *pts, chunk.end]
    out = []
    for idx, (a, b) in enumerate(pairwise(bounds)):
        if open_holes:
            lo_open = (
                chunk.left_open or any(sp.simplify(p - chunk.start) == 0 for p in points)
                if idx == 0
                else True
            )
            hi_open = (
                chunk.right_open or any(sp.simplify(p - chunk.end) == 0 for p in points)
                if idx == len(bounds) - 2
                else True
            )
        else:
            lo_hit = any(sp.simplify(p - chunk.start) == 0 for p in points)
            hi_hit = any(sp.simplify(p - chunk.end) == 0 for p in points)
            lo_open = (chunk.left_open or (lo_hit and not left_closed)) if idx == 0 else not left_closed
            hi_open = (
                (chunk.right_open or (hi_hit and left_closed))
                if idx == len(bounds) - 2
                else left_closed
            )
        out.append(sp.Interval(a, b, lo_open, hi_open))
    return out


def _subtract_chunks(chunks, removed):
    """Subtract a list of intervals from chunks without merging distinct chunks."""
    if not removed:
        return list(chunks)
    rem_union = sp.Union(*removed)
    out = []
    for chunk in chunks:
        diff = _as_intervals(chunk - rem_union)
        if diff is None:
            raise NotImplementedError
        out.extend(diff)
    return out


def _eval_rel_at(guard, x, pt):
    sub = guard.subs(x, pt)
    if sub is sp.true:
        return True
    if sub is sp.false:
        return False
    lhs = float(guard.lhs.subs(x, pt).evalf())
    rhs = float(guard.rhs.subs(x, pt).evalf())
    if not (isfinite(lhs) and isfinite(rhs)):
        return False
    if isinstance(guard, sp.GreaterThan):
        return lhs >= rhs
    if isinstance(guard, sp.StrictGreaterThan):
        return lhs > rhs
    if isinstance(guard, sp.LessThan):
        return lhs <= rhs
    if isinstance(guard, sp.StrictLessThan):
        return lhs < rhs
    if isinstance(guard, sp.Equality):
        return lhs == rhs
    if isinstance(guard, sp.Unequality):
        return lhs != rhs
    return False


def _apply_guard_chunks(guard, x, chunks):
    """Intersect a 1D guard with a list of finite Interval chunks, preserving finite pole splits."""
    if guard is sp.true:
        return list(chunks)
    if guard is sp.false or not chunks:
        return []
    if isinstance(guard, sp.And):
        cur = list(chunks)
        for arg in guard.args:
            cur = _apply_guard_chunks(arg, x, cur)
        return cur
    if isinstance(guard, sp.Or):
        out = []
        for chunk in chunks:
            pieces = []
            for arg in guard.args:
                pieces.extend(_apply_guard_chunks(arg, x, [chunk]))
            if pieces:
                merged = _as_intervals(sp.Union(*pieces))
                if merged is None:
                    raise NotImplementedError
                out.extend(merged)
        return out
    if isinstance(guard, sp.Not):
        inner = _apply_guard_chunks(guard.args[0], x, chunks)
        return _subtract_chunks(chunks, inner)
    if isinstance(guard, sp.Unequality):
        out = []
        for chunk in chunks:
            holes = sp.solveset(guard.lhs - guard.rhs, x, chunk)
            if holes is sp.EmptySet:
                out.append(chunk)
            elif isinstance(holes, sp.FiniteSet):
                if len(holes) > _MAX_CHUNKS:
                    raise NotImplementedError
                out.extend(_split_chunk_at_points(chunk, list(holes), open_holes=True))
            else:
                raise NotImplementedError
            if len(out) > _MAX_CHUNKS:
                raise NotImplementedError
        return out
    if isinstance(
        guard,
        (sp.Equality, sp.LessThan, sp.StrictLessThan, sp.GreaterThan, sp.StrictGreaterThan),
    ):
        out = []
        for chunk in chunks:
            try:
                inter = _as_intervals(chunk.intersect(guard.as_set()))
                if inter is None:
                    raise NotImplementedError
                out.extend(inter)
                continue
            except NotImplementedError:
                pass
            if isinstance(guard, sp.Equality):
                raise NotImplementedError
            zeros = sp.solveset(guard.lhs - guard.rhs, x, chunk)
            if zeros is not sp.EmptySet and not (
                isinstance(zeros, sp.FiniteSet) and len(zeros) <= _MAX_CHUNKS
            ):
                raise NotImplementedError
            pts = [] if zeros is sp.EmptySet else list(zeros)
            sub_chunks = _split_chunk_at_points(chunk, pts, open_holes=True)
            inclusive = isinstance(guard, (sp.LessThan, sp.GreaterThan))
            for sub in sub_chunks:
                mid = (sub.start + sub.end) / 2
                if _eval_rel_at(guard, x, mid):
                    lo_open = sub.left_open if not inclusive else (
                        chunk.left_open if sub.start == chunk.start else False
                    )
                    hi_open = sub.right_open if not inclusive else (
                        chunk.right_open if sub.end == chunk.end else False
                    )
                    out.append(sp.Interval(sub.start, sub.end, lo_open, hi_open))
            if len(out) > _MAX_CHUNKS:
                raise NotImplementedError
        return out
    raise NotImplementedError


def _split_expr_chunks(expr, x, chunks):
    """Partition finite Interval chunks across Piecewise branches, floor/ceil steps and poles."""
    if not chunks:
        return []
    if expr.has(sp.Piecewise):
        pw = next(iter(expr.atoms(sp.Piecewise)))
        out = []
        for chunk in chunks:
            rem = [chunk]
            for branch_expr, branch_cond in pw.args:
                if not rem:
                    break
                branch_dom = (
                    rem
                    if branch_cond in (True, sp.true)
                    else _apply_guard_chunks(branch_cond, x, rem)
                )
                if branch_dom:
                    out.extend(_split_expr_chunks(expr.xreplace({pw: branch_expr}), x, branch_dom))
                    rem = _subtract_chunks(rem, branch_dom)
                if len(out) > _MAX_CHUNKS:
                    raise NotImplementedError
        out.sort(key=lambda iv: (float(iv.start), float(iv.end)))
        return out
    if expr.has(sp.floor, sp.ceiling):
        step_fn = next(iter(expr.atoms(sp.floor, sp.ceiling)))
        arg = step_fn.args[0]
        a = sp.simplify(arg.diff(x))
        b = sp.simplify(arg - a * x)
        if a.has(x) or b.has(x) or a.is_real is not True or b.is_real is not True or a == 0:
            raise NotImplementedError
        is_floor = isinstance(step_fn, sp.floor)
        left_closed = is_floor if (a > 0) is sp.true else not is_floor
        out = []
        for chunk in chunks:
            v_lo = float((a * chunk.start + b).evalf())
            v_hi = float((a * chunk.end + b).evalf())
            if not (isfinite(v_lo) and isfinite(v_hi)):
                raise NotImplementedError
            k_min = floor(min(v_lo, v_hi)) - 1
            k_max = ceil(max(v_lo, v_hi)) + 1
            if k_max - k_min > _MAX_CHUNKS:
                raise NotImplementedError
            pts = [sp.simplify((sp.Integer(k) - b) / a) for k in range(k_min, k_max + 1)]
            sub_chunks = _split_chunk_at_points(
                chunk, pts, open_holes=False, left_closed=left_closed
            )
            for sub in sub_chunks:
                mid = (sub.start + sub.end) / 2
                const_val = sp.simplify(step_fn.subs(x, mid))
                if not const_val.is_Integer:
                    raise NotImplementedError
                out.extend(_split_expr_chunks(expr.xreplace({step_fn: const_val}), x, [sub]))
                if len(out) > _MAX_CHUNKS:
                    raise NotImplementedError
        out.sort(key=lambda iv: (float(iv.start), float(iv.end)))
        return out
    for lg in expr.atoms(sp.log):
        arg = lg.args[0]
        if arg.has(sp.sin, sp.cos, sp.tan, sp.cot, sp.sec, sp.csc):
            sub = _split_expr_chunks(arg, x, chunks)
            sub = _apply_guard_chunks(arg > 0, x, sub)
            if sp.fraction(expr)[1].has(lg):
                sub = _apply_guard_chunks(sp.Ne(arg, 1), x, sub)
            return _split_expr_chunks(expr.xreplace({lg: sp.S.One}), x, sub)
    for pw_node in expr.atoms(sp.Pow):
        base, exp = pw_node.args
        if (
            isinstance(exp, sp.Rational)
            and exp.q % 2 == 0
            and base.has(sp.sin, sp.cos, sp.tan, sp.cot, sp.sec, sp.csc)
        ):
            sub = _split_expr_chunks(base, x, chunks)
            sub = _apply_guard_chunks(base > 0 if exp < 0 else base >= 0, x, sub)
            if sp.fraction(expr)[1].has(pw_node):
                sub = _apply_guard_chunks(sp.Ne(base, 0), x, sub)
            return _split_expr_chunks(expr.xreplace({pw_node: sp.S.One}), x, sub)
    out = []
    for chunk in chunks:
        dom = sp.calculus.util.continuous_domain(expr, x, chunk)
        pieces = _as_intervals(dom)
        if pieces is None:
            raise NotImplementedError
        out.extend(pieces)
        if len(out) > _MAX_CHUNKS:
            raise NotImplementedError
    out.sort(key=lambda iv: (float(iv.start), float(iv.end)))
    return out


def segments(values, x, interval, at, parametric=False):
    """Partition at exclusions first. Midpoint refinement never reconnects separate paths."""
    full_interval = sp.Interval(interval.lo, interval.hi)
    chunks = [full_interval]
    for v in values:
        if v.term.free_symbols - {x}:
            raise FormaError(at, "E_ARG", "Supply values for the other plot parameters.")
        try:
            chunks = _split_expr_chunks(v.term, x, chunks)
            for guard in v.guards:
                if guard.free_symbols - {x}:
                    raise FormaError(at, "E_ARG", "Unresolved plot condition.")
                chunks = _apply_guard_chunks(guard, x, chunks)
        except NotImplementedError as exc:
            raise FormaError(
                at, "E_UNSUPPORTED", "Cannot isolate the curve's discontinuities."
            ) from exc
    funcs = [sp.lambdify(x, v.term, "math", dummify=True) for v in values]
    gaps = int(len(chunks) != 1 or chunks[0] != full_interval)
    paths = []

    def sample(t):
        try:
            point = tuple(float(f(t)) for f in funcs)
            if all(map(isfinite, point)):
                return point if parametric else (t, point[0])
        except (ValueError, TypeError, ArithmeticError):
            pass
        return None

    def interior(a, b, pa, pb, depth):
        mid = (a + b) / 2
        pm = sample(mid)
        if pm is None:
            yield None
        elif (
            pa
            and pb
            and any(abs((l + r) / 2 - m) > 0.001 * max(1, abs(m)) for l, r, m in zip(pa, pb, pm))
        ):
            # A vertical tangent at a valid endpoint (e.g. sqrt at 0)
            # needs extra bisections only along the edge of the interval.
            if depth < 6 or (depth < 12 and (a == low or b == high)):
                yield from interior(a, mid, pa, pm, depth + 1)
                yield pm
                yield from interior(mid, b, pm, pb, depth + 1)
            else:
                # Let the path builder count the unresolved interval and break the line.
                yield None

    for chunk in chunks:
        if chunk is sp.EmptySet:
            continue
        if not isinstance(chunk, sp.Interval):
            raise FormaError(
                at, "E_UNSUPPORTED", "Need nondegenerate intervals for line rendering."
            )
        low, high = float(chunk.start), float(chunk.end)
        margin = (high - low) / 400
        if chunk.left_open:
            low += margin
        if chunk.right_open:
            high -= margin
        prev, point = low, sample(low)
        samples = [point]
        for i in range(1, 97):
            t = low + (high - low) * i / 96
            q = sample(t)
            samples.extend(interior(prev, t, point, q, 0))
            samples.append(q)
            prev, point = t, q
        path = []
        for q in samples:
            if q is None:
                gaps += 1
                if path:
                    paths.append(path)
                    path = []
            else:
                path.append(q)
        if path:
            paths.append(path)
    return paths, gaps


def _guard_mask(guard, x_sym, y_sym, xs, ys, np, at, ix=None, iy=None):
    """Evaluate a 2D scalar guard expression to a boolean numpy mask over (xs, ys)."""
    if guard is sp.true:
        return np.ones(xs.shape, dtype=bool)
    if guard is sp.false:
        return np.zeros(xs.shape, dtype=bool)
    if isinstance(guard, sp.Implies):
        # A branch's domain restriction only applies where that branch is active.
        cond, required = guard.args
        active = _guard_mask(cond, x_sym, y_sym, xs, ys, np, at, ix=ix, iy=iy)
        return ~active | _guard_mask(required, x_sym, y_sym, xs, ys, np, at, ix=ix, iy=iy)
    if isinstance(guard, sp.And):
        mask = np.ones(xs.shape, dtype=bool)
        for arg in guard.args:
            mask &= _guard_mask(arg, x_sym, y_sym, xs, ys, np, at, ix=ix, iy=iy)
        return mask
    if isinstance(guard, sp.Or):
        mask = np.zeros(xs.shape, dtype=bool)
        for arg in guard.args:
            mask |= _guard_mask(arg, x_sym, y_sym, xs, ys, np, at, ix=ix, iy=iy)
        return mask
    if isinstance(guard, sp.Not):
        return ~_guard_mask(guard.args[0], x_sym, y_sym, xs, ys, np, at, ix=ix, iy=iy)
    if isinstance(
        guard,
        (
            sp.Equality,
            sp.Unequality,
            sp.GreaterThan,
            sp.StrictGreaterThan,
            sp.LessThan,
            sp.StrictLessThan,
        ),
    ):
        lhs_f = sp.lambdify((x_sym, y_sym), guard.lhs, "numpy", dummify=True)
        rhs_f = sp.lambdify((x_sym, y_sym), guard.rhs, "numpy", dummify=True)
        with np.errstate(all="ignore"):
            left = np.broadcast_to(np.asarray(lhs_f(xs, ys)), xs.shape)
            right = np.broadcast_to(np.asarray(rhs_f(xs, ys)), xs.shape)
            finite = np.isfinite(left) & np.isfinite(right)
            finite &= np.isreal(left) & np.isreal(right)
            left, right = np.real(left), np.real(right)
            if isinstance(guard, sp.Unequality):
                mask = finite & (left != right)
                if ix is not None and guard.free_symbols == {x_sym}:
                    try:
                        holes = sp.solveset(guard.lhs - guard.rhs, x_sym, sp.Interval(ix.lo, ix.hi))
                    except (NotImplementedError, ValueError):
                        holes = None
                    if isinstance(holes, sp.FiniteSet) and len(holes) <= _MAX_CHUNKS:
                        for h in holes:
                            mask &= xs != float(h)
                elif iy is not None and guard.free_symbols == {y_sym}:
                    try:
                        holes = sp.solveset(guard.lhs - guard.rhs, y_sym, sp.Interval(iy.lo, iy.hi))
                    except (NotImplementedError, ValueError):
                        holes = None
                    if isinstance(holes, sp.FiniteSet) and len(holes) <= _MAX_CHUNKS:
                        for h in holes:
                            mask &= ys != float(h)
                return mask
            if isinstance(guard, sp.Equality):
                return finite & (left == right)
            if isinstance(guard, sp.GreaterThan):
                return finite & (left >= right)
            if isinstance(guard, sp.StrictGreaterThan):
                return finite & (left > right)
            if isinstance(guard, sp.LessThan):
                return finite & (left <= right)
            if isinstance(guard, sp.StrictLessThan):
                return finite & (left < right)
    raise FormaError(at, "E_UNSUPPORTED", "Cannot evaluate 2D field guard condition.")


def _field_axis(symbol, domain, guards, np, count=101):
    """Include the origin and explicit one-variable exclusions even between grid points."""
    lo, hi = float(domain.lo), float(domain.hi)
    axis = np.linspace(lo, hi, count)
    extra = [0.0] if lo < 0 < hi else []
    for guard in guards:
        if isinstance(guard, sp.Unequality) and guard.free_symbols == {symbol}:
            try:
                holes = sp.solveset(
                    guard.lhs - guard.rhs, symbol, sp.Interval(domain.lo, domain.hi)
                )
            except NotImplementedError:
                continue
            if isinstance(holes, sp.FiniteSet):
                extra.extend(float(v) for v in holes)
    return np.unique(np.append(axis, extra)) if extra else axis


PALETTE = ("#006c73", "#b14a21", "#6843a3", "#194d93", "#a52b5f")


def geometries(fig):
    return [
        layer
        for layer in fig.layers
        if layer.name in ("points", "line", "band", "bars", "histogram")
    ]


def draw(ax, x, y, geoms, label, color, at, fig=None, indices=None):
    for layer in geoms:
        opts = {
            k: float(term(v, at)) if isinstance(v, Scalar) else v for k, v in layer.options.items()
        }
        if layer.name == "line":
            ax.plot(x, y, color=color, label=label, linewidth=opts.get("width", 2))
        elif layer.name == "points":
            ax.scatter(x, y, color=color, label=label, s=opts.get("size", 4) ** 2, zorder=3)
        elif layer.name == "bars":
            ax.bar(x, y, color=color, label=label)
        elif layer.name == "histogram":
            values = x if y is None else y
            ax.hist(values, bins=int(opts.get("bins", 10)), color=color, label=label, alpha=0.85)
        elif layer.name == "band":
            bands = [
                [float(term(fig.column(opts[k], at)[i], at)) for i in indices]
                for k in ("low", "high")
            ]
            ax.fill_between(x, *bands, color=color, label=label, alpha=0.25)
        label = None


def _style_axes(ax, theme):
    ax.set_axisbelow(True)
    if theme == "minimal":
        ax.grid(True, color="#e6ecef", linewidth=0.6)
        ax.spines[["top", "right", "bottom", "left"]].set_visible(False)
        ax.tick_params(colors="#334b59", length=0)
    elif theme == "classic":
        ax.grid(True, color="#cfd8dc", linewidth=0.6, linestyle="--")
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_color("#263238")
        ax.tick_params(colors="#263238")
    else:
        ax.grid(True, color="#dde6ea", linewidth=0.75)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["bottom", "left"]].set_color("#81949d")
        ax.tick_params(colors="#334b59")


def render(fig, path, size, at):
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure as Canvas

    if fig.kind == "network":
        from .network_plot import render_network

        return render_network(fig.data, path, size)
    if fig.kind == "mesh":
        from .facets import draw as draw_mesh

        return draw_mesh(fig, path, size, at)
    if fig.kind == "image":
        canvas = Canvas(figsize=(size[0] / 100, size[1] / 100), dpi=100)
        FigureCanvasAgg(canvas)
        ax = canvas.add_axes((0, 0, 1, 1))
        ax.imshow(fig.data, cmap="gray", vmin=0, vmax=255)
        ax.set_axis_off()
        canvas.savefig(path)
        return f"Image {fig.data.width} x {fig.data.height}"

    labels, scale, facet, theme = {}, {}, None, "paper"
    for layer in fig.layers:
        if layer.name == "labels":
            labels.update(layer.options)
        if layer.name == "scale":
            scale.update(layer.options)
        if layer.name == "facet":
            facet = layer.arg
        if layer.name == "theme":
            theme = layer.arg
    groups = [None] if not facet else list(dict.fromkeys(fig.column(facet, at)))
    if not groups:
        raise FormaError(at, "E_DOMAIN", "There are no observations to facet.")
    lit = theme == "matlab"
    canvas = Canvas(
        figsize=(size[0] / 100, size[1] / 100), dpi=100, layout="none" if lit else "constrained"
    )
    if lit and "log" in scale.values():
        raise FormaError(at, "E_UNSUPPORTED", "The MATLAB surface theme requires linear axes.")
    if lit:
        canvas.set_facecolor("black")
    FigureCanvasAgg(canvas)
    title = labels.get("title")
    if title:
        canvas.suptitle(title, fontsize=16, weight="bold", color="white" if lit else "#182c3a")
    gaps = 0
    series = []
    for j, group in enumerate(groups):
        if lit:
            ax = canvas.add_axes([0, 0, 1, 1 - 36 / size[1] if title else 1])
        else:
            ax = canvas.add_subplot(
                1, len(groups), j + 1, projection="3d" if fig.kind == "surface" else None
            )
        if group is not None:
            ax.set_title(f"{facet} = {show(group)}", loc="left", weight="bold")
        geoms = geometries(fig)
        if fig.kind == "table":
            xlabel = fig.options["x"]
            has_y = "y" in fig.options
            if not has_y and (not geoms or any(g.name != "histogram" for g in geoms)):
                raise FormaError(at, "E_ARG", "A table plot needs x and y mappings.")
            ylabel = fig.options["y"] if has_y else "count"
            xs = fig.column(xlabel, at)
            ys = fig.column(ylabel, at) if has_y else None
            colors = fig.options.get("color")
            mapping = isinstance(colors, Layer)
            keys = fig.column(colors.arg, at) if mapping else [None] * len(xs)
            for i, key in enumerate(dict.fromkeys(keys)):
                ids = [
                    k
                    for k, v in enumerate(keys)
                    if v == key and (not facet or fig.column(facet, at)[k] == group)
                ]
                if not ids:
                    continue
                label = show(key) if mapping else (ylabel if has_y else xlabel)
                series.append(label)
                color = PALETTE[i % len(PALETTE)] if mapping or not colors else colors
                x_vals = [
                    float(term(xs[k], at)) if isinstance(xs[k], Scalar) else xs[k] for k in ids
                ]
                y_vals = (
                    [float(term(ys[k], at)) if isinstance(ys[k], Scalar) else ys[k] for k in ids]
                    if has_y
                    else None
                )
                draw(ax, x_vals, y_vals, geoms or [Layer("points", {})], label, color, at, fig, ids)
            if mapping and colors.arg != facet:
                ax.legend(frameon=False)
        elif len(fig.domains) == 2:
            import numpy as np

            (x, ix), (y, iy) = fig.domains
            xlabel, ylabel = show(x), show(y)
            datum = fig.data[0]
            if datum.term.free_symbols - {x.term, y.term}:
                raise FormaError(at, "E_ARG", "Supply values for the other plot parameters.")
            for guard in datum.guards:
                if guard.free_symbols - {x.term, y.term}:
                    raise FormaError(at, "E_ARG", "Unresolved plot condition.")
            count = 201 if lit else 101
            xs, ys = np.meshgrid(
                _field_axis(x.term, ix, datum.guards, np, count),
                _field_axis(y.term, iy, datum.guards, np, count),
            )
            valid = np.ones(xs.shape, dtype=bool)
            for guard in datum.guards:
                valid &= _guard_mask(guard, x.term, y.term, xs, ys, np, at, ix=ix, iy=iy)
            f = sp.lambdify((x.term, y.term), datum.term, "numpy", dummify=True)
            with np.errstate(all="ignore"):
                raw = np.broadcast_to(np.asarray(f(xs, ys)), xs.shape)
                if np.iscomplexobj(raw):
                    valid &= np.isreal(raw)
                    z = np.real(raw).astype(float, copy=True)
                else:
                    z = raw.astype(float, copy=True)
            valid &= np.isfinite(z)
            omitted = int(z.size - np.count_nonzero(valid))
            if omitted == z.size:
                raise FormaError(at, "E_DOMAIN", "No valid samples in the plotted field.")
            gaps += omitted
            z = np.where(valid, z, np.nan)
            if lit:
                from .lighting import draw_surface

                draw_surface(ax, xs, ys, z, at)
                xlabel, ylabel = labels.get("x", xlabel), labels.get("y", ylabel)
                series.append("MATLAB surface")
                continue
            draw_field = {
                "heatmap": ax.pcolormesh,
                "contour": ax.contour,
                "surface": getattr(ax, "plot_surface", None),
            }
            payload = z if fig.kind == "surface" else np.ma.masked_invalid(z)
            field = draw_field[fig.kind](xs, ys, payload, cmap="viridis")
            canvas.colorbar(field, ax=ax, shrink=0.8)
            series.append(show(datum))
        else:
            x, domain = fig.domains[0]
            param = fig.kind == "parametric"
            xlabel, ylabel = ("x", "y") if param else (show(x), "f(" + show(x) + ")")
            fixed_color = fig.options.get("color")
            any_paths = False
            for i, values in enumerate([fig.data] if param else [(v,) for v in fig.data]):
                paths, omitted = segments(values, x.term, domain, at, param)
                gaps += omitted
                label = ", ".join(fmt(v.term) for v in values)
                series.append(label)
                color = fixed_color or PALETTE[i % len(PALETTE)]
                for path_data in paths:
                    if len(path_data) < 2 and all(g.name == "line" for g in geoms):
                        continue
                    any_paths = True
                    draw(
                        ax,
                        *zip(*path_data),
                        geoms or [Layer("line", {})],
                        label,
                        color,
                        at,
                    )
                    label = None
            if any_paths:
                ax.legend(frameon=False)
        xlabel, ylabel = labels.get("x", xlabel), labels.get("y", ylabel)
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        for axis, kind in scale.items():
            if kind == "log" and getattr(ax.dataLim, axis + "min") <= 0:
                raise FormaError(at, "E_DOMAIN", "A logarithmic scale requires positive values.")
            getattr(ax, "set_" + axis + "scale")(kind)
        _style_axes(ax, theme)
    summary = f"{xlabel} / {ylabel}, series {', '.join(series)}, gaps {gaps}"
    with mpl.rc_context({"svg.fonttype": "none", "svg.hashsalt": "forma", "text.usetex": False}):
        canvas.savefig(path, metadata={"Title": title or summary})
    return summary
