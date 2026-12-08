"""
步驟 6：k-means 依「車種比例」與「車流量」把月份分群

特徵（CLUSTER_COLS）：大型車比例、聯結車比例、當月延車公里
  - 小型車比例 = 1 - 另外兩個，放進去等於重複計算，所以不放。
  - 三個特徵單位差很多（比例是 0.0x，延車公里是幾十億），k-means 用距離分群，
    不縮放的話延車公里會完全主導，所以先用 StandardScaler 縮放。

用哪些月份：全部 144 個月（103～114 年）。
  k-means 在這裡是「描述資料長什麼樣子」，不拿分群結果去預測測試期，
  所以不需要切訓練／測試（和迴歸、KNN 不同）。

選 k：k = 2～8 都試，畫「手肘法」（群內距離平方和 inertia）和「輪廓係數」，
      以輪廓係數最高的 k 為主，再對照手肘位置。

輸出：
  - outputs/tables/kmeans_k_selection.csv、kmeans_clusters.csv、kmeans_summary.csv
  - outputs/figures/kmeans_k_selection.png（手肘法＋輪廓係數）
  - outputs/figures/kmeans_scatter.png（分群散佈圖）
  - outputs/figures/kmeans_calendar.png（年×月：每個月屬於哪一群）

執行方式（在專案資料夾）：
  .venv/bin/python src/model_kmeans.py
"""

import numpy as np
import pandas as pd
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from common import PROCESSED, TARGET, CLUSTER_COLS, FIG_DIR, TABLE_DIR, COLORS, TEXT, TEXT_2, setup_plot

SEED = 42
K_RANGE = range(2, 9)


def main():
    plt = setup_plot()
    df = pd.read_csv(PROCESSED / "features.csv")
    X = StandardScaler().fit_transform(df[CLUSTER_COLS])

    # ---------- 1. 選 k：手肘法 + 輪廓係數 ----------
    rows = []
    for k in K_RANGE:
        km = KMeans(n_clusters=k, n_init=20, random_state=SEED).fit(X)
        rows.append({"k": k, "inertia": km.inertia_, "輪廓係數": silhouette_score(X, km.labels_)})
    ksel = pd.DataFrame(rows)
    best_k = int(ksel.loc[ksel["輪廓係數"].idxmax(), "k"])
    ksel.to_csv(TABLE_DIR / "kmeans_k_selection.csv", index=False, encoding="utf-8-sig")
    print("=== 選 k ===")
    print(ksel.round(3).to_string(index=False))
    print(f"輪廓係數最高：k = {best_k}")

    # ---------- 2. 用選出的 k 分群 ----------
    km = KMeans(n_clusters=best_k, n_init=20, random_state=SEED).fit(X)
    df["cluster_raw"] = km.labels_
    # 群的編號依「平均延車公里」由低到高重新排，第 1 群＝車流最少，報告比較好說明
    order = df.groupby("cluster_raw")[TARGET].mean().sort_values().index
    df["群"] = df["cluster_raw"].map({c: i + 1 for i, c in enumerate(order)})

    summary = df.groupby("群").agg(
        月數=("ym", "size"),
        平均延車公里_億=(TARGET, lambda s: s.mean() / 1e8),
        小型車比例=("share_small", "mean"),
        大型車比例=("share_large", "mean"),
        聯結車比例=("share_trailer", "mean"),
        最早=("ym", "min"), 最晚=("ym", "max"),
        含春節月數=("has_spring", "sum"),
        三級警戒月數=("covid_lv3_days", lambda s: int((s > 0).sum())),
    ).reset_index()
    summary.to_csv(TABLE_DIR / "kmeans_summary.csv", index=False, encoding="utf-8-sig")
    df[["ym", "roc_year", "month", "群", TARGET] + ["share_small", "share_large", "share_trailer"]].to_csv(
        TABLE_DIR / "kmeans_clusters.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 200)
    print("\n=== 各群摘要 ===")
    print(summary.round(4).to_string(index=False))
    print("\n=== 每年各群月數 ===")
    print(pd.crosstab(df["roc_year"], df["群"]).to_string())

    # ---------- 圖 1：手肘法 + 輪廓係數（兩張小圖，各自的 y 軸，不用雙軸） ----------
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.8))
    a1.plot(ksel["k"], ksel["inertia"], color=COLORS[0], marker="o", markersize=7,
            markeredgecolor="white", markeredgewidth=1.5)
    a1.set_title("手肘法：群內距離平方和（越小越緊密）", loc="left", fontsize=11)
    a1.set_xlabel("k（分幾群）")
    a1.set_ylabel("inertia")
    a2.plot(ksel["k"], ksel["輪廓係數"], color=COLORS[0], marker="o", markersize=7,
            markeredgecolor="white", markeredgewidth=1.5)
    b = ksel[ksel["k"] == best_k].iloc[0]
    a2.scatter([b["k"]], [b["輪廓係數"]], s=140, facecolor="none", edgecolor=COLORS[1], linewidth=2, zorder=5)
    a2.annotate(f"最高：k={best_k}", (b["k"], b["輪廓係數"]), xytext=(10, -4),
                textcoords="offset points", fontsize=9, color=TEXT_2)
    a2.set_title("輪廓係數（越接近 1 分得越清楚）", loc="left", fontsize=11)
    a2.set_xlabel("k（分幾群）")
    a2.set_ylabel("輪廓係數")
    for a in (a1, a2):
        a.set_xticks(list(K_RANGE))
    fig.tight_layout()
    fig.savefig(FIG_DIR / "kmeans_k_selection.png")
    plt.close(fig)

    # ---------- 圖 2：散佈圖（x＝大型車＋聯結車比例，y＝延車公里） ----------
    palette = COLORS[:best_k]
    fig, ax = plt.subplots(figsize=(8, 5))
    df["truck_share"] = df["share_large"] + df["share_trailer"]
    for g, color in zip(range(1, best_k + 1), palette):
        sub = df[df["群"] == g]
        ax.scatter(sub["truck_share"] * 100, sub[TARGET] / 1e8, s=46, color=color,
                   edgecolor="white", linewidth=1.5, label=f"第 {g} 群（{len(sub)} 個月）", zorder=3)
    for ym in ["2021-06", "2014-01", "2025-08"]:  # 標幾個代表點
        r = df[df["ym"] == ym].iloc[0]
        ax.annotate(ym, (r["truck_share"] * 100, r[TARGET] / 1e8), xytext=(6, 4),
                    textcoords="offset points", fontsize=8.5, color=TEXT_2)
    ax.set_xlabel("大型車＋聯結車 占延車公里比例（%）")
    ax.set_ylabel("延車公里（億車公里）")
    ax.set_title(f"k-means 分群結果（k={best_k}）", loc="left", fontsize=12)
    ax.legend(frameon=False, fontsize=9, loc="best")
    fig.savefig(FIG_DIR / "kmeans_scatter.png")
    plt.close(fig)

    # ---------- 圖 3：年×月 格子，每格顏色＝那個月屬於哪一群 ----------
    grid = df.pivot(index="roc_year", columns="month", values="群")
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    ax.imshow(grid.values - 1, cmap=ListedColormap(palette), vmin=0, vmax=best_k - 1, aspect="auto")
    ax.grid(False)
    # 格子之間留白線
    ax.set_xticks(np.arange(-0.5, 12, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(grid), 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.tick_params(which="minor", length=0)
    for i in range(grid.shape[0]):
        for j in range(12):
            ax.text(j, i, int(grid.values[i, j]), ha="center", va="center", fontsize=8, color="white")
    ax.set_xticks(range(12), [f"{m}月" for m in range(1, 13)])
    ax.set_yticks(range(len(grid)), [f"{y}年" for y in grid.index])
    for s in ax.spines.values():
        s.set_visible(False)
    ax.legend(handles=[Patch(color=c, label=f"第 {g} 群") for g, c in zip(range(1, best_k + 1), palette)],
              frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1.01, 1))
    ax.set_title("每個月被分到哪一群（年 × 月）", loc="left", fontsize=12)
    fig.savefig(FIG_DIR / "kmeans_calendar.png")
    plt.close(fig)
    print("\n已輸出 outputs/figures/kmeans_*.png 與 outputs/tables/kmeans_*.csv")


if __name__ == "__main__":
    main()
