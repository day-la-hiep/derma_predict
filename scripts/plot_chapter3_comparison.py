"""Vẽ so sánh từ hai bảng tổng hợp trong chương 3, không suy diễn kiểm định thống kê."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns


if Path("/kaggle/working").is_dir():
    OUTPUT = Path("/kaggle/working/chapter3_charts")
else:
    # Notebook không có __file__, nên dùng thư mục hiện tại khi chạy trực tiếp trong cell.
    ROOT = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
    OUTPUT = ROOT / "tmp" / "chapter3_charts"
MODELS = [
    "ResNet-18 Baseline", "ResNet-18 + AMKC", "EfficientNet-B0",
    "DenseNet-121", "ResNet-50",
]
DATASETS = ["HAM10000", "ISIC 2019", "SkinDisease", "PAD-UFES-20"]

# Mỗi cặp là Accuracy, Macro-F1 (%), theo thứ tự DATASETS.
SCORES = [
    [(81.10, 71.46), (71.39, 57.08), (70.05, 66.62), (70.39, 65.45)],
    [(81.26, 70.51), (71.11, 56.73), (69.47, 66.12), (68.44, 60.09)],
    [(81.70, 70.53), (72.24, 58.62), (71.09, 68.26), (68.72, 60.76)],
    [(82.19, 73.33), (74.07, 59.63), (72.57, 69.69), (70.67, 63.81)],
    [(83.16, 72.56), (73.82, 58.89), (74.90, 71.57), (72.63, 63.78)],
]
PARAMS = [11.45, 11.45, 4.68, 7.49, 24.57]
LATENCY = [79.4, 83.9, 70.9, 186.8, 202.9]
PALETTE = dict(zip(MODELS, sns.color_palette("colorblind", len(MODELS))))


def save(fig, name):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for extension in ("png", "pdf"):
        fig.savefig(OUTPUT / f"{name}.{extension}", dpi=300, bbox_inches="tight")
    plt.close(fig)


def main():
    sns.set_theme(style="whitegrid", context="paper", font="DejaVu Sans", font_scale=1.15)
    df = pd.DataFrame([
        dict(model=model, dataset=dataset, accuracy=acc, macro_f1=f1,
             params_m=PARAMS[i], cpu_ms=LATENCY[i])
        for i, model in enumerate(MODELS)
        for dataset, (acc, f1) in zip(DATASETS, SCORES[i])
    ])

    # Cùng giới hạn màu để độ đậm có cùng ý nghĩa ở cả hai metric.
    deltas = []
    for metric in ("accuracy", "macro_f1"):
        matrix = df.pivot(index="model", columns="dataset", values=metric).loc[MODELS, DATASETS]
        deltas.append(matrix.subtract(matrix.loc[MODELS[0]], axis="columns"))
    limit = max(float(delta.abs().to_numpy().max()) for delta in deltas)
    fig, axes = plt.subplots(1, 2, figsize=(14, 4.5), sharey=True)
    for ax, delta, title in zip(axes, deltas, ("ΔAccuracy", "ΔMacro-F1")):
        sns.heatmap(delta, ax=ax, annot=True, fmt="+.2f", cmap="RdBu", center=0,
                    vmin=-limit, vmax=limit, linewidths=0.6,
                    cbar_kws={"label": "Điểm phần trăm"})
        ax.set(title=title, xlabel="", ylabel="")
        ax.tick_params(axis="x", rotation=15)
        ax.tick_params(axis="y", rotation=0)
    fig.suptitle("Chênh lệch so với ResNet-18 Baseline")
    fig.tight_layout()
    save(fig, "01_delta_baseline")

    grid = sns.relplot(
        data=df, x="accuracy", y="macro_f1", hue="model", style="model",
        hue_order=MODELS, style_order=MODELS, palette=PALETTE,
        col="dataset", col_order=DATASETS, col_wrap=2,
        kind="scatter", s=120, height=3.5, aspect=1.2,
    )
    for ax in grid.axes.flat:
        ax.plot([54, 85], [54, 85], "--", color="0.55", linewidth=1, zorder=0)
        ax.set(xlim=(54, 85), ylim=(54, 85))
    grid.set_axis_labels("Accuracy (%)", "Macro-F1 (%)")
    grid.set_titles("{col_name}")
    grid.figure.suptitle("Quan hệ giữa Accuracy và Macro-F1", y=1.03)
    save(grid.figure, "02_accuracy_macro_f1")

    # Diện tích tỷ lệ với số tham số; dùng chung một benchmark CPU cho bốn dataset.
    grid = sns.relplot(
        data=df, x="cpu_ms", y="macro_f1", hue="model", style="model",
        hue_order=MODELS, style_order=MODELS, palette=PALETTE,
        size="params_m", sizes=(4.68 * 18, 24.57 * 18), size_norm=(4.68, 24.57),
        col="dataset", col_order=DATASETS, col_wrap=2,
        kind="scatter", alpha=0.85, height=3.5, aspect=1.2,
    )
    grid.set(xlim=(55, 220), ylim=(54, 76))
    grid.set_axis_labels("Độ trễ CPU (ms/ảnh) — thấp hơn tốt hơn", "Macro-F1 (%)")
    grid.set_titles("{col_name}")
    grid.figure.suptitle("Đánh đổi Macro-F1, độ trễ CPU và số tham số", y=1.03)
    grid.figure.text(
        0.05, -0.035,
        "Diện tích: số tham số (triệu). CPU: batch 1, 224×224, 4 luồng, không TTA.\n"
        "Độ trễ là benchmark chung theo model, không phải phép đo riêng từng dataset.",
        fontsize=10,
    )
    save(grid.figure, "03_cpu_tradeoff")
    print(f"Đã xuất 3 biểu đồ PNG/PDF tại: {OUTPUT}")


if __name__ == "__main__":
    main()
