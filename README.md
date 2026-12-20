# Forma

Forma is a command-line language for applied mathematics. Define a function once, differentiate it, solve an equation, draw a curve and optimize a model with the same expression.

**New to Forma?** [Set up the CLI on your machine](#run-forma-on-different-machines), then follow the [Forma Primer](docs/Forma-Primer.md) to turn a square sheet into a box with the largest possible volume. For a specific topic, pick a [worked example](#worked-examples) or start with the [figure tutorial](docs/tutorials.md#preview-a-figure).

Explore the diagrams and syntax checker in the [interactive Forma companion](https://faridani.github.io/forma/) or download the [standalone HTML file](docs/Forma-Companion.html) for offline use. The [Forma 0.1 draft specification](docs/Forma-Specification.md) describes the language, and the [CLI guide](docs/language.md) covers the implemented features.

```forma
volume(x) := x*(12 - 2*x)^2
symbol x: Real
slope := factor(diff(volume(x), x))
critical := solve(slope = 0, x in interval(0, 6))
print(slope, critical.values)
```

```text
12*(x - 6)*(x - 2) set(2, 6)
```

Cut a square from each corner of a 12 × 12 sheet and fold up the sides. The [box example](examples/box.forma) compares the stationary points and endpoints. A cut of **2 units** gives the largest volume, **128 cubic units**.

![Box volume rises from zero to 128 at a corner cut of 2, then falls to zero at a cut of 6.](docs/graphs/box.png)

The [box proof](examples/box-bound.forma) checks the upper bound, feasibility and attainment separately.

## Run Forma on different machines

### Install

Forma runs locally with **Python 3.11 or newer**. Use a separate virtual environment on each computer. You can share your `.forma` files and any modules they import. Leave `.venv` on the machine that created it.

On a new machine with Git installed, open a terminal and get the source. If you already have the repository, open its folder and skip these two commands. The correct folder contains `pyproject.toml`.

```sh
git clone https://github.com/faridani/forma.git
cd forma
```

### Windows · PowerShell

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
forma run -e "1/3 + 1/6"
forma repl
```

If `python` is unavailable, use `py -3` for the first two commands. If PowerShell blocks activation, use the executables directly. These commands also work in a new terminal without changing the execution policy.

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\forma.exe run examples\critical-points.forma
.\.venv\Scripts\forma.exe repl
```

### macOS and Linux · Terminal

Open Terminal on macOS or a shell on Linux. Check that `python3` is 3.11 or newer. If it is older, use an installed version such as `python3.12` for the first two commands. On Linux, if the environment creation step reports a missing `venv` module, install the matching Python virtual environment package from your distribution.

```sh
python3 --version
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
forma run -e "1/3 + 1/6"
forma repl
```

### Check the installation

The arithmetic command prints `1/2`. At the `>>>` prompt, try `2^3` and expect `8`. Enter `:quit` to return to the terminal. With the environment active, try the [primer example](examples/critical-points.forma) on any platform.

```sh
forma check examples/critical-points.forma
forma run examples/critical-points.forma
```

The first command reports `OK`. The second prints the cut and volume at each stationary point, followed by the left endpoint.

```text
cut volume
2 128
6 0
left endpoint 0 0
```

### Return to Forma later

From the project directory, activate the environment again or start Forma directly.

| Shell | Activate, then run `forma repl` | Start without activation |
| --- | --- | --- |
| Windows PowerShell | `.\.venv\Scripts\Activate.ps1` | `.\.venv\Scripts\forma.exe repl` |
| Windows Command Prompt | `.venv\Scripts\activate.bat` | `.venv\Scripts\forma.exe repl` |
| macOS or Linux (bash or zsh) | `. .venv/bin/activate` | `.venv/bin/forma repl` |

If the `forma` command is missing after activation, try `python -m forma repl`. To leave an activated environment, run `deactivate` in the terminal.

### Optional features

The core installation includes the [Forma Primer](docs/Forma-Primer.md) examples, symbolic math, exact optimization and the proof checker. Install `plots` for rendering figures and `solvers` for SciPy, HiGHS and SLSQP. To enable both, run the following in the activated environment.

```sh
python -m pip install -e ".[plots,solvers]"
forma run examples/box.forma
```

## Use the CLI

```sh
forma --help
forma check examples/box.forma
forma run examples/heat.forma
forma run examples/supply.forma
forma verify examples/box-bound.forma
forma verify examples/box-bound.forma --emit-lean box.lean
forma run -e "symbol x: Real; integrate(x^2, x, 0, 1)"
forma repl
```

| Command | Behavior |
| --- | --- |
| `forma run FILE` | Compile and execute in order. Prints explicit output and a final expression if it has a value. |
| `forma check FILE` | Parse, resolve imports, check names, types, shapes and effects without running the program. Dynamic conditions are checked during execution. |
| `forma verify FILE` | Check top-level theorem plans and list any remaining goals. Skips script execution. |
| `forma verify FILE --emit-lean OUT.lean` | Also export supported statements and proof plans for Lean 4 with Mathlib. Use `-` for source on standard output. Export alone provides no additional proof evidence. |
| `forma repl` | Submit expressions and multiline blocks. Earlier closures keep captured bindings. A failed submission publishes no new bindings. Exit with `:quit` or EOF. |

`python -m forma` accepts the same arguments. File commands accept `-` for UTF-8 standard input or `-e` for inline code. Add `-I DIR` for module roots. File-local modules take priority. Exit codes are 0 for success, 1 for a diagnostic or unverified theorem, 2 for incorrect command usage and 130 for interruption. A solver's infeasibility or unsupported report is a value. Inspect its fields in the program.

`display(fig)` writes a fresh `forma-N.svg` and prints the path and a text summary. To choose the directory, run `forma run examples/box.forma --output-dir figures`. Use `save(fig, "plot.png")` to specify a path directly. Scripts can load modules, print and write figures. Run trusted code only.

### Prove a whole-number bound

How many boxes do you need for 17 items if each box holds four? Give the count type `Int` so `by order` can use the gap between consecutive integers.

```forma
theorem enoughBoxes(n: Int) given 4*n >= 17 prove n >= 5 by order
print(verify(enoughBoxes).status)
```

```text
verified
```

The [Primer](docs/Forma-Primer.md#why-the-type-matters-in-a-proof) shows what happens with `Real`. The [complete script](examples/integer-bounds.forma) also proves that five boxes suffice and some space must remain.

```sh
forma run examples/integer-bounds.forma
forma verify examples/integer-bounds.forma
forma verify examples/integer-bounds.forma --emit-lean integer-bounds.lean
```

The last command writes Lean 4 source. For `order` steps involving integer parameters, the exporter tries `linarith` first and includes a fallback using `norm_cast` and `omega`. Forma reports its own verification result. Running the generated file requires Lean and Mathlib.

### Read a diagnostic from a script

```sh
forma check --json examples/box.forma
forma check --json missing.forma
```

The second command deliberately names a missing file. It exits with code 1 and writes a JSON object with `"status": "error"` and `"code": "E_IO"`. The same code covers invalid UTF-8. Both `check --json` and `verify --json` write reports to standard output. With `verify --json --emit-lean -`, read the report from standard error because standard output carries Lean source.

Run `python examples/json_diagnostics.py` to [handle both cases](examples/json_diagnostics.py) without relying on a particular file being absent.

### Recalculate a notebook after an edit

Run [the reactive notebook example](examples/reactive_notebook.py) from the project directory with Forma installed.

```sh
python examples/reactive_notebook.py
```

```text
volume 128
invalidated sheet formula report
volume 392
cut runs 1
```

The Python host uses `forma.notebook.Notebook`. Each cell contains ordinary Forma code. Changing the sheet size reruns the volume formula and its report. The independent cut stays at 2. Try [editing a cell in the Primer](docs/Forma-Primer.md#change-one-notebook-cell).

### Preview a figure

Install the `plots` extra and try this in the REPL. A figure is a description of a plot. Call `show` to see it.

```forma
symbol x: Real
fig := plot(x*(12-2*x)^2, x in interval(0, 6))
show(fig)
```

In a recent Windows Terminal, `show(fig)` draws inline using Sixel. On other interactive desktops it tries the default PNG viewer. Redirected output uses text. Choose explicitly with `show(fig, target: "viewer")`, `show(fig, target: "terminal")` or `show(fig, target: "text")`. The viewer prints the path of the PNG it leaves in the output directory. [Try the preview tutorial](docs/tutorials.md#preview-a-figure).

### Render the MATLAB logo

With the `plots` extra installed, run the [membrane example](examples/membrane.forma) from the repository root.

```sh
forma run examples/membrane.forma
```

![Forma rendering of an L-shaped membrane with a cyan wing, a red fold and a golden highlight on black](docs/graphs/membrane.png)

The example adds `theme("matlab")` to a 3D surface. The colors come from two lights reflecting off the fold. The [step-by-step tutorial](docs/tutorials.md#render-the-matlab-logo) shows how to build the surface and save a full-color PNG. Compare it with the [MathWorks rendering](https://www.mathworks.com/help/matlab/visualize/creating-the-matlab-logo.html).

### Render Mathematica 15 Spikey

With the `plots` extra, run the [Spikey script](examples/spikey.forma) to draw a transparent, full-color figure.

```sh
forma run examples/spikey.forma
```

![Mathematica 15 Spikey drawn in Forma with scarlet ridges and violet inset triangles](docs/graphs/spikey.png)

The [Spikey tutorial](docs/tutorials.md#render-mathematica-15-spikey) builds 60 faces, tiles each with 52 triangles and explains how to change the camera, bevels and colors. Compare it with Wolfram’s [version 15 reference](https://resources.wolframcloud.com/FunctionRepository/resources/SpikeyData/).

## Count perfect matchings

Four people each draw a different name. How many assignments avoid drawing
one's own name? Put a 1 at each allowed person-name pair and a 0 elsewhere.

```forma
A := [[0,1,1,1],[1,0,1,1],[1,1,0,1],[1,1,1,0]]
print(permanent(A), det(A))
```

```text
9 -3
```

The permanent counts all 9 assignments. The determinant weights each by
its permutation sign. Three ways to swap two pairs contribute +1 each,
and six cycles of length four contribute −1 each. The signed count is −3.

Run `forma run examples/matrix-counts.forma` to [add a fifth person](examples/matrix-counts.forma)
and see why a canceled term can still restrict the domain. For a smaller example,
try the [two-by-two calculation](docs/Forma-Primer.md#two-products-from-one-matrix).

Both accept symbolic entries and retain domain conditions. `permanent`
uses subset dynamic programming with O(n 2^n) arithmetic operations and
O(2^n) stored values. It accepts orders up to 12. Symbolic expressions can
grow quickly even within this limit.

## Read a handwritten line

Start with [one neuron](examples/handwriting/neuron.forma). Then use [the handwriting tutorial](docs/handwriting.md) to train a character recognizer from scratch. The [network and loss](examples/handwriting/Ink.forma) are Forma functions. The optional tensor runtime runs the backward pass and Adam on CPU or CUDA.

```sh
forma run examples/handwriting/neuron.forma
python -m pip install -e ".[handwriting]"
forma run examples/handwriting/prepare.forma
forma run examples/handwriting/train.forma
forma run examples/handwriting/read.forma
forma run examples/handwriting/evaluate.forma
```

`prepare.forma` downloads about 691 MB from the [IAM 3.0 release](https://zenodo.org/records/19003721) (CC BY-NC 4.0). The images and best checkpoint stay in `.forma-local/`. Once trained, [read.forma](examples/handwriting/read.forma) accepts a figure containing one cropped line of English handwriting and returns text and a confidence score. Run the reader again without retraining. See [measured accuracy and limitations](docs/handwriting.md#measure-the-errors).

### Handwriting examples

The [gallery script](examples/handwriting/gallery.forma) reads these four lines from the second IAM validation split. Run `forma run examples/handwriting/gallery.forma` after training. The output preserves the reader’s spacing and spelling.

| Handwriting | Recognized text |
| --- | --- |
| ![Handprinted line reading the water or along the ground](docs/graphs/iam/e06-041-04.png) | `the water or along the ground .` |
| ![Cursive line reading deals with a similar theme](docs/graphs/iam/d07-102-07.png) | `deals with a similar theme .` |
| ![Joined handwriting reading over the binding, or the whole codex rebound](docs/graphs/iam/d01-123-07.png) | `over the binding , or the whole codex rebound .` |
| ![Handwriting reading text with absolute precision](docs/graphs/iam/d01-052-07.png) | `text with absolule precision .` |

The last line contains a real error. The reader substituted **l** for the **t** in “absolute.” The four examples were selected to illustrate different handwriting styles. On the full **1,861-line test split**, the original reader had 11.08% character error and 34.17% word error. The [new model with three-view decoding](docs/handwriting.md#measure-the-errors) reduced these to **8.10%** and **25.82%**.

Images and reference text from U.-V. Marti and H. Bunke, [IAM Handwriting Database 3.0](https://zenodo.org/records/19003721), under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The PNGs retain their original pixels and line IDs. Embedded metadata was removed. The dataset’s noncommercial terms apply to these samples.

## Draw a neural network

With the `plots` extra installed, run the [diagram script](examples/handwriting/diagram.forma) to save an editable SVG, a vector PDF and a 300 dpi PNG. No training or dataset is required.

```sh
forma run examples/handwriting/diagram.forma
```

[![Handwriting network with convolutional feature maps, identity shortcuts and a time-by-class output](docs/graphs/reader-architecture.png)](docs/graphs/reader-architecture.svg)

`networkDiagram` returns an ordinary Forma figure. Try a dense classifier in the REPL or see [network diagrams for papers](docs/network-diagrams.md) for traced operations, named branches, grayscale output and export settings.

```forma
fig := networkDiagram([4, 8, 2], title: "Dense classifier")
show(fig)
save(fig, "classifier.pdf")
```

## Classify waveform sequences

Can a network tell a sine wave from a triangle wave? The [waveform example](examples/waveform-lstm.forma) generates four kinds of three-channel signals in Forma and trains a long short-term memory (LSTM) classifier to identify them. It follows the [MathWorks Deep Network Designer workflow](https://www.mathworks.com/help/deeplearning/gs/get-started-with-deep-network-designer.html) using synthetic data. The core installation is enough. NumPy speeds up training.

Start by inspecting the 128-unit network. `input: [3]` means three channels at each time step. The report counts five layers, four connections and 68,100 trainable parameters.

```forma
waveformNet(s, classes) := softmax(fullyConnected(dropout(lstm(s, "lstm", 128), 0.5), "fc", classes))
report := analyzeNetwork(waveformNet, input: [3], classes: 4)
print(report.layers, report.connections, report.parameters, report.errors)
```

```text
5 4 68100 0
```

[![Five-layer sequence-to-label LSTM network with 3 input channels, 128 hidden units, 50% dropout, 4 fully connected outputs and softmax](docs/graphs/waveform-lstm.png)](docs/graphs/waveform-lstm.svg)

For a faster CPU run, the script trains a smaller 24-unit model with Adam. It uses 96 signals to learn, 12 to pick the best checkpoint and 12 more to test it. The script prints a confusion matrix and predicts the labels of four signals of different lengths.

```sh
forma check examples/waveform-lstm.forma
forma run examples/waveform-lstm.forma
```

In a run with NumPy, the model classified 11 of 12 test signals correctly. It mistook one sine wave for a triangle. The Python-only run scored 10/12. Both recognized all four variable-length probes. These results describe a small synthetic dataset and can vary with floating-point arithmetic.

Start with [rising and falling signals in the Primer](docs/Forma-Primer.md#classify-waveform-sequences), [train a four-class network](docs/tutorials.md#classify-waveform-sequences) or [export the diagram](docs/network-diagrams.md#diagram-a-sequence-classifier).

## Heat flow

The [heat example](examples/heat.forma) models a rod with both ends held at zero temperature. The heatmap shows the rod cooling over time with `k = 1`. The curves track the midpoint for three values of `k`. A higher value makes the center cool faster.

| Temperature across the rod | Temperature at the midpoint |
| --- | --- |
| ![Temperature is highest at the center initially and falls over time. Both ends stay at zero.](docs/graphs/rod.png) | ![Starting at 1, the center temperature falls to about 0.40, 0.16 and 0.03 at time 1 for k equal to 0.5, 1 and 2 respectively.](docs/graphs/cooling.png) |

For `k = 1`, the center first reaches `1/e` at time **0.510973429388569**. Run `forma run examples/heat.forma` to compute the crossing and check the equation's residual.

To regenerate the box and heat-flow graphs, install the `plots` extra and run [the plotting script](examples/graphs.forma) from the repository root.

```sh
forma run examples/graphs.forma
```

## What to try

- [Critical points](examples/critical-points.forma) orders a small set of real roots and prints each cut with its volume. It runs with the core installation.
- [Box](examples/box.forma) combines exact algebra, a plot, polynomial optimization and a factored gap.
- [Supply](examples/supply.forma) chooses production lines. Its exact cost is 75/2. Add `method: "highs"` to `solve` to compare a numerical result.
- [Box bound](examples/box-bound.forma) has three proofs. Remove a hypothesis to see how `verify` handles missing evidence.
- [Waveform LSTM](examples/waveform-lstm.forma) trains a classifier for sine, square, triangle and sawtooth waves and tests it on unseen signals.
- [Language guide](docs/language.md) covers syntax, solvers, evidence, budgets and limitations.

## Worked examples

Follow each link for the definitions, a complete example and the expected result. Start with the [tutorials](docs/tutorials.md) if you are new to the REPL.

### Core methods

| Exercise | Example |
| --- | --- |
| [Check an integral](docs/tutorials.md#check-an-integral) | `integrate(x^2, x, 0, 1, guarantee: "verified")` |
| [Predict a vector length](docs/tutorials.md#predict-a-vector-length) | `typeOf(twice(3, [2, 4, 6]))` |
| [Approach an open boundary](docs/tutorials.md#approach-an-open-boundary) | `solve(Cut()).bound` |
| [Compare two time steppers](docs/tutorials.md#compare-two-time-steppers) | `solve(decay, method: "rk45")` |
| [Prove a distance bound](docs/tutorials.md#prove-a-distance-bound) | `verify(distance).status` |
| [Prove a minimum box count](docs/tutorials.md#prove-a-minimum-box-count) | `verify(minimumBoxes).status` |
| [Plot a pole](docs/tutorials.md#plot-a-pole) | `show(wave, target: "text")` |

### Matrices and inspection

| Exercise | Example |
| --- | --- |
| [Differentiate a linear system](docs/tutorials.md#differentiate-a-linear-system) | `diff(first, 2)` |
| [Count valid name draws](docs/tutorials.md#count-valid-name-draws) | `permanent(choices)` and `det(choices)` |
| [Recognize dependent equations](docs/tutorials.md#recognize-dependent-equations) | `linearSolve(A, [3, 6]).status` |
| [Inspect without running](docs/tutorials.md#inspect-without-running) | `:check 1/x` |
| [Spot a saddle point](docs/tutorials.md#spot-a-saddle-point) | `r.trace.saddleDetected` |
| [Inspect a collection](docs/tutorials.md#inspect-a-collection) | `info([numeric(pi), 1]).kind` |

### Equations and models

| Exercise | Example |
| --- | --- |
| [Solve two equations together](docs/tutorials.md#solve-two-equations-together) | `solve([x+y=5, x*y=6], [x,y])` |
| [Choose a whole number](docs/tutorials.md#choose-a-whole-number) | `solve(Stock(), guarantee: "verified")` |
| [Find a temperature on a plate](docs/tutorials.md#find-a-temperature-on-a-plate) | `a.solution(1/2, 1/2)` |
| [Reproduce the box calculation](docs/tutorials.md#reproduce-the-box-calculation) | `forma run examples/autodiff.forma` |
| [Fix both ends of a curve](docs/tutorials.md#fix-both-ends-of-a-curve) | `solve(arch).trace.method` |

### Further experiments

| Exercise | Example |
| --- | --- |
| [Watch a square plate cool](docs/tutorials.md#watch-a-square-plate-cool) | `temperature.solution(1/2, 1/2, 1)` |
| [Choose a branch from an assumption](docs/tutorials.md#choose-a-branch-from-an-assumption) | `near([1,2], [1,2.001], atol: 0.01)` |
| [Count roots in an interval](docs/tutorials.md#count-roots-in-an-interval) | `solve(sin(x)=x/2, x in interval(-pi,pi))` |
| [Differentiate a path](docs/tutorials.md#differentiate-a-path) | `diff([t,t^2], t)` |
| [Find a peak with exponential decay](docs/tutorials.md#find-a-peak-with-exponential-decay) | `exact(solve(Peak()))` |
| [Track coupled motion](docs/tutorials.md#track-coupled-motion) | `motion.solution(1)` |
| [Break a tie with a quadratic objective](docs/tutorials.md#break-a-tie-with-a-quadratic-objective) | `lex("cost", "energy")` |
| [Heat a rod from within](docs/tutorials.md#heat-a-rod-from-within) | `heat.solution(1/2, 1)` |
| [Classify waveform sequences](docs/tutorials.md#classify-waveform-sequences) | `analyzeNetwork` and `trainSequence` |

## Implementation status

This is an early implementation of the Forma 0.1 draft. The Python compiler produces a source-located syntax tree and a graph of type, shape, effect and guard judgments. The runtime interprets the checked program. SymPy and mpmath provide mathematical operations. The CLI does not emit native binaries.

The supported subset includes exact numbers, guarded simplification, functions, records, scoped mutation, modules, tensors, calculus, root isolation, linear and polynomial systems, selected differential equations, small optimization models and plots. General PDEs, arbitrary nonlinear constrained optimization and full type inference remain outside this release. The proof checker and Lean source exporter support selected exact polynomial arguments and finite case splits. Inspect the evidence in each report before relying on a result.

## Test and extend

```sh
python -m unittest discover -v
python -m unittest tests.test_examples -v
```

CI runs on Windows and Linux with Python 3.11 and 3.13. Optional adapter tests are skipped when their dependencies are absent. No test fetches its reference online.

**Adding tests with an AI assistant?** Start with [AGENTS.md](AGENTS.md) and [the worked guide](docs/adding-tests.md). The guide includes a ready-to-copy task, source selection, a translation table, independent checks and exact commands. Add an object to [the JSON cases](tests/cases/trigonometry.json) to create a separately runnable unit test.
