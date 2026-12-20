"""Sequence-to-label neural networks (LSTM, dropout, dense, softmax) with BPTT and Adam.

Uses NumPy when installed and falls back to pure Python ``math`` with identical
deterministic ``random.Random`` seeding, initialization, shuffling and dropout.
"""

import math
import random
from dataclasses import dataclass
from importlib.util import find_spec

from .syntax import FormaError
from .tape import Trace, number, order
from .values import Collection, integer, scalar

HAS_NUMPY = find_spec("numpy") is not None


@dataclass(frozen=True)
class SequenceModel:
    """Trained sequence classifier with its own copy of the selected weights."""

    nodes: tuple
    layers: tuple
    params: dict
    input_channels: int
    num_classes: int
    parameter_count: int
    label: str = "<SequenceModel>"


def _extract_sequences(value, at):
    """Validate a seq(...) or 3D array of [T_i, C] numeric sequences."""
    if isinstance(value, Collection) and value.name == "seq":
        items = value.items
    elif isinstance(value, tuple):
        items = value
    else:
        raise FormaError(at, "E_TYPE", "Expected a seq(...) or array of sequence matrices.")
    if not items:
        raise FormaError(at, "E_ARG", "Supply at least one input sequence.")
    sequences = []
    channels = None
    for seq_item in items:
        if isinstance(seq_item, Collection) and seq_item.name == "seq":
            rows = seq_item.items
        elif isinstance(seq_item, tuple):
            rows = seq_item
        else:
            raise FormaError(at, "E_SHAPE", "Each sequence must be a 2D [time, channels] matrix.")
        if not rows:
            raise FormaError(at, "E_SHAPE", "Each sequence needs at least one time step.")
        mat = []
        for row in rows:
            if not isinstance(row, tuple) or not row:
                raise FormaError(
                    at, "E_SHAPE", "Each time step must be a nonempty vector of channel values."
                )
            if channels is None:
                channels = len(row)
            elif len(row) != channels:
                raise FormaError(
                    at,
                    "E_SHAPE",
                    f"Expected {channels} channels at every time step, got {len(row)}.",
                )
            mat.append([number(v, at) for v in row])
        sequences.append(mat)
    return sequences, channels


def _extract_labels(value, expected_count, at, num_classes=None):
    """Validate 1-based integer class labels and convert to 0-based indices."""
    if isinstance(value, Collection) and value.name == "seq":
        items = value.items
    elif isinstance(value, tuple):
        items = value
    else:
        raise FormaError(at, "E_TYPE", "Expected a vector of integer class labels.")
    if len(items) != expected_count:
        raise FormaError(at, "E_SHAPE", f"Expected {expected_count} labels, got {len(items)}.")
    labels = [integer(v, at) for v in items]
    if min(labels) < 1:
        raise FormaError(at, "E_ARG", "Class labels are one-based positive integers (1..classes).")
    k = num_classes if num_classes is not None else max(labels)
    if max(labels) > k:
        raise FormaError(at, "E_ARG", f"Class label {max(labels)} exceeds class count {k}.")
    if k < 2:
        raise FormaError(at, "E_ARG", "Sequence classification requires at least two classes.")
    return [y - 1 for y in labels], k


def _compile_graph(engine, net_fn, obj_fn, channels, num_classes, at):
    """Trace pure Forma network and objective functions into validated layer specs."""
    if getattr(getattr(net_fn, "node", None), "tag", None) not in ("def", "fn"):
        raise FormaError(at, "E_TYPE", "Pass a pure network function.")
    if getattr(getattr(obj_fn, "node", None), "tag", None) not in ("def", "fn"):
        raise FormaError(at, "E_TYPE", "Pass a pure objective function.")
    net_params = [key for key, _ in net_fn.typ.signature]
    if len(net_params) == 1:
        net_args = [Trace("input", arg=net_params[0])]
    elif len(net_params) == 2:
        net_args = [Trace("input", arg=net_params[0]), scalar(num_classes)]
    else:
        raise FormaError(at, "E_ARG", "Network function takes (x) or (x, classes).")
    out_trace = engine.apply(net_fn, net_args, {}, at)
    if not isinstance(out_trace, Trace):
        raise FormaError(at, "E_TYPE", "The network function must return a trace.")
    labels_trace = Trace("labels")
    loss_trace = engine.apply(obj_fn, [out_trace, labels_trace], {}, at)
    if not isinstance(loss_trace, Trace) or loss_trace.op != "crossEntropy":
        raise FormaError(at, "E_TYPE", "Return crossEntropy(output, targets) as the objective.")
    if loss_trace.parents != (out_trace, labels_trace):
        raise FormaError(
            at,
            "E_TYPE",
            "Objective must apply crossEntropy directly to the network output and targets.",
        )

    if out_trace.op != "softmax":
        # The trained model and its diagram both include the probability transform.
        out_trace = Trace("softmax", (out_trace,))
    nodes = tuple(order(out_trace))
    return nodes, sequence_layers(nodes, channels, num_classes, at)


def sequence_layers(nodes, channels, num_classes, at):
    """Check the same sequence pipeline for training, inspection and rendering."""
    if not nodes or nodes[0].op != "input":
        raise FormaError(at, "E_TYPE", "Connect the sequence input through trainable layers.")

    # Verify a clean sequential pipeline from input to class scores/probabilities.
    layers = []
    seen_keys = set()
    dim = channels
    is_seq = True
    prev = nodes[0]
    for node in nodes[1:]:
        if node.parents != (prev,):
            raise FormaError(
                at, "E_TYPE", "Sequence classifier layers must form a single chain from input."
            )
        if node.op == "lstm":
            if not is_seq:
                raise FormaError(at, "E_SHAPE", "LSTM must consume the sequence input.")
            key, units = node.arg
            if key in seen_keys:
                raise FormaError(at, "E_ARG", f"Duplicate layer name {key!r}.")
            seen_keys.add(key)
            layers.append(("lstm", key, dim, units))
            dim = units
            is_seq = False
        elif node.op == "dropout":
            if is_seq:
                raise FormaError(at, "E_SHAPE", "Place dropout after an LSTM or dense layer.")
            layers.append(("dropout", None, dim, node.arg))
        elif node.op == "fullyConnected":
            if is_seq:
                raise FormaError(
                    at, "E_SHAPE", "Reduce the sequence with lstm before fullyConnected."
                )
            key, units = node.arg
            if key in seen_keys:
                raise FormaError(at, "E_ARG", f"Duplicate layer name {key!r}.")
            seen_keys.add(key)
            layers.append(("fullyConnected", key, dim, units))
            dim = units
        elif node.op == "relu":
            if is_seq:
                raise FormaError(at, "E_SHAPE", "Reduce the sequence with lstm before relu.")
            layers.append(("relu", None, dim, dim))
        elif node.op == "softmax":
            if is_seq:
                raise FormaError(at, "E_SHAPE", "Reduce the sequence with lstm before softmax.")
            layers.append(("softmax", None, dim, dim))
        else:
            raise FormaError(at, "E_UNSUPPORTED", f"Unsupported sequence layer {node.op!r}.")
        prev = node

    if is_seq:
        raise FormaError(at, "E_SHAPE", "Sequence classifier must include an lstm layer.")
    if num_classes is not None and dim != num_classes:
        raise FormaError(
            at,
            "E_SHAPE",
            f"Final layer output size ({dim}) must match class count ({num_classes}).",
        )
    if any(kind == "softmax" for kind, *_ in layers[:-1]):
        raise FormaError(at, "E_SHAPE", "Place softmax only as the final output layer.")
    if layers[-1][0] == "softmax" and dim < 2:
        raise FormaError(at, "E_SHAPE", "A sequence classifier needs at least two classes.")
    return tuple(layers)


def _orthogonal_block(rng, n, scale=0.8):
    """Deterministic modified Gram-Schmidt orthogonal n x n matrix using rng."""
    cols = [[rng.gauss(0.0, 1.0) for _ in range(n)] for _ in range(n)]
    q = []
    for c in cols:
        v = list(c)
        for u in q:
            dot = sum(vi * ui for vi, ui in zip(v, u))
            v = [vi - dot * ui for vi, ui in zip(v, u)]
        norm = math.sqrt(sum(vi * vi for vi in v))
        if norm < 1e-12:
            v = [1.0 if i == len(q) else 0.0 for i in range(n)]
        else:
            v = [vi / norm for vi in v]
        q.append(v)
    return [[q[col][row] * scale for col in range(n)] for row in range(n)]


def _init_params(layers, rng):
    """Initialize all trainable layer parameters deterministically as nested Python lists."""
    params = {}
    total = 0
    for kind, key, in_dim, out_dim in layers:
        if kind == "lstm":
            std_x = math.sqrt(2.0 / (in_dim + out_dim))
            wx = [[rng.gauss(0.0, std_x) for _ in range(in_dim)] for _ in range(4 * out_dim)]
            wh = []
            for _ in range(4):
                wh.extend(_orthogonal_block(rng, out_dim, scale=0.8))
            b = [1.0 if out_dim <= i < 2 * out_dim else 0.0 for i in range(4 * out_dim)]
            params[key] = {"Wx": wx, "Wh": wh, "b": b}
            total += 4 * out_dim * (in_dim + out_dim + 1)
        elif kind == "fullyConnected":
            std = math.sqrt(2.0 / (in_dim + out_dim))
            w = [[rng.gauss(0.0, std) for _ in range(in_dim)] for _ in range(out_dim)]
            b = [0.0 for _ in range(out_dim)]
            params[key] = {"W": w, "b": b}
            total += out_dim * (in_dim + 1)
    return params, total


def _check_workspace(layers, data, batch, at, *, training):
    """Bound padded time steps and parameter copies before allocating Python lists."""
    _, _, channels, hidden = layers[0]
    weights = 4 * hidden * (channels + hidden + 1)
    widths = 0
    for kind, _, inputs, outputs in layers[1:]:
        if kind == "fullyConnected":
            weights += (inputs + 1) * outputs
        widths += inputs
    # Hidden state, cell state, four gates and tanh(cell) at every padded step.
    time = max(map(len, data))
    activations = min(batch, len(data)) * (time * (channels + 7 * hidden + 1) + widths)
    # Training also needs gradients, Adam's two moments and the best checkpoint.
    if (5 if training else 1) * weights + activations > 32_000_000:
        raise FormaError(at, "E_LIMIT", "Sequence workspace too large. Reduce units or batch size.")


def _sample_dropout_mask(rng, rows, cols, p):
    """Deterministic inverted dropout mask matching both NumPy and pure-Python backends."""
    scale = 1.0 / (1.0 - p)
    return [[scale if rng.random() >= p else 0.0 for _ in range(cols)] for _ in range(rows)]


# ---------------------------------------------------------------------------
# Pure-Python math backend (zero external dependencies)
# ---------------------------------------------------------------------------


def _sigmoid_scalar(z):
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def _py_forward_backward(layers, params, sequences, targets, rng, training, *, evaluate=False):
    batch_size = len(sequences)
    cache = []
    cur = sequences

    for kind, key, in_dim, out_dim in layers:
        if kind == "lstm":
            h_dim = out_dim
            wx = params[key]["Wx"]
            wh = params[key]["Wh"]
            b = params[key]["b"]
            t_max = max(len(s) for s in cur)
            # Left-pad so every sequence finishes cleanly at step t_max - 1.
            x_pad = [[[0.0] * in_dim for _ in range(batch_size)] for _ in range(t_max)]
            mask = [[0.0] * batch_size for _ in range(t_max)]
            for j, seq in enumerate(cur):
                offset = t_max - len(seq)
                for k, row in enumerate(seq):
                    x_pad[offset + k][j] = row
                    mask[offset + k][j] = 1.0
            hs = [[[0.0] * h_dim for _ in range(batch_size)] for _ in range(t_max + 1)]
            cs = [[[0.0] * h_dim for _ in range(batch_size)] for _ in range(t_max + 1)]
            ig = [[[0.0] * h_dim for _ in range(batch_size)] for _ in range(t_max)]
            fg = [[[0.0] * h_dim for _ in range(batch_size)] for _ in range(t_max)]
            gg = [[[0.0] * h_dim for _ in range(batch_size)] for _ in range(t_max)]
            og = [[[0.0] * h_dim for _ in range(batch_size)] for _ in range(t_max)]
            tc = [[[0.0] * h_dim for _ in range(batch_size)] for _ in range(t_max)]
            for t in range(t_max):
                for j in range(batch_size):
                    if mask[t][j] == 0.0:
                        continue
                    xj = x_pad[t][j]
                    hj = hs[t][j]
                    cj = cs[t][j]
                    a = [
                        b[r]
                        + sum(wx[r][c] * xj[c] for c in range(in_dim))
                        + sum(wh[r][u] * hj[u] for u in range(h_dim))
                        for r in range(4 * h_dim)
                    ]
                    i_v = [_sigmoid_scalar(a[u]) for u in range(h_dim)]
                    f_v = [_sigmoid_scalar(a[h_dim + u]) for u in range(h_dim)]
                    g_v = [math.tanh(a[2 * h_dim + u]) for u in range(h_dim)]
                    o_v = [_sigmoid_scalar(a[3 * h_dim + u]) for u in range(h_dim)]
                    c_new = [f_v[u] * cj[u] + i_v[u] * g_v[u] for u in range(h_dim)]
                    tc_v = [math.tanh(c_new[u]) for u in range(h_dim)]
                    h_new = [o_v[u] * tc_v[u] for u in range(h_dim)]
                    cs[t + 1][j] = c_new
                    hs[t + 1][j] = h_new
                    ig[t][j], fg[t][j], gg[t][j], og[t][j], tc[t][j] = i_v, f_v, g_v, o_v, tc_v
            cache.append((kind, key, in_dim, h_dim, x_pad, mask, hs, cs, ig, fg, gg, og, tc))
            cur = hs[t_max]
        elif kind == "dropout":
            p = out_dim
            if training and p > 0.0:
                dmask = _sample_dropout_mask(rng, batch_size, in_dim, p)
                cur = [[cur[j][u] * dmask[j][u] for u in range(in_dim)] for j in range(batch_size)]
            else:
                dmask = None
            cache.append((kind, None, dmask))
        elif kind == "fullyConnected":
            w = params[key]["W"]
            b = params[key]["b"]
            inp = cur
            cur = [
                [b[r] + sum(w[r][c] * inp[j][c] for c in range(in_dim)) for r in range(out_dim)]
                for j in range(batch_size)
            ]
            cache.append((kind, key, in_dim, out_dim, inp))
        elif kind == "relu":
            inp = cur
            cur = [[max(0.0, v) for v in row] for row in inp]
            cache.append((kind, None, inp))
        elif kind == "softmax":
            probs = []
            losses = []
            for j, row in enumerate(cur):
                m_val = max(row)
                ex = [math.exp(v - m_val) for v in row]
                s_val = sum(ex)
                probs.append([e / s_val for e in ex])
                if targets is not None:
                    # Compute from logits even if the target probability underflows.
                    losses.append(math.log(s_val) - (row[targets[j]] - m_val))
            cur = probs
            cache.append((kind, None, probs))

    if targets is None:
        return cur

    loss = sum(losses) / batch_size
    if evaluate:
        return loss, cur, None
    # Fused softmax + cross-entropy gradient wrt logits.
    grad_cur = [
        [(cur[j][k] - (1.0 if k == targets[j] else 0.0)) / batch_size for k in range(len(cur[j]))]
        for j in range(batch_size)
    ]
    grads = {}
    for entry in reversed(cache):
        kind = entry[0]
        if kind == "softmax":
            continue
        if kind == "relu":
            inp = entry[2]
            grad_cur = [
                [g if v > 0.0 else 0.0 for g, v in zip(gr, ir)] for gr, ir in zip(grad_cur, inp)
            ]
        elif kind == "dropout":
            dmask = entry[2]
            if dmask is not None:
                grad_cur = [[g * m for g, m in zip(gr, mr)] for gr, mr in zip(grad_cur, dmask)]
        elif kind == "fullyConnected":
            _, key, in_dim, out_dim, inp = entry
            w = params[key]["W"]
            dw = [
                [sum(grad_cur[j][r] * inp[j][c] for j in range(batch_size)) for c in range(in_dim)]
                for r in range(out_dim)
            ]
            db = [sum(grad_cur[j][r] for j in range(batch_size)) for r in range(out_dim)]
            grads[key] = {"W": dw, "b": db}
            grad_cur = [
                [sum(grad_cur[j][r] * w[r][c] for r in range(out_dim)) for c in range(in_dim)]
                for j in range(batch_size)
            ]
        elif kind == "lstm":
            _, key, in_dim, h_dim, x_pad, mask, hs, cs, ig, fg, gg, og, tc = entry
            wh = params[key]["Wh"]
            t_max = len(x_pad)
            dh = grad_cur
            dc = [[0.0] * h_dim for _ in range(batch_size)]
            dwx = [[0.0] * in_dim for _ in range(4 * h_dim)]
            dwh = [[0.0] * h_dim for _ in range(4 * h_dim)]
            db = [0.0] * (4 * h_dim)
            for t in range(t_max - 1, -1, -1):
                next_dh = [[0.0] * h_dim for _ in range(batch_size)]
                next_dc = [[0.0] * h_dim for _ in range(batch_size)]
                for j in range(batch_size):
                    if mask[t][j] == 0.0:
                        next_dh[j] = dh[j]
                        next_dc[j] = dc[j]
                        continue
                    dhj = dh[j]
                    dcj = dc[j]
                    iv, fv, gv, ov, tcv = ig[t][j], fg[t][j], gg[t][j], og[t][j], tc[t][j]
                    cprev = cs[t][j]
                    da = [0.0] * (4 * h_dim)
                    for u in range(h_dim):
                        dc_act = dcj[u] + dhj[u] * ov[u] * (1.0 - tcv[u] * tcv[u])
                        da[u] = dc_act * gv[u] * iv[u] * (1.0 - iv[u])
                        da[h_dim + u] = dc_act * cprev[u] * fv[u] * (1.0 - fv[u])
                        da[2 * h_dim + u] = dc_act * iv[u] * (1.0 - gv[u] * gv[u])
                        da[3 * h_dim + u] = dhj[u] * tcv[u] * ov[u] * (1.0 - ov[u])
                        next_dc[j][u] = dc_act * fv[u]
                    xj = x_pad[t][j]
                    hj = hs[t][j]
                    for r in range(4 * h_dim):
                        dar = da[r]
                        db[r] += dar
                        for c in range(in_dim):
                            dwx[r][c] += dar * xj[c]
                        for u in range(h_dim):
                            dwh[r][u] += dar * hj[u]
                            next_dh[j][u] += dar * wh[r][u]
                dh, dc = next_dh, next_dc
            grads[key] = {"Wx": dwx, "Wh": dwh, "b": db}
    return loss, cur, grads


def _py_clip_and_adam(params, grads, m_state, v_state, step, rate, threshold):
    sq_norm = 0.0
    for key, gdict in grads.items():
        for name, arr in gdict.items():
            if isinstance(arr[0], list):
                sq_norm += sum(x * x for row in arr for x in row)
            else:
                sq_norm += sum(x * x for x in arr)
    norm = math.sqrt(sq_norm)
    scale = threshold / norm if threshold > 0.0 and norm > threshold else 1.0
    bc1 = 1.0 - 0.9**step
    bc2 = 1.0 - 0.999**step
    for key, pdict in params.items():
        for name, arr in pdict.items():
            garr = grads[key][name]
            marr = m_state[key][name]
            varr = v_state[key][name]
            if isinstance(arr[0], list):
                for r in range(len(arr)):
                    for c in range(len(arr[r])):
                        g = garr[r][c] * scale
                        m_val = 0.9 * marr[r][c] + 0.1 * g
                        v_val = 0.999 * varr[r][c] + 0.001 * g * g
                        marr[r][c] = m_val
                        varr[r][c] = v_val
                        arr[r][c] -= rate * (m_val / bc1) / (math.sqrt(v_val / bc2) + 1e-8)
            else:
                for i in range(len(arr)):
                    g = garr[i] * scale
                    m_val = 0.9 * marr[i] + 0.1 * g
                    v_val = 0.999 * varr[i] + 0.001 * g * g
                    marr[i] = m_val
                    varr[i] = v_val
                    arr[i] -= rate * (m_val / bc1) / (math.sqrt(v_val / bc2) + 1e-8)


def _py_zeros_like(params):
    out = {}
    for key, pdict in params.items():
        out[key] = {
            name: (
                [[0.0] * len(row) for row in arr] if isinstance(arr[0], list) else [0.0] * len(arr)
            )
            for name, arr in pdict.items()
        }
    return out


def _py_copy(params):
    return {
        key: {
            name: ([list(row) for row in arr] if isinstance(arr[0], list) else list(arr))
            for name, arr in pdict.items()
        }
        for key, pdict in params.items()
    }


# ---------------------------------------------------------------------------
# Fast vectorized NumPy backend (identical math & deterministic rng draws)
# ---------------------------------------------------------------------------


def _np_sigmoid(x, np):
    # Both arms of np.where are evaluated, so neither may exponentiate a large positive.
    small = np.exp(-np.abs(x))
    return np.where(x >= 0.0, 1.0 / (1.0 + small), small / (1.0 + small))


def _np_forward_backward(layers, params, sequences, targets, rng, training, np, *, evaluate=False):
    batch_size = len(sequences)
    cache = []
    cur = sequences

    for kind, key, in_dim, out_dim in layers:
        if kind == "lstm":
            h_dim = out_dim
            wx = params[key]["Wx"]
            wh = params[key]["Wh"]
            b = params[key]["b"]
            t_max = max(len(s) for s in cur)
            x_pad = np.zeros((t_max, batch_size, in_dim), dtype=np.float64)
            mask = np.zeros((t_max, batch_size), dtype=np.float64)
            for j, seq in enumerate(cur):
                length = len(seq)
                x_pad[t_max - length :, j, :] = seq
                mask[t_max - length :, j] = 1.0
            hs = np.zeros((t_max + 1, batch_size, h_dim), dtype=np.float64)
            cs = np.zeros((t_max + 1, batch_size, h_dim), dtype=np.float64)
            ig = np.zeros((t_max, batch_size, h_dim), dtype=np.float64)
            fg = np.zeros((t_max, batch_size, h_dim), dtype=np.float64)
            gg = np.zeros((t_max, batch_size, h_dim), dtype=np.float64)
            og = np.zeros((t_max, batch_size, h_dim), dtype=np.float64)
            tc = np.zeros((t_max, batch_size, h_dim), dtype=np.float64)
            for t in range(t_max):
                m_t = mask[t][:, None]
                a = x_pad[t] @ wx.T + hs[t] @ wh.T + b
                i_t = _np_sigmoid(a[:, :h_dim], np)
                f_t = _np_sigmoid(a[:, h_dim : 2 * h_dim], np)
                g_t = np.tanh(a[:, 2 * h_dim : 3 * h_dim])
                o_t = _np_sigmoid(a[:, 3 * h_dim :], np)
                c_new = f_t * cs[t] + i_t * g_t
                tc_t = np.tanh(c_new)
                h_new = o_t * tc_t
                cs[t + 1] = m_t * c_new + (1.0 - m_t) * cs[t]
                hs[t + 1] = m_t * h_new + (1.0 - m_t) * hs[t]
                ig[t], fg[t], gg[t], og[t], tc[t] = i_t, f_t, g_t, o_t, tc_t
            cache.append((kind, key, in_dim, h_dim, x_pad, mask, hs, cs, ig, fg, gg, og, tc))
            cur = hs[t_max]
        elif kind == "dropout":
            p = out_dim
            if training and p > 0.0:
                dmask = np.asarray(
                    _sample_dropout_mask(rng, batch_size, in_dim, p), dtype=np.float64
                )
                cur = cur * dmask
            else:
                dmask = None
            cache.append((kind, None, dmask))
        elif kind == "fullyConnected":
            w = params[key]["W"]
            b = params[key]["b"]
            inp = cur
            cur = inp @ w.T + b
            cache.append((kind, key, in_dim, out_dim, inp))
        elif kind == "relu":
            inp = cur
            cur = np.maximum(inp, 0.0)
            cache.append((kind, None, inp))
        elif kind == "softmax":
            shifted = cur - cur.max(axis=1, keepdims=True)
            ex = np.exp(shifted)
            normalizer = ex.sum(axis=1, keepdims=True)
            cur = ex / normalizer
            cache.append((kind, None, cur))

    if targets is None:
        return cur.tolist()

    ys = np.asarray(targets, dtype=np.int64)
    rows_idx = np.arange(batch_size)
    loss = float(np.mean(np.log(normalizer[:, 0]) - shifted[rows_idx, ys]))
    if evaluate:
        return loss, cur.tolist(), None
    grad_cur = cur.copy()
    grad_cur[rows_idx, ys] -= 1.0
    grad_cur /= batch_size
    grads = {}
    for entry in reversed(cache):
        kind = entry[0]
        if kind == "softmax":
            continue
        if kind == "relu":
            inp = entry[2]
            grad_cur = grad_cur * (inp > 0.0)
        elif kind == "dropout":
            dmask = entry[2]
            if dmask is not None:
                grad_cur = grad_cur * dmask
        elif kind == "fullyConnected":
            _, key, in_dim, out_dim, inp = entry
            w = params[key]["W"]
            grads[key] = {"W": grad_cur.T @ inp, "b": grad_cur.sum(axis=0)}
            grad_cur = grad_cur @ w
        elif kind == "lstm":
            _, key, in_dim, h_dim, x_pad, mask, hs, cs, ig, fg, gg, og, tc = entry
            wh = params[key]["Wh"]
            t_max = x_pad.shape[0]
            dh = grad_cur
            dc = np.zeros((batch_size, h_dim), dtype=np.float64)
            dwx = np.zeros_like(params[key]["Wx"])
            dwh = np.zeros_like(wh)
            db = np.zeros_like(params[key]["b"])
            for t in range(t_max - 1, -1, -1):
                m_t = mask[t][:, None]
                dh_act = dh * m_t
                dc_act = dc * m_t + dh_act * og[t] * (1.0 - tc[t] * tc[t])
                di = dc_act * gg[t] * ig[t] * (1.0 - ig[t])
                df = dc_act * cs[t] * fg[t] * (1.0 - fg[t])
                dg = dc_act * ig[t] * (1.0 - gg[t] * gg[t])
                do = dh_act * tc[t] * og[t] * (1.0 - og[t])
                da = np.concatenate((di, df, dg, do), axis=1)
                dwx += da.T @ x_pad[t]
                dwh += da.T @ hs[t]
                db += da.sum(axis=0)
                dh = dh * (1.0 - m_t) + da @ wh
                dc = dc * (1.0 - m_t) + dc_act * fg[t]
            grads[key] = {"Wx": dwx, "Wh": dwh, "b": db}
    return loss, cur.tolist(), grads


def _np_clip_and_adam(params, grads, m_state, v_state, step, rate, threshold, np):
    sq_norm = sum(float(np.sum(arr * arr)) for gdict in grads.values() for arr in gdict.values())
    norm = math.sqrt(sq_norm)
    scale = threshold / norm if threshold > 0.0 and norm > threshold else 1.0
    bc1 = 1.0 - 0.9**step
    bc2 = 1.0 - 0.999**step
    for key, pdict in params.items():
        for name, arr in pdict.items():
            g = grads[key][name] * scale
            m_state[key][name] = 0.9 * m_state[key][name] + 0.1 * g
            v_state[key][name] = 0.999 * v_state[key][name] + 0.001 * (g * g)
            arr -= rate * (m_state[key][name] / bc1) / (np.sqrt(v_state[key][name] / bc2) + 1e-8)


def _eval_split(layers, params, sequences, targets, rng, use_numpy, np_mod, batch, at):
    """Score without dropout or gradients, bounding padding to one batch at a time."""
    n = len(targets)
    loss, correct = 0.0, 0
    for start in range(0, n, batch):
        xs = sequences[start : start + batch]
        ys = targets[start : start + batch]
        args = (layers, params, xs, ys, rng, False)
        if use_numpy:
            value, probs, _ = _np_forward_backward(*args, np_mod, evaluate=True)
        else:
            value, probs, _ = _py_forward_backward(*args, evaluate=True)
        if not math.isfinite(value):
            raise FormaError(at, "E_NEURAL", "Non-finite sequence evaluation loss.")
        loss += value * len(xs)
        correct += sum(max(range(len(p)), key=p.__getitem__) == y for p, y in zip(probs, ys))
    return loss / n, correct / n


def _to_python_params(params, use_numpy):
    if not use_numpy:
        return _py_copy(params)
    return {
        key: {name: arr.tolist() for name, arr in pdict.items()} for key, pdict in params.items()
    }


def train_sequence(
    engine,
    net_fn,
    obj_fn,
    train_x,
    train_y,
    opts,
    at,
    *,
    _force_python=False,
):
    sequences, channels = _extract_sequences(train_x, at)
    labels, num_classes = _extract_labels(train_y, len(sequences), at)

    has_val_x = "validationData" in opts
    has_val_y = "validationLabels" in opts
    if has_val_x != has_val_y:
        raise FormaError(at, "E_ARG", "Provide both validationData and validationLabels.")
    val_seqs = val_labels = None
    if has_val_x:
        val_seqs, val_channels = _extract_sequences(opts["validationData"], at)
        if val_channels != channels:
            raise FormaError(
                at,
                "E_SHAPE",
                f"Validation data has {val_channels} channels, expected {channels}.",
            )
        val_labels, _ = _extract_labels(opts["validationLabels"], len(val_seqs), at, num_classes)

    epochs = integer(opts.get("epochs", 50), at)
    batch = integer(opts.get("batch", 32), at)
    rate = number(opts.get("rate", scalar(0.005)), at)
    threshold = number(opts.get("gradientThreshold", scalar(1.0)), at)
    seed = integer(opts.get("seed", 42), at)
    if epochs < 1 or batch < 1 or not (0.0 < rate <= 1.0) or threshold < 0.0:
        raise FormaError(
            at,
            "E_ARG",
            "Use positive epochs/batch, rate in (0, 1], and nonnegative gradientThreshold.",
        )

    nodes, layers = _compile_graph(engine, net_fn, obj_fn, channels, num_classes, at)
    _check_workspace(layers, sequences, batch, at, training=True)
    if has_val_x:
        _check_workspace(layers, val_seqs, batch, at, training=True)
    rng = random.Random(seed)
    py_params, param_count = _init_params(layers, rng)

    use_numpy = HAS_NUMPY and not _force_python
    np_mod = None
    if use_numpy:
        import numpy as np_mod

        params = {
            key: {name: np_mod.asarray(arr, dtype=np_mod.float64) for name, arr in pdict.items()}
            for key, pdict in py_params.items()
        }
        del py_params
        m_state = {
            key: {name: np_mod.zeros_like(arr) for name, arr in pdict.items()}
            for key, pdict in params.items()
        }
        v_state = {
            key: {name: np_mod.zeros_like(arr) for name, arr in pdict.items()}
            for key, pdict in params.items()
        }
    else:
        params = py_params
        m_state = _py_zeros_like(params)
        v_state = _py_zeros_like(params)

    n_train = len(sequences)
    indices = list(range(n_train))
    step = 0
    best_epoch = 1
    best_metric = math.inf
    best_params = None
    loss_history = []
    val_history = []

    def evaluate(weights, xs, ys):
        return _eval_split(layers, weights, xs, ys, rng, use_numpy, np_mod, batch, at)

    for epoch in range(1, epochs + 1):
        rng.shuffle(indices)
        epoch_loss = 0.0
        for start in range(0, n_train, batch):
            engine.tick(at)
            idx = indices[start : start + batch]
            bx = [sequences[i] for i in idx]
            by = [labels[i] for i in idx]
            if use_numpy:
                batch_loss, _, grads = _np_forward_backward(
                    layers, params, bx, by, rng, True, np_mod
                )
            else:
                batch_loss, _, grads = _py_forward_backward(layers, params, bx, by, rng, True)
            if not math.isfinite(batch_loss):
                raise FormaError(at, "E_NEURAL", "Non-finite loss during sequence training.")
            step += 1
            if use_numpy:
                _np_clip_and_adam(params, grads, m_state, v_state, step, rate, threshold, np_mod)
            else:
                _py_clip_and_adam(params, grads, m_state, v_state, step, rate, threshold)
            epoch_loss += batch_loss * len(idx)
        train_loss = epoch_loss / n_train
        loss_history.append(train_loss)

        # Compare complete checkpoints with dropout disabled, never an average
        # of losses from different weight updates.
        if has_val_x:
            metric, _ = evaluate(params, val_seqs, val_labels)
            val_history.append(metric)
        else:
            metric, _ = evaluate(params, sequences, labels)
        if metric < best_metric:
            best_metric = metric
            best_epoch = epoch
            best_params = _to_python_params(params, use_numpy)

    # Restore best-validation (or best-training) checkpoint and measure final metrics.
    if use_numpy:
        eval_params = {
            key: {name: np_mod.asarray(arr, dtype=np_mod.float64) for name, arr in pdict.items()}
            for key, pdict in best_params.items()
        }
    else:
        eval_params = best_params

    final_train_loss, final_train_acc = evaluate(eval_params, sequences, labels)
    if has_val_x:
        final_val_loss, final_val_acc = evaluate(eval_params, val_seqs, val_labels)

    model = SequenceModel(
        nodes=nodes,
        layers=layers,
        params=best_params,
        input_channels=channels,
        num_classes=num_classes,
        parameter_count=param_count,
    )
    return {
        "network": model,
        "parameters": scalar(param_count),
        "bestEpoch": scalar(best_epoch),
        "loss": scalar(float(final_train_loss)),
        "accuracy": scalar(float(final_train_acc)),
        "hasValidation": scalar(has_val_x),
        "validationLoss": scalar(float(final_val_loss)) if has_val_x else None,
        "validationAccuracy": scalar(float(final_val_acc)) if has_val_x else None,
        "lossHistory": tuple(scalar(float(v)) for v in loss_history),
        "validationHistory": tuple(scalar(float(v)) for v in val_history),
    }


def predict_sequence(model, data, at, *, _force_python=False):
    if not isinstance(model, SequenceModel):
        raise FormaError(at, "E_TYPE", "Expected a trained SequenceModel.")
    sequences, channels = _extract_sequences(data, at)
    if channels != model.input_channels:
        raise FormaError(
            at,
            "E_SHAPE",
            f"Expected {model.input_channels} input channels, got {channels}.",
        )
    use_numpy = HAS_NUMPY and not _force_python
    rng = random.Random(0)
    batch = 32
    _check_workspace(model.layers, sequences, batch, at, training=False)
    if use_numpy:
        import numpy as np_mod

        params = {
            key: {name: np_mod.asarray(arr, dtype=np_mod.float64) for name, arr in pdict.items()}
            for key, pdict in model.params.items()
        }
    probs = []
    for start in range(0, len(sequences), batch):
        xs = sequences[start : start + batch]
        if use_numpy:
            rows = _np_forward_backward(model.layers, params, xs, None, rng, False, np_mod)
        else:
            rows = _py_forward_backward(model.layers, model.params, xs, None, rng, False)
        if not all(math.isfinite(p) for row in rows for p in row):
            raise FormaError(at, "E_NEURAL", "Non-finite sequence prediction.")
        probs.extend(rows)
    return tuple(tuple(scalar(float(p)) for p in row) for row in probs)


def run(engine, name, args, kw, at):
    if name == "trainSequence":
        return train_sequence(engine, args[0], args[1], args[2], args[3], kw, at)
    if name == "predictSequence":
        return predict_sequence(args[0], args[1], at)
    raise FormaError(at, "E_UNSUPPORTED", f"Unknown sequence operation {name}.")
