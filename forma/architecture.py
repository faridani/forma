"""Extract architecture figures without allocating tensors or loading checkpoints."""

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from itertools import pairwise, zip_longest
from math import prod

from .graphics import Figure
from .syntax import FormaError
from .tape import Trace, order
from .values import integer, scalar


@dataclass(frozen=True)
class Layer:
    name: str
    note: str = ""
    kind: str = "layer"
    shape: tuple = ()
    parents: tuple = ()
    units: int = 0


@dataclass(frozen=True)
class Diagram:
    layers: tuple
    title: str
    mono: bool
    mode: str
    parameters: int | None
    rows: tuple
    size: tuple


def _label(value, at, limit=48):
    if (
        not isinstance(value, str)
        or not value.strip()
        or not value.isprintable()
        or len(value) > limit
    ):
        raise FormaError(at, "E_ARG", f"Use a printable label of 1 to {limit} characters.")
    return value.strip()


def _positive(value, at):
    n = integer(value, at)
    if not 1 <= n <= 1_000_000_000:
        raise FormaError(at, "E_ARG", "Use a positive layer dimension up to one billion.")
    return n


def _manual(values, options, at):
    if len(values) < 2 or len(values) > 256:
        raise FormaError(at, "E_ARG", "Specify between 2 and 256 layers.")
    if all(isinstance(x, str) for x in values):
        if options.keys() - {"edges"}:
            raise FormaError(at, "E_ARG", "Named layers take an optional list of edges.")
        parents = [[] for _ in values]
        edges = options.get("edges", tuple((i, i + 1) for i in range(1, len(values))))
        if not isinstance(edges, tuple) or not edges:
            raise FormaError(at, "E_ARG", "Supply a list of [source, target] pairs.")
        for pair in edges:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise FormaError(at, "E_ARG", "Each edge needs two one-based layer indices.")
            a, b = (integer(k, at) - 1 for k in pair)
            if min(a, b) < 0 or max(a, b) >= len(values) or a == b or a in parents[b]:
                raise FormaError(at, "E_ARG", "Invalid or duplicate diagram edge.")
            parents[b].append(a)
        layers = tuple(Layer(_label(v, at), parents=tuple(p)) for v, p in zip(values, parents))
        return layers, "graph", None
    if options.keys() - {"labels"}:
        raise FormaError(at, "E_ARG", "Dense layer widths take optional labels.")
    widths = [_positive(x, at) for x in values]
    names = options.get(
        "labels", ("Input", *(f"Hidden {i}" for i in range(1, len(values) - 1)), "Output")
    )
    if not isinstance(names, tuple) or len(names) != len(widths):
        raise FormaError(at, "E_ARG", "Supply one label per layer.")
    layers = tuple(Layer(_label(n, at, 24), units=w) for n, w in zip(names, widths))
    return layers, "dense", sum((a + 1) * b for a, b in pairwise(widths))


def _shapes(nodes, dims, at):
    """Infer feature dimensions without a batch axis."""
    shapes = {}
    seq_nodes = set()
    for n in nodes:
        x = shapes[n.parents[0]] if n.parents else ()
        if n.op == "input":
            x = dims
            if len(dims) == 1:
                seq_nodes.add(n)
        elif n.op == "weight":
            x = n.arg[1]
        elif n.op == "lstm":
            if x and (len(x) != 1 or n.parents[0] not in seq_nodes):
                raise FormaError(
                    at,
                    "E_SHAPE",
                    "LSTM requires a 1D sequence input [channels] before reducing to a hidden state.",
                )
            x = (n.arg[1],)
        elif n.op == "fullyConnected":
            if x and len(x) != 1:
                raise FormaError(at, "E_SHAPE", "Fully connected layer requires a 1D vector input.")
            x = (n.arg[1],)
        elif n.op == "softmax":
            if x and len(x) != 1:
                raise FormaError(at, "E_SHAPE", "Softmax requires a 1D score vector.")
        elif n.op == "conv2d" and x:
            w = shapes[n.parents[1]]
            if len(x) != 3 or len(w) != 4 or x[0] != w[1] or any(v % 2 == 0 for v in w[2:]):
                raise FormaError(at, "E_SHAPE", "Check input channels and convolution kernels.")
            x = (w[0], *x[1:])
        elif n.op == "maxPool" and x:
            if len(x) != 3 or x[1] < n.arg[0] or x[2] < n.arg[1]:
                raise FormaError(at, "E_SHAPE", "Pooling would produce an empty feature map.")
            x = (x[0], x[1] // n.arg[0], x[2] // n.arg[1])
        elif n.op == "toSequence" and x:
            if len(x) != 3 or x[1] != 1:
                raise FormaError(at, "E_SHAPE", "Sequence input must have height one.")
            x = (x[2], x[0])
        elif n.op in ("+", "-", "*", "/"):
            y = shapes[n.parents[1]]
            if x and y:
                pairs = list(zip_longest(reversed(x), reversed(y), fillvalue=1))
                if any(a != b and min(a, b) != 1 for a, b in pairs):
                    raise FormaError(at, "E_SHAPE", "Incompatible dimensions at diagram merge.")
                x = tuple(max(a, b) for a, b in reversed(pairs))
                if len(x) == 4 and x[0] == 1:
                    x = x[1:]
            elif n.parents[0].op == "weight" or n.parents[1].op == "weight":
                # An unknown activation shape cannot be inferred from its bias.
                x = ()
            else:
                x = x or y
        elif n.op in ("ctcLoss", "crossEntropy"):
            x = ()
        shapes[n] = x
    return shapes


def dimensions(shape):
    return " × ".join(str(d) for d in shape)


def _details(node, shape=()):
    if node.op == "weight":
        return node.arg[0], "parameter"
    if node.op in ("constant", "tracked"):
        return f"{node.op} {node.arg:g}", "parameter"
    if node.op == "input":
        if len(shape) == 1:
            return "Sequence Input", "input"
        return node.arg or "Input", "input"
    if node.op == "lstm":
        return f"LSTM ({node.arg[1]})", "layer"
    if node.op == "fullyConnected":
        return f"Fully Connected ({node.arg[1]})", "layer"
    if node.op == "softmax":
        return "Softmax", "output"
    if node.op == "crossEntropy":
        return "Cross-Entropy", "output"
    if node.op == "conv2d":
        return f"Conv  d={node.arg}", "layer"
    if node.op == "maxPool":
        return f"Max pool {dimensions(node.arg)}", "layer"
    if node.op == "dropout":
        return f"Dropout {node.arg:g}", "layer"
    if node.op == "^":
        return f"Power {node.arg:g}", "merge"
    if node.op in ("+", "-", "*", "/"):
        return {"+": "Add", "-": "Subtract", "*": "Multiply", "/": "Divide"}[node.op], "merge"
    return {"batchNorm": "Batch norm", "relu": "ReLU", "toSequence": "Sequence"}.get(
        node.op, node.op
    ), "layer"


def _operations(nodes, shapes, at):
    index = {n: i for i, n in enumerate(nodes)}
    layers = []
    for n in nodes:
        shape = shapes[n]
        name, kind = _details(n, shape)
        note = f"{shape[0]} channels" if n.op == "input" and len(shape) == 1 else dimensions(shape)
        layers.append(
            Layer(
                _label(name, at),
                note,
                kind,
                shape=shape,
                parents=tuple(index[p] for p in n.parents),
            )
        )
    return tuple(layers)


def _blocks(root, shapes):
    """Fold only straight convolution chains and explicit identity shortcuts.

    Any unfamiliar branch falls back to the complete operation graph.
    """
    layers = []
    node = root
    while node.op != "input":
        end = node
        pool = skip = None
        convs = []
        while True:
            if node is skip and convs:
                break
            if node.op in ("toSequence", "relu", "batchNorm", "dropout"):
                node = node.parents[0]
            elif node.op == "maxPool" and pool is None:
                pool = node.arg
                node = node.parents[0]
            elif node.op == "+" and node.parents[1].op == "weight":
                node = node.parents[0]
            elif node.op == "+" and skip is None and not convs:
                skip, node = node.parents
            elif node.op == "conv2d" and node.parents[1].op == "weight":
                convs.append(node)
                node = node.parents[0]
                if not skip or node is skip:
                    break
            else:
                return None
        if not shapes[end]:
            return None
        names = [c.parents[1].arg[0] for c in reversed(convs)]
        if len(convs) > 2 or len({(c.arg, c.parents[1].arg[1][2:]) for c in convs}) > 1:
            return None
        label = " → ".join(names)
        if len(label) > 18:
            return None
        k = convs[0].parents[1].arg[1][2:]
        note = f"{k[0]}×{k[1]}"
        if len(convs) > 1:
            note = f"{len(convs)} × {note}"
        if pool:
            note += f" · pool {pool[0]}×{pool[1]}"
        elif convs[0].arg > 1 or k[0] == 1 and k[1] > 1:
            note += f" · d={convs[0].arg}"
        kind = "residual" if skip else "conv"
        if end.op == "toSequence":
            kind = "output"
            note += " · logits"
        layers.append(Layer(label, note, kind, shapes[end]))
    layers.append(Layer("Input", "image", "input", shapes[node]))
    return tuple(reversed(layers))


def _param_count(nodes, shapes):
    total = 0
    for n in nodes:
        if n.op == "weight":
            total += prod(n.arg[1])
        elif n.op == "tracked":
            total += 1
        elif n.op == "lstm":
            in_shape = shapes[n.parents[0]]
            if not in_shape:
                return None
            units = n.arg[1]
            total += 4 * units * (in_shape[0] + units + 1)
        elif n.op == "fullyConnected":
            in_shape = shapes[n.parents[0]]
            if not in_shape:
                return None
            units = n.arg[1]
            total += units * (in_shape[0] + 1)
    return total


def _trace(engine, obj, opts, detail, at):
    dims = opts.get("input", ())
    if not isinstance(dims, tuple) or len(dims) not in (0, 1, 3):
        raise FormaError(at, "E_SHAPE", "Use input: [channels] or [channels, height, width].")
    dims = tuple(_positive(d, at) for d in dims)
    if opts.keys() - {"input", "classes"}:
        raise FormaError(at, "E_ARG", "Supply input dimensions and optional classes for a network.")
    if hasattr(obj, "input_channels"):
        if dims and dims != (obj.input_channels,):
            raise FormaError(
                at, "E_SHAPE", f"Trained model expects {obj.input_channels} input channels."
            )
        dims = (obj.input_channels,)
    classes = None
    if getattr(getattr(obj, "node", None), "tag", None) in ("def", "fn"):
        params = [key for key, _ in obj.typ.signature]
        args = [Trace("input", arg=key) for key in params]
        if "classes" in opts:
            if len(args) < 2:
                raise FormaError(at, "E_ARG", "The network needs a class count argument.")
            classes = _positive(opts["classes"], at)
            args[-1] = scalar(classes)
        obj = engine.apply(obj, args, {}, at)
    elif "classes" in opts:
        raise FormaError(at, "E_ARG", "Use classes with a network function.")
    if hasattr(obj, "nodes") and hasattr(obj, "params"):
        obj = obj.nodes[-1]
    if not isinstance(obj, Trace):
        raise FormaError(at, "E_TYPE", "Supply a pure trace function, trace, reader or layer list.")
    nodes = order(obj)
    if len(dims) == 1 and any(n.op in ("lstm", "fullyConnected", "softmax") for n in nodes):
        from .sequence import sequence_layers

        sequence_layers(nodes, dims[0], classes, at)
    named = [n for n in nodes if n.op in ("weight", "lstm", "fullyConnected")]
    for n in named:
        _label(n.arg[0], at)
    if len({n.arg[0] for n in named}) != len(named):
        raise FormaError(at, "E_ARG", "Independent parameters need distinct names.")
    shapes = _shapes(nodes, dims, at)
    count = _param_count(nodes, shapes)
    weights = [n for n in nodes if n.op == "weight"]
    blocks = _blocks(obj, shapes) if detail == "blocks" and dims and weights else None
    if blocks:
        return blocks, "blocks", count
    return _operations(nodes, shapes, at), "graph", count


def analyze(engine, obj, kw, at):
    """Inspect a traced network architecture without training or allocating weights."""
    opts = dict(kw)
    previous = engine.mode
    if previous == "exact":
        engine.mode = "auto"
    try:
        layers, _, count = _trace(engine, obj, opts, "ops", at)
    finally:
        engine.mode = previous
    if count is None:
        raise FormaError(at, "E_ARG", "Supply input: [...] dimensions to count layer parameters.")
    connections = sum(len(layer.parents) for layer in layers)
    in_shape = next((layer.shape for layer in layers if layer.kind == "input"), ())
    out_shape = layers[-1].shape if layers else ()
    return {
        "layers": scalar(len(layers)),
        "connections": scalar(connections),
        "parameters": scalar(count),
        "warnings": scalar(0),
        "errors": scalar(0),
        "inputShape": tuple(scalar(d) for d in in_shape),
        "outputShape": tuple(scalar(d) for d in out_shape),
    }


def _layout(layers, mode, at):
    if mode == "dense":
        w = max(90, max(len(l.name) for l in layers) * 5 + 12)
        return (), (max(280, w * len(layers)), min(10, max(l.units for l in layers)) * 18 + 84)
    if mode == "blocks":
        columns = min(8, len(layers))
        rows = tuple(
            tuple(range(i, min(i + columns, len(layers)))) for i in range(0, len(layers), columns)
        )
        cell = max(
            66,
            max(len(l.name) for l in layers) * 4.5 + 8,
            max(len(dimensions(l.shape)) for l in layers) * 4 + 8,
        )
        return rows, (max(300, cell * columns + 20), len(rows) * 102 + 49)
    parents = {i: l.parents for i, l in enumerate(layers)}
    depths = {}
    try:
        for i in TopologicalSorter(parents).static_order():
            depths[i] = max((depths[p] + 1 for p in parents[i]), default=0)
    except CycleError as exc:
        raise FormaError(
            at, "E_ARG", "Unroll recurrent edges or use a single recurrent block."
        ) from exc
    # Place parameter leaves alongside their first consumer's other inputs.
    for i, layer in enumerate(layers):
        if layer.kind == "parameter":
            depths[i] = min((depths[k] - 1 for k, ps in parents.items() if i in ps), default=0)
    ranks = [[] for _ in range(max(depths.values()) + 1)]
    for i in range(len(layers)):
        ranks[depths[i]].append(i)
    rows = tuple(tuple(row) for row in ranks)
    width = max(108, 5.5 * max(max(len(l.name), len(l.note)) for l in layers) + 22)
    return rows, (max(310, max(map(len, rows)) * width + 72), 52 + 50 * len(rows))


def diagram(engine, obj, kw, at):
    opts = dict(kw)
    title = _label(opts.pop("title", "Network architecture"), at, 80)
    palette = opts.pop("palette", "color")
    detail = opts.pop("detail", "blocks")
    if palette not in ("mono", "color") or detail not in ("blocks", "ops"):
        raise FormaError(at, "E_ARG", "Use color or mono and blocks or ops.")
    if isinstance(obj, tuple):
        layers, mode, count = _manual(obj, opts, at)
    else:
        layers, mode, count = _trace(engine, obj, opts, detail, at)
    rows, (w, h) = _layout(layers, mode, at)
    size = (max(w, len(title) * 6 + 160), h)
    return Figure(
        "network", Diagram(layers, title, palette == "mono", mode, count, rows, size), (), {}
    )
