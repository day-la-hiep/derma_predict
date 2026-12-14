"""Phân tích dự đoán và tài nguyên từ CSV để tránh suy diễn từ metric tổng hợp."""

from pathlib import Path
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns


# Đổi hai đường dẫn này thành đường dẫn dataset đã Add Input trên Kaggle.
PREDICTIONS = Path("/kaggle/input/YOUR_DATASET/predictions.csv")
RESOURCES = Path("/kaggle/input/YOUR_DATASET/resources.csv")
OUTPUT = (Path("/kaggle/working/chapter3_diagnostics")
          if Path("/kaggle/working").is_dir()
          else Path.cwd() / "tmp" / "chapter3_diagnostics")


def save(fig, name):
    for ext in ("png", "pdf"):
        fig.savefig(OUTPUT / f"{name}.{ext}", dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_predictions(df):
    required = {"dataset", "model", "sample_id", "y_true", "y_pred", "confidence"}
    if missing := required - set(df.columns):
        raise ValueError(f"predictions.csv thiếu cột: {sorted(missing)}")
    if df[list(required)].isna().any().any():
        raise ValueError("Các cột bắt buộc không được thiếu dữ liệu.")
    if not df.confidence.between(0, 1).all():
        raise ValueError("confidence phải thuộc [0, 1].")
    if df.duplicated(["dataset", "model", "sample_id"]).any():
        raise ValueError("Mỗi sample chỉ có một dự đoán/model; cần tách seed trước.")
    df = df.copy()
    df["correct"] = df.y_true.eq(df.y_pred)
    df["outcome"] = np.where(df.correct, "Correct", "Incorrect")
    models, datasets = list(df.model.unique()), list(df.dataset.unique())
    blocks, supports, labels, boundaries = [], [], [], []
    for dataset in datasets:
        group = df[df.dataset.eq(dataset)]
        reference = group[group.model.eq(models[0])].set_index("sample_id").y_true.sort_index()
        if reference.empty:
            raise ValueError(f"{dataset}: thiếu model {models[0]}.")
        classes = reference.value_counts().index.tolist()
        matrix = pd.DataFrame(index=classes, columns=models, dtype=float)
        for model in models:
            part = group[group.model.eq(model)]
            actual = part.set_index("sample_id").y_true.sort_index()
            if not reference.equals(actual):
                raise ValueError(f"{dataset}: thiếu model hoặc các model không dùng cùng tập ảnh/nhãn.")
            matrix[model] = part.groupby("y_true").correct.mean().reindex(classes) * 100
        blocks.append(matrix.to_numpy())
        supports.extend(reference.value_counts().reindex(classes).tolist())
        labels.extend(f"{dataset} | {label}" for label in classes)
        boundaries.append(len(labels))
    recall = pd.DataFrame(np.vstack(blocks), index=labels, columns=models)
    counts = np.array(supports)[:, None]
    fig, axes = plt.subplots(1, 2, figsize=(max(13, len(models) * 2.2), max(7, len(labels) * 0.36)),
                             gridspec_kw={"width_ratios": [1, 5]}, sharey=True)
    sns.heatmap(np.log10(counts + 1), annot=counts, fmt="d", cmap="Greys", cbar=False,
                yticklabels=labels, xticklabels=["Test support"], ax=axes[0])
    sns.heatmap(recall, annot=True, fmt=".1f", cmap="YlGnBu", vmin=0, vmax=100,
                linewidths=0.4, cbar_kws={"label": "Recall (%)"}, ax=axes[1])
    for ax in axes:
        for boundary in boundaries[:-1]:
            ax.axhline(boundary, color="#172033", lw=2)
        ax.tick_params(axis="y", rotation=0)
        ax.set_ylabel("")
    axes[1].tick_params(axis="x", rotation=20)
    fig.suptitle("ALL MODELS × ALL DATASETS | Class recall and test support\n"
                 "Classes are grouped by dataset; support shading is log10(n+1).")
    fig.tight_layout()
    save(fig, "01_all_models_all_datasets_recall")
    recall.to_csv(OUTPUT / "all_class_recall.csv")

    # Mỗi ô là một model × dataset; giữ cùng thang trục để đối chiếu trực tiếp.
    rows, cols = len(models), len(datasets)
    hist_fig, hist_axes = plt.subplots(rows, cols, figsize=(4.2 * cols, 2.9 * rows),
                                       squeeze=False, sharex=True)
    cal_fig, cal_axes = plt.subplots(rows, cols, figsize=(4.2 * cols, 2.9 * rows),
                                     squeeze=False, sharex=True, sharey=True)
    summary = []
    for i, model in enumerate(models):
        for j, dataset in enumerate(datasets):
            part = df[df.model.eq(model) & df.dataset.eq(dataset)].copy()
            ax = hist_axes[i, j]
            sns.histplot(data=part, x="confidence", hue="outcome",
                         hue_order=["Correct", "Incorrect"],
                         palette={"Correct": "#16877b", "Incorrect": "#d64b4b"},
                         bins=np.linspace(0, 1, 21), stat="percent", common_norm=True,
                         alpha=0.55, ax=ax, legend=(i == 0 and j == 0))
            ax.set(xlim=(0, 1), ylim=(0, 100),
                   title=dataset if i == 0 else "",
                   ylabel=f"{model}\nSamples (%)" if j == 0 else "",
                   xlabel="Confidence" if i == rows - 1 else "")
            wrong = ~part.correct
            high_error_rate = float((wrong & part.confidence.ge(0.9)).mean() * 100)
            ax.text(0.03, 0.94, f"Wrong & conf ≥ .9: {high_error_rate:.1f}% of all samples",
                    transform=ax.transAxes, va="top", fontsize=8)
            part["bin"] = pd.cut(part.confidence, np.linspace(0, 1, 11), include_lowest=True)
            stats = part.groupby("bin", observed=True).agg(
                confidence=("confidence", "mean"), accuracy=("correct", "mean"),
                n=("correct", "size"))
            ece = float((stats.n * (stats.accuracy - stats.confidence).abs()).sum() / len(part))
            ax = cal_axes[i, j]
            ax.plot([0, 1], [0, 1], "--", color="0.6", lw=1)
            ax.plot(stats.confidence, stats.accuracy, color="#355caa", lw=1.5)
            # Diện tích là tỷ lệ mẫu trong bin, dùng cùng hệ số cho mọi ô.
            ax.scatter(stats.confidence, stats.accuracy, s=stats.n / len(part) * 350 + 8,
                       color="#355caa", edgecolors="white", zorder=3)
            ax.set(xlim=(0, 1), ylim=(-0.03, 1.06),
                   title=f"{dataset} | ECE={ece:.3f}" if i == 0 else f"ECE={ece:.3f}",
                   ylabel=f"{model}\nObserved accuracy" if j == 0 else "",
                   xlabel="Mean confidence" if i == rows - 1 else "")
            summary.append(dict(dataset=dataset, model=model, ece=ece,
                                high_confidence_error_pct=high_error_rate))
    hist_fig.suptitle("ALL MODELS × ALL DATASETS | Correct vs incorrect confidence\n"
                      "Rows: models · Columns: datasets · Percentages use all samples in each cell", y=1.005)
    cal_fig.suptitle("ALL MODELS × ALL DATASETS | Reliability diagrams\n"
                     "Dashed: ideal calibration · Bubble area: bin sample proportion · 10 fixed bins", y=1.005)
    for fig, name in [(hist_fig, "02_all_confidence"), (cal_fig, "03_all_calibration")]:
        fig.tight_layout()
        save(fig, name)
    pd.DataFrame(summary).to_csv(OUTPUT / "calibration_summary.csv", index=False)


def plot_resources(df):
    required = {"model", "cpu_ms", "gpu_ms", "params_m", "gflops", "checkpoint_mb"}
    if missing := required - set(df.columns):
        raise ValueError(f"resources.csv thiếu cột: {sorted(missing)}")
    numeric = sorted(required - {"model"})
    if df[numeric].isna().any().any() or not (df[numeric] > 0).all().all():
        raise ValueError("Thông số tài nguyên phải là số dương đã đo, không điền số giả.")
    if df.model.isna().any() or df.model.duplicated().any():
        raise ValueError("resources.csv cần đúng một dòng/model.")
    fig, axes = plt.subplots(1, 2, figsize=(16, 6), gridspec_kw={"width_ratios": [1.2, 1]})
    ax = axes[0]
    sns.scatterplot(data=df, x="cpu_ms", y="gpu_ms", hue="gflops", palette="viridis",
                    size="params_m", sizes=(100, 850), alpha=0.85, ax=ax)
    for row in df.itertuples():
        ax.annotate(f"{row.model}\n{row.checkpoint_mb:g} MB", (row.cpu_ms, row.gpu_ms),
                    xytext=(7, 7), textcoords="offset points", fontsize=9)
    ax.set(xlabel="CPU latency (ms/image)", ylabel="GPU latency (ms/image)",
           title="Hardware trade-offs | lower-left is faster")
    ax.margins(0.25)
    ax.legend(bbox_to_anchor=(0, -0.2), loc="upper left", ncol=3, fontsize=8)
    raw = df.set_index("model")[numeric]
    relative = raw / raw.min(axis=0)
    sns.heatmap(np.log2(relative), annot=relative, fmt=".2f", cmap="magma_r",
                linewidths=0.5, cbar_kws={"label": "log2(value / minimum)"}, ax=axes[1])
    axes[1].set_title("Resource ratios | labels: × column minimum")
    axes[1].set_ylabel("")
    fig.text(0.05, -0.12, "Use the same input size, batch size and timing protocol. Report CPU/GPU hardware, threads, precision and warm-up.\n"
             "GFLOPs must use one counting convention. Small resource values alone do not imply better prediction quality.", fontsize=10)
    fig.tight_layout()
    save(fig, "03_resource_map")


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", font="DejaVu Sans", context="notebook")
    if PREDICTIONS.is_file():
        plot_predictions(pd.read_csv(PREDICTIONS, dtype={"sample_id": str, "y_true": str, "y_pred": str}))
    else:
        print(f"Chưa có dữ liệu dự đoán: {PREDICTIONS}")
    if RESOURCES.is_file():
        plot_resources(pd.read_csv(RESOURCES))
    else:
        print(f"Chưa có benchmark tài nguyên: {RESOURCES}")
    if not list(OUTPUT.glob("*.png")):
        raise FileNotFoundError("Sửa PREDICTIONS/RESOURCES tới CSV thật trước khi chạy.")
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
