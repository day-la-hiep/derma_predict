"""Vẽ 20 kết quả chương 3 và Pareto theo từng dataset, không cần train lại."""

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
SHORT = ["R18", "AMKC", "EB0", "D121", "R50"]
DATASETS = ["HAM10000", "ISIC 2019", "SkinDisease", "PAD-UFES-20"]
# Mỗi hàng: GPU latency (ms), Macro-Recall (%), ROC-AUC; theo thứ tự MODELS.
VALUES = [
    [[2.44,74.79,.9612],[2.99,74.62,.9607],[8.76,73.62,.9636],[15.22,77.10,.9620],[6.71,75.20,.9590]],
    [[2.74,58.84,.9163],[2.57,56.44,.9173],[8.17,60.14,.9318],[14.86,58.80,.9228],[5.91,58.85,.9019]],
    [[3.50,67.56,.9646],[3.18,67.19,.9637],[8.24,69.67,.9672],[15.52,70.89,.9674],[5.85,71.66,.9668]],
    [[3.69,64.78,.8855],[3.44,61.29,.8503],[8.58,62.58,.8887],[15.83,63.47,.8693],[6.30,63.35,.8980]],
]


def main():
    output = (Path("/kaggle/working/chapter3_3d") if Path("/kaggle/working").is_dir()
              else Path.cwd() / "tmp" / "chapter3_3d")
    output.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame([
        dict(dataset=d, model=m, gpu_ms=VALUES[i][j][0], recall=VALUES[i][j][1], auc=VALUES[i][j][2])
        for i, d in enumerate(DATASETS) for j, m in enumerate(MODELS)
    ])
    df["pareto"] = False
    for _, part in df.groupby("dataset", sort=False):
        # Đổi latency thành số âm để cả ba mục tiêu đều là tối đa hóa.
        objectives = part[["gpu_ms", "recall", "auc"]].to_numpy() * [-1, 1, 1]
        for i, idx in enumerate(part.index):
            dominated = np.any(np.all(objectives >= objectives[i], axis=1)
                               & np.any(objectives > objectives[i], axis=1))
            df.loc[idx, "pareto"] = not dominated
    df.to_csv(output / "results_with_pareto.csv", index=False)
    sns.set_theme(style="whitegrid", font="DejaVu Sans")
    colors = sns.color_palette("colorblind", 5).as_hex()
    symbols = ["o", "s", "^", "D"]
    fig = plt.figure(figsize=(17, 11))
    ax = fig.add_subplot(111, projection="3d")
    floor_z, floor_y, floor_x = .84, 54, 0
    for row in df.itertuples():
        mi, di = MODELS.index(row.model), DATASETS.index(row.dataset)
        ax.scatter(row.gpu_ms, row.recall, row.auc, s=110 if row.pareto else 65,
                   marker=symbols[di], color=colors[mi], alpha=.95,
                   edgecolors="#111827" if row.pareto else "white",
                   linewidths=1.6 if row.pareto else .6, depthshade=False)
        ax.text(row.gpu_ms+.15, row.recall+.2, row.auc+.0008, SHORT[mi], fontsize=8)
        # Các hình chiếu chỉ là tọa độ tham chiếu, không phải quan sát bổ sung.
        for x, y, z in [(row.gpu_ms,row.recall,floor_z),
                         (row.gpu_ms,floor_y,row.auc), (floor_x,row.recall,row.auc)]:
            ax.scatter(x,y,z,s=20,color=colors[mi],marker=symbols[di],alpha=.18,depthshade=False)
        ax.plot([row.gpu_ms]*2,[row.recall]*2,[floor_z,row.auc],color=colors[mi],alpha=.12,lw=.7)
    ax.set(xlim=(0,18), ylim=(54,80), zlim=(.84,.98),
           xlabel="GPU latency (ms/image) ↓", ylabel="Macro-Recall (%) ↑", zlabel="ROC-AUC ↑")
    ax.set_box_aspect((1.3,1.1,1))
    ax.view_init(elev=24, azim=-57)
    model_handles = [Line2D([],[],marker="o",ls="",color=c,label=m) for c,m in zip(colors,MODELS)]
    dataset_handles = [Line2D([],[],marker=s,ls="",color="0.4",label=d) for s,d in zip(symbols,DATASETS)]
    legend = ax.legend(handles=model_handles,loc="upper left",bbox_to_anchor=(1.02,.97),title="Model / color")
    ax.add_artist(legend)
    ax.legend(handles=dataset_handles + [Line2D([],[],marker="o",ls="",color="white",
              markeredgecolor="black",markeredgewidth=1.6,label="Pareto-efficient")],
              loc="upper left",bbox_to_anchor=(1.02,.60),title="Dataset / shape")
    fig.suptitle("QUALITY–LATENCY LANDSCAPE | 5 models × 4 datasets",fontsize=19,weight="bold",y=.96)
    fig.text(.08,.91,"Black outline: Pareto-efficient within the same dataset. Faint points: projections onto reference planes.",fontsize=11)
    fig.text(.08,.04,"Each model is trained separately per dataset. Different datasets have different tasks and class counts.\n"
             "Pareto is descriptive, not a significance test. HAM10000: 3-seed means; others: seed 42.\n"
             "Source: Chapter 3 test-result tables. Latency values use the GPU measurements reported there.",fontsize=10)
    fig.subplots_adjust(left=.03,right=.76,bottom=.14,top=.87)
    for ext in ("png","pdf"):
        fig.savefig(output / f"chapter3_3d.{ext}",dpi=300,bbox_inches="tight",bbox_extra_artists=[legend])
    plt.close(fig)

    # HTML dùng Plotly CDN để vẫn xuất được khi môi trường local chưa cài plotly.
    traces = []
    plotly_symbols = ["circle","square","diamond","cross"]
    for row in df.itertuples():
        mi,di = MODELS.index(row.model),DATASETS.index(row.dataset)
        traces.append(dict(type="scatter3d",mode="markers",name=f"{row.model} | {row.dataset}",
                           x=[row.gpu_ms],y=[row.recall],z=[row.auc],
                           legendgroup=row.model,
                           marker=dict(size=8 if row.pareto else 5,color=colors[mi],symbol=plotly_symbols[di],
                                       line=dict(color="#111827" if row.pareto else "white",width=3 if row.pareto else 1)),
                           text=[f"{row.model}<br>{row.dataset}<br>Pareto: {row.pareto}"],
                           hovertemplate="%{text}<br>GPU: %{x:.2f} ms<br>Recall: %{y:.2f}%<br>AUC: %{z:.4f}<extra></extra>"))
    layout = dict(title="Quality–latency landscape | Black outline: Pareto within each dataset",
                  height=850,margin=dict(l=0,r=0,b=30,t=70),
                  scene=dict(xaxis=dict(title="GPU latency (ms) ↓"),yaxis=dict(title="Macro-Recall (%) ↑"),
                             zaxis=dict(title="ROC-AUC ↑")),
                  legend=dict(font=dict(size=10)),
                  updatemenus=[dict(type="dropdown",x=0,y=1.08,buttons=[
                      dict(label="All datasets",method="update",args=[dict(visible=[True]*len(traces))])
                  ] + [dict(label=d,method="update",args=[dict(visible=[r.dataset==d for r in df.itertuples()])]) for d in DATASETS])])
    html = ('<!doctype html><html><head><meta charset="utf-8">'
            '<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script></head>'
            '<body><div id="plot"></div><p>Rotate / zoom / hover; dropdown filters datasets. '
            'Pareto comparisons are within each dataset, not across datasets. HTML requires internet for Plotly CDN.</p>'
            '<script>Plotly.newPlot("plot",' + json.dumps(traces) + ',' + json.dumps(layout)
            + ',{responsive:true});</script></body></html>')
    (output / "chapter3_3d.html").write_text(html,encoding="utf-8")
    archive = shutil.make_archive(str(output),"zip",root_dir=output)
    print(df.groupby("dataset").pareto.sum().to_string())
    print(f"Output: {output}\nZIP: {archive}")
    try:
        from IPython import get_ipython
        from IPython.display import Image, FileLink, display
        if get_ipython() is not None:
            display(Image(filename=str(output / "chapter3_3d.png"),width=1200))
            for name in ("chapter3_3d.html","chapter3_3d.pdf"):
                display(FileLink(str(output / name)))
            display(FileLink(archive))
    except ImportError:
        pass


if __name__ == "__main__":
    main()
