"""Draw the baseline_100k median latency chart used in results/baseline_100k/README.md.

Run from the repo root:
    .venv/Scripts/python.exe scripts/plot_baseline.py
"""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "results" / "baseline_100k"
OUT = RUN / "charts"

# Neo4j's bare `RETURN 1` round trip through the Python driver (see README).
NEO4J_FLOOR_MS = 2.3

QUERIES = {
    "q1_account_summary": "Q1 outgoing transfers",
    "q2_reach_2_hops": "Q2 reach ≤2 hops",
    "q3_reach_3_hops": "Q3 reach ≤3 hops",
    "q4_cycles_3": "Q4 3-account cycles",
    "q5_top_fan_out": "Q5 top fan-out (whole graph)",
}
PER_ACCOUNT = list(QUERIES)[:4]
ENGINES = ["postgres", "neo4j"]
ENGINE_LABEL = {"postgres": "Postgres", "neo4j": "Neo4j"}

# Reference categorical palette, slots 1 and 2 (light mode).
COLOR = {"postgres": "#2a78d6", "neo4j": "#eb6834"}
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e4e3df"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "text.color": TEXT,
    "axes.labelcolor": TEXT_2,
    "axes.edgecolor": GRID,
    "axes.facecolor": SURFACE,
    "figure.facecolor": SURFACE,
    "xtick.color": TEXT_2,
    "ytick.color": TEXT_2,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "svg.fonttype": "path",
})


def load_summary():
    rows = {}
    with (RUN / "summary.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            rows[(r["query"], r["start_group"], r["engine"])] = r
    return rows


def style_value_axis(ax, label):
    ax.set_xlabel(label)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)


def legend_handles():
    return [plt.Rectangle((0, 0), 1, 1, color=COLOR[e]) for e in ENGINES]


def chart_median(summary):
    """Median latency per query, random start accounts."""
    fig, (ax, ax5) = plt.subplots(
        1, 2, figsize=(10, 4.2), gridspec_kw={"width_ratios": [3, 2], "wspace": 0.55}
    )
    bar_h = 0.36

    def draw(axis, queries, group):
        for i, q in enumerate(queries):
            for j, e in enumerate(ENGINES):
                v = float(summary[(q, group, e)]["median_ms"])
                y = i + (j - 0.5) * (bar_h + 0.04)
                axis.barh(y, v, height=bar_h, color=COLOR[e])
                axis.text(v, y, f"  {v:.2f}" if v < 10 else f"  {v:.1f}",
                          va="center", fontsize=9, color=TEXT)
        axis.set_yticks(range(len(queries)), [QUERIES[q] for q in queries])
        axis.invert_yaxis()
        style_value_axis(axis, "median ms (lower is faster)")
        axis.margins(x=0.18)

    draw(ax, PER_ACCOUNT, "random")
    ax.axvline(NEO4J_FLOOR_MS, color=TEXT_2, linestyle="--", linewidth=1)
    ax.text(NEO4J_FLOOR_MS + 0.08, 3.62, "Neo4j driver floor\n(bare RETURN 1, 2.3 ms)",
            fontsize=8, color=TEXT_2, ha="left", va="bottom")
    ax.set_title("Per-account queries (20 random accounts)", loc="left",
                 fontsize=10, color=TEXT_2, pad=10)

    draw(ax5, ["q5_top_fan_out"], "whole graph")
    ax5.set_ylim(0.6, -0.6)
    ax5.set_title("Whole-graph query", loc="left", fontsize=10, color=TEXT_2, pad=10)

    fig.suptitle("Median query time: Postgres is faster on every query",
                 x=0.02, y=1.06, ha="left", fontsize=13, fontweight="bold")
    fig.legend(legend_handles(), [ENGINE_LABEL[e] for e in ENGINES],
               loc="upper right", ncol=2, frameon=False, bbox_to_anchor=(0.98, 1.07))
    fig.savefig(OUT / "median_latency.svg", bbox_inches="tight")
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    summary = load_summary()
    chart_median(summary)
    print(f"Charts written to {OUT}")


if __name__ == "__main__":
    main()
