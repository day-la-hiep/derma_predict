"""Dùng trực tiếp bảng kết quả chương 3 để chạy độc lập trong notebook Kaggle."""

from pathlib import Path
import shutil
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

MODELS = ["ResNet-18 Baseline", "ResNet-18 + AMKC", "EfficientNet-B0", "DenseNet-121", "ResNet-50"]
DATASETS = ["HAM10000", "ISIC 2019", "SkinDisease", "PAD-UFES-20"]
METRICS = ["Accuracy (%)", "Macro-F1 (%)", "Macro-Recall (%)", "ROC-AUC", "GPU latency (ms)"]
# Mỗi dataset có 5 hàng theo MODELS; các cột theo METRICS.
VALUES = [
    [[81.10,71.46,74.79,.9612,2.44], [81.26,70.51,74.62,.9607,2.99],
     [81.70,70.53,73.62,.9636,8.76], [82.19,73.33,77.10,.9620,15.22], [83.16,72.56,75.20,.9590,6.71]],
    [[71.39,57.08,58.84,.9163,2.74], [71.11,56.73,56.44,.9173,2.57],
     [72.24,58.62,60.14,.9318,8.17], [74.07,59.63,58.80,.9228,14.86], [73.82,58.89,58.85,.9019,5.91]],
    [[70.05,66.62,67.56,.9646,3.50], [69.47,66.12,67.19,.9637,3.18],
     [71.09,68.26,69.67,.9672,8.24], [72.57,69.69,70.89,.9674,15.52], [74.90,71.57,71.66,.9668,5.85]],
    [[70.39,65.45,64.78,.8855,3.69], [68.44,60.09,61.29,.8503,3.44],
     [68.72,60.76,62.58,.8887,8.58], [70.67,63.81,63.47,.8693,15.83], [72.63,63.78,63.35,.8980,6.30]],
]
OUTPUT = (Path("/kaggle/working/chapter3_all_metrics") if Path("/kaggle/working").is_dir()
          else Path.cwd() / "tmp" / "chapter3_all_metrics")


def save(fig, name):
    for ext in ("png", "pdf"):
        fig.savefig(OUTPUT / f"{name}.{ext}", dpi=300, bbox_inches="tight")
    plt.close(fig)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", font="DejaVu Sans", context="notebook")
    palette = dict(zip(MODELS, sns.color_palette("colorblind", 5)))
    df = pd.DataFrame([dict(dataset=d, model=m, **dict(zip(METRICS, VALUES[i][j])))
                       for i, d in enumerate(DATASETS) for j, m in enumerate(MODELS)])
    df.to_csv(OUTPUT / "chapter3_results.csv", index=False)

    # Màu là hạng trong từng dataset/metric; chữ giữ giá trị và đơn vị gốc.
    fig, axes = plt.subplots(4, 1, figsize=(15, 14))
    for ax, dataset in zip(axes, DATASETS):
        raw = df[df.dataset.eq(dataset)].set_index("model").loc[MODELS, METRICS]
        ranks = raw.rank(ascending=False, method="min")
        ranks[METRICS[-1]] = raw[METRICS[-1]].rank(ascending=True, method="min")
        annot = np.array([[f"{raw.iloc[i,j]:.{4 if j == 3 else 2}f}" +
                           (" ★" if ranks.iloc[i,j] == 1 else "")
                           for j in range(5)] for i in range(5)])
        sns.heatmap(ranks, annot=annot, fmt="", cmap="YlGnBu_r", vmin=1, vmax=5,
                    linewidths=1, cbar=False, ax=ax)
        ax.set(title=dataset, xlabel="", ylabel="")
        ax.tick_params(axis="both", rotation=0)
    fig.suptitle("ALL MODELS × ALL DATASETS | Five-metric performance atlas\n"
                 "Dark = better rank within each column/dataset; labels = raw values; ★ = best.\n"
                 "Accuracy / F1 / Recall / AUC: higher is better. GPU latency: lower is better.", y=1.015)
    fig.tight_layout()
    save(fig, "01_performance_atlas")

    # Các metric có thể đổi thứ hạng; không cộng hạng thành điểm chất lượng tổng.
    fig, axes = plt.subplots(2, 2, figsize=(16, 10), sharey=True)
    for ax, dataset in zip(axes.flat, DATASETS):
        raw = df[df.dataset.eq(dataset)].set_index("model").loc[MODELS, METRICS]
        ranks = raw.rank(ascending=False, method="min")
        ranks[METRICS[-1]] = raw[METRICS[-1]].rank(ascending=True, method="min")
        for model in MODELS:
            ax.plot(range(5), ranks.loc[model], marker="o", lw=2, color=palette[model], label=model)
        ax.set(title=dataset, xticks=range(5), xticklabels=["Acc", "F1", "Recall", "AUC", "GPU speed"],
               yticks=range(1, 6), ylim=(5.3, .7), ylabel="Rank (1 = best)")
    axes[0, 0].legend(loc="upper left", bbox_to_anchor=(0, 1.43), ncol=3, frameon=False)
    fig.suptitle("RANK REVERSALS | Which model wins depends on the objective", y=1.04)
    fig.tight_layout()
    save(fig, "02_rank_reversals")

    df["Params (M)"] = df.model.map(dict(zip(MODELS, [11.45,11.45,4.68,7.49,24.57])))
    df["CPU latency (ms)"] = df.model.map(dict(zip(MODELS, [79.4,83.9,70.9,186.8,202.9])))
    fig, axes = plt.subplots(2, 2, figsize=(16, 11), sharex=True, sharey=True)
    for ax, dataset in zip(axes.flat, DATASETS):
        part = df[df.dataset.eq(dataset)]
        sns.scatterplot(data=part, x="GPU latency (ms)", y="ROC-AUC", hue="model",
                        hue_order=MODELS, palette=palette, size="Params (M)",
                        size_norm=(4.68,24.57), sizes=(4.68*20,24.57*20),
                        legend=False, ax=ax)
        for row in part.to_dict("records"):
            label = row["model"].replace("ResNet-18 ", "")
            ax.annotate(label, (row["GPU latency (ms)"], row["ROC-AUC"]),
                        xytext=(5, 6), textcoords="offset points", fontsize=8)
        ax.set(title=dataset, xlim=(0,19), ylim=(.83,.985))
    handles = [plt.Line2D([], [], marker="o", linestyle="", color=palette[m], label=m) for m in MODELS]
    fig.legend(handles=handles, loc="lower center", ncol=3, bbox_to_anchor=(.5,-.02))
    fig.suptitle("DISCRIMINATION vs GPU COST | All models and datasets\n"
                 "Higher-left: higher ROC-AUC, lower latency. Bubble area: parameters (M).")
    fig.tight_layout(rect=(0,.05,1,.94))
    save(fig, "03_auc_gpu_cost")

    resources = pd.DataFrame({"Params (M)": [11.45,11.45,4.68,7.49,24.57],
                              "GFLOPs": [1.81,1.83,.39,2.83,4.09],
                              "Checkpoint (MB)": [44,44,18,29,94],
                              "CPU (ms)": [79.4,83.9,70.9,186.8,202.9]}, index=MODELS)
    fig, ax = plt.subplots(figsize=(10,5))
    ratios = resources / resources.min()
    sns.heatmap(np.log2(ratios), annot=resources, fmt=".2f", cmap="magma_r", ax=ax,
                linewidths=1, cbar_kws={"label": "log2(value / column minimum)"})
    ax.set_title("Shared architecture resources | Labels: raw values; brighter: smaller\n"
                 "CPU: batch 1, 224×224, 4 threads, no TTA")
    fig.tight_layout()
    save(fig, "04_shared_resources")
    print("HAM10000: means of 3 seeds; other datasets: seed 42. Evaluation tables use TTA.\n"
          "Ranks are descriptive; plots do not establish statistical significance.\n"
          "CPU and GPU timings use different protocols; do not interpret their ratio as hardware speedup.")
    archive = shutil.make_archive(str(OUTPUT), "zip", root_dir=OUTPUT)
    print(f"Output: {OUTPUT}\nZIP: {archive}")
    try:
        from IPython import get_ipython
        from IPython.display import Image, FileLink, display
        if get_ipython() is not None:
            for path in sorted(OUTPUT.glob("*.png")):
                display(Image(filename=str(path), width=1200))
            display(FileLink(archive))
    except ImportError:
        pass


if __name__ == "__main__":
    main()
