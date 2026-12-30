"""Draws images/results.png from the logged runs. Needs matplotlib."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

from analysis import caught, is_spelling_edit, load

INK, SOFT, GRID = "#191919", "#666666", "#e4e4e4"
COLORS = {"A": "#257de0", "B": "#f47230"}
NAMES = {"A": "Judge: \"is this claim true?\"", "B": "Derive: \"what is the value?\""}
PANELS = [("gemini-2_5-flash-lite", "Gemini 2.5 Flash-Lite (smaller model)"),
          ("gemini-2_5-flash", "Gemini 2.5 Flash")]

fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharey=True)
fig.patch.set_facecolor("white")
for ax, (model, title) in zip(axes, PANELS):
    rows = load(model)
    names = [r for r in rows if r["stratum"] == "entity_swap"]
    groups = [
        ("Wrong arithmetic", [r for r in rows if r["stratum"] == "numeric_composed"]),
        ("Different name", [r for r in names if not is_spelling_edit(r)]),
        ("Small spelling edit", [r for r in names if is_spelling_edit(r)]),
    ]
    for i, (_, group) in enumerate(groups):
        for arm, offset in (("A", -0.17), ("B", 0.17)):
            share = 100 * sum(caught(group, arm)) / len(group)
            ax.barh(i + offset, share, height=0.30, color=COLORS[arm])
            ax.text(share + 1.5, i + offset, f"{share:.0f}%", va="center", color=INK, fontsize=11)
    ax.set_yticks(range(3), [f"{n}\n(n={len(g)})" for n, g in groups], color=INK, fontsize=11)
    ax.set_xlim(0, 112)
    ax.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"], color=SOFT)
    ax.set_title(title, loc="left", color=INK, fontsize=12, pad=10)
    ax.grid(axis="x", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)
axes[0].invert_yaxis()  # shared axis, so once is enough
fig.suptitle("Share of made-up claims caught", x=0.012, y=0.985, ha="left",
             fontsize=16, fontweight="bold", color=INK)
fig.legend(handles=[Patch(color=COLORS[a], label=NAMES[a]) for a in "AB"], loc="upper left",
           bbox_to_anchor=(0.005, 0.935), ncol=2, frameon=False, fontsize=11, labelcolor=SOFT)
fig.tight_layout(rect=(0, 0, 1, 0.95))
out = Path(__file__).parent / "images" / "results.png"
out.parent.mkdir(exist_ok=True)
fig.savefig(out, dpi=160)
print(f"Wrote {out.name}")
