"""Reactive notebook session with static dependency tracking, invalidation, and figure display."""

from dataclasses import dataclass
from pathlib import Path

from .checker import Scope
from .compiler import Compiler
from .graphics import Figure, graphic
from .library import REDUCTIONS
from .runtime import Engine, Session
from .syntax import FormaError, Node, parse
from .types import ARRAY_RANK, PRIMITIVES
from .values import show


def _parameters(params, bound, out):
    local = set(bound)
    for param in params:
        _collect_free_names(param.args[0], local, out)
        local.add(param.value)
    return local


def _collect_free_names(node, bound, out):
    """Walk expressions before evaluation, respecting each lexical binder."""
    if not isinstance(node, Node):
        return
    tag, args, name = node.tag, node.args, node.value
    if tag in ("name", "update") and name not in bound:
        out.add(name)
    if tag == "type":
        # Record types and named dimensions resolve in the surrounding scope.
        if (
            name not in (*PRIMITIVES, *ARRAY_RANK, "Seq", "Set", "Approx", "Function")
            and name not in bound
        ):
            out.add(name)
        for part in args:
            _collect_free_names(part, bound, out)
        return
    if tag == "block":
        local = set(bound)
        for stmt in args:
            _collect_stmt_refs(stmt, local, out)
        return
    if tag in ("for", "collect"):
        binder, body = args if tag == "for" else args[::-1]
        _collect_free_names(binder.args[0], bound, out)
        _collect_free_names(body, bound | {binder.value}, out)
        return
    if tag in ("def", "fn", "proc", "model", "unknown") and args[0] is not None:
        local = _parameters(args[0], bound, out)
        _collect_free_names(args[1], local, out)
        if tag != "unknown":
            _collect_free_names(args[2], local | {name}, out)
        return
    if tag == "record":
        _parameters(args, bound, out)
        return
    if tag in ("decision", "constraint", "minimize", "maximize"):
        indices, expr = args
        local = _parameters(indices, bound, out)
        _collect_free_names(expr, local, out)
        return
    if tag == "theorem":
        params, given, claim, steps = args
        local = _parameters(params, bound, out)
        _collect_free_names(given, local, out)
        _collect_free_names(claim, local, out)
        for step in steps[:-1]:
            _collect_free_names(step.args[0], local, out)
            local.add(step.value)
        return
    if tag == "call" and len(args) == 3:
        callee, first, body = args
        if (
            callee.tag == "name"
            and callee.value in REDUCTIONS
            and first.tag == "compare"
            and first.value == "in"
            and first.args[0].tag == "name"
        ):
            _collect_free_names(callee, bound, out)
            _collect_free_names(first.args[1], bound, out)
            _collect_free_names(body, bound | {first.args[0].value}, out)
            return
    for arg in args:
        _collect_free_names(arg, bound, out)


def _collect_stmt_refs(stmt, local, out):
    """Only later statements see a new value binding."""
    if stmt.tag == "symbol":
        local.update(_parameters(stmt.args, local, out))
        return
    _collect_free_names(stmt, local, out)
    if stmt.tag in (
        "def",
        "proc",
        "var",
        "decision",
        "unknown",
        "import",
        "record",
        "model",
        "theorem",
    ):
        local.add(stmt.value)


def analyze_cell(source, file="<cell>", *, previous_defines=frozenset()):
    """Return (defines, uses) for a cell source string without executing it."""
    try:
        nodes = parse(source, str(file))
    except FormaError:
        # Keep an incomplete edit from silently exposing a shadowed value.
        return previous_defines, frozenset()
    defines = set()
    uses = set()
    for node in nodes:
        _collect_stmt_refs(node, defines, uses)
    return frozenset(defines), frozenset(uses)


@dataclass
class NotebookCell:
    cell_id: str
    source: str
    status: str = "pending"
    value: object = None
    outputs: tuple[str, ...] = ()
    figures: tuple[dict, ...] = ()
    error: FormaError | None = None
    defines: frozenset[str] = frozenset()
    uses: frozenset[str] = frozenset()
    run_count: int = 0


@dataclass
class _CellState:
    cell: NotebookCell
    delta_scope: dict
    delta_env: dict
    delta_graph: dict


class _NotebookSession(Session):
    """Capture only files written by this cell, even if older SVGs share its directory."""

    def __init__(self, **kwargs):
        self.lines = []
        self.figures = []
        self.final_output = False
        super().__init__(output=self.lines.append, **kwargs)

    def display_figure(self, path, summary):
        source = "final_output" if self.final_output else "display"
        self.figures.append({"path": path, "summary": summary, "source": source})
        if not self.final_output:
            super().display_figure(path, summary)


class Notebook:
    """Dependency-tracking reactive notebook built on Forma's compiler and evaluator."""

    def __init__(
        self,
        roots=(),
        budget=256,
        steps=1000000,
        output_dir=".",
        auto_display=True,
    ):
        self.roots = tuple(roots)
        self.budget = budget
        self.limit = steps
        self.output_dir = Path(output_dir)
        self.auto_display = auto_display
        self._compiler = Compiler(self.roots)
        self._modules = {}
        self._entries: list[_CellState] = []
        self._seq = 0
        self._figure_count = 0

    def _index_of(self, cell_id):
        for i, entry in enumerate(self._entries):
            if entry.cell.cell_id == cell_id:
                return i
        raise KeyError(f"Unknown notebook cell: {cell_id}")

    def _next_id(self):
        while True:
            self._seq += 1
            cid = f"cell-{self._seq}"
            if all(e.cell.cell_id != cid for e in self._entries):
                return cid

    def _invalidate(self, cell_ids):
        invalidated = []
        target = set(cell_ids)
        for entry in self._entries:
            if entry.cell.cell_id in target:
                c = entry.cell
                c.status = "stale"
                c.value = None
                c.outputs = ()
                c.figures = ()
                c.error = None
                entry.delta_scope = {}
                entry.delta_env = {}
                entry.delta_graph = {}
                invalidated.append(c.cell_id)
        return tuple(invalidated)

    def add_cell(self, source, cell_id=None):
        return self.insert_cell(len(self._entries), source, cell_id=cell_id)

    def insert_cell(self, index, source, cell_id=None):
        cid = cell_id or self._next_id()
        if any(e.cell.cell_id == cid for e in self._entries):
            raise ValueError(f"Duplicate notebook cell id: {cid}")
        index = max(0, min(index, len(self._entries)))
        defines, uses = analyze_cell(source, f"<{cid}>")
        cell = NotebookCell(
            cell_id=cid, source=source, status="pending", defines=defines, uses=uses
        )
        self._entries.insert(index, _CellState(cell, {}, {}, {}))
        # Inserting a cell that shadows an earlier name invalidates downstream users of those names.
        if defines:
            downstream = self.dependents(cid)
            if downstream:
                self._invalidate(downstream)
        return cid

    def replace_cell(self, cell_id, source):
        idx = self._index_of(cell_id)
        old_deps = set(self.dependents(cell_id))
        entry = self._entries[idx]
        defines, uses = analyze_cell(source, f"<{cell_id}>", previous_defines=entry.cell.defines)
        entry.cell.source = source
        entry.cell.defines = defines
        entry.cell.uses = uses
        new_deps = set(self.dependents(cell_id))
        return self._invalidate({cell_id} | old_deps | new_deps)

    def delete_cell(self, cell_id):
        idx = self._index_of(cell_id)
        affected = set(self.dependents(cell_id))
        del self._entries[idx]
        return self._invalidate(affected)

    def cell(self, cell_id):
        return self._entries[self._index_of(cell_id)].cell

    def cells(self):
        return tuple(e.cell for e in self._entries)

    def _links(self):
        """Resolve each reference to the closest preceding declaration."""
        latest, links = {}, {}
        for i, entry in enumerate(self._entries):
            cell = entry.cell
            providers = sorted({latest[n] for n in cell.uses if n in latest})
            links[cell.cell_id] = tuple(self._entries[j].cell.cell_id for j in providers)
            for name in cell.defines:
                latest[name] = i
        return links

    def dependencies(self, cell_id):
        """Direct upstream cell IDs, in document order."""
        return self._links()[cell_id]

    def dependents(self, cell_id):
        """Transitive downstream users, in document order."""
        self._index_of(cell_id)
        dirty = {cell_id}
        ordered = []
        for cid, providers in self._links().items():
            if dirty.intersection(providers):
                dirty.add(cid)
                ordered.append(cid)
        return tuple(ordered)

    def _ancestors(self, cell_id, links):
        needed = set(links[cell_id])
        upstream = []
        for entry in reversed(self._entries):
            cid = entry.cell.cell_id
            if cid in needed:
                upstream.append(entry)
                needed.update(links[cid])
        return list(reversed(upstream))

    def _check(self, cell_id):
        # Compile from source without executing pending cells or inheriting failures
        # from unrelated cells. Proof checking needs the lexical sequence of declarations.
        scope = self._compiler.base
        upstream = []
        for entry in self._ancestors(cell_id, self._links()):
            cell = entry.cell
            prog = self._compiler.compile(cell.source, f"<{cell.cell_id}>", scope)
            scope = prog.scope
            upstream.extend(prog.nodes)
        program = self._compiler.compile(self.cell(cell_id).source, f"<{cell_id}>", scope)
        return program, upstream

    def check_cell(self, cell_id):
        """Elaborate a cell against its upstream scope without running effects."""
        program, _ = self._check(cell_id)
        return program

    def verify_cell(self, cell_id, refute=False):
        """Check just this cell's theorems, including captured upstream definitions."""
        from .proof import verify_program

        program, upstream = self._check(cell_id)
        return verify_program(program, refute=refute, upstream=upstream)

    def _execute(self, entry, upstream):
        cell = entry.cell
        session = _NotebookSession(
            roots=self.roots,
            budget=self.budget,
            steps=self.limit,
            output_dir=self.output_dir,
        )
        session.compiler = self._compiler
        session.scope = self._compiler.base
        session.modules = self._modules
        session.figure_count = self._figure_count
        # Imported closures may be cached from a different submission.
        for module in self._compiler.modules.values():
            session.graph.update(module.graph)
        for parent in upstream:
            if parent.delta_scope:
                session.scope = Scope(session.scope)
                session.scope.names.update(parent.delta_scope)
            session.env.update(parent.delta_env)
            session.graph.update(parent.delta_graph)

        file = f"<{cell.cell_id}>"
        cell.run_count += 1
        try:
            result = session.submit(cell.source, file)
            if self.auto_display and isinstance(result, Figure):
                session.final_output = True
                try:
                    graphic(Engine(session), "display", [result], {}, file)
                except FormaError as exc:
                    # Without the optional plots extra the figure is still a usable value.
                    if not isinstance(exc.__cause__, ImportError):
                        raise
        except (FormaError, OSError, UnicodeError) as exc:
            self._invalidate([cell.cell_id])
            cell.status = "error"
            cell.error = exc if isinstance(exc, FormaError) else FormaError(file, "E_IO", str(exc))
        else:
            program = session.programs[-1]
            entry.delta_scope = dict(program.scope.names)
            entry.delta_env = {
                name: session.env[name] for name in entry.delta_scope if name in session.env
            }
            entry.delta_graph = program.graph
            cell.status = "ok"
            cell.error = None
            cell.value = result
            cell.figures = tuple(session.figures)
        cell.outputs = tuple(session.lines)
        self._figure_count = session.figure_count
        return cell

    def _run_if_ready(self, entry, links):
        upstream = self._ancestors(entry.cell.cell_id, links)
        if any(parent.cell.status != "ok" for parent in upstream):
            # A failed shadowing cell must never expose an older value by accident.
            entry.cell.status = "stale"
            return None
        if entry.cell.status == "ok":
            self._invalidate(self.dependents(entry.cell.cell_id))
        return self._execute(entry, upstream)

    def run_cell(self, cell_id, run_dependencies=True):
        """Run the cell once its dependencies are ready. Failed inputs block their users."""
        entry = self._entries[self._index_of(cell_id)]
        links = self._links()
        if run_dependencies:
            for parent in self._ancestors(cell_id, links):
                if parent.cell.status in ("pending", "stale"):
                    self._run_if_ready(parent, links)
        self._run_if_ready(entry, links)
        return entry.cell

    def run_stale(self):
        """Run ready pending or stale cells in order, skipping blocked and clean cells."""
        links = self._links()
        ran = []
        for entry in self._entries:
            if entry.cell.status in ("pending", "stale"):
                result = self._run_if_ready(entry, links)
                if result is not None:
                    ran.append(result)
        return tuple(ran)

    def run_all(self):
        """Invalidate every result and execute in document order."""
        self._invalidate([e.cell.cell_id for e in self._entries])
        self.run_stale()
        return self.cells()

    def summary(self):
        """Return a structured summary of notebook cells, dependencies, statuses, and outputs."""
        rows = []
        for entry in self._entries:
            c = entry.cell
            rows.append(
                {
                    "id": c.cell_id,
                    "status": c.status,
                    "defines": sorted(c.defines),
                    "uses": sorted(c.uses),
                    "dependencies": list(self.dependencies(c.cell_id)),
                    "dependents": list(self.dependents(c.cell_id)),
                    "value": None if c.value is None else show(c.value),
                    "outputs": list(c.outputs),
                    "figures": [
                        {k: (str(v) if isinstance(v, Path) else v) for k, v in f.items()}
                        for f in c.figures
                    ],
                    "error": None if c.error is None else str(c.error),
                    "runCount": c.run_count,
                }
            )
        return rows
