"""Library signatures. Names remain shadowable in user scopes."""

SIGNATURES = {}
EFFECTS = {"print", "display", "show", "save"}
NETWORK_IO = {"prepareIAM", "readImage", "trainCTC", "loadCTC", "evaluateCTC"}
EFFECTS.update(NETWORK_IO)
TRACE_OPS = {
    "tracked",
    "relu",
    "weight",
    "conv2d",
    "batchNorm",
    "maxPool",
    "dropout",
    "toSequence",
    "ctcLoss",
    "lstm",
    "fullyConnected",
    "softmax",
    "crossEntropy",
}
NEURAL = (
    TRACE_OPS
    | NETWORK_IO
    | {"primal", "backward", "decodeCTC", "analyzeNetwork", "trainSequence", "predictSequence"}
)
REDUCTIONS = {"sum", "mean", "product"}
SPECIAL = REDUCTIONS | {
    "subst",
    "exact",
    "numeric",
    "typeOf",
    "check",
    "solve",
    "root",
    "ode",
    "pde",
    "plot",
    "parametric",
    "surface",
    "heatmap",
    "contour",
}


def register(names, lo=1, hi=1, options=""):
    for name in names.split():
        SIGNATURES[name] = (lo, hi, set(options.split()))


register("tracked relu batchNorm toSequence softmax primal prepareIAM readImage")
register("backward maxPool dropout ctcLoss crossEntropy predictSequence", 2, 2)
register("lstm fullyConnected", 3, 3)
register("analyzeNetwork", 1, 1, "input classes")
register(
    "trainSequence",
    4,
    4,
    "validationData validationLabels epochs batch rate gradientThreshold seed",
)
register("decodeCTC", 2, 2, "views")
register("weight", 2, 2, "init")
register("conv2d", 2, 2, "dilation")
register("trainCTC", 4, 4, "epochs batch rate seed device limit augment ema")
register("loadCTC", 2, 2, "device")
register("evaluateCTC", 2, 2, "batch split limit views")


register(
    "sin cos tan asin acos atan sinh cosh tanh exp log abs sqrt real imag complex conjugate floor ceil asInt"
)
register("typeOf check info exact conditions simplify expand factor transpose adjoint display")
register("det permanent")
register("verify", 1, 1, "refute")
register("numeric", 1, 1, "digits")
register("map compose sum mean product dot linearSolve interval", 2, 2)
register("grad jacobian hessian", 2, 2, "method step scheme")
register("root", 2, 2, "method backend atol rtol steps guarantee")
register("near", 2, 2, "atol rtol")
register("range", 2, 2, "step")
register("reshape", 2, None)
register("contract ode pde", 4, 4)
register("diff", 2, 3, "method side convention step scheme")
register("integrate", 2, 4, "method backend atol rtol steps guarantee")
register("limit", 3, 3, "side")
register("subst", 2, None)
register(
    "solve",
    1,
    2,
    "policy method backend start atol rtol gap steps seconds rate batch seed guarantee step",
)
register("print seq set", 0, None)
register("lex", 1, None)
register("pareto", 0, 0, "limit")
register("point weighted table", 0, 0, "*")
register("plot", 1, 2, "x y color")
register("parametric", 2, 2, "color")
register("heatmap surface contour", 3, 3)
register("beveledMesh", 2, 2, "rise inset rim fill shine view up")
register("networkDiagram", 1, 1, "input classes title detail palette labels edges")
register("line", 0, 0, "width")
register("points", 0, 0, "size")
register("bars", 0, 0)
register("band", 0, 0, "low high")
register("histogram", 0, 0, "bins")
register("scale", 0, 0, "x y")
register("labels", 0, 0, "title x y")
register("col theme facet")
register("save", 2, 2, "width height")
register("show", 1, 1, "target width height")
