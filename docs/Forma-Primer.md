# Forma Primer

**How big a box can you make from a square sheet?** Start with a sheet 12 units on each side. Cut a square from each corner and fold up the four flaps. A small cut gives you a wide, shallow box. A large cut gives you a tall box with a tiny base. Somewhere in between is the best cut.

In this lesson you’ll build the volume formula, try a few cuts, find the best one, and check it two ways. The first four sections need only basic algebra. The later sections introduce the calculus as you use it.

[Start the CLI](#1-start-the-cli) · [Define a function](#2-give-a-formula-a-name) · [Choose an operator](#define-compare-or-update) · [Compare cuts](#3-try-several-cuts) · [Solve an equation](#4-find-where-the-slope-is-zero) · [Print the results](#5-print-each-critical-point) · [Practice](#9-try-a-larger-sheet)

## 1. Start the CLI

Follow [the installation instructions for your machine](../README.md#run-forma-on-different-machines). The core installation is enough. From the project directory with your environment activated, run this in your terminal.

```sh
forma repl
```

The prompt `>>>` means Forma is waiting for input. This interactive session is called the REPL. **Keep one session open and enter the Forma blocks in order.** Each block uses names from the earlier ones. The plain block underneath shows what Forma prints. Skip the prompts and output when you paste.

```forma
print(1/3 + 1/6)
print(0.1 + 0.2)
print(numeric(1/3, digits: 6))
```

```text
1/2
3/10
≈ 0.333333
```

Fractions and finite decimals start exact. `numeric` asks for an approximation, and `digits: 6` requests six significant digits. The `≈` marks a rounded value. You can also type `1/3 + 1/6` by itself at the prompt. Use `print` to show several values or to make a script display intermediate steps.

Type `:quit` on its own line when you want to leave. To see the completed box calculation immediately, run `forma run examples/critical-points.forma` in your terminal.

## 2. Give a formula a name

Call the corner cut `t`. Folding gives a height of `t`. Each edge loses `t` at both ends, so the base is a square of side `12 - 2*t`. Volume is height times base area.

```forma
cutSize := 2
volume(t) := t * (12 - 2*t)^2
print(volume(cutSize))
print(volume(0), volume(6))
```

```text
128
0 0
```

Read `:=` as “define.” The first line names a number. The second defines a function of one input, `t`. On the third line, Forma substitutes 2 for `t` and computes `2 * 8^2`, or **128 cubic units**.

Write multiplication with `*` and powers with `^`. Parentheses keep the side length together before squaring. The possible cuts run from 0 to 6. Both endpoints give zero volume, for different reasons. At 0 the box has no height. At 6 it has no base.

### Define, compare, or update?

Suppose you want to try a cut of 3 while remembering the original cut of 2. Choose the operator by what you want to do.

| Write | What happens |
| --- | --- |
| `cutSize := 2` | **Define** a name. You already did this above. Use `:=` for functions too. |
| `cutSize = 3` | **Compare** two values. This gives `false` and leaves `cutSize` at 2. |
| `cutSize == 3` | **Compare** using the other spelling of `=`. Both work in equations and conditions. |
| `trial <- trial + 1` | **Update** a local variable that you created with `var` inside a block. |

```forma
print(cutSize = 2, cutSize == 2)
print(cutSize == 3, cutSize)
do {
    var trial := cutSize
    trial <- trial + 1
    print(trial, cutSize)
}
```

```text
true true
false 2
3 2
```

The line `var trial := cutSize` starts `trial` at 2. Forma evaluates `trial + 1` first, then stores 3 in `trial`. After the `do` block ends, `trial` goes out of scope and `cutSize` is still 2. Writing `cutSize <- 3` would be an error because you defined `cutSize` without `var`.

## 3. Try several cuts

A vector stores values in order. Indexing starts at **1**. The first element of `cuts` is 0, and the third is 2.

```forma
cuts := [0, 1, 2, 3, 4, 5, 6]
print(cuts[1], cuts[3])
print(map(volume, cuts))
print([[t, volume(t)] for t in 1..3])
```

```text
0 2
[0, 100, 128, 108, 64, 20, 0]
[[1, 100], [2, 128], [3, 108]]
```

`map(volume, cuts)` calls `volume` once per cut. Read `[expression for t in 1..3]` as “build a vector with one result for each `t` from 1 through 3.” Each inner `[t, volume(t)]` puts a cut beside its volume.

Three small patterns will help later. Build a list with brackets, add results with `sum`, and choose a value with `if … then … else`.

```forma
print([j^2 for j in 1..4])
print(sum(j in 1..4, j^2))
print(if volume(1) > volume(3) then 1 else 3)
```

```text
[1, 4, 9, 16]
30
3
```

The last line chooses cut 3 because its volume is 108 and cut 1 gives 100. The integer trials make 2 look promising. A fractional cut could still do better.

![Volume rises to 128 at a cut of 2 and falls to zero at a cut of 6.](graphs/box.png)

## 4. Find where the slope is zero

A derivative describes how fast a function changes. At a smooth peak inside the interval, the slope is zero. Have Forma find every place where that happens, then check the endpoints too.

```forma
symbol x: Real
slope := factor(diff(volume(x), x))
print(slope)
print(subst(slope, x = 2))
```

```text
12*(x - 6)*(x - 2)
0
```

- `symbol x: Real` declares an unknown real number. The `t` in the function definition was a local parameter. Here `x` is a symbol you can differentiate with respect to.
- `diff(volume(x), x)` computes the derivative. `factor` makes the zeros visible as factors.
- `subst(slope, x = 2)` evaluates that expression at 2. The original expression stays available.

Now ask Forma to solve an equation on the closed interval from 0 to 6.

```forma
critical := solve(slope = 0, x in interval(0, 6))
print(critical.coverage)
print(critical.values)
```

```text
complete
set(2, 6)
```

In `critical := solve(slope = 0, …)`, the outer `:=` saves a report. The inner `=` states the equation. You can also write `solve(slope == 0, x in interval(0, 6))` and get the same roots. A dot reads a field of the report.

`complete` means the solver accounted for every solution in the requested domain. When coverage is `partial` or `unknown`, finding no values does not establish that there are no roots.

### See the curve

This optional step needs the `plots` extra. In the same REPL, type `fig := plot(volume(x), x in interval(0, 6))`. Entering `fig` shows `<Figure>` because you built a picture you can reuse. Enter **`show(fig)`** to see the picture. Look for the peak above 2.

Try `show(fig, target: "viewer")` to open a PNG in the default app or `show(fig, target: "text")` for a rough sketch. In a Sixel terminal, `show(fig, target: "terminal")` draws inline. To keep a named copy use `save(fig, "volume.png")`. [Try all the preview modes](tutorials.md#preview-a-figure).

### Light a 3D surface

The box curve gives one height for each cut. A surface gives one height for each pair of coordinates. Try `forma run examples/membrane.forma` in your terminal to draw the [MATLAB logo](tutorials.md#render-the-matlab-logo) with the same `plots` extra.

In the [example](../examples/membrane.forma), `height` determines the shape. Adding `theme("matlab")` to `surface(...)` lights it from two directions. Try removing the theme and running the example again. The same fold appears with axes and a scale that maps height to color.

A single height for every coordinate pair works well for the membrane. The [Mathematica 15 Spikey tutorial](tutorials.md#render-mathematica-15-spikey) shows how to draw overlapping faces. Try `forma run examples/spikey.forma`. A short loop repeats a pattern of triangles across 60 rhombi. The camera and three colors are arguments to `beveledMesh`.

If you’d like to turn a picture into a value, try the [handwriting tutorial](handwriting.md). First you’ll use `backward` to find how much one weight changes a prediction error. Then you’ll train a network and pass a handwritten line to `extractText(figure)`.

You can also draw the network before training. In a fresh REPL, enter `show(networkDiagram([4,8,2]))` to see four inputs, eight hidden units and two outputs. The [diagram guide](network-diagrams.md) shows how to label a model and save it for a paper. To design, analyze and train a five-layer LSTM sequence classifier without MATLAB, jump to [Classify waveform sequences](#classify-waveform-sequences) or run `forma run examples/waveform-lstm.forma`.

## 5. Print each critical point

### Find the type of an expression

Use `typeOf` to ask which type the compiler can infer. This works with a name or a formula.

```forma
print(typeOf(1/3), typeOf(slope))
print(typeOf(set(2, 6)), typeOf([2, 6]))
print(typeOf(critical.values))
```

```text
Rat Real
Set[Int] Vec[2, Int]
?
```

`Rat` means a rational number. `Vec[2, Int]` means a vector of two integers. The `?` means the compiler could not infer a type for that report field. `typeOf` never runs its argument. To inspect the actual result, use `print(critical.values)`, which showed `set(2, 6)` above. For a scalar, `info(slope).kind` also tells you that the expression is symbolic.

### What a set means

`critical.values` is a set. It keeps distinct answers and promises no order. A sequence keeps order and repetitions. Adding one per member counts this set.

```forma
print(set(2, 6, 2))
print(seq(2, 6, 2))
print(sum(t in critical.values, 1))
```

```text
set(2, 6)
seq(2, 6, 2)
2
```

`volume(critical.values)` raises `E_TYPE` because the formula expects one number at a time. A vector comprehension uses square brackets, as in `[volume(t) for t in [2, 6]]`. Forma has no parenthesized Python-style generator. It also requires an explicit order when a loop prints lines or builds a vector from a set.

### Use the roots that the solver found

For the two known cuts you can type `print(volume(2), volume(6))`. To use the actual answer even when a root is fractional, paste these two helper definitions once. They work for small finite sets of distinct, comparable real numbers.

```forma
rankOf(t, S) := sum(u in S, if u <= t then 1 else 0)
ascending(S) := [
    sum(t in S, if rankOf(t, S) = i then t else 0)
    for i in 1..sum(t in S, 1)
]
points := ascending(critical.values)
print(points)
print(map(volume, points))
```

```text
[2, 6]
[128, 0]
```

`rankOf(t, S)` counts the members of `S` at or below `t`. The smaller root has rank 1 and the larger has rank 2. For each rank, the inner sum keeps just the matching value and contributes zero for every other member. `ascending` is a helper you just defined. You can reuse it with another set.

For one line per point, put the `for` statement inside a `do` block.

```forma
do {
    for t in points {
        print(t, volume(t))
    }
}
```

```text
2 128
6 0
```

The first column is the cut, and the second is the volume. To compare every candidate, include 0 as well. The other endpoint, 6, is already in the root set.

```forma
print([[t, volume(t)] for t in [0, 2, 6]])
```

```text
[[0, 0], [2, 128], [6, 0]]
```

A polynomial is smooth throughout this interval. Its maximum must occur at an endpoint or an interior point with zero derivative. We checked them all. **Cut 2 units from each corner to make an 8 × 8 × 2 box.**

The complete [critical points script](../examples/critical-points.forma) keeps the helpers and the calculation in one file.

## 6. Check a formula before running it

What happens if a denominator can be zero?

```forma
print(check(1/x).obligations)
print(check(if x = 0 then 0 else 1/x).obligations)
print(simplify(x/x))
```

```text
[x != 0]
[]
1 where x != 0
```

`check` inspects the code without evaluating it. An obligation is a condition that still needs to be established. The first line needs `x != 0`. The second handles zero separately, so the division is safe on its branch. The third shows how Forma remembers the original restriction after cancellation. Assigning the value 0 to the zero case in the second line is an explicit choice.

If you see a diagnostic, read the line and column first. With `E_NAME`, check the spelling and whether you defined the name in this session. With `E_TYPE`, inspect the input using `typeOf`. With `E_DOMAIN`, check whether the supplied value is allowed. A failed submission leaves the earlier definitions available.

### Read a file error in PowerShell

Leave the REPL open. In another PowerShell window with Forma activated, try a filename that does not exist. The first command below is meant to fail. `ConvertFrom-Json` turns the report into an object whose fields you can read.

```powershell
$report = forma check --json missing.forma | ConvertFrom-Json
$LASTEXITCODE
$report.code
$report.file
```

```text
1
E_IO
missing.forma
```

`E_IO` means Forma could not read the input. Check the filename, permissions and UTF-8 encoding. A file that cannot be read has no source line or column to point to. Now try `forma check --json examples/box.forma` to see a successful check.

On any platform, run `python examples/json_diagnostics.py`. [The example](../examples/json_diagnostics.py) also feeds invalid bytes to `verify`. When `--emit-lean -` reserves standard output for Lean code, the JSON report goes to standard error.

## 7. Ask for one root or a total change

Suppose you want a box of volume 64 on the rising part of the curve. `root` asks for one solution. The interval `0` to `2` selects the smaller cut.

```forma
small := numeric(root(volume(x) = 64, x in interval(0, 2),
                      method: "interval", guarantee: "verified"), digits: 6)
print(info(small).kind, info(small).evidence)
print(small)
```

```text
approximate checked_enclosure
≈ 0.535898
```

The stored number is approximate. `checked_enclosure` means Forma also established an interval containing a root. Inspect `info(small).enclosure` for its endpoints. If verification cannot be established, the result stays `unresolved` and `info(small).reason` explains why.

You can also add up the changes in volume over an interval. The integral of the slope from 0 to 2 equals `volume(2) - volume(0)`.

```forma
print(integrate(slope, x, 0, 2))
```

```text
128
```

## 8. Describe a goal and check a claim

A model lets you ask directly for the best cut. A `decision` is a value the solver may choose. A `constraint` restricts the choice. An objective tells the solver what to improve.

```forma
model Box() {
    decision cut: Real
    constraint fits: 0 <= cut <= 6
    maximize capacity: volume(cut)
}
best := solve(Box())
print(best.status)
if best.hasPoint then do {
    print(best.point.cut, best.objectives.capacity)
} else print(best.termination)
```

```text
optimal
2 128
```

`best.hasPoint` tells you whether there is a point to read. Here the solver agrees with the comparison we did by hand.

To check a precise mathematical claim, give it a name and a proof method. The `ring` method checks polynomial identities by expanding and collecting terms.

```forma
theorem atTwo() prove volume(2) = 128 by ring
print(verify(atTwo).status)
```

```text
verified
```

This proves the cut of 2 attains 128. To prove the upper bound too, the [box proof](../examples/box-bound.forma) uses the identity `128 - volume(x) = 4*(x - 2)^2*(8 - x)`. Every factor on the right is nonnegative on the allowed interval. To check the proof, run this command in a second terminal or after finishing the next exercise.

```sh
forma verify examples/box-bound.forma
```

### Why the type matters in a proof

Suppose each finished box holds four items. How many boxes do you need to pack 17 items? Let `n` be the number of boxes. The total capacity is `4*n`, so `given 4*n >= 17` describes every choice with enough room.

```forma
theorem enoughBoxes(n: Int) given 4*n >= 17 prove n >= 5 by order
print(verify(enoughBoxes).status)
```

```text
verified
```

`order` uses inequalities to check the claim. Dividing by four gives `n >= 17/4`. The smallest integer that satisfies this is 5. Now change just the type and ask Forma for a value that breaks the claim.

```forma
theorem fractionalBoxes(n: Real) given 4*n >= 17 prove n >= 5 by order
sample := verify(fractionalBoxes, refute: true)
print(sample.status, sample.counterexample.n)
```

```text
refuted 17/4
```

The real number `17/4` passes the capacity test exactly and is smaller than 5. Choosing `Int` tells Forma that boxes come in whole units. A `refuted` report includes a checked counterexample. A `failed` proof alone tells you only that the proof attempt did not succeed.

Try the [minimum box count tutorial](tutorials.md#prove-a-minimum-box-count) to prove that five is the smallest possible count. Run `forma verify examples/integer-bounds.forma --emit-lean integer-bounds.lean` in the terminal to inspect the corresponding Lean proof steps. Exporting the file does not run Lean.

## 9. Try a larger sheet

Stay in the same REPL for the exercise. If you restarted it, enter `symbol x: Real` first.

1. Change the sheet size to 18 × 18. What is the largest possible cut?
2. Define `bigger(t)` and find the zeros of its derivative.
3. Compare the volumes at the endpoints and the interior candidate. Predict the best cut before reading the answer.

### Check your answer

```forma
bigger(t) := t * (18 - 2*t)^2
print(factor(diff(bigger(x), x)))
print([[t, bigger(t)] for t in [0, 3, 9]])
```

```text
12*(x - 9)*(x - 3)
[[0, 0], [3, 432], [9, 0]]
```

The best cut grows from 2 to 3. All three dimensions grow by a factor of 1.5, so the volume grows by `1.5^3`. That takes 128 to 432.

### Change one notebook cell

What if the sheet grows to 18 but the cutter stays set to 2? You can try the change without retyping your formula. A notebook keeps a list of Forma submissions called *cells*. It tracks which cells read a name defined earlier.

In a second terminal with your environment activated, start `python` and paste this **Python** block. The strings passed to `add_cell` are Forma code.

```python
from forma.notebook import Notebook

book = Notebook()
sheet = book.add_cell("side := 12", "sheet")
formula = book.add_cell("volume(t) := t*(side - 2*t)^2", "formula")
cut = book.add_cell("cut := 2", "cut")
report = book.add_cell("print(volume(cut))", "report")
print(*book.run_cell(report).outputs)
print(*book.replace_cell(sheet, "side := 18"))
changed = book.run_stale()
print(*book.cell(report).outputs)
print(book.cell(cut).run_count)
```

```text
128
sheet formula report
392
1
```

The middle line names the cells whose results are now *stale*. `run_stale()` recalculates those cells in order. The cut ran once. The new volume is `2*(18 - 4)^2`, or 392. Try changing the cut to 3 with `book.replace_cell(cut, "cut := 3")` and run `book.run_stale()` again. The report should now show 432.

See the [complete example](../examples/reactive_notebook.py). Use `exit()` to leave Python.

## Beyond the box

Each link opens a short exercise with the definitions you need for the example beside it. Start each exercise in a fresh session.

### Core methods

- [Check an integral](tutorials.md#check-an-integral) · How much area lies under `x^2` from 0 to 1? Try `integrate(x^2, x, 0, 1, guarantee: "verified")`. Name the result `area` and inspect `info(area).evidence`.
- [Predict a vector length](tutorials.md#predict-a-vector-length) · Can Forma know the length before computing a result? Use `Vec[n, Real]` to link the length to the first argument and try `typeOf(twice(3, [2, 4, 6]))`.
- [Approach an open boundary](tutorials.md#approach-an-open-boundary) · Does a smallest positive cut exist? After `r := solve(Cut())`, compare `r.bound` with `r.hasPoint` before reading a point.
- [Compare two time steppers](tutorials.md#compare-two-time-steppers) · How much remains after one time unit? Run `solve(decay, method: "rk45")` and compare its result with `exp(-1)` using `near`.
- [Prove a distance bound](tutorials.md#prove-a-distance-bound) · Can a distance be negative? Check both signs of a real number with `verify(distance).status`.
- [Plot a pole](tutorials.md#plot-a-pole) · What should happen at `pi/2`? With the plots extra, run `show(wave, target: "text")` and look for a gap.

### Two products from one matrix

Return to the Forma REPL. In a square matrix you can pick one entry from each row while using each column exactly once. A two-by-two matrix gives you two choices. Multiply along each diagonal to get `2*7 = 14` and `3*5 = 15`.

```forma
weights := [[2, 3], [5, 7]]
print(det(weights))
print(permanent(weights))
```

```text
-1
29
```

The **determinant** subtracts the second product, giving `14 - 15`. The **permanent** adds both products, giving `14 + 15`. For a matrix of zeros and ones the permanent counts the ways to make a selection using only ones.

Try four people drawing names. Each row represents a person, each column a name. The diagonal zeros prevent anyone from drawing their own name.

```forma
choices := [[0,1,1,1],[1,0,1,1],[1,1,0,1],[1,1,1,0]]
print(permanent(choices), det(choices))
```

```text
9 -3
```

There are nine valid draws. The determinant counts three with a plus sign and six with a minus sign. [Try five people](tutorials.md#count-valid-name-draws) or run `forma run examples/matrix-counts.forma` from your terminal. Both operations require square numeric matrices. `permanent` accepts up to 12 rows.

### Classify waveform sequences

Imagine a sensor records a value every second. Can you teach Forma to tell whether the signal is rising or falling? A long short-term memory (LSTM) layer reads the measurements in order, carrying information from one time step to the next. We want one label for the entire signal.

Each **row** is a time step. Each **column** is a channel, such as a sensor. Here we have one channel. The first signal, `[[0], [1], [2]]`, lasts three steps. The second lasts two. Use `seq(...)` to put different lengths in the same batch. Label 1 means rising and label 2 means falling.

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

```text
[rising, falling]
```

`lstm` keeps six hidden values. `fullyConnected` turns the last hidden state into two scores. `softmax` converts the scores into probabilities that sum to one. During training, `crossEntropy` penalizes a low probability for the correct label. `predictSequence` returns one row of probabilities per signal. The first column is the probability of class 1. Compare the two columns to pick a label.

Try `print(scores)`, then change the probes. Four training signals are enough to demonstrate the commands. They tell you very little about how well the model will do on other data.

For a larger problem, inspect a three-channel network for four waveform classes. `dropout` randomly suppresses half the hidden values on average during training. It switches off during prediction.

```forma
waveformNet(s, classes) := do {
    hidden := lstm(s, "lstm", 128)
    scores := fullyConnected(dropout(hidden, 0.5), "fc", classes)
    softmax(scores)
}
analysis := analyzeNetwork(waveformNet, input: [3], classes: 4)
print(analysis.layers, analysis.connections, analysis.parameters, analysis.errors)
```

```text
5 4 68100 0
```

`analyzeNetwork` counts the layers, connections, trainable parameters and errors without training. The network has 68,100 parameters. With the plots extra installed, enter `show(networkDiagram(waveformNet, input: [3], classes: 4))` to inspect it.

[Train the four-class classifier](tutorials.md#classify-waveform-sequences) or run `forma run examples/waveform-lstm.forma`. The script uses a smaller 24-unit model for training and tests it on 12 held-out signals.

### Matrices and inspection

- [Differentiate a linear system](tutorials.md#differentiate-a-linear-system) · How quickly does a solution change when its coefficient changes? Use `diff(first, 2)` on the first component.
- [Recognize dependent equations](tutorials.md#recognize-dependent-equations) · What if the second row repeats the first at double scale? Check `linearSolve(A, [3, 6]).status` before using the solution.
- [Inspect without running](tutorials.md#inspect-without-running) · Which inputs make division safe? In the REPL enter `symbol x: Real`, then `:type 1/x` and `:check 1/x`. Try the same check from a terminal.
- [Spot a saddle point](tutorials.md#spot-a-saddle-point) · Is a flat gradient enough to find a minimum? Start `bfgs` at the origin and read `r.trace.saddleDetected`.
- [Inspect a collection](tutorials.md#inspect-a-collection) · Does rounding a single entry matter? Try `info([numeric(pi), 1]).kind`, then replace the first entry with a symbol.

### Equations and models

- [Solve two equations together](tutorials.md#solve-two-equations-together) · Two numbers add to 5 and multiply to 6. Does reversing the two numbers count? Read the results of `solve([x+y=5, x*y=6], [x,y])` in coordinate order.
- [Choose a whole number](tutorials.md#choose-a-whole-number) · How many whole items come closest to `7/3`? Make the decision integer, then request `solve(Stock(), guarantee: "verified")`.
- [Find a temperature on a plate](tutorials.md#find-a-temperature-on-a-plate) · How hot is the center of a square with cool edges? Give all four edge values, then sample `a.solution(1/2, 1/2)`.
- [Reproduce the box calculation](tutorials.md#reproduce-the-box-calculation) · Can you check a worked example independently? Predict the slope and curvature at the best cut, then try `forma run examples/autodiff.forma`.
- [Fix both ends of a curve](tutorials.md#fix-both-ends-of-a-curve) · What curve has second derivative −2 and zero height at each end? Try `numeric(-2)` in the equation and inspect `solve(arch).trace.method`.

### Further experiments

- [Watch a square plate cool](tutorials.md#watch-a-square-plate-cool) · Can you predict how the center cools? Add time as a third coordinate and sample `temperature.solution(1/2, 1/2, 1)`.
- [Choose a branch from an assumption](tutorials.md#choose-a-branch-from-an-assumption) · Which branch runs when `x` is known to exceed 2? Then compare measured vectors with `near([1,2], [1,2.001], atol: 0.01)`.
- [Count roots in an interval](tutorials.md#count-roots-in-an-interval) · How many times does the sine curve meet `x/2`? Check the coverage of `solve(sin(x)=x/2, x in interval(-pi,pi))` before counting the roots.
- [Differentiate a path](tutorials.md#differentiate-a-path) · Where does a moving point head next? Try `diff([t,t^2], t)`, then evaluate at 2.
- [Find a peak with exponential decay](tutorials.md#find-a-peak-with-exponential-decay) · When does `x*exp(-x)` stop growing? Use `exact(solve(Peak()))` to compare the stationary point with both endpoints.
- [Track coupled motion](tutorials.md#track-coupled-motion) · With constant acceleration `a`, what is the position after one second? Use `motion.solution(1)` to read both unknowns in declaration order.
- [Break a tie with a quadratic objective](tutorials.md#break-a-tie-with-a-quadratic-objective) · Use `lex("cost", "energy")` to find the cheapest plan first, then the lowest energy among those plans. Which split wins when both inputs cost the same?
- [Heat a rod from within](tutorials.md#heat-a-rod-from-within) · If a rod starts at `x*(1-x)` and receives a constant heat source of 2, does its midpoint warm up? Check `heat.solution(1/2, 1)` after one second.
- [Classify waveform sequences](tutorials.md#classify-waveform-sequences) · How many parameters are in a 128-unit LSTM for 3-channel, 4-class waveform data? Check with `analyzeNetwork`, then train and classify variable-length sequences in pure Forma.

## Keep going

Save Forma code as a UTF-8 file with the extension `.forma`. Lines beginning with `#` are comments. To work with the sample file, try these commands in the terminal.

```sh
forma check examples/critical-points.forma
forma run examples/critical-points.forma
```

`check` inspects the file and `run` executes it. The [box example with a graph](../examples/box.forma) adds plotting and needs the optional `plots` dependency. The [CLI guide](language.md) covers modules, matrices, optimization, differential equations and solver limits. The [language specification](Forma-Specification.md) explains the mathematical rules.
