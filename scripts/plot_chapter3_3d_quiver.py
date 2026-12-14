"""Biểu diễn đánh đổi so với baseline; độ dài vector không phải điểm tổng hợp."""

from pathlib import Path
import json
import shutil
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd
import seaborn as sns

MODELS = ["ResNet-18 Baseline", "ResNet-18 + AMKC", "EfficientNet-B0", "DenseNet-121", "ResNet-50"]
SHORT = ["Baseline", "AMKC", "EB0", "D121", "R50"]
DATASETS = ["HAM10000", "ISIC 2019", "SkinDisease", "PAD-UFES-20"]
VALUES = np.array([
    [[2.44,74.79,.9612],[2.99,74.62,.9607],[8.76,73.62,.9636],[15.22,77.10,.9620],[6.71,75.20,.9590]],
    [[2.74,58.84,.9163],[2.57,56.44,.9173],[8.17,60.14,.9318],[14.86,58.80,.9228],[5.91,58.85,.9019]],
    [[3.50,67.56,.9646],[3.18,67.19,.9637],[8.24,69.67,.9672],[15.52,70.89,.9674],[5.85,71.66,.9668]],
    [[3.69,64.78,.8855],[3.44,61.29,.8503],[8.58,62.58,.8887],[15.83,63.47,.8693],[6.30,63.35,.8980]],
])


def main():
    output = (Path("/kaggle/working/chapter3_quiver") if Path("/kaggle/working").is_dir()
              else Path.cwd() / "tmp" / "chapter3_quiver")
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for di, dataset in enumerate(DATASETS):
        for mi in range(1, 5):
            diff = VALUES[di, mi] - VALUES[di, 0]
            rows.append(dict(dataset=dataset, model=MODELS[mi], label=SHORT[mi],
                             recall_pp=float(diff[1]), auc_pp=float(diff[2] * 100),
                             gpu_saved_ms=float(-diff[0])))
    df = pd.DataFrame(rows)
    df.to_csv(output / "baseline_deltas.csv", index=False)
    sns.set_theme(style="whitegrid", font="DejaVu Sans")
    colors = dict(zip(MODELS[1:], sns.color_palette("colorblind", 4).as_hex()))
    markers = dict(zip(DATASETS, ["o", "s", "^", "D"]))
    limits = [(-4, 3), (-4, 2), (-14, 2)]

    def setup(ax):
        ax.set(xlim=limits[0], ylim=limits[1], zlim=limits[2],
               xlabel="Δ Macro-Recall (percentage points)",
               ylabel="Δ ROC-AUC (percentage points)",
               zlabel="GPU time saved (ms/image)")
        ax.view_init(elev=23, azim=-52)
        ax.set_box_aspect((1, 1, 1.15))
        # Ba mặt phẳng 0 thể hiện ranh giới đổi dấu, không nội suy dữ liệu.
        for axis in range(3):
            others = [i for i in range(3) if i != axis]
            a, b = np.meshgrid(limits[others[0]], limits[others[1]])
            coords = [None, None, None]
            coords[axis] = np.zeros_like(a)
            coords[others[0]], coords[others[1]] = a, b
            ax.plot_surface(*coords, color="#94a3b8", alpha=.07, shade=False)
        for i in range(3):
            coords = [np.zeros(2), np.zeros(2), np.zeros(2)]
            coords[i] = np.array(limits[i])
            ax.plot(*coords, color="#64748b", lw=1)
        ax.scatter(0, 0, 0, color="black", marker="*", s=140, depthshade=False)

    def draw(ax, part, labels):
        for r in part.itertuples():
            ax.quiver(0, 0, 0, r.recall_pp, r.auc_pp, r.gpu_saved_ms,
                      color=colors[r.model], arrow_length_ratio=.08, lw=1.8, alpha=.8)
            ax.scatter(r.recall_pp, r.auc_pp, r.gpu_saved_ms, s=75,
                       color=colors[r.model], marker=markers[r.dataset],
                       edgecolor="white", linewidth=.7, depthshade=False)
            if labels:
                ax.text(r.recall_pp+.07, r.auc_pp+.04, r.gpu_saved_ms+.15, r.label, fontsize=8)

    fig = plt.figure(figsize=(16, 11))
    ax = fig.add_subplot(111, projection="3d")
    setup(ax)
    draw(ax, df, False)
    model_handles = [Line2D([], [], color=c, marker="o", label=m) for m, c in colors.items()]
    dataset_handles = [Line2D([], [], color="0.4", marker=s, ls="", label=d) for d, s in markers.items()]
    legend = ax.legend(handles=model_handles + dataset_handles,
                       bbox_to_anchor=(1.08, .95), loc="upper left", fontsize=10)
    fig.suptitle("DIRECTION OF CHANGE | 16 model–dataset vectors from baseline", weight="bold", fontsize=18)
    fig.text(.06, .91, "Origin = ResNet-18 Baseline for each dataset. Positive on every axis means improvement.", fontsize=12)
    fig.text(.06, .04, "AUC delta is multiplied by 100: 0.01 AUC = 1 percentage point. Vector length is not an overall score.\n"
             "Same axis limits in all views. Results are descriptive; HAM10000 uses 3-seed means, other datasets use seed 42.", fontsize=10)
    fig.subplots_adjust(left=.02, right=.74, bottom=.15, top=.88)
    for ext in ("png", "pdf"):
        fig.savefig(output / f"quiver_all.{ext}", dpi=300, bbox_inches="tight", bbox_extra_artists=[legend])
    plt.close(fig)

    fig = plt.figure(figsize=(17, 15))
    for i, dataset in enumerate(DATASETS):
        ax = fig.add_subplot(2, 2, i + 1, projection="3d")
        setup(ax)
        draw(ax, df[df.dataset.eq(dataset)], True)
        ax.set_title(dataset, weight="bold", pad=10)
    fig.suptitle("SAME SCALE, DIFFERENT TRADE-OFFS | All 5 models × 4 datasets\n"
                 "Black star = baseline; arrows = four alternatives; positive = improvement", fontsize=17)
    fig.legend(handles=model_handles, loc="lower center", ncol=4, bbox_to_anchor=(.5,.035))
    fig.text(.08,.015,"Vector length is not a composite quality measure. AUC and Recall deltas are percentage points; GPU savings are milliseconds.",fontsize=10)
    fig.subplots_adjust(left=.05, right=.94, top=.9, bottom=.12, hspace=.18, wspace=.13)
    for ext in ("png", "pdf"):
        fig.savefig(output / f"quiver_by_dataset.{ext}", dpi=300, bbox_inches="tight")
    plt.close(fig)

    traces = []
    symbols = dict(zip(DATASETS, ["circle", "square", "diamond", "cross"]))
    for r in df.itertuples():
        tip = f"{r.model}<br>{r.dataset}<br>ΔRecall: {r.recall_pp:+.2f} pp<br>ΔAUC: {r.auc_pp:+.2f} pp<br>GPU saved: {r.gpu_saved_ms:+.2f} ms"
        traces.append(dict(type="scatter3d", mode="lines+markers", name=f"{r.label} | {r.dataset}",
                           x=[0,r.recall_pp], y=[0,r.auc_pp], z=[0,r.gpu_saved_ms],
                           line=dict(color=colors[r.model], width=5),
                           marker=dict(color=colors[r.model], size=[0,6], symbol=symbols[r.dataset]),
                           text=["Baseline",tip], hovertemplate="%{text}<extra></extra>"))
    layout = dict(title="Change from baseline | All models and datasets | All positive directions are improvements",
                  height=850, scene=dict(xaxis=dict(title="ΔRecall (pp)",range=limits[0]),
                  yaxis=dict(title="ΔAUC (pp)",range=limits[1]),
                  zaxis=dict(title="GPU time saved (ms)",range=limits[2])),
                  legend=dict(font=dict(size=10)),
                  updatemenus=[dict(type="dropdown", x=0, y=1.09, buttons=[
                      dict(label="All datasets",method="update",args=[dict(visible=[True]*16)])
                  ] + [dict(label=d,method="update",args=[dict(visible=[r.dataset==d for r in df.itertuples()])]) for d in DATASETS])])
    html = ('<!doctype html><html><head><meta charset="utf-8"><script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>'
            '</head><body><div id="plot"></div><p>Origin = baseline for each dataset. Rotate/zoom/hover or filter by dataset. '
            'Vector length is not a composite score. Internet required for Plotly CDN.</p><script>Plotly.newPlot("plot",'
            + json.dumps(traces) + ',' + json.dumps(layout) + ',{responsive:true});</script></body></html>')
    (output / "quiver_interactive.html").write_text(html, encoding="utf-8")
    archive = shutil.make_archive(str(output), "zip", root_dir=output)
    print(f"Output: {output}\nZIP: {archive}")
    try:
        from IPython import get_ipython
        from IPython.display import Image, FileLink, display
        if get_ipython() is not None:
            for name in ("quiver_all.png", "quiver_by_dataset.png"):
                display(Image(filename=str(output / name), width=1200))
            display(FileLink(str(output / "quiver_interactive.html")))
            display(FileLink(archive))
    except ImportError:
        pass


if __name__ == "__main__":
    main()
