# Forma 0.1 CLI guide

Follow the [Forma Primer](Forma-Primer.md) for a first session or choose a [standalone tutorial](tutorials.md). In the REPL, use `:type expr` to inspect a type, `:check expr` to see its obligations and effects, and `:help` to list commands. For scripts, `forma check --json file.forma` and `forma verify --json file.forma` emit structured reports.

If the input file or standard input cannot be read as UTF-8, `check --json` and `verify --json` exit with code 1 and report `status`, `code` (`E_IO`), `file` and `message`. Read JSON from standard output, except when `--emit-lean -` sends the report to standard error. See [both streams in Python](../examples/json_diagnostics.py).

## Notebook cells

Use [`forma.notebook.Notebook`](../examples/reactive_notebook.py) from Python. `add_cell(source, cell_id)` and `insert_cell(index, source, cell_id)` return IDs. Omit the ID to generate one. `dependencies(id)` lists direct providers and `dependents(id)` lists all downstream users in document order. Use `replace_cell(id, source)` or `delete_cell(id)` for edits.

`run_cell(id)` runs any missing dependencies first. `run_stale()` runs only ready pending or invalidated cells. `run_all()` starts over. Inspect `cell(id).status`, `.outputs`, `.value`, `.error` and `.figures` or call `summary()` for the whole notebook. With the plots extra, final figures render automatically into `output_dir`. Pass `auto_display=False` to render only explicit display requests. `check_cell(id)` and `verify_cell(id)` work without executing cells.

## Source

Use UTF-8 `.forma` files. Names are case sensitive and normalized to NFC. Use `#` for comments. Newlines and semicolons separate statements. Parentheses and brackets allow a formula to span lines. Inside braces, newlines still separate statements.

```forma
offset := 1/3
f(t) := t^2 + offset
symbol x: Real
print(f(2), diff(f(x), x))
```

- `:=` defines a name or function. `=` and `==` both test equality or construct a symbolic equation. `<-` updates a local variable declared with `var`. Write `x < -1` with a space to compare.
- Use `2*x` for multiplication and `2^3^2` for a right-associated power. The sign in `-2^2` applies after exponentiation.
- Numbers, including finite decimal and scientific literals, start exact. `pi`, `e` and `im` are built in. Real square roots require nonnegative inputs. Select complex arithmetic explicitly with `sqrt(complex(-1))`.
- Declare unknowns with `symbol`. Use `Int`, `Rat`, `Real`, `Imaginary`, `Complex` or `Binary` when the domain matters. Real calculus can constrain an unannotated symbol. A domain-sensitive equation may require an annotation.
- Functions close over previous bindings. A parameter can specialize independently at each call. `typeOf(expr)` and `check(expr)` inspect code without running it. An unresolved static type is shown as `?`. The checker is conservative and some shape, type and domain failures surface only when executed.

## Conditions and evidence

```forma
symbol x: Real
ratio := simplify(x/x)
print(ratio, conditions(ratio))
print(subst(ratio, x = 4))
print(assuming x >= 0 { simplify(sqrt(x^2)) })
print(simplify(sqrt(x^2)))
```

A simplified quotient still requires a nonzero denominator. Replacing x by zero in `ratio` raises `E_DOMAIN`. A lexical assumption travels with the value it justifies. Contradiction detection covers single-variable inequalities and conjunctions of rational linear equalities, inequalities and disequalities in up to eight real variables.

`check(...).obligations` lists the conditions the checker could not establish without running the expression. For example, `check(if x = 0 then 0 else 1/x)` leaves no obligation. Replacing `1/x` with `1/y` leaves `not (x = 0) => y != 0`. Facts from comparisons in `if`, `while` and `assuming` apply to the bindings they tested. Shadowing a name or updating a cell prevents reuse of that fact for the new value.

The checker tracks division, literal rational powers, `sqrt`, `log`, `tan`, `asin`, `acos` and indexing into arrays of known or symbolic size. For literal and symbolic `1..n` ranges it tracks the reached bounds, including descending `range(n, 1, step: -1)` and stepped literal ranges, tied to binding identity and cell write versions. These checks cover simple comparisons and bounds. General nonlinear implications and complex branch conditions remain incomplete.

```forma
symbol t: Real
answer := root(t + sin(t) = 1, t in interval(0, 1))
print(answer, info(answer))
print(numeric(pi, digits: 30))
```

`exact(...)` forbids numerical fallback. `numeric(...)` requests a target precision in significant decimal digits, default 16. Rounded values print with ≈. For approximate comparisons use `near(a, b, atol: 1e-10, rtol: 1e-10)`. A residual or numerical error estimate is not a rigorous bound.

The default `--budget 256` gates exact attempts for scalar equations and definite integrals. One unit covers the request and one additional unit covers each operation counted by SymPy in the residual or integrand. The cost estimate controls admission to the symbolic routine. It cannot interrupt an individual backend call. To exercise fallback, run the following command.

```sh
forma run --budget 0 -e "symbol x: Real; info(root(cos(x)=x, x in interval(0,1)))"
```

`--steps` defaults to 1,000,000 evaluator visits per submission. It also counts numerical root iterations, ODE steps and model index expansion. Recursive programs are additionally subject to Python's recursion depth.

## Programs and collections

```forma
record Sample {
    time: Real
    value
}

sumSquares(n: Int) := do {
    var total := 0
    for i in 1..n {
        total <- total + i^2
    }
    total
}

proc report(n: Int) {
    print(Sample(0, sumSquares(n)))
}
report(4)
```

Use `if condition then a else b`, `while condition { ... }`, `fn(t) => t+1`, `map` and `compose`. Ordinary functions are pure. Put output in a procedure or at top level. A symbolic predicate can describe a scalar piecewise value. A loop or effect needs a decided condition.

```forma
A := [[1,2,3], [4,5,6]]
v := [1,2,3]
print(A*v, A[2,3], dot(v,v), v ./ 6)
print([j^2 for j in 1..3])
print(sum(j in 1..3, v[j]^2))
```

Indices and tensor axes start at 1. Ranges include reachable endpoints. Use `range(5,1,step: -2)` to count down. `interval(0,1)` describes a continuous domain. Arrays are rectangular. Use `seq` for variable-length members. Other operations include `set`, `mean`, `product`, `.*`, `.^`, `transpose`, `adjoint`, `linearSolve`, `reshape` and `contract`. Static shape checks cover array literals, immutable integer bindings, symbolic array dimensions (including call-site dimension unification and substitution), comprehensions over literal and nonnegative symbolic `1..n` ranges, `map`, `dot`, `transpose`, `adjoint`, `linearSolve`, `reshape` and `contract`. General dynamic and arithmetic dimension expressions remain partial.

An import such as `import Geometry as g` loads `Geometry.forma` once per session. Start that file with `module Geometry`, define the function and finish with `export volume`. Call `g.volume(2)` from the importing file. Exported names are qualified. Import cycles are rejected.

### Determinant and permanent

For a square numeric matrix, `det(A)` sums products with permutation signs. `permanent(A)` adds the same products with coefficient +1. For `[[a,b],[c,d]]` these are `a*d - b*c` and `a*d + b*c`. Symbolic guards and approximation status survive cancellation. The permanent uses subset dynamic programming and supports orders up to 12. Try [counting valid draws](../examples/matrix-counts.forma).

## Calculus and equations

```forma
symbol x: Real, y: Real
f(x,y) := x^2*y + sin(y)
print(grad(f(x,y), [x,y]))
print(hessian(f(x,y), [x,y]))
print(jacobian([x*y, x+y], [x,y]))
print(integrate(x^2, x, 1, 0))
print(limit(sin(x)/x, x, 0))
print(solve([x+y=5, x-y=1], [x,y]).values)
```

`diff(expr, x, n)` uses symbolic differentiation and guards `abs` and `Piecewise` derivative kinks where one-sided limits disagree.

Pass a pure function and a real evaluation point to get a derivative at that point. Compare the three forms on the box volume.

```forma
volume(t) := t * (12 - 2*t)^2
symbol x: Real
print(factor(diff(volume(x), x)))
print(diff(volume, 2), diff(volume, 2, 2))
estimate := diff(volume, 2, method: "finite_difference", step: 1/100)
print(estimate, info(estimate).derivativeKind)
```

The first line of output is a symbolic formula. The second gives the slope 0 and second derivative −48 at the best cut. The third gives a sampled estimate of the slope. For this cubic the central difference at step 0.01 is 0.0004.

- `diff(f, x0, n)`, `grad(f, pt)`, `jacobian(f, pt)` and `hessian(f, pt)` use forward-mode automatic differentiation on supported pure programs. The evaluator propagates truncated Taylor series through local variables, loops, recursion, elementary functions, symbolic `subst` and `assuming`, matrix powers and inverses (`A^-1`), implicit `linearSolve(A, b)` systems, and tensor operations (`reshape`, `transpose`, `adjoint`, `contract`). Results record `derivativeKind: "automatic"`. Integer inputs can specify evaluation points for a function of real variables. A function declared only on integers has no such derivative.
- At a detected branch boundary (including `if`, `abs`, `floor`, `ceil`, and interval `in` membership) Forma checks continuity and agreement of the two sides. A kink or jump normally raises `E_DOMAIN`. For a one-sided derivative of a scalar function use `side: "left"` or `side: "right"`. For a continuous first-order kink, `convention: "clarke"` requests the interval of one-sided slopes. Unresolved boundaries and multivariable Hessians crossing a branch boundary are rejected conservatively.
- For a numerical estimate use `method: "finite_difference"` with a positive `step`. Supported schemes are `"central"`, `"forward"` and `"backward"` for derivative orders 1 through 6. A sampled Hessian requires the central scheme. Forma checks the center and sample domains. Samples alone cannot establish differentiability or bound the error. The reported order describes the truncation error for sufficiently smooth functions.

`integrate(expr, x)` displays an additive constant convention. Use four arguments for oriented definite integrals. Definite `integrate` accepts `method: "tanh_sinh"` (`backend: "mpmath"`) for numerical estimates and `method: "interval"` (`backend: "forma"`) with `atol`, `rtol`, `steps` and `guarantee: "verified"` for adaptive pure-rational Taylor-jet interval enclosures (`evidence: "checked_enclosure"`, exact rational `error.lower`/`error.upper` and a rigorous stored-value `error.bound`, or `evidence: "checked_exact"` when an exact antiderivative passes an independent Fundamental Theorem of Calculus check). Numerical quadrature requires a closed expression continuous on the entire interval. For an endpoint singularity with a continuous interior, a numerical request without `method: "interval"` or `guarantee: "verified"` can instead evaluate a finite symbolic integral within the exact budget and round it. Detection of improper integrals and general derivative singularities is incomplete. Check conditions around poles, kinks and branch cuts.

Use `solve` to request all solutions and inspect `.coverage` before counting them. Supported cases include [linear and polynomial systems](tutorials.md#solve-two-equations-together), [interval root isolation and bounded integer search](tutorials.md#count-roots-in-an-interval). An unresolved interval can contain further roots. Use `root` to seek one real zero on an interval.

```forma
symbol t: Real
r := root(cos(t) = t, t in interval(0, 1), method: "interval", guarantee: "verified")
print(r, info(r).evidence)
print(info(r).enclosure, info(r).error.bound)
```

- `method: "bisection"` and `"brent"` use mpmath. With exact inputs Forma independently checks the bracket using rational interval arithmetic when possible. Without a certificate it reports the observed residual.
- `method: "interval"` uses the Forma backend. It bounds the expression over closed intervals, discards intervals that cannot contain zero and refines a bracket with certified endpoint signs. It requires exact inputs. Numerical methods accept `atol`, `rtol` and `steps`. Supplying one tolerance sets the other to zero. An initial search for a bracket precedes the refinement step count.
- `guarantee: "verified"` requires a checked exact substitution or a certified enclosure. Check `info(r).kind` and `info(r).evidence` before using the result. If the request remains unresolved, `.evidence` is `"unmet"` and `.reason` explains why.
- For `"checked_enclosure"`, `.error.lower` and `.error.upper` are exact rational endpoints. The decimal string `.error.bound` bounds the distance from the stored value to a root. A true `.error.unique` proves uniqueness within that enclosure. A true `.error.uniqueInDomain` extends the proof to the whole requested interval. A false flag leaves uniqueness open.
- Interval subdivision can establish `E_NO_ROOT` by excluding zero on the entire domain. A failed search, a pole or a missing sign change is insufficient. An iteration limit preserves the last available bracket.

```forma
symbol t: Real
unknown y(t: Real): Real
decay := ode(diff(y(t),t) = -2*y(t), y, t in interval(0,4), [y(0)=3])
a := solve(decay)
b := numeric(solve(decay, method: "rk4", step: 1/100))
print(a.solution(1), b.solution(1))
```

The ODE adapter supports scalar initial-value and boundary-value problems, including higher-order equations via `dsolve` and explicit higher-order initial-value problems via `method: "rk4"`. For a coupled first-order system, supply one equation and one value condition per unknown. The derivative matrix must be invertible over the interval. The solution vector follows the declared order of the unknowns.

```forma
symbol t: Real
unknown y(t: Real): Real
unknown z(t: Real): Real
p := ode([diff(y(t), t) = z(t), diff(z(t), t) = 1], [y, z],
         t in interval(0, 1), [y(0) = 0, z(0) = 1])
a := solve(p)
print(a.solution(1))
print(a.solutions.z(1))
```

This prints `[3/2, 2]` and `2`. The three numerical steppers below support scalar and coupled initial value problems, including [mixed orders](tutorials.md#track-coupled-motion). Use `backend: "forma"` for explicit numerical integration.

- `method: "rk4"` — classical fixed-step fourth-order Runge–Kutta (`step`, `steps`) with endpoint shortening and linear interpolation.
- `method: "rk45"` — adaptive Dormand–Prince 5(4) (`atol`, `rtol`, optional initial `step`, `steps`) in working `mpmath` precision with $C^1$ cubic Hermite interpolation (`interpolant: "cubic_hermite"`). The trace reports `acceptedSteps`, `rejectedSteps`, step bounds and `maxLocalErrorRatio` (a local estimate, not a global error certificate).
- `method: "trapezoidal"` — A-stable implicit trapezoidal (Crank–Nicolson) stepper (`step`, `atol`, `rtol`, `steps`) using exact symbolic Jacobians and Newton iteration for stiff ODEs, with cubic Hermite interpolation.

Use `subst(diff(y(t),t),t=0)=1` to prescribe an initial slope of 1. Forward numerical steppers require the complete initial state at the left endpoint and reject vanishing leading coefficients over the interval. Symbolic solutions can use conditions elsewhere in the interval.

### Partial differential equations

For a rod or string, specify the space and time intervals in that order. Give a value at each end (Dirichlet), a spatial derivative at each end (Neumann), or one of each (mixed). A condition such as `subst(diff(u(x,t),x),x=0)=1` measures the slope in the direction of increasing x at either end.

- **Heat on a line.** Supply the initial temperature and the two end conditions. Forma can solve finite combinations of spatial eigenmodes with compatible constant end conditions symbolically. Use `method: "crank_nicolson"` for a numerical solution.
- **Heat with a source.** Add a [source term](tutorials.md#heat-a-rod-from-within), linear reaction or advection to the diffusion equation. Forma checks supported exact profiles against the equation and boundary data. For concrete numerical data use `method: "crank_nicolson"`.
- **Heat and waves on a rectangle.** Specify the two spatial intervals, then time. Supply four edge conditions, the initial profile and, for waves, the initial velocity. The [cooling plate](tutorials.md#watch-a-square-plate-cool) shows how to compare a symbolic solution with the alternating-direction numerical method.
- **Waves on a line.** For `diff(u(x,t),t,2) = c^2 * diff(u(x,t),x,2)`, give both initial displacement and velocity. For example, `subst(diff(u(x,t),t),t=0)=0` starts the string at rest. Forma supports finite eigenmode solutions with constant speed. Use `method: "leapfrog"` for a numerical solution. If you omit `step`, Forma chooses a time step using the speed bound. It rejects steps that violate the Courant condition `max_speed * dt <= dx`.
- **Laplace on a rectangle.** For `diff(u(x,y),x,2) + diff(u(x,y),y,2) = 0`, supply compatible values along all four edges. The exact solver matches the corners with a bilinear function and solves the remaining boundary data as finite sine series.

Both time-dependent PDE steppers require concrete inputs. Forma uses interval bounds over the whole domain to check that diffusivity or squared wave speed is finite and nonnegative. A conservative bound can rule out a step or leave a problem unsupported. Approximate data require a numerical solution.

Line meshes use 64 spatial subdivisions for simple heat and wave equations and 48 for the extended diffusion solver. Their interpolants are bilinear in space and time. The two-dimensional solvers use 24 subdivisions per spatial axis and trilinear interpolation. Inspect the trace for mesh and precision details. All these steppers use binary64 arithmetic and provide no certified error bound. Use `exact(...)` or `backend: "sympy"` to disable numerical fallback. For an explicit numerical stepper, omit the backend or choose `backend: "forma"`.

## Optimization

See [Supply](../examples/supply.forma) for indexed decisions. `require` checks input when constructing a model. `constraint` restricts feasible decisions. Real decisions are free unless constrained. Declare integer and binary decisions explicitly.

| Route | Supported problem and evidence |
| --- | --- |
| Default exact linear solver | Small rational LPs with closed, strict (`<`, `>`) and linear disequality (`!=` / guard) constraints, plus exact integer tightening and branch-and-bound for discrete variables. Pair expansion is capped at 25,000 per projection. |
| Default polynomial solver | A univariate polynomial on a bounded closed, open or punctured interval domain, an unconstrained positive definite quadratic, or a small strictly convex rational quadratic program with rational linear (including strict and disequality) constraints. |
| `method: "qp"` | Exact active-set search for a strictly convex rational quadratic with at most eight continuous variables and twelve linear inequality rows. An equality counts as two rows. Automatic selection also covers half-line constraints. |
| `method: "highs"` or `backend: "scipy"` | Optional numerical LP and mixed-integer solver, including `lex`, `weighted` and `pareto` policies. Binary64 arithmetic. Integer coordinates are checked before rounding and constraints are rechecked in the original model. Default validation tolerances are absolute 1e-7 and relative 1e-9. |
| `method: "slsqp"` | Optional SciPy solver for smooth continuous models with closed equality and inequality constraints. Uses symbolic gradients and constraint Jacobians. Forma checks feasibility in the original model and reports `stationary` only when the first-order and complementarity residuals meet the recorded tolerance. Both `stationary` and `feasible` are candidates without a global bound. Time limits are checked during evaluations and between iterations. |
| `method: "adam"` or `"gradient_descent"` | Smooth unconstrained objective with scalar or indexed real decisions. For a finite `mean` or `sum`, use `batch` and `seed` to sample terms. A batch estimates the mean gradient for `mean` and the total gradient for `sum`. The stopping test uses the full gradient. Accepts `rate`, `start: point(...)`, `steps`, `seconds`, `atol` and `rtol`. |
| `method: "bfgs"` | Smooth unconstrained objective with scalar or indexed real decisions. Uses symbolic gradients and Armijo backtracking. Accepts `start: point(...)`, `steps`, `seconds`, `atol` and `rtol`. Outside `exact` mode automatic selection may use BFGS for smooth nonlinear fits. A stationary point is a candidate with no global bound or gap. |

Multiple objectives require `policy: lex("cost","emissions")`, `weighted(cost:1,emissions:1/10)` or `pareto(limit:20)`. Pareto search combines lexicographic extremes with dichotomic scalarization, epsilon-constraint probing for discrete bi-objective models and positive simplex weights, reporting partial coverage and nondominance evidence. Finite scenario models use shared decisions and indexed recourse. Active objective and constraint guards (such as `x != 0` from `x/x`) and strict linear inequalities are preserved exactly without numerical margins: when a finite infimum or supremum is excluded by an open boundary or guard, Forma reports `status: "unknown"`, `termination: "completed"`, `diagnostics: "unattained"` and the established `.bound` with `.trace.boundDirection`. Nonlinear constraints and mixed continuous-discrete strict inequalities remain unsupported by exact routes. Explicit incompatible options do not silently select another method.

Lexicographic solves lock each achieved priority with zero intentional degradation. A [quadratic tie-breaker](tutorials.md#break-a-tie-with-a-quadratic-objective) can select a unique solution from a set of equally good linear solutions. HiGHS checks the original model and previous priorities after integer rounding. Inspect `.trace.priorities` for the individual bounds and gaps. Pareto probes share the request's step and time limits. A numerical frontier only claims nondominance among the returned points under the validation tolerances.

For [small mixed-integer quadratics](tutorials.md#choose-a-whole-number), check the returned evidence and bounds, especially if the search reached a limit. For [smooth univariate objectives](tutorials.md#find-a-peak-with-exponential-decay), Forma can compare stationary points with endpoints exactly when it can establish completeness. An automatic SLSQP fallback requires the optional solvers extra and yields a numerical candidate.

Inspect `.termination`, `.status`, `.hasPoint`, `.objectives`, `.evidence` and `.trace`. Read `.point` only when available. Check for a missing bound or gap after a limit. Limits are checked between search nodes or iterations by the built-in methods. The numerical adapter forwards time and iteration or node limits to HiGHS.

Default exact solver conclusions have `solver_report` evidence. With `guarantee: "verified"`, Forma checks exact rational certificates for continuous LP duality (including strict/disequality feasibility checks), Farkas or Motzkin infeasibility, unconstrained positive-definite quadratics, strictly convex constrained QPs (`convex_qp_kkt`) and supported polynomial bounds on rational intervals. Look for `checked_certificate` and inspect `.trace.certificate`. A weighted certificate covers the combined objective. An unavailable certificate or partial Pareto search leaves the guarantee unmet. If `numeric` changes a certified point, the trace retains `exactPoint`, `exactCertificate` and `roundedCandidate`. The rounded candidate requires a fresh feasibility check. Use a separate theorem for a general mathematical claim.

## Graphics

```forma
symbol x: Real
curve := plot([sin(x), cos(x)], x in interval(0, 2*pi))
show(curve, target: "text")
save(curve + labels(title: "Two waves"), "waves.svg")
```

The optional renderer works without a GUI. See [preview modes](tutorials.md#preview-a-figure) for automatic, viewer, Sixel and text output. Formula plots and parametric paths accept a constant color such as `color: "crimson"`. For a single table column, use `plot(readings, x: "temp") + histogram(bins: 20)`. Other table geometries include `line()`, `points()`, `bars()` and `band(...)`. Add `facet("run")`, `labels(...)`, `scale(y: "log")` or a theme such as `theme("minimal")`, `theme("classic")` or `theme("paper")`.

Heatmaps, contours and surfaces mask excluded samples (including finite 1D periodic poles such as `cos(x) != 0` in `tan(x)*y`) and count them in `gaps`. Curves split across finite poles (including periodic poles such as `tan(x)`, `1/sin(x)` and `log(sin(x))` on bounded intervals), piecewise `if` branches, affine `floor`/`ceil` step discontinuities, and intervals where adaptive refinement runs out of steps. A finite grid can miss features between samples. Accumulating discontinuities (such as `tan(1/x)` near 0) or symbolic domains cannot be isolated. A chart has no proof status.

### Surface lighting

The [MATLAB logo tutorial](tutorials.md#render-the-matlab-logo) uses `surface(height, x in interval(-1,1), y in interval(-1,1)) + theme("matlab")`. This surface-only theme lights a red material with a cyan point light and a yellow directional light. It uses an orthographic camera, a black background and hidden axes. Ordinary surfaces retain the height color scale.

For display, Forma maps each horizontal domain to 1 through 201, keeps zero height fixed and scales the largest absolute sampled height to 160. It fits the surface to the frame without stretching it. The renderer omits cells with excluded vertices. It supports linear axes and a title. SVG and PDF files embed the shaded surface as a raster image.

Use `show(fig, target: "viewer", width: 1000, height: 600)` for a full-color preview or `save(fig, "membrane.png", width: 1000, height: 600)` to keep it. A Sixel terminal uses a palette of up to 256 colors for surfaces.

### A patterned 3D mesh

The [Mathematica 15 Spikey tutorial](tutorials.md#render-mathematica-15-spikey) uses `beveledMesh(frames, tiles, rise: 0.01475, inset: 0.475)`. Each 3 by 3 frame holds an origin and two edge vectors. The rows of each 3 by 2 tile are local triangle coordinates. `rim`, `fill` and `shine` take RGB triples in the unit interval. `view` and `up` control perspective and orientation. Use the `plots` extra to render or save.

### Network diagrams

`networkDiagram([4,8,2], title: "Classifier")` makes a figure for a fully connected architecture. Pass a trace, a trace function or a loaded reader for automatic inspection. Use `networkDiagram(ink.deep, input: [1,48,768], classes: 80)` for the [current reader](../examples/handwriting/Ink.forma). Select `detail: "ops"` for individual operations or `palette: "mono"` for grayscale. For arbitrary topologies, pass a list of layer names and `edges` as directed index pairs. See the [illustrated guide](network-diagrams.md).

## Sequence classification

Use `trainSequence` when you want one label for an entire signal. Put time steps in rows and channels in columns. For example, `[[0], [1], [2]]` has three time steps and one channel. Pass a rectangular `[batch, time, channels]` array or use `seq(...)` to mix lengths. All signals must have the same channel count.

```forma
directionNet(s, classes) := softmax(fullyConnected(lstm(s, "memory", 6), "scores", classes))
directionLoss(p, y) := crossEntropy(p, y)
signals := seq([[0], [1], [2]], [[0], [2]], [[2], [1], [0]], [[2], [0]])
labels := [1, 1, 2, 2]
fit := trainSequence(directionNet, directionLoss, signals, labels,
    epochs: 30, batch: 2, rate: 0.02, gradientThreshold: 1, seed: 7)
probe := seq([[0], [1/2], [1], [2]], [[2], [1/2], [0]])
scores := predictSequence(fit.network, probe)
print([if scores[i, 1] > scores[i, 2] then "rising" else "falling" for i in 1..2])
```

Each label is a one-based integer. The largest training label sets the number of classes. Here column 1 of `scores` means rising and column 2 means falling. The predicted labels are `[rising, falling]`. Leave signals you plan to test out of training.

`lstm` reads the signal in order. The final hidden state passes through `fullyConnected` and `softmax` to produce class probabilities. `crossEntropy` measures how well those probabilities fit the supplied labels. `analyzeNetwork(directionNet, input: [1], classes: 2)` reports the architecture and parameter count. Use `networkDiagram(fit.network)` to draw the trained model.

For checkpoint selection, pass both `validationData` and `validationLabels` to `trainSequence`. Inspect `fit.bestEpoch` and `fit.validationLoss`. Without validation, Forma picks the epoch with the lowest training loss measured with dropout disabled. `fit.hasValidation` tells you whether validation metrics are available.

The [four-waveform lesson](tutorials.md#classify-waveform-sequences) explains dropout, Adam and gradient clipping. See the [specification](Forma-Specification.md#sequence-classification) for argument defaults and report fields.

## Reverse-mode differentiation and handwriting

Begin with [one neuron](../examples/handwriting/neuron.forma) or follow the [full tutorial](handwriting.md). The scalar operations are part of core Forma. Tensor execution and image input require `python -m pip install -e ".[handwriting]"`. Checking the examples requires no data or packages beyond core.

| Call | Result |
| --- | --- |
| `tracked(x)` | A new differentiable leaf with a finite real value |
| `primal(t)`, `backward(t, x)` | Approximate scalar value and reverse derivative with respect to the tracked leaf `x` |
| `relu(t)` | A trace clamped at zero, using slope zero at the origin |
| `weight(key, [out, inChannels, h, w], init: "he")` | A trainable tensor. Other initializers are `"xavier"`, `"ones"` and `"zeros"` |
| `conv2d(x, w, dilation: 1)` | Same-size convolution with odd kernel sizes. Dilation applies horizontally |
| `batchNorm(x)`, `maxPool(x, [h,w])`, `dropout(x, p)` | Channel normalization, nonoverlapping window maxima and training-only dropout with `0 <= p < 1` |
| `toSequence(x)` | Convert `[batch, channels, 1, width]` to `[width, batch, channels]` |
| `ctcLoss(logits, targets)` | A trace for mean negative log probability of the target strings |
| `prepareIAM(folder)` | Download, verify and unpack the four official IAM line splits. Returns split counts |
| `trainCTC(network, objective, folder, path)` | Fit and save the best validation model. Report fields are `epoch`, `cer` and `path` |
| `loadCTC(network, path)` | A recognizer with checked weights and running statistics |
| `readImage(path)` | A grayscale `Figure` loaded from a local raster image |
| `decodeCTC(reader, figure)` | A single-line reading with fields `text` and `confidence` |
| `evaluateCTC(reader, folder)` | A report with `lines`, `cer` and `wer` |

Trace arithmetic supports `+`, `-`, `*`, `/` and constant powers. A named parameter can be reused by referring to its binding. Independent declarations require distinct keys. Pass pure two-argument functions as `network(image, classes)` and `objective(logits, targets)`. The objective must include one `ctcLoss` over those arguments.

Training options default to `epochs: 30`, `batch: 16`, `rate: 0.001`, `seed: 42` and `device: "auto"`. The [full example](../examples/handwriting/train.forma) overrides epochs and batch size. Loading also supports `device`. Use `"cpu"` or `"cuda"` to choose explicitly. Evaluation defaults to `split: "test"` and `batch: 16`. The available splits are `"train"`, `"validation"`, `"validation2"` and `"test"`. A positive `limit` caps the number of lines per split for training or evaluation.

Run `prepareIAM`, `readImage`, `trainCTC`, `loadCTC` and `evaluateCTC` at the top level or in procedures. They perform I/O. In-memory decoding is pure. Neural arithmetic uses floating point and cannot be requested inside `exact`.

The default augmentation is `augment: "affine"`. Use `augment: "elastic"` for varied letter widths, baseline and stroke thickness. The optional `ema` in `[0,1)` averages weights and running statistics for inference. Zero disables averaging. `decodeCTC` and `evaluateCTC` use one view by default. Pass `views: 3` for the [three-view decoder](handwriting.md#read-your-own-handwriting).

## Verification

`forma verify` checks declarations in the input file without executing top-level effects. `verify(theoremName)` returns a report during normal evaluation. See [the box plans](../examples/box-bound.forma).

The local checker translates a restricted, explicitly typed ordered polynomial fragment (`Real`, `Int`, `Rat`). It unfolds supported pure functions, immutable scalar definitions, pure local `do { ... }` bindings, and finite literal `sum`/`product`/`mean` reductions (up to 64 terms), normalizing monomials with exact rational coefficients. It also handles `abs(...)`, piecewise `if ... then ... else ...` expressions, and logical disjunctions (`or`, including negated comparison chains) via sound finite case splitting (up to 64 branches). The `ring` hint checks identities, `order` checks linear consequences over repeated monomials by exact elimination, `squares` handles even powers and sums/products of squares, and `nonnegative` composes known nonnegative expressions. Accepted powers are integers up to 64 (constant nonzero bases support zero and negative integer exponents). There are expansion limits.

In an `order` proof, `4*n >= 17` implies `n >= 5` for `n: Int`. See [the box-count example](../examples/integer-bounds.forma). The checker uses exact bounds on integer monomials and keeps strict real bounds intact. Products involving `Real` or `Rat` parameters retain their continuous relaxation. The checker can branch on fractional integer coordinates, with at most 256 nodes per feasibility check. Reaching this limit leaves the goal open. Inconsistent integer hypotheses give `unsupported`.

A missing plan stays open. A variable denominator leaves a nonzero obligation. Unsupported statements stay unsupported and invalid proof steps fail. To look for a counterexample, use `forma verify FILE --refute` or pass `refute: true` in the REPL.

```forma
theorem strictlyPositive(x: Real) given x >= 0 prove x > 0
r := verify(strictlyPositive, refute: true)
print(r.status, r.evidence, r.counterexample.x)
```

This prints `refuted checked_counterexample 0`. The checker substitutes an exact rational assignment, checks every hypothesis and requires at least one false conclusion. Integer parameters require integer witnesses. The search is bounded. If it finds no checked counterexample, the original status stands. A missing counterexample cannot prove a claim. An open definedness obligation prevents refutation.

Verification trusts the translation, ordered-field rules, arithmetic and projection implementation. Reports link to source locations. The report cache includes the statement, unfolded definitions, proof plan, checker and mapping versions, library version, trust assumptions, counterexample evidence and source location.

Use `forma verify FILE --emit-lean OUT.lean` to export supported statements and proposed Lean 4 tactics (and hole-free `<name>_refuted` witness lemmas when combined with `--refute`). Use `--emit-lean -` to send only the module to standard output and local proof reports to standard error. The generated module imports `Mathlib.Tactic`. Integer and rational parameters retain their domains and are embedded into the reals for ordered polynomial comparisons. A variable denominator or a nonpositive power with an unknown base generates a separate nonzero obligation. Missing proofs are explicit holes (`exact ?_`). An incomplete export or refuted theorem returns a nonzero exit code.

For theorems with integer parameters, exported `order` steps try `linarith`, then normalize casts and try `omega`. The CLI reports the local checker’s result. It does not run Lean. The optional Python helper `check_with_lean` probes compilation if Lean is installed. Even a successful compilation leaves external verification open until the proof dependencies and trusted axioms have been checked.
