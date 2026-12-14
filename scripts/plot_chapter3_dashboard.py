"""Ghép các góc nhìn để đối chiếu chất lượng và chi phí từ số liệu chương 3."""

from pathlib import Path
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd
import seaborn as sns


MODELS = ["ResNet-18 Baseline", "ResNet-18 + AMKC", "EfficientNet-B0", "DenseNet-121", "ResNet-50"]
SHORT = ["Baseline", "AMKC", "EfficientNet-B0", "DenseNet-121", "ResNet-50"]
DATASETS = ["HAM10000", "ISIC 2019", "SkinDisease", "PAD-UFES-20"]
# Trục: model × dataset × (Accuracy, Macro-F1), đơn vị %.
SCORES = np.array([
    [[81.10, 71.46], [71.39, 57.08], [70.05, 66.62], [70.39, 65.45]],
    [[81.26, 70.51], [71.11, 56.73], [69.47, 66.12], [68.44, 60.09]],
    [[81.70, 70.53], [72.24, 58.62], [71.09, 68.26], [68.72, 60.76]],
    [[82.19, 73.33], [74.07, 59.63], [72.57, 69.69], [70.67, 63.81]],
    [[83.16, 72.56], [73.82, 58.89], [74.90, 71.57], [72.63, 63.78]],
])
CPU = np.array([79.4, 83.9, 70.9, 186.8, 202.9])
PARAMS = np.array([11.45, 11.45, 4.68, 7.49, 24.57])


def main():
    output = (Path("/kaggle/working/chapter3_dashboard")
              if Path("/kaggle/working").is_dir()
              else Path.cwd() / "tmp" / "chapter3_dashboard")
    output.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", font="DejaVu Sans", context="notebook")
    colors = sns.color_palette("colorblind", 5)
    fig = plt.figure(figsize=(19, 16), facecolor="#f8fafc")
    gs = fig.add_gridspec(3, 4, height_ratios=[1.35, 1, 1.2],
                          hspace=0.65, wspace=0.35)
    fig.suptitle("MODEL × DATASET | PERFORMANCE & TRADE-OFFS",
                 fontsize=23, weight="bold", x=0.08, ha="left", y=0.985)
    fig.text(0.08, 0.955, "5 models · 4 datasets · Accuracy / Macro-F1 · CPU inference",
             color="#475569", fontsize=13)

    # A: màu biểu diễn delta, chữ biểu diễn điểm tuyệt đối để không mất ngữ cảnh.
    ax = fig.add_subplot(gs[0, :])
    absolute = SCORES.reshape(5, 8)
    delta = absolute - absolute[0]
    limit = float(np.abs(delta).max())
    cmap = sns.diverging_palette(15, 145, s=85, l=40, as_cmap=True)
    norm = TwoSlopeNorm(vmin=-limit, vcenter=0, vmax=limit)
    sns.heatmap(delta, ax=ax, cmap=cmap, norm=norm,
                linewidths=2, linecolor="white", annot=False,
                xticklabels=[f"{d}\n{m}" for d in DATASETS for m in ("Accuracy", "Macro-F1")],
                yticklabels=MODELS,
                cbar_kws={"label": "Δ vs baseline (percentage points)", "pad": 0.02})
    for i in range(5):
        for j in range(8):
            rgba = cmap(norm(delta[i, j]))
            luminance = sum(a * b for a, b in zip(rgba[:3], [0.2126, 0.7152, 0.0722]))
            ink = "white" if luminance < 0.5 else "#172033"
            best = absolute[i, j] == absolute[:, j].max()
            ax.text(j + 0.5, i + 0.37,
                    f"{absolute[i, j]:.2f}" + (" ★" if best else ""),
                    ha="center", va="center", color=ink, weight="bold", fontsize=13)
            ax.text(j + 0.5, i + 0.72, f"Δ {delta[i, j]:+.2f}",
                    ha="center", va="center", color=ink, fontsize=10)
    for boundary in (2, 4, 6):
        ax.axvline(boundary, color="#334155", lw=2)
    ax.tick_params(axis="both", rotation=0, length=0)
    ax.set_title("A   Absolute scores + change from baseline     ★ column winner",
                 loc="left", weight="bold", pad=18)

    # B: chung thang trục để so sánh khoảng cách giữa các dataset.
    for d, dataset in enumerate(DATASETS):
        ax = fig.add_subplot(gs[1, d])
        for i in range(5):
            acc, f1 = SCORES[i, d]
            ax.hlines(i, f1, acc, color=colors[i], lw=3, alpha=0.7)
            ax.scatter(f1, i, marker="s", s=65, color=colors[i], zorder=3)
            ax.scatter(acc, i, marker="o", s=65, color=colors[i], zorder=3)
            ax.text((acc + f1) / 2, i - 0.16, f"{acc - f1:.2f}",
                    ha="center", fontsize=9, color="#334155")
        ax.set(xlim=(54, 86), ylim=(4.55, -0.65), xlabel="Score (%)",
               yticks=range(5), yticklabels=SHORT if d == 0 else [""] * 5)
        ax.set_title(dataset, fontsize=12, weight="bold")
        ax.grid(axis="y", visible=False)
        sns.despine(ax=ax, left=True)
        if d == 0:
            ax.text(0, 1.28, "B   Accuracy–Macro-F1 gaps (percentage points)",
                    transform=ax.transAxes, weight="bold", fontsize=13)
            ax.legend(handles=[
                Line2D([], [], color="0.4", marker="o", ls="", label="Accuracy"),
                Line2D([], [], color="0.4", marker="s", ls="", label="Macro-F1"),
            ], loc="upper left", bbox_to_anchor=(0, -0.2), ncol=2, frameon=False, fontsize=10)

    # C: frontier tính trực tiếp từ dữ liệu thay vì chỉ định sẵn model thắng.
    ax = fig.add_subplot(gs[2, :3])
    mean_f1 = SCORES[:, :, 1].mean(axis=1)
    dominated = np.array([
        any(CPU[j] <= CPU[i] and mean_f1[j] >= mean_f1[i]
            and (CPU[j] < CPU[i] or mean_f1[j] > mean_f1[i])
            for j in range(5))
        for i in range(5)
    ])
    frontier = np.flatnonzero(~dominated)
    frontier = frontier[np.argsort(CPU[frontier])]
    ax.plot(CPU[frontier], mean_f1[frontier], "--", color="#64748b", lw=1.6,
            zorder=1, label="Pareto frontier")
    offsets = [(-8, 18), (12, -30), (10, -15), (-95, 18), (-90, -35)]
    for i in range(5):
        sns.scatterplot(x=[CPU[i]], y=[mean_f1[i]], s=float(PARAMS[i] * 26),
                        color=colors[i], edgecolor="white", linewidth=1.5, ax=ax, zorder=3)
        ax.annotate(f"{SHORT[i]}\n{mean_f1[i]:.2f}% · {CPU[i]:.1f} ms",
                    (CPU[i], mean_f1[i]), xytext=offsets[i], textcoords="offset points",
                    fontsize=10, arrowprops={"arrowstyle": "-", "color": colors[i]})
    ax.set(xlim=(55, 225), ylim=(62.3, 68.1),
           xlabel="CPU latency (ms/image) — lower is better",
           ylabel="Mean Macro-F1 (%) — higher is better")
    ax.set_title("C   Quality–latency Pareto frontier", loc="left", weight="bold", pad=16)
    ax.legend(loc="lower right", frameon=False)
    for size in (5, 12, 25):
        ax.scatter([], [], s=size * 26, color="#94a3b8", label=f"{size}M")
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles, labels, loc="lower right", frameon=False, labelspacing=1.3,
              title="Bubble area: parameters")
    sns.despine(ax=ax)

    note = fig.add_subplot(gs[2, 3])
    note.axis("off")
    wins = (absolute == absolute.max(axis=0)).sum(axis=1)
    note.text(0, 1, "COLUMN WINS / 8", weight="bold", fontsize=13, va="top")
    for row, i in enumerate(np.argsort(-wins, kind="stable")):
        note.text(0, 0.86 - row * 0.12, f"{SHORT[i]}", color=colors[i], fontsize=11)
        note.text(0.98, 0.86 - row * 0.12, str(wins[i]), ha="right", weight="bold")
    note.text(0, 0.17, "AMKC is dominated by baseline:\nslower CPU, lower mean Macro-F1.\n\nPareto membership depends on\nthe two selected objectives.",
              fontsize=10, va="top", linespacing=1.5, color="#475569")
    fig.text(0.08, 0.025,
             "Source: Chapter 3 summary tables. Each dataset uses a separately trained model. Mean F1 gives equal weight to each dataset.\n"
             "CPU: batch 1, 224×224, 4 threads, no TTA; shared benchmark per architecture. Only HAM10000 has 3 seeds.\n"
             "Observed differences/ranks do not establish statistical significance or cross-dataset generalization.",
             fontsize=10, color="#475569", linespacing=1.6)
    fig.subplots_adjust(top=0.90, bottom=0.12, left=0.15, right=0.96)
    for extension in ("png", "pdf"):
        fig.savefig(output / f"chapter3_dashboard.{extension}", dpi=300,
                    bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    pd.DataFrame(absolute, index=MODELS,
                 columns=[f"{d}_{m}" for d in DATASETS for m in ("accuracy", "macro_f1")]
                 ).to_csv(output / "scores.csv", encoding="utf-8-sig")
    archive = shutil.make_archive(str(output), "zip", root_dir=output)
    print(f"Output: {output}\nZIP: {archive}")
    try:
        from IPython import get_ipython
        from IPython.display import Image, FileLink, display
        if get_ipython() is not None:
            display(Image(filename=str(output / "chapter3_dashboard.png"), width=1400))
            display(FileLink(archive))
    except ImportError:
        pass


if __name__ == "__main__":
    main()
