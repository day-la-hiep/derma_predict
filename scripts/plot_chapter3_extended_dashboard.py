"""Vẽ ba hình mở rộng từ số liệu chương 3; chạy độc lập trong một cell Kaggle."""

from pathlib import Path
import shutil
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd
import seaborn as sns

MODELS = ["ResNet-18 Baseline", "ResNet-18 + AMKC", "EfficientNet-B0", "DenseNet-121", "ResNet-50"]
SHORT = ["Baseline", "AMKC", "EfficientNet-B0", "DenseNet-121", "ResNet-50"]
DATASETS = ["HAM10000", "ISIC 2019", "SkinDisease", "PAD-UFES-20"]
METRICS = ["Accuracy", "Macro-F1", "Macro-Recall", "ROC-AUC", "GPU ms"]
# Mỗi dataset gồm 5 model, mỗi hàng theo thứ tự METRICS.
VALUES = np.array([
    [[81.10,71.46,74.79,.9612,2.44], [81.26,70.51,74.62,.9607,2.99],
     [81.70,70.53,73.62,.9636,8.76], [82.19,73.33,77.10,.9620,15.22], [83.16,72.56,75.20,.9590,6.71]],
    [[71.39,57.08,58.84,.9163,2.74], [71.11,56.73,56.44,.9173,2.57],
     [72.24,58.62,60.14,.9318,8.17], [74.07,59.63,58.80,.9228,14.86], [73.82,58.89,58.85,.9019,5.91]],
    [[70.05,66.62,67.56,.9646,3.50], [69.47,66.12,67.19,.9637,3.18],
     [71.09,68.26,69.67,.9672,8.24], [72.57,69.69,70.89,.9674,15.52], [74.90,71.57,71.66,.9668,5.85]],
    [[70.39,65.45,64.78,.8855,3.69], [68.44,60.09,61.29,.8503,3.44],
     [68.72,60.76,62.58,.8887,8.58], [70.67,63.81,63.47,.8693,15.83], [72.63,63.78,63.35,.8980,6.30]],
])
CPU = np.array([79.4,83.9,70.9,186.8,202.9])
PARAMS = np.array([11.45,11.45,4.68,7.49,24.57])
OUTPUT = (Path("/kaggle/working/chapter3_extended") if Path("/kaggle/working").is_dir()
          else Path.cwd() / "tmp" / "chapter3_extended")


def save(fig, name):
    for ext in ("png", "pdf"):
        fig.savefig(OUTPUT / f"{name}.{ext}", dpi=300, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", font="DejaVu Sans", rc={
        "font.size": 10, "axes.titlesize": 11, "axes.labelsize": 10,
        "xtick.labelsize": 9, "ytick.labelsize": 9, "legend.fontsize": 9,
        "pdf.fonttype": 42,
    })
    colors = sns.color_palette("colorblind", 5)

    # Chung thang 50–100; AUC nhân 100, không min-max theo model/dataset.
    angles = np.linspace(0, 2*np.pi, 4, endpoint=False)
    closed_angles = np.r_[angles, angles[0]]
    fig, axes = plt.subplots(2, 2, figsize=(6.3, 6.3), subplot_kw={"projection": "polar"})
    line_styles = ["--", "-", ":", "-.", "-"]
    markers = ["o", "s", "^", "D", "P"]
    for di, ax in enumerate(axes.flat):
        ax.set_theta_offset(np.pi/2)
        ax.set_theta_direction(-1)
        ax.set_thetagrids(np.degrees(angles),
                         ["Accuracy", "Macro-F1", "Macro-Recall", "ROC-AUC\n(×100)"], fontsize=9)
        ax.tick_params(axis="x", pad=7)
        ax.set_ylim(50, 100)
        ax.set_yticks([60, 70, 80, 90, 100])
        ax.set_yticklabels(["60", "70", "80", "90", "100"], fontsize=7, color="#64748b")
        ax.set_rlabel_position(35)
        ax.grid(color="#cbd5e1", linewidth=.7)
        ax.spines["polar"].set_color("#94a3b8")
        for mi in range(5):
            scores = VALUES[di, mi, :4] * [1, 1, 1, 100]
            closed = np.r_[scores, scores[0]]
            ax.plot(closed_angles, closed, color=colors[mi], ls=line_styles[mi],
                    marker=markers[mi], markersize=3.5,
                    lw=1.8 if mi == 1 else 1.2, alpha=.95, label=MODELS[mi])
        ax.set_title(DATASETS[di], y=1.22, fontsize=11, weight="bold")
    handles = [Line2D([], [], color=colors[i], ls=line_styles[i], marker=markers[i],
                      markersize=4, label=MODELS[i]) for i in range(5)]
    fig.legend(handles=handles, loc="lower center", ncol=2, bbox_to_anchor=(.5,.035),
               frameon=False, fontsize=9, columnspacing=1.2, handlelength=2.2)
    fig.subplots_adjust(left=.15, right=.87, top=.85, bottom=.23, hspace=.7, wspace=.7)
    save(fig, "A_four_metric_radar")

    # B dùng vị trí tương đối; số liệu chính xác nằm trong các bảng thực nghiệm.
    fig, axes = plt.subplots(2,2,figsize=(6.3,6.5),sharex=True,sharey=True)
    tick_names = ["R18", "AMKC", "EB0", "D121", "R50"]
    marker_styles = ["o","s","^"]
    for di, ax in enumerate(axes.flat):
        for mi in range(5):
            scores = VALUES[di,mi,:3]
            ax.hlines(mi,scores.min(),scores.max(),color=colors[mi],lw=2,alpha=.65)
            for k,marker in enumerate(marker_styles):
                ax.scatter(scores[k],mi+(k-1)*.16,s=42,color=colors[mi],marker=marker,zorder=3)
        ax.set(title=DATASETS[di],xlim=(52,87),ylim=(4.7,-.7),xticks=[55,65,75,85],
               yticks=range(5),yticklabels=tick_names,xlabel="Score (%)")
        ax.tick_params(axis="y",labelleft=True)
        ax.tick_params(axis="x",labelbottom=True)
        ax.grid(axis="y",visible=False)
        sns.despine(ax=ax,left=True)
    handles = [Line2D([],[],marker=m,ls="",color="#475569",label=l)
               for m,l in zip(marker_styles,METRICS[:3])]
    fig.legend(handles=handles,loc="lower center",ncol=3,bbox_to_anchor=(.53,.07),frameon=False,
               handletextpad=.25,columnspacing=.8)
    fig.text(.08,.025,"R18: ResNet-18 Baseline; EB0: EfficientNet-B0;\nD121: DenseNet-121; R50: ResNet-50.",fontsize=9)
    fig.subplots_adjust(left=.12,right=.98,top=.95,bottom=.23,hspace=.48,wspace=.32)
    save(fig,"B_accuracy_f1_recall")

    # Hai panel dọc, giữ cả 20 quan sát GPU và dùng chú giải riêng theo dataset.
    fig, axes = plt.subplots(2,1,figsize=(6.3,8.0))
    means = VALUES[:,:,2].mean(axis=0)
    ax = axes[0]
    offsets = [(10,15),(12,-29),(-20,38),(-100,13),(-100,-31)]
    for mi in range(5):
        ax.scatter(CPU[mi],means[mi],s=PARAMS[mi]*13,color=colors[mi],edgecolors="white",lw=1)
        ax.annotate(f"{tick_names[mi]}: {means[mi]:.2f}%\n{CPU[mi]:.1f} ms",(CPU[mi],means[mi]),
                    xytext=offsets[mi],textcoords="offset points",fontsize=9,
                    arrowprops={"arrowstyle":"-","color":colors[mi]})
    ax.set(xlim=(55,225),ylim=(63,72),xlabel="CPU latency (ms/image)",
           ylabel="Mean Macro-Recall (%)",title="(a) CPU — equal-weight mean over 4 datasets")
    ax = axes[1]
    shapes = ["o","s","^","D"]
    for di in range(4):
        for mi in range(5):
            ax.scatter(VALUES[di,mi,4],VALUES[di,mi,3],s=PARAMS[mi]*13,
                       color=colors[mi],marker=shapes[di],alpha=.85,edgecolors="white",lw=.7)
    ax.set(xlim=(0,18),ylim=(.84,.98),xlabel="GPU latency (ms/image)",
           ylabel="ROC-AUC",title="(b) GPU — all 20 model–dataset combinations")
    dataset_handles = [Line2D([],[],marker=shapes[i],ls="",color="0.4",label=DATASETS[i]) for i in range(4)]
    fig.legend(handles=dataset_handles,loc="lower center",ncol=2,fontsize=9,
               bbox_to_anchor=(.5,.105),handletextpad=.2,columnspacing=1,frameon=False)
    model_handles = [Line2D([],[],marker="o",ls="",color=colors[i],label=tick_names[i]) for i in range(5)]
    fig.legend(handles=model_handles,loc="lower center",ncol=5,bbox_to_anchor=(.5,.065),frameon=False,
               columnspacing=1,handletextpad=.2)
    fig.text(.13,.018,"Bubble area ∝ parameters (M). CPU / GPU use different protocols.\nR18: baseline; EB0: EfficientNet-B0; D121: DenseNet-121; R50: ResNet-50.",fontsize=8)
    fig.subplots_adjust(left=.14,right=.98,top=.95,bottom=.25,hspace=.5)
    save(fig,"C_cpu_gpu_tradeoffs")

    records = [dict(dataset=d,model=m,**dict(zip(METRICS,VALUES[di,mi])),
                    cpu_ms=CPU[mi],params_m=PARAMS[mi])
               for di,d in enumerate(DATASETS) for mi,m in enumerate(MODELS)]
    pd.DataFrame(records).to_csv(OUTPUT / "source_results.csv",index=False)
    archive = shutil.make_archive(str(OUTPUT),"zip",root_dir=OUTPUT)
    print(f"Output: {OUTPUT}\nZIP: {archive}")
    try:
        from IPython import get_ipython
        from IPython.display import Image, FileLink, display
        if get_ipython() is not None:
            for path in [OUTPUT / f"{name}.png" for name in ("A_four_metric_radar", "B_accuracy_f1_recall", "C_cpu_gpu_tradeoffs")]:
                display(Image(filename=str(path),width=900))
            display(FileLink(archive))
    except ImportError:
        pass


if __name__ == "__main__":
    main()
