"""Reproduce the grouped matching rates in Figures 2–5 of HARP-Math.

Run python plot_figures.py from the extracted directory. No GUI is required.
"""
import argparse
import csv
import math
from pathlib import Path
from statistics import NormalDist

import matplotlib as mpl
mpl.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.textpath import TextToPath

ROOT = Path(__file__).resolve().parent
MODELS = ("Qwen3-8B", "Llama-3.1-8B", "Granite-3.3-8B")
STYLES = {
    "Base":    ("#7C858E", "o", 3.84),
    "RAJ-SFT": ("#336B9D", "s", 3.84),
    "HVR-DPO": ("#C36552", "^", 4.34),
}
# Figure number -> criterion, left margin, first row centre, row spacing (pt).
LAYOUT = {
    2: ("K",  94.216, 36.245, 28.430),  # Knowledge domains
    3: ("M", 128.924, 37.845, 36.840),  # MATH task categories
    4: ("R",  98.824, 37.845, 36.840),  # Core mathematical competencies
    5: ("D",  44.018, 36.000, 27.128),  # Difficulty levels
}
Z = NormalDist().inv_cdf(0.975)
WIDTH, HEIGHT = 472.613, 183.719  # Physical size in points, approximately 16.67 x 6.48 cm
TOP, BOTTOM, RIGHT, GAP = 24.626, 161.588, 465.687, 14.55
FIELDS = ("figure", "criterion", "group", "model", "stage", "confirmed", "n")


def matching_rate(k, n):
    """Return 100*k/n and the two-sided 95% Wilson score limits in percent."""
    if not (0 <= k <= n and n > 0):
        raise ValueError(f"Invalid counts: k={k}, n={n}")
    p = k / n
    divisor = 1 + Z**2 / n
    centre = (p + Z**2 / (2*n)) / divisor
    half_width = Z * math.sqrt(p*(1-p)/n + Z**2/(4*n**2)) / divisor
    lower = 0.0 if k == 0 else 100 * (centre - half_width)
    upper = 100.0 if k == n else 100 * (centre + half_width)
    return 100*p, lower, upper


def load_counts(path):
    """Keep the order of groups in the CSV and check the complete study design."""
    data = {f: {} for f in LAYOUT}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        if not set(FIELDS).issubset(rows.fieldnames or []):
            raise ValueError(f"Required columns: {', '.join(FIELDS)}")
        for line, row in enumerate(rows, 2):
            f, group = int(row["figure"]), row["group"].strip()
            model, stage = row["model"], row["stage"]
            k, n = int(row["confirmed"]), int(row["n"])
            if f not in LAYOUT or row["criterion"] != LAYOUT[f][0] or not group:
                raise ValueError(f"Line {line}: invalid figure, criterion or group")
            if model not in MODELS or stage not in STYLES:
                raise ValueError(f"Line {line}: unknown model or training stage")
            block = data[f].setdefault(group, {})
            if (model, stage) in block:
                raise ValueError(f"Line {line}: duplicate observation")
            block[model, stage] = (k, n, *matching_rate(k, n))
    for f, groups in data.items():
        if len(groups) != (5 if f in (2, 5) else 4):
            raise ValueError(f"Figure {f}: unexpected number of plotted groups")
        for group, block in groups.items():
            if len(block) != len(MODELS) * len(STYLES):
                raise ValueError(f"Figure {f}, {group}: incomplete model-by-stage panel")
            if len({entry[1] for entry in block.values()}) != 1:
                raise ValueError(f"Figure {f}, {group}: inconsistent denominators")
    return data


def write_statistics(data, path):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow((*FIELDS, "rate_pct", "wilson_low_pct", "wilson_high_pct"))
        for f, groups in data.items():
            for group, block in groups.items():
                for (model, stage), (k, n, rate, low, high) in block.items():
                    writer.writerow((f, LAYOUT[f][0], group, model, stage, k, n,
                                     f"{rate:.10f}", f"{low:.10f}", f"{high:.10f}"))


def set_style():
    fonts = {font.name for font in font_manager.fontManager.ttflist}
    family = next(f for f in ("Arial", "Liberation Sans", "DejaVu Sans") if f in fonts)
    mpl.rcdefaults()
    mpl.rcParams.update({
        "font.family": family, "font.size": 7.55, "text.usetex": False,
        "pdf.fonttype": 42, "svg.fonttype": "path", "svg.hashsalt": "HARP-Math",
        "figure.facecolor": "white", "savefig.facecolor": "white",
        "axes.linewidth": 0.68, "axes.edgecolor": "#666666",
    })
    return family


def draw(f, groups, family):
    """Draw the three model panels, with a shared row scale and legend."""
    _, left, first, step = LAYOUT[f]
    labels = [f"{g}  (n = {next(iter(b.values()))[1]})" for g, b in groups.items()]
    # Leave room for labels when the original typeface is unavailable.
    measure = TextToPath().get_text_width_height_descent
    font = font_manager.FontProperties(family=family, size=7.55)
    left = max(left, max(measure(s, font, False)[0] for s in labels) + 4.5)
    panel_width = (RIGHT - left - 2*GAP) / 3
    centres = [first + i*step for i in range(len(groups))]
    fig = plt.figure(figsize=(WIDTH/72, HEIGHT/72))

    def label(x, baseline, text, size=7.55, align="center", weight="normal"):
        fig.text(x/WIDTH, 1-baseline/HEIGHT, text, va="baseline", ha=align,
                 fontsize=size, weight=weight)

    for x, (stage, (colour, marker, size)) in zip((156.79, 209.97, 276.70), STYLES.items()):
        key = Line2D([(x-8)/WIDTH, x/WIDTH, (x+8)/WIDTH], [1-4.33/HEIGHT]*3,
                     color=colour, lw=0.94, marker=marker, markersize=size*1.13,
                     markeredgewidth=0, markevery=[1], solid_capstyle="butt",
                     transform=fig.transFigure)
        fig.add_artist(key)
        label(x+11.04, 6.993, stage, align="left")

    for y, text in zip(centres, labels):
        label(left-3.55, y+1.29, text, align="right")

    for j, model in enumerate(MODELS):
        x0 = left + j*(panel_width + GAP)
        middle = x0 + panel_width/2
        ax = fig.add_axes([x0/WIDTH, 1-BOTTOM/HEIGHT, panel_width/WIDTH, (BOTTOM-TOP)/HEIGHT])
        ax.set(xlim=(0, 100), ylim=(BOTTOM, TOP), xticks=[], yticks=[])
        ax.spines[["top", "right"]].set_visible(False)
        label(middle, 19.104, f"({chr(97+j)}) {model}", 8.06, weight="bold")
        label(middle, 180.74, "Matching rate (%)")
        for tick in range(0, 101, 20):
            if tick:
                ax.axvline(tick, color="#E4E7EB", lw=0.57, zorder=1, clip_on=False)
            ax.plot([tick, tick], [BOTTOM, BOTTOM+2.13], lw=0.68, color="#666666",
                    clip_on=False, solid_capstyle="butt")
            label(x0+panel_width*tick/100, 172.258, str(tick), 7.06)
        for centre, block in zip(centres, groups.values()):
            if f == 5 and block[model, "Base"][1] < 10:
                ax.axhspan(centre-0.4*step, centre+0.4*step, color="#F2EEE5", lw=0, zorder=0)
            for offset, (stage, style) in enumerate(STYLES.items(), start=-1):
                colour, marker, size = style
                _, _, rate, low, high = block[model, stage]
                y = centre + offset*step*0.19
                ax.plot([low, high], [y, y], color=colour, lw=0.83,
                        solid_capstyle="round", clip_on=False, zorder=3)
                ax.plot(rate, y, color=colour, marker=marker, markersize=size,
                        markeredgewidth=0, clip_on=False, zorder=4)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT/"data"/"figure_counts.csv")
    parser.add_argument("--out", type=Path, default=ROOT/"output")
    parser.add_argument("--formats", nargs="+", choices=("pdf", "svg", "png"),
                        default=["pdf", "svg", "png"])
    parser.add_argument("--dpi", type=int, default=1200, help="PNG resolution (default 1200)")
    args = parser.parse_args()
    if args.dpi < 1:
        parser.error("--dpi must be positive")
    data = load_counts(args.input)
    args.out.mkdir(parents=True, exist_ok=True)
    write_statistics(data, args.out/"figure_statistics.csv")
    family = set_style()
    print(f"Font: {family}")
    for f, groups in data.items():
        fig = draw(f, groups, family)
        for fmt in args.formats:
            path = args.out/f"Figure_{f}.{fmt}"
            options = {"dpi": args.dpi} if fmt == "png" else {"metadata": {"Creator": "HARP-Math"}}
            fig.savefig(path, **options)
        plt.close(fig)
        print(f"Figure {f}: {sum(map(len, groups.values()))} points")
    print(f"Files saved in {args.out}")


if __name__ == "__main__":
    main()
