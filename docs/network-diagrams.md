# Network diagrams for papers

`networkDiagram` creates a Forma `Figure`. Use the same graph for a quick preview, an editable SVG, a PDF for a manuscript or a high-resolution PNG. Install the plotting extra once in the [activated Forma environment](../README.md#run-forma-on-different-machines).

```sh
python -m pip install -e ".[plots]"
forma run examples/handwriting/diagram.forma
```

This starts with a network definition. You can render a figure before training or installing PyTorch.

## Trace a convolutional network

Run `forma repl -I examples/handwriting` from the repository root to try the [example](../examples/handwriting/diagram.forma).

```forma
import Ink as ink
architecture := networkDiagram(ink.deep, input: [1, 48, 768], classes: 80,
    title: "Handwritten line recognizer")
show(architecture)
save(architecture, "reader-architecture.pdf")
save(architecture, "reader-architecture.svg")
save(architecture, "reader-architecture.png")
```

[![The reader maps a grayscale line through residual blocks to a matrix of character logits](graphs/reader-architecture.png)](graphs/reader-architecture.svg)

**Reading the figure.** Start at the upper left. Each stack represents a feature tensor. The numbers underneath give channels, height and width. The sketch uses a few planes to suggest depth. The printed numbers give the actual dimensions. A bypass ending in ⊕ adds the original input to the transformed result. The first two pools reduce the width from 768 to 192. The last matrix has 192 time positions, each with scores for 79 characters and a CTC blank. Its colored squares illustrate the output shape. They contain no measured predictions.

The input width is a worked example. Change `768` to the length you wish to illustrate. Forma computes the sizes from the pooling windows and counts each shared parameter once. When an example has a `classes` argument, Forma binds that integer to the final argument of the function. Other arguments receive trace inputs.

Use `detail: "blocks"` for a compact view. It groups normalization, activation, dropout and bias with convolutions and summarizes identity shortcuts. For every operation and parameter, ask for `detail: "ops"`. The complete reader graph is tall, so SVG is convenient for zooming.

```forma
operations := networkDiagram(ink.deep, input: [1, 48, 768], classes: 80,
    detail: "ops", title: "Reader operations")
save(operations, "operations.svg")
```

If a `Recognizer` is already in memory, use `networkDiagram(reader, input: [1,48,768])`. A branched graph that cannot be summarized safely uses the operation view. Omitting the example dimensions also selects that view for the reader.

## Diagram a sequence classifier

Give the network the number of channels recorded at each time step. The signal duration can vary. This example draws the network before training.

```forma
waveformNet(s, classes) := softmax(fullyConnected(dropout(lstm(s, "lstm", 128), 0.5), "fc", classes))
report := analyzeNetwork(waveformNet, input: [3], classes: 4)
print(report.layers, report.connections, report.parameters)
waveFigure := networkDiagram(waveformNet, input: [3], classes: 4, title: "Waveform classifier")
save(waveFigure, "waveform-lstm.svg")
```

The [diagram](graphs/waveform-lstm.svg) has five layers, four connections and 68,100 parameters. The [complete script](../examples/waveform-lstm.forma) trains a 24-unit version. Use `networkDiagram(trained.network)` after training to draw that smaller model with its own dimensions.

## Sketch a dense classifier

For fully connected layers, give a list of widths. Optional labels follow the same order. No model object is necessary.

```forma
dense := networkDiagram([6, 12, 5, 2], title: "Dense classifier",
    labels: ["Input", "Projection", "Features", "Classes"])
show(dense)
```

![A fully connected classifier with six input features, two hidden layers and two outputs](graphs/network-dense.png)

The ellipsis hides the middle units in layers wider than ten. The parameter count assumes one bias per output unit. In this example the total is `(6+1)*12 + (12+1)*5 + (5+1)*2 = 161`. To depict an architecture with different connections, describe its graph explicitly.

## Draw arbitrary branches and shortcuts

Supply a name for each block and a list of directed edges. In Forma, the first block has index 1. The edge `[2,5]` below sends the encoder output directly to the addition. Without `edges`, named layers connect sequentially.

```forma
branches := networkDiagram(
    ["Input", "Encoder", "Local features", "Context", "Add", "Classifier"],
    edges: [[1,2], [2,3], [2,4], [3,5], [4,5], [2,5], [5,6]],
    title: "Residual classifier", palette: "mono")
show(branches)
```

![Monochrome network with two feature branches and a direct encoder shortcut](graphs/network-branches.png)

Use this form to illustrate attention heads, a U-Net, an external model, or a preprocessing pipeline. It draws the connections you supply and leaves parameter counts unspecified. Only directed acyclic graphs are supported. Draw a recurrent layer as one named block or unroll its steps. External framework files require a manual description.

## Inspect a scalar neuron

Any scalar trace can be the root of a diagram. In the operation view, dashed outlines identify parameter and constant leaves. Shared values appear once, even when several operations use them.

```forma
w := tracked(2)
b := tracked(-1)
loss := (relu(w*3 + b) - 4)^2
traceFig := networkDiagram(loss, palette: "mono", title: "Squared error")
save(traceFig, "loss.svg")
```

## Prepare a manuscript

- **PDF** keeps lines and type as vectors and embeds TrueType subsets. Check legibility at the final column width.
- **SVG** preserves editable text. Install DejaVu Sans in your editor for consistent spacing. The [reader SVG](graphs/reader-architecture.svg) is available directly.
- **PNG** uses approximately 300 dpi at the default layout size. Set `width` alone to preserve the aspect ratio, for example `save(dense, "dense.png", width: 2400)`. If you specify both dimensions, the drawing fits without stretching.
- **Grayscale** uses `palette: "mono"`. Labels, line styles, dimensions and skip arrows remain visible without color. For a crowded figure, use a compact overview in the paper and a detailed operation graph in supplementary material.
