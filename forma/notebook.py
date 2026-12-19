"""Reactive notebook session with static dependency tracking, invalidation, and figure display."""

from dataclasses import dataclass
from pathlib import Path

from .checker import Scope
from .compiler import Compiler
from .graphics import Figure, render
from .library import REDUCTIONS
from .runtime import Engine, Session, constants
from .syntax import FormaError, parse
from .values import show


def _collect_free_names(node, bound, out):
    """Collect free variable references in an AST node given currently bound local names."""
    if node is None or not hasattr(node, "tag"):
        return
    tag = node.tag
    args = node.args
    val = node.value

    if tag == "name":
        if val not in bound:
            out.add(val)
        return
    if tag in ("number", "string", "true", "false", "module", "export", "import"):
        return
    if tag == "symbol":
        return
    if tag == "unknown":
        return
    if tag == "field":
        _collect_free_names(args[0], bound, out)
        return
    if tag == "option":
        _collect_free_names(args[0], bound, out)
        return
    if tag == "type":
        # Type dimensions may reference symbolic integer variables (e.g., Vec[n, Real]).
        for arg in args:
            if hasattr(arg, "tag"):
                if arg.tag == "type" and not arg.args and arg.value not in bound:
                    # Could be a type name or symbolic dim; only record if not a built-in type.
                    if arg.value not in (
                        "Real",
                        "Int",
                        "Rat",
                        "Binary",
                        "Complex",
                        "Bool",
                        "String",
                        "Unit",
                        "Vec",
                        "Mat",
                        "Tensor",
                        "Seq",
                        "Set",
                        "Interval",
                        "Figure",
                        "Table",
                        "Function",
                    ):
                        out.add(arg.value)
                else:
                    _collect_free_names(arg, bound, out)
        return
    if tag == "block":
        local = set(bound)
        for stmt in args:
            _collect_stmt_refs(stmt, local, out)
        return
    if tag == "var":
        _collect_free_names(args[-1], bound, out)
        if args[0]:
            _collect_free_names(args[0], bound, out)
        return
    if tag == "update":
        if val not in bound:
            out.add(val)
        _collect_free_names(args[0], bound, out)
        return
    if tag in ("for", "collect"):
        binder, body = args if tag == "for" else args[::-1]
        _collect_free_names(binder.args[0], bound, out)
        _collect_free_names(body, bound | {binder.value}, out)
        return
    if tag == "fn":
        params = args[0] or ()
        local = set(bound)
        for p in params:
            if p.args and p.args[0]:
                _collect_free_names(p.args[0], local, out)
            local.add(p.value)
        _collect_free_names(args[-1], local, out)
        return
    if tag in ("def", "proc"):
        params = args[0]
        if params is None:
            if args[1]:
                _collect_free_names(args[1], bound, out)
            _collect_free_names(args[-1], bound, out)
            return
        local = set(bound)
        if val:
            local.add(val)
        for p in params:
            if p.args and p.args[0]:
                _collect_free_names(p.args[0], local, out)
            local.add(p.value)
        if args[1]:
            _collect_free_names(args[1], local, out)
        _collect_free_names(args[-1], local, out)
        return
    if tag == "record":
        for field in args:
            if field.args and field.args[0]:
                _collect_free_names(field.args[0], bound, out)
        return
    if tag == "model":
        params, members = args
        local = set(bound)
        for p in params:
            if p.args and p.args[0]:
                _collect_free_names(p.args[0], local, out)
            local.add(p.value)
        for member in members:
            mtag = member.tag
            if mtag == "decision":
                idx_local = set(local)
                for idx in member.args[0] or ():
                    _collect_free_names(idx.args[0], idx_local, out)
                    idx_local.add(idx.value)
                if member.args[1]:
                    _collect_free_names(member.args[1], idx_local, out)
                local.add(member.value)
            elif mtag == "constraint":
                idx_local = set(local)
                for idx in member.args[0] or ():
                    _collect_free_names(idx.args[0], idx_local, out)
                    idx_local.add(idx.value)
                _collect_free_names(member.args[1], idx_local, out)
            elif mtag in ("minimize", "maximize", "require"):
                _collect_free_names(member.args[0], local, out)
            else:
                _collect_stmt_refs(member, local, out)
        return
    if tag == "theorem":
        params, given, prove, proof = args
        local = set(bound)
        for p in params:
            if p.args and p.args[0]:
                _collect_free_names(p.args[0], local, out)
            local.add(p.value)
        if given is not None:
            _collect_free_names(given, local, out)
        _collect_free_names(prove, local, out)
        if proof is not None and hasattr(proof, "tag") and proof.tag == "proof":
            for step in proof.args[:-1]:
                _collect_free_names(step.args[0], local, out)
                local.add(step.value)
        return
    if tag == "call":
        callee = args[0]
        _collect_free_names(callee, bound, out)
        call_args = args[1:]
        if callee.tag == "name" and callee.value in REDUCTIONS and len(call_args) >= 2:
            first = call_args[0]
            if first.tag == "compare" and first.value == "in" and first.args[0].tag == "name":
                _collect_free_names(first.args[1], bound, out)
                _collect_free_names(call_args[1], bound | {first.args[0].value}, out)
                for rest in call_args[2:]:
                    _collect_free_names(rest, bound, out)
                return
        for arg in call_args:
            _collect_free_names(arg, bound, out)
        return
    for arg in args:
        if isinstance(arg, (tuple, list)):
            for item in arg:
                _collect_free_names(item, bound, out)
        else:
            _collect_free_names(arg, bound, out)


def _collect_stmt_refs(stmt, local, out):
    """Collect free references for one statement and record any new binding it introduces."""
    tag = stmt.tag
    if tag == "symbol":
        for p in stmt.args:
            if p.args and p.args[0]:
                _collect_free_names(p.args[0], local, out)
            local.add(p.value)
        return
    if tag == "unknown":
        params, ret = stmt.args
        plocal = set(local)
        for p in params:
            if p.args and p.args[0]:
                _collect_free_names(p.args[0], plocal, out)
            plocal.add(p.value)
        if ret:
            _collect_free_names(ret, plocal, out)
        local.add(stmt.value)
        return
    if tag == "import":
        local.add(stmt.value)
        return
    if tag == "var":
        _collect_free_names(stmt, local, out)
        local.add(stmt.value)
        return
    if tag in ("def", "proc", "record", "model", "theorem"):
        _collect_free_names(stmt, local, out)
        if stmt.value:
            local.add(stmt.value)
        return
    _collect_free_names(stmt, local, out)


def analyze_cell(source, file="<cell>"):
    """Return (defines, uses) for a cell source string without executing it."""
    try:
        nodes = parse(source, str(file))
    except FormaError:
        return frozenset(), frozenset()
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
        cell = NotebookCell(cell_id=cid, source=source, status="pending", defines=defines, uses=uses)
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
        old_defines = self._entries[idx].cell.defines
        defines, uses = analyze_cell(source, f"<{cell_id}>")
        entry = self._entries[idx]
        entry.cell.source = source
        entry.cell.defines = defines
        entry.cell.uses = uses
        new_deps = set(self.dependents(cell_id))
        # Also invalidate downstream cells referencing names previously defined by this cell
        # whose binding now resolves to an earlier cell (or becomes undefined).
        removed_names = old_defines - defines
        extra = set()
        if removed_names:
            for later in self._entries[idx + 1 :]:
                if later.cell.uses & removed_names:
                    extra.add(later.cell.cell_id)
                    extra.update(self.dependents(later.cell.cell_id))
        to_invalidate = {cell_id} | old_deps | new_deps | extra
        return self._invalidate(to_invalidate)

    def delete_cell(self, cell_id):
        idx = self._index_of(cell_id)
        affected = set(self.dependents(cell_id))
        del self._entries[idx]
        return self._invalidate(affected)

    def cell(self, cell_id):
        return self._entries[self._index_of(cell_id)].cell

    def cells(self):
        return tuple(e.cell for e in self._entries)

    def dependencies(self, cell_id):
        """Return direct upstream cell IDs whose bindings are referenced by cell_id."""
        idx = self._index_of(cell_id)
        uses = self._entries[idx].cell.uses
        if not uses:
            return ()
        providers = {}
        for j in range(idx):
            cid = self._entries[j].cell.cell_id
            for name in self._entries[j].cell.defines:
                providers[name] = cid
        needed = {providers[name] for name in uses if name in providers}
        return tuple(e.cell.cell_id for e in self._entries[:idx] if e.cell.cell_id in needed)

    def dependents(self, cell_id):
        """Return all transitive downstream cell IDs depending on cell_id in document order."""
        idx = self._index_of(cell_id)
        # Precompute direct provider for every cell after idx.
        providers_by_idx = {}
        latest = {}
        for j, entry in enumerate(self._entries):
            cid = entry.cell.cell_id
            if j > idx:
                providers_by_idx[cid] = {
                    latest[name] for name in entry.cell.uses if name in latest
                }
            for name in entry.cell.defines:
                latest[name] = cid
        dirty = {cell_id}
        ordered = []
        for entry in self._entries[idx + 1 :]:
            cid = entry.cell.cell_id
            if providers_by_idx[cid] & dirty:
                dirty.add(cid)
                ordered.append(cid)
        return tuple(ordered)

    def _build_context(self, index):
        """Fold upstream cells 0..index-1 into an isolated (scope, env, graph) context."""
        scope = self._compiler.base
        env = constants()
        graph = {}
        for entry in self._entries[:index]:
            if entry.delta_scope:
                child = Scope(scope)
                child.names = dict(entry.delta_scope)
                scope = child
            if entry.delta_env:
                env.update(entry.delta_env)
            if entry.delta_graph:
                graph.update(entry.delta_graph)
        return scope, env, graph

    def _build_check_scope(self, index):
        """Build static Scope for index by folding executed deltas or checking pending upstream cells."""
        scope = self._compiler.base
        for entry in self._entries[:index]:
            if entry.delta_scope:
                child = Scope(scope)
                child.names = dict(entry.delta_scope)
                scope = child
            elif entry.cell.status in ("pending", "stale"):
                prog = self._compiler.compile(entry.cell.source, f"<{entry.cell.cell_id}>", scope)
                scope = prog.scope
        return scope

    def check_cell(self, cell_id):
        """Elaborate a cell against its upstream scope without running effects."""
        idx = self._index_of(cell_id)
        scope = self._build_check_scope(idx)
        return self._compiler.compile(self._entries[idx].cell.source, f"<{cell_id}>", scope)

    def verify_cell(self, cell_id, refute=False):
        """Verify theorems declared in a cell against its upstream definitions and scope."""
        from .compiler import Program
        from .proof import verify_program

        idx = self._index_of(cell_id)
        scope = self._compiler.base
        upstream_defs = []
        merged_graph = {}
        for entry in self._entries[:idx]:
            prog = self._compiler.compile(entry.cell.source, f"<{entry.cell.cell_id}>", scope)
            scope = prog.scope
            merged_graph.update(prog.graph)
            for node in prog.nodes:
                if node.tag == "def":
                    upstream_defs.append(node)
        target_prog = self._compiler.compile(self._entries[idx].cell.source, f"<{cell_id}>", scope)
        merged_graph.update(target_prog.graph)
        # Keep only theorems declared in target_prog while exposing upstream def bodies for unfolding.
        combined = Program(
            (*upstream_defs, *target_prog.nodes),
            target_prog.scope,
            merged_graph,
            target_prog.imports,
            target_prog.exports,
        )
        return verify_program(combined, refute=refute)

    def run_cell(self, cell_id, run_dependencies=True):
        """Execute a cell (and stale upstream dependencies if requested), capturing outputs and figures."""
        idx = self._index_of(cell_id)
        if run_dependencies:
            for dep_id in self.dependencies(cell_id):
                dep_cell = self.cell(dep_id)
                if dep_cell.status == "error":
                    return self._entries[idx].cell
                if dep_cell.status in ("pending", "stale"):
                    self.run_cell(dep_id, run_dependencies=True)
                    if self.cell(dep_id).status == "error":
                        # Upstream failure keeps downstream cell stale without running.
                        return self._entries[idx].cell

        entry = self._entries[idx]
        cell = entry.cell
        scope, env, graph = self._build_context(idx)

        captured_lines = []
        captured_figures = []
        before_fig_count = self._figure_count

        def capture_output(line):
            text = str(line)
            captured_lines.append(text)

        session = Session(
            output=capture_output,
            roots=self.roots,
            budget=self.budget,
            steps=self.limit,
            output_dir=self.output_dir,
        )
        session.compiler = self._compiler
        session.scope = scope
        session.env = env
        session.graph = graph
        session.modules = self._modules
        session.figure_count = self._figure_count

        try:
            program = self._compiler.compile(cell.source, f"<{cell_id}>", scope)
            engine = Engine(session)
            new_env, result = engine.program(program, env)
        except FormaError as exc:
            # Transactional failure: publish no new bindings, invalidate downstream dependents.
            entry.delta_scope = {}
            entry.delta_env = {}
            entry.delta_graph = {}
            cell.status = "error"
            cell.value = None
            cell.outputs = tuple(captured_lines)
            cell.figures = ()
            cell.error = exc
            cell.run_count += 1
            self._figure_count = session.figure_count
            deps = self.dependents(cell_id)
            if deps:
                self._invalidate(deps)
            return cell

        self._figure_count = session.figure_count
        # Collect any figures written via explicit display(...) calls during this cell.
        for fig_idx in range(before_fig_count + 1, self._figure_count + 1):
            fig_path = self.output_dir / f"forma-{fig_idx}.svg"
            if fig_path.is_file():
                captured_figures.append({"path": fig_path, "source": "display"})

        # Spec Section 12: a notebook automatically displays a final Figure expression output.
        if self.auto_display and isinstance(result, Figure):
            self.output_dir.mkdir(parents=True, exist_ok=True)
            self._figure_count += 1
            fig_path = self.output_dir / f"forma-{self._figure_count}.svg"
            while fig_path.exists():
                self._figure_count += 1
                fig_path = self.output_dir / f"forma-{self._figure_count}.svg"
            try:
                summary = render(result, fig_path, (860, 480), f"<{cell_id}>")
                captured_figures.append(
                    {"path": fig_path, "summary": summary, "source": "final_output"}
                )
            except ImportError:
                pass

        # Persist only this cell's published delta so independent cells stay untouched on edits.
        published = dict(program.scope.names)
        entry.delta_scope = published
        entry.delta_env = {name: new_env[name] for name in published if name in new_env}
        entry.delta_graph = dict(program.graph)

        cell.status = "ok"
        cell.value = result
        cell.outputs = tuple(captured_lines)
        cell.figures = tuple(captured_figures)
        cell.error = None
        cell.run_count += 1
        return cell

    def run_stale(self):
        """Run all pending or stale cells in document order without re-running clean cells."""
        ran = []
        for entry in list(self._entries):
            if entry.cell.status in ("pending", "stale"):
                ran.append(self.run_cell(entry.cell.cell_id, run_dependencies=False))
        return tuple(ran)

    def run_all(self):
        """Re-execute every cell in document order from a clean state."""
        self._invalidate([e.cell.cell_id for e in self._entries])
        return tuple(
            self.run_cell(entry.cell.cell_id, run_dependencies=False) for entry in self._entries
        )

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
