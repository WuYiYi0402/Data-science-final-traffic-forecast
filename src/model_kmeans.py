"""
步驟 7：k-means 把全國臺鐵車站分群（車站類型）

輸入：data/processed/station_profile.csv（步驟 4；2024～2025，平均每天 ≥ 50 人的 172 站）
特徵（4 個）：
  log_avg_daily  每天平均進站（取 log10：臺北站 6 萬多、小站幾十人，不取 log 大站會自成一群）
  holiday_ratio  放假日 ÷ 上班日（> 1 觀光型、< 1 通勤型）
  spring_ratio   春節連假 ÷ 上班日（返鄉、進香）
  cv_daily       上班日每天人數的變異係數（每天穩不穩）
  不放 out_in_ratio：大部分站都接近 1，少數極端值（例如只進不出的站）會自己成一群，沒有解釋力。
縮放：4 個特徵單位不同，k-means 用距離分群，先用 StandardScaler 縮放。
     k-means 在這裡是「描述」車站，不預測未來，所以不切訓練／測試（同主題一）。
選 k：k = 2～8，看手肘法（inertia）和輪廓係數。
     規則（事先定好）：輪廓係數和最高值差不到 0.02 的 k 裡，選手肘位置（inertia 下降開始變慢）的那個；
     手肘不在這些 k 裡時，選其中最大的 k。
     只選輪廓係數最高的 k=2，通常只會分出「大站／小站」，看不出車站類型。

輸出：outputs/tables/kmeans_k_selection.csv、kmeans_clusters.csv、kmeans_summary.csv
      outputs/figures/kmeans_k_selection.png、kmeans_scatter.png、kmeans_map.png
執行方式：python src/model_kmeans.py
"""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from common import COLORS, FIG_DIR, PROCESSED, TABLE_DIR, TEXT_2, setup_plot

FEATS = ["log_avg_daily", "holiday_ratio", "spring_ratio", "cv_daily"]


def main():
    plt = setup_plot()
    p = pd.read_csv(PROCESSED / "station_profile.csv", dtype={"sta_code": str})
    st = pd.read_csv(PROCESSED / "stations.csv", dtype={"sta_code": str})[["sta_code", "lat", "lon"]]
    p = p.merge(st, on="sta_code", how="left")
    X = StandardScaler().fit_transform(p[FEATS])

    rows = []
    for k in range(2, 9):
        km = KMeans(n_clusters=k, n_init=20, random_state=0).fit(X)
        rows.append({"k": k, "inertia": km.inertia_, "輪廓係數": silhouette_score(X, km.labels_)})
    ks = pd.DataFrame(rows)
    ks.round(4).to_csv(TABLE_DIR / "kmeans_k_selection.csv", index=False, encoding="utf-8-sig")
    print(ks.round(3).to_string(index=False))

    # 手肘：每多一群，inertia 少掉多少；下降量第一次小於前一次的一半 → 手肘
    ks["下降"] = -ks.inertia.diff()
    near = ks[ks["輪廓係數"] >= ks["輪廓係數"].max() - 0.02].k
    drops = ks.set_index("k")["下降"]
    elbow = next((k for k in range(3, 8) if drops.get(k + 1, 0) < drops[k] / 2), 4)
    k = elbow if elbow in set(near) else int(near.max())
    print(f"輪廓係數接近最高的 k：{list(near)}；手肘 k = {elbow} → 選 k = {k}")

    km = KMeans(n_clusters=k, n_init=20, random_state=0).fit(X)
    p["cluster"] = km.labels_
    summ = p.groupby("cluster").agg(站數=("sta_name", "size"), 每天平均進站中位數=("avg_daily", "median"),
                                    假日比=("holiday_ratio", "mean"), 春節比=("spring_ratio", "mean"),
                                    變異係數=("cv_daily", "mean"))
    summ["代表車站"] = p.sort_values("avg_daily", ascending=False).groupby("cluster").sta_name.apply(
        lambda s: "、".join(s.head(6)))
    print(summ.round(2).to_string())
    print("臺中市各站：\n" + p[p.county == "臺中市"].sort_values("cluster")[["sta_name", "cluster"]]
          .groupby("cluster").sta_name.apply("、".join).to_string())

    # 依特徵替每一群取名字（k=4 時）：最大站那群、變異最大那群、假日比最低那群、剩下那群
    if k == 4:
        names = {}
        names[summ["每天平均進站中位數"].idxmax()] = "大型轉運站"
        names[summ.drop(index=list(names))["變異係數"].idxmax()] = "活動尖峰站"
        names[summ.drop(index=list(names))["假日比"].idxmin()] = "通勤站"
        names[summ.drop(index=list(names)).index[0]] = "假日／返鄉站"
    else:
        names = {c: f"第 {c + 1} 群" for c in summ.index}
    p["群名"] = p.cluster.map(names)
    summ.insert(0, "群名", summ.index.map(names))
    summ.round(3).to_csv(TABLE_DIR / "kmeans_summary.csv", encoding="utf-8-sig")
    p.round(4).to_csv(TABLE_DIR / "kmeans_clusters.csv", index=False, encoding="utf-8-sig")
    order = ["大型轉運站", "通勤站", "假日／返鄉站", "活動尖峰站"] if k == 4 else list(names.values())
    color = {n: COLORS[i] for i, n in enumerate(order)}

    # ---------- 圖 1：選 k ----------
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4))
    a1.plot(ks.k, ks.inertia, marker="o", color=COLORS[0])
    a1.set_title("手肘法：群內距離平方和", loc="left")
    a2.plot(ks.k, ks["輪廓係數"], marker="o", color=COLORS[0])
    a2.set_title("輪廓係數（越高分得越清楚）", loc="left")
    for ax in (a1, a2):
        ax.axvline(k, color=COLORS[1], ls="--", lw=1.2)
        ax.set_xlabel("k（群數）")
    a1.annotate(f"選 k = {k}", (k, ks.set_index("k").inertia[k]), xytext=(8, 8), textcoords="offset points")
    fig.savefig(FIG_DIR / "kmeans_k_selection.png")
    plt.close(fig)

    # ---------- 圖 2：分群散佈圖 ----------
    fig, ax = plt.subplots(figsize=(10, 6.5))
    for n in order:
        g = p[p["群名"] == n]
        ax.scatter(g.avg_daily, g.holiday_ratio, s=46, color=color[n], edgecolor="white", linewidth=1.2,
                   label=f"{n}（{len(g)} 站）", zorder=3)
    label = set(p.nlargest(6, "avg_daily").sta_name) | set(p.nlargest(6, "cv_daily").sta_name) \
        | set(p.nsmallest(3, "holiday_ratio").sta_name) | set(p.nlargest(3, "holiday_ratio").sta_name)
    for _, r in p[p.sta_name.isin(label)].iterrows():
        ax.annotate(r.sta_name, (r.avg_daily, r.holiday_ratio), xytext=(5, 3), textcoords="offset points", fontsize=9)
    ax.axhline(1, color=TEXT_2, lw=1, ls="--")
    ax.set_xscale("log")
    ax.set_xlabel("每天平均進站人數（對數刻度）")
    ax.set_ylabel("放假日 ÷ 上班日 進站人數")
    ax.set_title(f"k-means 把 {len(p)} 個車站分成 {k} 群（2024～2025）", loc="left")
    ax.legend(frameon=False, loc="upper right")
    fig.savefig(FIG_DIR / "kmeans_scatter.png")
    plt.close(fig)

    # ---------- 圖 3：分群地圖（經緯度散佈，不需要底圖套件） ----------
    fig, ax = plt.subplots(figsize=(6.2, 8.6))
    for n in order:
        g = p[p["群名"] == n]
        ax.scatter(g.lon, g.lat, s=np.clip(g.avg_daily / 300, 12, 260), color=color[n], alpha=.85,
                   edgecolor="white", linewidth=.8, label=n, zorder=3)
    ax.set_aspect(1 / np.cos(np.radians(23.7)))
    ax.set_xticks([])
    ax.set_yticks([])
    ax.grid(False)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_title("車站類型分布（點越大＝人越多）", loc="left")
    # 圖例的點用同樣大小（不然會跟著第一個站的大小變）
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], marker="o", ls="", color=color[n], markersize=9, label=n) for n in order]
    ax.legend(handles=handles, frameon=False, loc="lower right")
    fig.savefig(FIG_DIR / "kmeans_map.png")
    plt.close(fig)
    print(summ.round(2).to_string())


if __name__ == "__main__":
    main()
