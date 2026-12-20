"""Vector-first drawing for networkDiagram. All geometry uses typographic points."""

from math import log2, sqrt

from matplotlib import rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Circle, FancyBboxPatch, Polygon


class Plot:
    def __init__(self, data, canvas):
        self.data = data
        self.ink, self.text, self.rule = "#152734", "#455a67", "#bbc7cd"
        self.blue, self.teal, self.gold = "#216699", "#087b72", "#aa5214"
        if data.mono:
            self.ink, self.text, self.rule = "#101010", "#393939", "#bdbdbd"
            self.blue, self.teal, self.gold = "#383838", "#616161", "#252525"
        self.w, self.h = data.size
        self.ax = canvas.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, self.w)
        self.ax.set_ylim(self.h, 0)
        self.ax.set_aspect("equal")
        self.ax.set_axis_off()

    def label(self, x, y, text, size=8, bold=False, color=None, align="center", limit=None):
        if limit is not None:
            from matplotlib.font_manager import FontProperties
            from matplotlib.textpath import TextToPath

            font = FontProperties(size=size, weight="bold" if bold else "normal")
            extent, _, _ = TextToPath().get_text_width_height_descent(text, font, ismath=False)
            if extent > limit:
                size *= limit / extent
        self.ax.text(
            x,
            y,
            text,
            fontsize=size,
            weight="bold" if bold else "normal",
            color=color or self.ink,
            ha=align,
            va="center",
            parse_math=False,
        )

    def line(self, points, color=None, lw=0.7, arrow=False, **kw):
        color = color or self.text
        self.ax.plot(
            *zip(*points),
            color=color,
            linewidth=lw,
            solid_capstyle="round",
            solid_joinstyle="round",
            zorder=1,
            **kw,
        )
        if arrow:
            (a, b), (x, y) = points[-2:]
            d = sqrt((x - a) ** 2 + (y - b) ** 2)
            if d:
                dx, dy = 4 * (x - a) / d, 4 * (y - b) / d
                self.poly(
                    [
                        (x, y),
                        (x - dx - dy / 2, y - dy + dx / 2),
                        (x - dx + dy / 2, y - dy - dx / 2),
                    ],
                    color,
                )

    def poly(self, points, fill, edge="none", lw=0.6):
        self.ax.add_patch(Polygon(points, facecolor=fill, edgecolor=edge, linewidth=lw, zorder=2))

    def circle(self, x, y, radius, color, fill="white"):
        self.ax.add_patch(
            Circle((x, y), radius, facecolor=fill, edgecolor=color, linewidth=0.85, zorder=2)
        )

    def draw(self):
        self.label(11, 12, self.data.title, 10.5, True, align="left", limit=self.w - 151)
        if self.data.parameters is not None:
            count = f"{self.data.parameters:,} parameters"
            self.label(self.w - 11, 12, count, 8, color=self.text, align="right", limit=123)
        self.line([(11, 24), (self.w - 11, 24)], self.rule, 0.55)
        if self.data.mode == "dense":
            self.dense()
        elif self.data.mode == "blocks":
            self.blocks()
        else:
            self.graph()

    def dense(self):
        layers = self.data.layers
        previous = []
        for i, layer in enumerate(layers):
            x = (i + 0.5) * self.w / len(layers)
            total = min(10, layer.units)
            positions = [(x, (self.h + 30) / 2 + (j - (total - 1) / 2) * 18) for j in range(total)]
            if layer.units > 10:
                del positions[4:6]
                self.label(x, (self.h + 30) / 2, "⋮", 13)
            for start in previous:
                for end in positions:
                    self.line([start, end], self.text, 0.45, alpha=0.40)
            color = self.blue if i == 0 else self.gold if i == len(layers) - 1 else self.teal
            for px, py in positions:
                self.circle(px, py, 5.6, color)
                self.circle(px, py, 2.1, color, color)
            self.label(x, 38, layer.name, 8.5, True, limit=self.w / len(layers) - 6)
            self.label(
                x,
                self.h - 11,
                f"{layer.units:,} {'unit' if layer.units == 1 else 'units'}",
                color=self.text,
            )
            previous = positions

    def stack(self, x, y, layer, color):
        """Draw a stack of feature planes or a time-by-class matrix."""
        if layer.kind == "output":
            for i in range(9):
                for j in range(5):
                    px, py = x - 18 + i * 4, y - 10 + j * 4
                    self.poly(
                        [(px, py), (px + 3, py), (px + 3, py + 3), (px, py + 3)],
                        color if j == (i // 2) % 5 else self.rule,
                    )
            return
        channels, height, width = layer.shape
        planes = 1 if channels == 1 else min(5, 1 + round(log2(channels) / 2))
        h = 9 + 3.4 * log2(height)
        w = min(32, 16 + 2 * log2(max(1, width / height)))
        depth = (planes - 1) * 2.3
        for i in range(planes):
            dx = i * 2.3 - depth / 2
            a, b = x - w / 2 - dx, y - h / 2 + dx
            vertices = [(a, b + 3), (a + w, b - 3), (a + w, b + h - 3), (a, b + h + 3)]
            self.poly(vertices, "white", color, 0.85)
            self.ax.add_patch(
                Polygon(
                    vertices, facecolor=color, edgecolor="none", alpha=0.08 + 0.06 * i, zorder=2
                )
            )
        if layer.kind == "input":
            for i in (1, 2, 3):
                self.ax.plot(
                    [a + 4, a + w - 4],
                    [b + 3 + h * i / 5, b - 1 + h * i / 5],
                    color=color,
                    linewidth=0.65,
                    zorder=3,
                )

    def blocks(self):
        from .architecture import dimensions

        rows, layers = self.data.rows, self.data.layers
        step = (self.w - 20) / max(map(len, rows))
        for row, indices in enumerate(rows):
            y = 57 + 102 * row
            for j, i in enumerate(indices):
                layer = layers[i]
                x = 10 + (j + 0.5) * step
                color = {"input": self.text, "residual": self.teal, "output": self.gold}.get(
                    layer.kind, self.blue
                )
                if j:
                    left = x - step + (28 if layers[i - 1].kind == "residual" else 22)
                    self.line([(left, y), (x - 23, y)], arrow=True)
                elif row:
                    self.line(
                        [
                            (self.w - 16, y - 102),
                            (self.w - 6, y - 102),
                            (self.w - 6, y - 31),
                            (6, y - 31),
                            (6, y),
                            (x - 23, y),
                        ],
                        arrow=True,
                    )
                if layer.kind == "residual":
                    self.line(
                        [(x - 26, y), (x - 26, y - 23), (x + 24, y - 23), (x + 24, y - 4)],
                        color,
                        0.7,
                        True,
                    )
                    self.circle(x + 24, y, 4, color)
                    self.label(x + 24, y - 0.2, "+", 7.5, True, color)
                self.stack(x, y, layer, color)
                self.label(x, y + 26, layer.name, 8, True, limit=step - 6)
                self.label(x, y + 38, layer.note, 7.3, color=self.text, limit=step - 5)
                self.label(x, y + 50, dimensions(layer.shape), 7.5, color=color, limit=step - 5)
        self.line([(11, self.h - 20), (self.w - 11, self.h - 20)], self.rule, 0.55)
        self.label(
            11,
            self.h - 10,
            "C × H × W     ·     channels × height × width",
            7.5,
            color=self.text,
            align="left",
        )
        if self.w >= 480:
            notes = []
            if any("d=" in layer.note for layer in layers):
                notes.append("d = dilation")
            if any(layer.kind == "residual" for layer in layers):
                notes.append("⊕ identity shortcut")
            if layers[-1].kind == "output":
                notes.append("logits in time × classes")
            self.label(
                self.w - 11,
                self.h - 10,
                "     ·     ".join(notes),
                7.5,
                color=self.text,
                align="right",
                limit=self.w - 205,
            )

    def graph(self):
        layers, rows = self.data.layers, self.data.rows
        pos, level = {}, {}
        pitch = (self.w - 64) / max(map(len, rows))
        box = min(pitch - 12, max(92, 5.5 * max(max(len(l.name), len(l.note)) for l in layers) + 4))
        for row, ids in enumerate(rows):
            for col, i in enumerate(ids):
                pos[i] = (self.w / 2 + (col - (len(ids) - 1) / 2) * pitch, 51 + 50 * row)
                level[i] = row
        lanes = [[], []]
        for i, layer in enumerate(layers):
            x, y = pos[i]
            local = sorted((p for p in layer.parents if level[i] - level[p] == 1), key=pos.get)
            bypass = [p for p in layer.parents if level[i] - level[p] > 1]
            for col, p in enumerate(local + bypass):
                a, b = pos[p]
                if level[i] - level[p] == 1:
                    # Sort input ports spatially so arrows don't cross at an addition.
                    target = x + (col - (len(local) - 1) / 2) * min(13, box / len(local))
                    route = [(a, b + 15), (target, y - 15)]
                else:
                    side = int(a + x > self.w)
                    tracks = lanes[side]
                    lane = next((k for k, v in enumerate(tracks) if v < b), len(tracks))
                    if lane == len(tracks):
                        tracks.append(y)
                    tracks[lane] = y
                    via = 26 - lane * 20 / (lane + 3)
                    via = self.w - via if side else via
                    outer = -1 if side else 0
                    sign = 1 if side else -1
                    start = (
                        [(a + sign * box / 2, b), (via, b)]
                        if rows[level[p]][outer] == p
                        else [(a, b + 15), (a, b + 23), (via, b + 23)]
                    )
                    end = (
                        [(via, y), (x + sign * box / 2, y)]
                        if rows[level[i]][outer] == i
                        else [(via, y - 23), (x, y - 23), (x, y - 15)]
                    )
                    route = start + end
                self.line(route, arrow=True)
        for i, layer in enumerate(layers):
            x, y = pos[i]
            color = {
                "parameter": self.text,
                "merge": self.gold,
                "output": self.gold,
                "input": self.teal,
            }.get(layer.kind, self.blue)
            self.ax.add_patch(
                FancyBboxPatch(
                    (x - box / 2, y - 15),
                    box,
                    30,
                    boxstyle="round,pad=0,rounding_size=3",
                    linewidth=0.9,
                    edgecolor=color,
                    facecolor="white",
                    linestyle="--" if layer.kind == "parameter" else "-",
                    zorder=2,
                )
            )
            self.label(x, y - 5 if layer.note else y, layer.name, 8.3, True, color, limit=box - 6)
            if layer.note:
                self.label(x, y + 6, layer.note, 7.5, color=self.text)


def render_network(data, path, size):
    """Keep text editable in SVG and embed TrueType subsets in PDF."""
    w, h = data.size
    dpi = min(size[0] * 72 / w, size[1] * 72 / h)
    settings = {
        "font.family": "DejaVu Sans",
        "svg.fonttype": "none",
        "svg.hashsalt": "forma",
        "text.usetex": False,
        "pdf.fonttype": 42,
    }
    with rc_context(settings):
        canvas = Figure(figsize=(size[0] / dpi, size[1] / dpi), dpi=dpi)
        FigureCanvasAgg(canvas)
        Plot(data, canvas).draw()
        metadata = {"Title": data.title}
        suffix = getattr(path, "suffix", "").lower()
        if suffix == ".svg":
            metadata["Date"] = None
        elif suffix == ".pdf":
            metadata["CreationDate"] = None
        canvas.savefig(path, dpi=dpi, metadata=metadata)
    return f"{data.title}, {len(data.layers)} {data.mode} layers"
