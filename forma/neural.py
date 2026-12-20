"""Forma-facing graph builders. Scalar tracing works without the tensor extra."""

import math
import tarfile
import zipfile

from .library import TRACE_OPS
from .syntax import FormaError
from .tape import Trace, number, scalar_result
from .types import ANY, BOOL, INT, REAL, STR, Type, array, expect
from .values import integer, scalar

TRACE = Type("Trace")
MODEL = Type("Recognizer")
SEQ_MODEL = Type("SequenceModel")
FIGURE = Type("Figure")
APPROX = Type("Approx", (REAL,))
RESULTS = {
    "primal": APPROX,
    "backward": APPROX,
    "readImage": FIGURE,
    "prepareIAM": Type(
        "Dataset", fields=dict.fromkeys(("train", "validation", "validation2", "test"), INT)
    ),
    "loadCTC": MODEL,
    "decodeCTC": Type("Reading", fields={"text": STR, "confidence": APPROX}),
    "evaluateCTC": Type("Metrics", fields={"lines": INT, "cer": APPROX, "wer": APPROX}),
    "trainCTC": Type("Training", fields={"epoch": INT, "cer": APPROX, "path": STR}),
    "analyzeNetwork": Type(
        "NetworkAnalysis",
        fields={
            "layers": INT,
            "connections": INT,
            "parameters": INT,
            "warnings": INT,
            "errors": INT,
            "inputShape": array(("?",), INT),
            "outputShape": array(("?",), INT),
        },
    ),
    "trainSequence": Type(
        "SequenceTraining",
        fields={
            "network": SEQ_MODEL,
            "parameters": INT,
            "bestEpoch": INT,
            "loss": APPROX,
            "accuracy": APPROX,
            "hasValidation": BOOL,
            "validationLoss": APPROX,
            "validationAccuracy": APPROX,
            "lossHistory": array(("?",), APPROX),
            "validationHistory": array(("?",), APPROX),
        },
    ),
}


def _sequence_inputs(data, labels, at):
    """Check known batch dimensions without running a network or inspecting data."""
    if data != ANY and data.name != "Seq" and len(data.dims) != 3:
        raise FormaError(at, "E_SHAPE", "Use [batch, time, channels] or a seq of matrices.")
    if labels != ANY and labels.name != "Seq" and len(labels.dims) != 1:
        raise FormaError(at, "E_SHAPE", "Supply one integer class label per sequence.")
    if labels.dims:
        expect(labels.element, INT, at)
    if data.dims and labels.dims:
        n, m = data.dims[0], labels.dims[0]
        if isinstance(n, int) and isinstance(m, int) and n != m:
            raise FormaError(at, "E_SHAPE", f"Expected {n} labels, got {m}.")


def result_type(name, vals, opts, at):
    params = {
        "tracked": [REAL],
        "relu": [TRACE],
        "batchNorm": [TRACE],
        "toSequence": [TRACE],
        "softmax": [TRACE],
        "primal": [TRACE],
        "backward": [TRACE, TRACE],
        "dropout": [TRACE, REAL],
        "ctcLoss": [TRACE, TRACE],
        "crossEntropy": [TRACE, TRACE],
        "conv2d": [TRACE, TRACE],
        "maxPool": [TRACE, ANY],
        "weight": [STR, ANY],
        "lstm": [TRACE, STR, INT],
        "fullyConnected": [TRACE, STR, INT],
        "loadCTC": [ANY, STR],
        "trainCTC": [ANY, ANY, STR, STR],
        "prepareIAM": [STR],
        "readImage": [STR],
        "decodeCTC": [MODEL, FIGURE],
        "evaluateCTC": [MODEL, STR],
        "analyzeNetwork": [ANY],
        "trainSequence": [ANY, ANY, ANY, ANY],
        "predictSequence": [SEQ_MODEL, ANY],
    }
    for got, expected in zip(vals, params[name], strict=True):
        expect(got, expected, at)
    for k, got in opts.items():
        if k in ("input", "validationData", "validationLabels"):
            continue
        expect(
            got,
            STR
            if k in ("device", "init", "split", "augment")
            else REAL
            if k in ("rate", "ema", "gradientThreshold")
            else INT,
            at,
        )
    if name == "trainSequence":
        for fn, arities in ((vals[0], (1, 2)), (vals[1], (2,))):
            if fn != ANY and (
                fn.name != "Function"
                or (fn.signature is not None and len(fn.signature) not in arities)
            ):
                raise FormaError(
                    at, "E_TYPE", "Supply a network function and a two-argument loss function."
                )
        _sequence_inputs(vals[2], vals[3], at)
        if ("validationData" in opts) != ("validationLabels" in opts):
            raise FormaError(at, "E_ARG", "Provide both validationData and validationLabels.")
        if "validationData" in opts:
            _sequence_inputs(opts["validationData"], opts["validationLabels"], at)
    if name == "predictSequence":
        _sequence_inputs(vals[1], ANY, at)
        dims = vals[1].dims
        return array((dims[0] if len(dims) == 3 else "?", "?"), APPROX)
    return TRACE if name in TRACE_OPS else RESULTS[name]


def dimensions(value, count, at):
    if not isinstance(value, tuple) or len(value) != count:
        raise ValueError(f"Expected {count} dimensions")
    shape = tuple(integer(v, at) for v in value)
    if min(shape) < 1 or math.prod(shape) > 32_000_000:
        raise ValueError("Invalid or excessive shape")
    return shape


def build(name, args, opts, at):
    x = args[0]
    if name == "tracked":
        return Trace("tracked", arg=number(x, at))
    if name in ("backward", "primal"):
        return scalar_result(x, args[1] if name == "backward" else None, at)
    if name == "weight":
        init = opts.get("init", "he")
        if not isinstance(x, str) or not x or init not in ("he", "zeros", "ones", "xavier"):
            raise ValueError("Give a weight a name and a valid initializer")
        return Trace(name, arg=(x, dimensions(args[1], 4, at), init))
    arg = None
    if name in ("lstm", "fullyConnected"):
        key = args[1]
        units = integer(args[2], at)
        limit = 4096 if name == "lstm" else 65536
        if not isinstance(key, str) or not 1 <= len(key.strip()) <= 48 or not key.isprintable():
            raise ValueError(f"Give {name} a printable layer name of 1 to 48 characters")
        if not 1 <= units <= limit:
            raise ValueError(f"Use between 1 and {limit} units for {name}")
        arg = (key.strip(), units)
    if name == "maxPool":
        arg = dimensions(args[1], 2, at)
    if name == "dropout":
        arg = number(args[1], at)
        if not 0 <= arg < 1:
            raise ValueError("Drop probability must be in [0,1)")
    if name == "conv2d":
        arg = integer(opts.get("dilation", 1), at)
        if not 1 <= arg <= 128:
            raise ValueError("Use a horizontal dilation between 1 and 128")
    parents = tuple(args) if name in ("conv2d", "ctcLoss", "crossEntropy") else (x,)
    if not all(isinstance(v, Trace) for v in parents):
        raise ValueError("Expected a trace")
    return Trace(name, parents, arg)


def neural(engine, name, args, kw, at):
    if name == "analyzeNetwork":
        from .architecture import analyze

        return analyze(engine, args[0], kw, at)
    if engine.mode == "exact":
        raise FormaError(at, "E_MODE", "Neural operations use numerical arithmetic.")
    try:
        if name in TRACE_OPS or name in ("primal", "backward"):
            return build(name, args, kw, at)
        if name in ("trainSequence", "predictSequence"):
            from .sequence import run as run_sequence

            return run_sequence(engine, name, args, kw, at)
        if name == "prepareIAM":
            from .iam import prepare

            counts = prepare(args[0], engine.session.output)
            return {key: scalar(n) for key, n in counts.items()}
        from .recognition import run

        options = {
            k: v
            if k in ("device", "split", "augment")
            else number(v, at)
            if k in ("rate", "ema")
            else integer(v, at)
            for k, v in kw.items()
        }
        return run(engine, name, args, options, at)
    except ImportError as exc:
        raise FormaError(
            at, "E_UNSUPPORTED", "Install the handwriting extra to use tensors."
        ) from exc
    except (
        ValueError,
        OSError,
        TypeError,
        RuntimeError,
        ArithmeticError,
        EOFError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as exc:
        raise FormaError(at, "E_NEURAL", f"{name} failed. {exc}") from exc
