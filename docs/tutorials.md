# Forma tutorials

Start with the [installation guide](../README.md#run-forma-on-different-machines). Each exercise starts in a fresh session. You can paste a block into `forma repl` or save it in a file and run `forma run lesson.forma`. Read the [primer](Forma-Primer.md) for a continuous first lesson.

For a longer project, [build a handwriting recognizer from a single neuron](handwriting.md). The guide covers automatic differentiation, downloading IAM, minibatches, training and reading a picture.

To illustrate a model, try [network diagrams for papers](network-diagrams.md). Start with a list of layer widths, trace a Forma function or draw a branched architecture with named layers.

To experiment with the box in a notebook, run `python examples/reactive_notebook.py`. In [the script](../examples/reactive_notebook.py), replace `side := 18` with `side := 16`. Predict the volume at a fixed cut of 2, then check that the report gives 288 and the cut still runs once. The [Primer](Forma-Primer.md#change-one-notebook-cell) shows how to make the edit interactively.

## Preview a figure

Install the renderer once with `python -m pip install -e ".[plots]"` in the activated environment. Try a square sheet with 12-unit sides.

```forma
symbol x: Real
volume(t) := t*(12-2*t)^2
fig := plot(volume(x), x in interval(0,6)) + labels(title: "Box volume")
show(fig)
```

The graph peaks at a cut of 2. Reuse the same figure to compare output formats.

| Try | What to expect |
| --- | --- |
| `show(fig, target: "terminal")` | Inline Sixel graphics. Use a compatible terminal, such as Windows Terminal 1.22 or newer. |
| `show(fig, target: "viewer", width: 1000, height: 600)` | The system opens a new PNG and Forma prints its path. The file stays available after the REPL exits. |
| `show(fig, target: "text")` | A small Unicode sketch and a series summary, useful over a remote shell. |
| `display(fig)` | A numbered SVG in the output directory and a text summary. |
| `save(fig, "volume.png")` | A PNG with the filename you chose. |

Automatic mode uses the Windows Terminal session marker or a Sixel terminal name, then tries the system viewer on a desktop. It uses text if the viewer fails or if output is redirected. Explicit terminal output also becomes text when redirected. For an older console, choose text or the viewer directly. PowerShell can run inside different terminal applications.

## Render the MATLAB logo

Why is one side of the fold cyan and the other orange? The slope changes across the membrane, so each part reflects a different mix of the two lights. This example pairs a [two-term membrane approximation](https://blogs.mathworks.com/cleve/2014/11/17/mathworks-logo-part-four-method-of-particular-solutions-generates-the-logo/) with the camera, lights and material in [Creating the MATLAB Logo](https://www.mathworks.com/help/matlab/visualize/creating-the-matlab-logo.html).

Install the `plots` extra, then run `forma run examples/membrane.forma` from the repository root or paste this block into a fresh REPL.

```forma
symbol x: Real, y: Real
r2 := x^2 + y^2
q := 9.639723844*r2/4
a := (2/3)*acos((x - y)/sqrt(2*r2 + 1e-12))

B(v) := 1 + sum(k in 1..10, (-q)^k / product(j in 1..k, j*(j + v)))
z := q^(1/3)*B(2/3)*cos(a) + 0.024970975*q^(5/3)*B(10/3)*cos(5*a)
height := if x < 0 and y > 0 then 0 else z

fig := surface(height, x in interval(-1, 1), y in interval(-1, 1)) + theme("matlab")
show(fig, width: 1000, height: 600)
```

![A cyan wing folds into a red and gold peak against a black background](graphs/membrane.png)

### Build the fold

1. `r2` is the squared distance from the inside corner. The small offset in `a` keeps the angle defined at the origin.
2. `B(v)` evaluates the radial power series through degree 10 in `q`. The two cosine terms combine the Bessel orders `2/3` and `10/3` into the shape of the fold.
3. `height` leaves the upper-left quadrant flat at zero. That flat patch catches cyan light. Try replacing the conditional with `height := assuming x >= 0 or y <= 0 { z }` in a fresh session to cut the patch away.

### Change the lighting

Remove `+ theme("matlab")` to see the same field with a height scale. Add it back to light the red surface with a cyan point light and a yellow directional light. The highlight moves with the slope, so two points at the same height can have different colors.

For full color, enter `show(fig, target: "viewer", width: 1000, height: 600)`. To save the [example](../examples/membrane.forma) as an image, use `save(fig, "membrane.png", width: 1000, height: 600)`. A terminal may reduce the palette or show a text sketch. The approximation and renderer can produce small differences from the MathWorks image.

## Render Mathematica 15 Spikey

The [version 15 script](../examples/spikey.forma) constructs a star from 60 rhombi. Run `forma run examples/spikey.forma` with the `plots` extra, or paste this block into a fresh REPL. The colored ridges come from the geometry of each triangle.

```forma
# Mathematica 15 Spikey. See https://resources.wolframcloud.com/FunctionRepository/resources/SpikeyData/
# Each icosahedron triangle contributes three rhombi.
pole := [0, 0, 1]
ring(k) := [2*cos((2*k+1)*pi/5), 2*sin((2*k+1)*pi/5), 1] / sqrt(5)
lower(k) := -ring(k + 3)
faces(a, b, c) := [[a,b,c], [b,c,a], [c,a,b]]
strip(k) := [
    faces(pole, ring(k), ring(k+1)),
    faces(ring(k), lower(k), ring(k+1)),
    faces(lower(k), lower(k+1), ring(k+1)),
    faces(lower(k), -pole, lower(k+1))
]
frames := reshape([strip(k) for k in 0..4], 60, 3, 3)

# One quarter of the tile in local coordinates, on a 12 by 12 grid.
quarter := [
    [[3,1],[0,0],[6,0]], [[3,1],[6,0],[3,3]], [[3,1],[3,3],[0,0]],
    [[1,3],[0,0],[3,3]], [[1,3],[3,3],[0,6]], [[1,3],[0,6],[0,0]],
    [[5,2],[3,3],[6,0]], [[5,2],[6,0],[6,3]], [[5,2],[6,3],[3,3]],
    [[2,5],[0,6],[3,3]], [[2,5],[3,3],[3,6]], [[2,5],[3,6],[0,6]],
    [[6,6],[3,3],[9,3]]
]
turn(p) := [12-p[2], p[1]]
rotate(tile) := [[turn(p) for p in tri] for tri in tile]
q2 := rotate(quarter)
q3 := rotate(q2)
tiles := reshape([quarter, q2, q3, rotate(q3)], 52, 3, 2) / 12

# Scarlet bevels, violet recesses and rose highlights.
fig := beveledMesh(frames, tiles, rise: 0.01475, inset: 0.475,
    rim: [255,21,61]/255, fill: [121,37,111]/255, shine: [252,92,118]/255,
    view: [0.2848,0.623,3.313], up: [-0.144,0.679,0.719])
show(fig, width: 800, height: 800)
```

![Forma rendering of the Mathematica 15 Spikey with scarlet ridges, violet recesses and a dark center](graphs/spikey.png)

### From twenty triangles to sixty faces

Imagine an icosahedron balanced on one vertex. The north and south poles account for two vertices. Two rings of five give the other ten. The rings sit at heights $\pm1/\sqrt{5}$ and have radius $2/\sqrt{5}$. Each `strip(k)` covers four triangular faces as you walk from top to bottom. Five strips close the solid.

Take a face with three vertex vectors `a`, `b` and `c`. Start at `a`, move along `b` and `c`, and you get a rhombus with corners `a`, `a+b`, `a+b+c` and `a+c`. Try `print(frames[1])` to inspect one patch. The three cyclic orderings share the same tip at `a+b+c`. Together the 20 tips and 60 rhombi form a rhombic hexecontahedron.

### Cut and color a face

The small numbers in `quarter` are two-dimensional grid coordinates. The point `[3,1]` is the centroid of `[0,0]`, `[6,0]` and `[3,3]`. Joining it to those corners creates the first three triangles. Each quarter contains four groups of three and one central wedge. A quarter turn maps `[x,y]` to `[12-y,x]`. Four copies make 52 triangles. Dividing by 12 maps the pattern into the unit square of each face.

`beveledMesh` places each local point `[u,v]` at `a + u*b + v*c`. It draws a smaller triangle about the centroid, raises the outer edges radially and joins the two outlines. Each slope catches a different amount of light. Try `rise: 0` to see the flat pattern, then `rise: 0.03` for deeper grooves. The three RGB triples specify scarlet edges, violet interiors and rose highlights. Dividing by 255 converts byte values into Forma’s unit interval.

For the full palette, use `show(fig, target: "viewer", width: 800, height: 800)`. To keep the transparent background, run `save(fig, "spikey.png", width: 800, height: 800)` in the same session. Changing `view` rotates the camera. A text-only terminal can show the silhouette.

### Compare with Wolfram’s construction

Jeremy Davis’s [SpikeyData guide](https://resources.wolframcloud.com/FunctionRepository/resources/SpikeyData/) points to [Michael Trott’s version 15 notebook](https://www.wolframcloud.com/download/microsites/Wolfram-Spikey/15/Wolfram-Spikey-v15.nb). In Wolfram Language, `ResourceFunction["SpikeyData"][15, "Graphics3D"]` opens the rotatable model. Use `"Image"` for the rendered reference or `"Notebook"` for the code. The Forma script reconstructs the geometry and matches the image palette with its own lighting. Small differences in highlights and antialiasing remain. Spikey is Wolfram Research’s logo.

## Classify waveform sequences

Can a network distinguish a sine wave from a triangle wave? Both rise and fall smoothly between peaks. This exercise follows the [MathWorks sequence classification workflow](https://www.mathworks.com/help/deeplearning/gs/get-started-with-deep-network-designer.html) with synthetic data generated in Forma. There is no dataset download. The core installation is sufficient. Installing NumPy speeds up training.

Paste the following into a fresh REPL. First inspect a 128-unit network. Then train a 12-unit version on 32 examples, use eight for validation, and predict four new signals. Each time step contains three phase-shifted measurements. Each group of four uses the same phase and frequency, so the class cannot be inferred from a frequency chosen only for that label.

```forma
designerNet(s, classes) := softmax(fullyConnected(dropout(lstm(s, "lstm", 128), 0.5), "fc", classes))
analysis := analyzeNetwork(designerNet, input: [3], classes: 4)
print(analysis.layers, analysis.connections, analysis.parameters, analysis.errors)

names := ["sine", "square", "triangle", "sawtooth"]
tau := numeric(2 * pi)
waveAt(cls, p) := do {
    u := p - floor(p)
    (if cls = 1 then sin(tau * u)
     else if cls = 2 then (if u < numeric(0.5) then numeric(1.0) else numeric(-1.0))
     else if cls = 3 then (if u < numeric(0.5) then numeric(4.0)*u - numeric(1.0) else numeric(3.0) - numeric(4.0)*u)
     else numeric(2.0)*u - numeric(1.0))
}
sample(i, len) := do {
    # Give each group of four the same signal settings, one example per class.
    group := 1 + floor((i - 1) / 4)
    cls := 1 + (i - 1 - 4 * floor((i - 1) / 4))
    step := (numeric(1.0) + numeric(0.1) * (group - 4 * floor(group / 4))) / numeric(len)
    phase := numeric(0.17 * group)
    [[waveAt(cls, phase + step * numeric(t - 1) + numeric(0.21 * (ch - 1))) for ch in 1..3] for t in 1..len]
}
labelOf(i) := 1 + (i - 1 - 4 * floor((i - 1) / 4))

net(s, classes) := softmax(fullyConnected(dropout(lstm(s, "lstm", 12), 0.25), "fc", classes))
lossFn(probs, targets) := crossEntropy(probs, targets)
fit := trainSequence(net, lossFn,
    [sample(i, 16) for i in 1..32], [labelOf(i) for i in 1..32],
    validationData: [sample(i, 16) for i in 33..40],
    validationLabels: [labelOf(i) for i in 33..40],
    epochs: 80, batch: 8, rate: 0.015, gradientThreshold: 1, seed: 42)
probe := seq(sample(41, 14), sample(42, 16), sample(43, 18), sample(44, 20))
scores := predictSequence(fit.network, probe)
bestClass(row) := do {
    var top := 1
    for k in 2..4 { top <- if row[k] > row[top] then k else top }
    top
}
preds := [bestClass([scores[i, k] for k in 1..4]) for i in 1..4]
print([names[k] for k in preds], mean(i in 1..4, if preds[i] = i then 1 else 0))
```

```text
5 4 68100 0
[sine, square, triangle, sawtooth] 1
```

![Five-layer sequence-to-label LSTM network with 3 input channels, 128 hidden units, 50% dropout, 4 fully connected outputs and softmax](graphs/waveform-lstm.png)

### Follow a signal through the model

1. **Count the parameters.** An LSTM has four sets of weights and biases. For 128 hidden units and three input channels, the count is `4*128*(3 + 128 + 1)`. The four output scores add `4*(128 + 1)`. Together they give 68,100. The figure shows this larger network. The small model above trains faster on a CPU.
2. **Train on labeled signals.** `trainSequence` shuffles the training examples each epoch and uses eight per update. Backpropagation through time accumulates gradients from the end of each signal to its beginning. A global gradient norm above 1 is scaled down to 1 before Adam updates the weights.
3. **Select the checkpoint.** Print `fit.bestEpoch` and `fit.validationLoss`. Forma keeps the weights with the lowest validation loss. Validation and prediction disable dropout. Shorter sequences are padded on the left and masked so the extra positions leave the hidden state unchanged.
4. **Read the probabilities.** Print `scores`. Each row corresponds to one probe. Columns follow the order in `names`. `bestClass` picks the largest value in the row. The four probes have 14, 16, 18 and 20 time steps.

### Read a confusion matrix

Run `forma run examples/waveform-lstm.forma`. The [complete script](../examples/waveform-lstm.forma) generates 120 noisy signals, trains a 24-unit model on 96, selects a checkpoint with 12 validation signals and evaluates it on 12 different test signals. It varies the amplitude, phase, frequency and noise together across groups, keeping the settings identical for the four shapes in each group.

Rows below are true labels. Columns are predicted labels. This is one run with NumPy.

| Actual waveform | Sine | Square | Triangle | Sawtooth |
| --- | ---: | ---: | ---: | ---: |
| Sine | 2 | 0 | 1 | 0 |
| Square | 0 | 3 | 0 | 0 |
| Triangle | 0 | 0 | 3 | 0 |
| Sawtooth | 0 | 0 | 0 | 3 |

The diagonal totals 11 correct predictions out of 12. One sine wave was classified as a triangle. The Python-only run classified two sine waves as triangles and scored 10/12. The seed fixes the random draws. Small differences in floating-point arithmetic can change the weights and the chosen epoch. These scores describe a small synthetic test set.

## Check an integral

How much area lies under `x^2` from 0 to 1? Ask for evidence, then read `info(area).evidence`.

```forma
symbol x: Real
area := integrate(x^2, x, 0, 1, guarantee: "verified")
print(area, info(area).evidence)
```

```text
1/3 checked_exact
```

For a numerical enclosure try `q := integrate(exp(-x^2), x, 0, 1, method: "interval", atol: 1e-6)` and inspect `info(q).error.bound`. A limit can leave the request unresolved.

A verified exact result must pass the derivative and endpoint checks. An interval estimate carries `checked_enclosure` only when a bound was established.

## Predict a vector length

Can Forma know the length before computing a result? Use `Vec[n, Real]` to link the vector to its first argument.

```forma
twice(n: Int, v: Vec[n, Real]) := [2*v[i] for i in 1..n]
print(typeOf(twice(3, [2, 4, 6])))
print(twice(3, [2, 4, 6]))
```

```text
Vec[3, Real]
[4, 8, 12]
```

A call with a known length of 3 must reject a two-element input with `E_SHAPE`. Unknown dimensions can leave index obligations open.

## Approach an open boundary

Does a smallest positive cut exist? Compare `r.bound` with `r.hasPoint` before reading a point.

```forma
model Cut() {
    decision x
    constraint positive: x > 0
    minimize cost: x
}
r := solve(Cut())
print(r.bound, r.hasPoint, r.diagnostics)
```

```text
0 false unattained
```

Replace `>` with `>=` and run the full example again. Now the least cost is attained at zero.

A strict constraint excludes its boundary. Forma may report the infimum 0 here, but must never return 0 as a feasible cut.

## Compare two time steppers

How much remains after one time unit? Use `near` to compare two numerical solutions with `exp(-1)`.

```forma
symbol t: Real
unknown y(t: Real): Real
decay := ode(diff(y(t),t) = -y(t), y, t in interval(0,1), [y(0)=1])
a := solve(decay, method: "rk45", atol: 1e-9, rtol: 1e-9)
b := solve(decay, method: "trapezoidal", step: 1/100)
print(near(a.solution(1), exp(-1), atol: 1e-6), near(b.solution(1), exp(-1), atol: 1e-5))
```

```text
≈ true ≈ true
```

Each `≈` marks a comparison involving approximate values. Both methods meet the chosen tolerance at the endpoint. Try `print(a.trace.acceptedSteps, a.trace.rejectedSteps)` and tighten the tolerances.

RK45 adapts its steps using a local error estimate. The implicit trapezoidal method solves for each new state. Neither trace certifies global accuracy.

## Prove a distance bound

Can a distance be negative? Ask `verify` to check both signs of a real number.

```forma
theorem distance(x: Real) prove abs(x) >= 0 by order
print(verify(distance).status)
```

```text
verified
```

Change `>=` to `>` and try `verify(distance, refute: true)` in a fresh session. Zero is a counterexample.

The checker splits the absolute value by sign. A missing domain condition must remain open even if simplification would hide it.

## Prove a minimum box count

Each box holds four items. You have 17 items. Five boxes hold 20, and four hold only 16. Can Forma show that *any* count with enough room and no removable box has to be five?

```forma
theorem minimumBoxes(n: Int) given 4*n >= 17 and 4*(n - 1) < 17 prove n = 5 by {
    have lower: n >= 5 by order
    have upper: n <= 5 by order
    finish order
}
theorem spareSpace(n: Int) prove 4*n != 17 by order
print(verify(minimumBoxes).status, verify(spareSpace).status)
```

```text
verified verified
```

The first inequality gives `n >= 17/4`. Round up to 5 because `n` is an integer. The second gives `n < 21/4`, so `n` is at most 5. The last step combines both bounds. The second theorem checks that no multiple of four equals 17.

Try changing 17 to 16 in both theorems. The smallest count drops to four and all spaces can be filled. Use `verify(spareSpace, refute: true)` to inspect the witness. The [Primer](Forma-Primer.md#why-the-type-matters-in-a-proof) shows why the type also matters.

Run `forma verify examples/integer-bounds.forma --emit-lean integer-bounds.lean` to export [the full example](../examples/integer-bounds.forma). Inspect the two `have` lines and the final step. Each offers Lean an `omega` fallback for integer arithmetic. The local report comes from Forma's checker.

## Plot a pole

What should happen at `pi/2`? A tangent graph needs two separate paths on the interval from 0 to `pi`.

```forma
symbol x: Real
wave := plot(tan(x), x in interval(0, pi))
print(typeOf(wave))
```

```text
Figure
```

Install the plots extra, then run `show(wave, target: "text")` or `show(wave, target: "viewer")`. Use `display(wave)` to see a count of gaps. An accumulation of poles may remain unsupported.

Rendering must split at the pole. A finite grid alone cannot establish continuity across a gap.

## Differentiate a linear system

How quickly does a solution change when its coefficient changes? Use `diff` on the first component.

```forma
first(t: Real) := linearSolve([[t,0],[0,1]], [6,1]).solution[1]
print(first(2), diff(first, 2))
```

```text
3 -3/2
```

The equation is `t*x = 6`. Differentiate `6/t` by hand and substitute 2 to check the result.

Automatic differentiation must account for the changing matrix. Inverting or solving a singular matrix cannot justify a unique derivative.

## Count valid name draws

Five people each take one name from a hat. How many ways can they do that if nobody draws their own name? Build the matrix one row at a time. The inner comprehension visits names and the outer one visits people.

```forma
allowed(n: Int) := [[if i = j then 0 else 1 for j in 1..n] for i in 1..n]
print(allowed(3))
print([permanent(allowed(k)) for k in 2..5])
print(det(allowed(4)))
```

```text
[[0, 1, 1], [1, 0, 1], [1, 1, 0]]
[1, 2, 9, 44]
-3
```

Every draw pairs one person with one name. Multiply the selected entries and a forbidden pairing makes the product zero. `permanent` adds those products, giving 44 valid draws for five people. You can check the count independently with [the derangement formula, equation (1)](https://mathworld.wolfram.com/Derangement.html).

With four people, three draws swap two pairs and six move everyone around a single cycle. `det` attaches opposite signs to those two groups, giving `3 - 6`. In [the complete example](../examples/matrix-counts.forma), try changing `1/x` to `1/(x - 2)` and inspect the condition on each result.

## Recognize dependent equations

What if the second row repeats the first at double scale? Inspect `r.status` before using the solution.

```forma
A := [[1,1],[2,2]]
r := linearSolve(A, [3,6])
print(r.status, r.rank)
print(A*r.particular, A*r.nullspace[1])
```

```text
affine 1
[3, 6] [0, 0]
```

Change the second entry of the right side from 6 to 7. The two equations then contradict each other.

An affine report supplies a particular solution and null directions. Any linear combination of those directions can be added to the particular solution.

## Inspect without running

Which inputs make division safe? In the REPL enter `symbol x: Real`, then `:type 1/x` and `:check 1/x`. Try the same check from a terminal.

```sh
forma check --obligations -e "symbol x: Real; 1/x"
forma check --json -e "symbol x: Real; 1/x"
```

The first command reports `obligation: x != 0`. In the JSON result, the last item has type `Real` and lists the same obligation.

Use `:env` for the names in the session, `:verify` for its theorems and `:help` for all the commands.

The REPL command `:check 1/x` checks without running effects. `:reset` clears session bindings. The CLI supports `--json` for `check` and `verify`.

### Handle an unreadable input

Run `python examples/json_diagnostics.py`. The [script](../examples/json_diagnostics.py) creates a temporary directory and asks `check --json` to read a missing file there. It prints `check 1 E_IO missing.forma`. Next, it sends invalid UTF-8 to `verify --json --emit-lean - -`. The first dash directs Lean output to standard output. The second reads Forma code from standard input. The script reads JSON from standard error and prints `verify 1 E_IO -`. In both cases the number 1 is the exit code of the Forma command.

## Spot a saddle point

Is a flat gradient enough to find a minimum? Start `bfgs` at the origin, where both first derivatives vanish.

```forma
model Saddle() {
    decision x
    decision y
    minimize cost: x^2 - y^2
}
r := solve(Saddle(), method: "bfgs", start: point(x: 0, y: 0))
print(r.status, r.trace.secondOrder, r.trace.saddleDetected)
```

```text
stationary indefinite true
```

Move a small distance along each coordinate. The cost rises along x and falls along y. For a continuous LP, the optional HiGHS adapter can also check dual information or a Farkas infeasibility certificate.

Opposite curvature signs indicate a saddle in this example. A negative definite Hessian alone does not show a saddle. A stationarity report is not an optimality certificate.

## Inspect a collection

Does rounding a single entry matter? Use `info` on the entire vector, then compare a vector containing a symbol.

```forma
symbol x: Real
print(info([numeric(pi), 1]).kind)
print(info([x, 1]).kind)
print(info([simplify(x/x), 1]).conditions)
```

```text
approximate
symbolic
x != 0
```

The static type from `typeOf` answers a different question. Use `info` to inspect a value that has already been evaluated.

Compound values retain approximation and domain information. Simplifying `x/x` to 1 must retain the exclusion of zero.

## Solve two equations together

Two numbers add to 5 and multiply to 6. Does reversing the two numbers count? Read the coordinates in the order `[x,y]`.

```forma
symbol x: Real, y: Real
pairs := solve([x+y=5, x*y=6], [x,y])
print(pairs.coverage, pairs.values)
```

```text
complete set([2, 3], [3, 2])
```

The numbers solve `t^2 - 5*t + 6 = 0`, so both orderings occur. Set order itself has no meaning.

A complete result must cover every admissible solution of the original equations. Unresolved factors, rank or domain tests must prevent a claim of completeness.

## Choose a whole number

How many whole items come closest to `7/3`? Make the decision integer before minimizing the squared error.

```forma
model Stock() {
    decision n: Int
    minimize miss: (n - 7/3)^2
}
r := solve(Stock(), guarantee: "verified")
print(r.point.n, r.objectives.miss, r.evidence)
```

```text
2 1/9 checked_certificate
```

Here 2 is one third away and 3 is two thirds away. With several coupled decisions, rounding each coordinate of a continuous solution can miss the optimum.

A checked integer quadratic optimum needs a feasible integer point and bounds covering all branches. An interrupted search cannot claim a complete certificate.

## Find a temperature on a plate

How hot is the center of a square with cool edges? Use `pde` to prescribe the Laplacian and all four edge values.

```forma
symbol x: Real, y: Real
unknown u(x: Real, y: Real): Real
plate := pde(diff(u(x,y),x,2) + diff(u(x,y),y,2) = -2*pi^2*sin(pi*x)*sin(pi*y), u,
             [x in interval(0,1), y in interval(0,1)],
             [u(0,y)=0, u(1,y)=0, u(x,0)=0, u(x,1)=0])
a := solve(plate)
print(a.solution(1/2,1/2), a.residual)
```

```text
1 0
```

The function `sin(pi*x)*sin(pi*y)` is zero on the boundary. Each second derivative contributes a factor of `-pi^2`.

The exact solution must satisfy all four edges and the source equation. The five-point finite difference fallback is approximate.

## Reproduce the box calculation

Can you check a worked example independently? Inspect `examples/autodiff.forma` and predict its slope and curvature at the best cut.

```sh
forma check examples/autodiff.forma
forma run examples/autodiff.forma
```

The slope and curvature at 2 are `0` and `-48`. Check them by differentiating `4*t^3 - 48*t^2 + 144*t` twice.

Explore [the oscillator](../examples/oscillator.forma), [quadratic allocation](../examples/convex-qp.forma), [capacity planning](../examples/reserve.forma) and [waves and plates](../examples/wave-laplace.forma) next.

The conformance examples must agree with the declared domain and the evidence rules in Section 16. Checking a file must not execute it.

## Fix both ends of a curve

What curve has second derivative −2 and zero height at each end? Use `numeric(-2)` to request a numerical treatment of the boundary data.

```forma
symbol x: Real
unknown u(x: Real): Real
arch := ode(diff(u(x),x,2) = numeric(-2), u, x in interval(0,1), [u(0)=0, u(1)=0])
a := solve(arch)
print(a.trace.method, near(a.solution(1/2), 1/4, atol: 1e-7))
```

```text
bvp_fd_newton ≈ true
```

Check the result against `x*(1-x)`. With exact data Forma can attempt a symbolic solution before trying Newton iterations.

A converged finite difference solution is approximate. Grid refinement estimates discretization error without proving uniqueness or a bound.

## Watch a square plate cool

Can you predict how the center cools? Add time as a third coordinate and start the plate at `sin(pi*x)*sin(pi*y)`.

```forma
symbol x: Real, y: Real, t: Real
unknown u(x: Real, y: Real, t: Real): Real
plate := pde(diff(u(x,y,t),t) = diff(u(x,y,t),x,2) + diff(u(x,y,t),y,2), u,
             [x in interval(0,1), y in interval(0,1), t in interval(0,1)],
             [u(0,y,t)=0, u(1,y,t)=0, u(x,0,t)=0, u(x,1,t)=0,
              u(x,y,0)=sin(pi*x)*sin(pi*y)])
temperature := solve(plate)
print(simplify(temperature.solution(1/2,1/2,1) - exp(-2*pi^2)))
```

```text
0
```

Each spatial second derivative contributes `-pi^2`. The center therefore decays at rate `2*pi^2`. Try `solve(plate, method: "crank_nicolson")` to compare the numerical result.

The exact solution must satisfy the initial profile and four edges. Numerical heat and wave traces must identify their mesh and approximation. Wave steps must satisfy the two-dimensional stability condition.

## Choose a branch from an assumption

Which branch runs when `x` is known to exceed 2? Then compare two measured vectors with a tolerance.

```forma
symbol x: Real
answer := assuming x > 2 { if x > 1 then 10 else 0 }
print(subst(answer, x=3))
print(near([1,2], [1,2.001], atol: 0.01))
```

```text
10
true
```

Assumptions apply only in their scope. A symbolic branch must not update a variable outside that branch. Array comparisons require equal shapes and test every entry.

## Count roots in an interval

How many times does the sine curve meet `x/2`? Check coverage before counting the returned values.

```forma
symbol x: Real
r := solve(sin(x)=x/2, x in interval(-pi,pi))
print(r.coverage, sum(t in r.values, 1))
symbol n: Int
print(solve(n^2 + 2^n = 17, n in interval(0,10)).values)
```

```text
complete 3
set(3)
```

Zero is one crossing. Odd symmetry pairs the other two. With integer inputs the solver can enumerate the finite interval instead.

A complete interval result requires proof that no other admissible roots remain. An unresolved subinterval must prevent complete coverage.

## Differentiate a path

Where does a moving point head next? Differentiate both coordinates of `[t,t^2]`, then evaluate at 2.

```forma
symbol t: Real
velocity := diff([t,t^2], t)
print(typeOf(velocity), subst(velocity, t=2))
print(limit(sqrt(t), t, 0, side: "right"))
```

```text
Vec[2, Real] [1, 4]
0
```

The square root approaches zero from the right. Trying the left side leaves its real domain.

Componentwise derivatives preserve array shape. One-sided real limits must respect the domain. Step derivatives exclude possible jumps.

## Find a peak with exponential decay

When does `x*exp(-x)` stop growing? Compare the stationary point with both endpoints.

```forma
model Peak() {
    decision x
    constraint domain: 0 <= x <= 3
    maximize height: x*exp(-x)
}
r := exact(solve(Peak()))
print(r.status, r.point.x, simplify(r.objectives.height - exp(-1)))
```

```text
optimal 1 0
```

The derivative is `(1-x)*exp(-x)`. It changes from positive to negative at 1. The optional solvers extra enables numerical fallback outside exact mode.

An exact maximum requires a complete stationary set and endpoint comparisons. A numerical SLSQP fallback on supported smooth constraints gives a candidate without an exact global bound.

## Track coupled motion

With constant acceleration `a`, what is the position after one second? Use `motion.solution(1)` to read both unknowns in declaration order.

```forma
symbol t: Real
unknown x(t: Real): Real
unknown a(t: Real): Real
p := ode([diff(x(t), t, 2) = a(t), diff(a(t), t) = 0], [x, a], t in interval(0, 1),
         [x(0) = 0, subst(diff(x(t), t), t = 0) = 0, a(0) = 2])
motion := solve(p)
print(motion.solution(1))
```

```text
[1, 2]
```

The acceleration stays at 2. Starting from rest, the velocity is `2*t` and the position is `t^2`. The solver uses the velocity internally, so the two entries in the result are position and acceleration.

For a mixed-order ODE system, `solution(t)` returns one value per declared unknown in order. Internal derivative coordinates are omitted. Explicit numerical methods apply to the full first-order system.

## Break a tie with a quadratic objective

Use `lex("cost", "energy")` to find the cheapest plan first, then the lowest energy among those plans. Which split wins when both inputs cost the same?

```forma
model Split() {
    decision x: Real
    decision y: Real
    constraint demand: x + y >= 2
    minimize cost: x + y
    minimize energy: x^2 + y^2
}
r := exact(solve(Split(), policy: lex("cost", "energy")))
print(r.point.x, r.point.y, r.objectives.energy)
```

```text
1 1 2
```

Every split with `x+y=2` has the same minimum cost. Substituting `y=2-x` gives `2*(x-1)^2+2`, so sharing the work equally minimizes energy. The order of the names in `lex` sets the priority.

For exact lexicographic optimization with closed rational linear constraints, each linear priority fixes its optimal face. A strictly convex quadratic minimization on that face fixes a unique point for all later priorities.

## Heat a rod from within

If a rod starts at `x*(1-x)` and receives a constant heat source of 2, does its midpoint warm up? Check `heat.solution(1/2, 1)` after one second.

```forma
symbol x: Real, t: Real
unknown u(x: Real, t: Real): Real
rod := pde(diff(u(x, t), t) = diff(u(x, t), x, 2) + 2, u,
           [x in interval(0, 1), t in interval(0, 1)],
           [u(0, t) = 0, u(1, t) = 0, u(x, 0) = x*(1-x)])
heat := exact(solve(rod))
print(heat.solution(1/2, 0), heat.solution(1/2, 1))
```

```text
1/4 1/4
```

The second derivative of `x*(1-x)` is `-2`. The heat source exactly balances that loss, so the profile stays fixed. To compare against a numerical solution, use `solve(rod, method: "crank_nicolson", step: 1/100)`.

Linear one-dimensional diffusion may include reaction, advection and a source. A symbolic profile must satisfy the equation and data. For supported concrete problems, Crank–Nicolson produces approximate grid samples and a bilinear interpolant.
