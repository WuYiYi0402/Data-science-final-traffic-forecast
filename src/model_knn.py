"""
步驟 6：KNN（k 鄰近演算法）預測臺中市各站「下個月是旺月、平月還是淡月」

為什麼不直接分「人多／人少」：臺中站永遠是「人多」，臺中港永遠是「人少」，那只是在分大站小站，沒用。
所以改看「這個月對這一站來說算不算忙」：
  rel = 當月每天平均進站 ÷ 該站「過去 12 個月」的每天平均進站
  rel 高 → 旺月（例如春節、連假多的月份）；低 → 淡月。
  分界值：只用訓練資料（2015～2023）的 rel 三等分決定（同主題一）。

特徵（都是這個月開始前就知道的）：
  month、days_in_month、holiday_days、spring_days、
  rel_lag1（上個月的 rel）、rel_lag12（去年同月的 rel）、三級警戒天數（事後解釋用）
應用：車站排班、站務人力、清潔與保全——提前一個月知道哪些站會忙。

選 k：訓練期內的時間序列交叉驗證（驗證 2019～2023 每一年，用之前的年份訓練），看 macro-F1；
     三級警戒月份不評分。StandardScaler 包在 Pipeline 裡，只用訓練資料 fit。
     KNN 用「距離」找鄰居，不縮放的話天數（0～31）會蓋過比值（約 0.5～1.5）。
基準：直接猜「和去年同月同一類」。

輸出：outputs/tables/knn_metrics.csv、knn_cv_scores.csv、knn_thresholds.csv、knn_predictions.csv
      outputs/figures/knn_confusion.png、knn_confusion_slide.png（簡報版）、knn_k_selection.png
執行方式：python src/model_knn.py
"""
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from common import COLORS, FIG_DIR, PROCESSED, TABLE_DIR, TEXT_2, load_model_table, setup_plot

CLASSES = ["淡月", "平月", "旺月"]
FEATS = ["month", "days_in_month", "holiday_days", "spring_days", "rel_lag1", "rel_lag12",
         "covid_lv3_days", "covid_lv3_days_lag1", "covid_lv3_days_lag12"]
VALID_YEARS = [2019, 2020, 2021, 2022, 2023]


def add_rel(f):
    """算每站每月的 rel，以及 rel 的落後值（用完整的月份網格，shift 才不會錯位）。"""
    m = pd.read_csv(PROCESSED / "tra_monthly.csv", dtype={"sta_code": str})
    m = m[m.sta_code.isin(f.sta_code.unique())]
    m["per_day"] = np.where(m.complete == 1, m.entries / m.days_in_month, np.nan)
    grid = m.pivot_table(index=["year", "month"], columns="sta_code", values="per_day")  # 列＝月份、欄＝車站
    base = grid.rolling(12, min_periods=12).mean().shift(1)   # 過去 12 個月（不含當月）都要有資料
    rel = grid / base
    out = pd.concat({"rel": rel.stack(), "rel_lag1": rel.shift(1).stack(), "rel_lag12": rel.shift(12).stack()},
                    axis=1).reset_index()
    return f.merge(out, on=["year", "month", "sta_code"], how="left")


def to_class(values, cuts):
    return pd.cut(values, [-np.inf, cuts[0], cuts[1], np.inf], labels=CLASSES).astype(str)


def knn(k):
    return make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=k))


def main():
    plt = setup_plot()
    f = add_rel(load_model_table())
    f = f[(f.split != "drop") & f[["rel", "rel_lag1", "rel_lag12"]].notna().all(axis=1)].copy()
    train, test = f[f.split == "train"].copy(), f[f.split == "test"].copy()
    cuts = train.rel.quantile([1 / 3, 2 / 3]).values                 # 分界值只用訓練資料
    for d in (train, test):
        d["cls"] = to_class(d.rel, cuts)
        d["cls_lag12"] = to_class(d.rel_lag12, cuts)
    pd.DataFrame({"分界": ["淡月／平月", "平月／旺月"], "rel": cuts}).round(4).to_csv(
        TABLE_DIR / "knn_thresholds.csv", index=False, encoding="utf-8-sig")
    print(f"訓練 {len(train)} 列、測試 {len(test)} 列；分界值 rel = {cuts.round(3)}"
          f"（低於 {cuts[0]:.3f} 淡月，高於 {cuts[1]:.3f} 旺月）")
    print("測試期各類比例：", test.cls.value_counts(normalize=True).round(2).to_dict())

    # 選 k
    rows = []
    for k in range(1, 42, 2):
        yt, yp = [], []
        for vy in VALID_YEARS:
            tr, va = train[train.year < vy], train[(train.year == vy) & (train.covid_lv3_days == 0)]
            yt += list(va.cls)
            yp += list(knn(k).fit(tr[FEATS], tr.cls).predict(va[FEATS]))
        rows.append({"k": k, "macro-F1": f1_score(yt, yp, average="macro", labels=CLASSES)})
    cv = pd.DataFrame(rows)
    k = int(cv.loc[cv["macro-F1"].idxmax(), "k"])
    # 基準在同樣的驗證年份上的成績（公平比較）
    va = train[train.year.isin(VALID_YEARS) & (train.covid_lv3_days == 0)]
    base_cv = f1_score(va.cls, va.cls_lag12, average="macro", labels=CLASSES)
    print(f"驗證期 macro-F1：KNN 最好 {cv['macro-F1'].max():.3f}；基準「和去年同月同一類」{base_cv:.3f}")
    cv.round(4).to_csv(TABLE_DIR / "knn_cv_scores.csv", index=False, encoding="utf-8-sig")
    print(f"交叉驗證選 k = {k}（macro-F1 {cv['macro-F1'].max():.3f}）")

    model = knn(k).fit(train[FEATS], train.cls)
    test["pred"] = model.predict(test[FEATS])
    met = pd.DataFrame({
        f"KNN（k={k}）": {"正確率": accuracy_score(test.cls, test.pred),
                         "macro-F1": f1_score(test.cls, test.pred, average="macro", labels=CLASSES)},
        "基準：和去年同月同一類": {"正確率": accuracy_score(test.cls, test.cls_lag12),
                          "macro-F1": f1_score(test.cls, test.cls_lag12, average="macro", labels=CLASSES)},
        "基準：全部猜最多的那類": {"正確率": test.cls.value_counts(normalize=True).max(), "macro-F1": np.nan},
    }).T
    met["驗證期 macro-F1（2019～2023）"] = [cv["macro-F1"].max(), base_cv, np.nan]
    met.round(3).to_csv(TABLE_DIR / "knn_metrics.csv", encoding="utf-8-sig")
    print("\n=== 測試期（2024/1～2026/11）===\n" + met.round(3).to_string())
    test[["sta_name", "year", "month", "rel", "cls", "pred", "cls_lag12"]].round(4).to_csv(
        TABLE_DIR / "knn_predictions.csv", index=False, encoding="utf-8-sig")

    # 每個月份猜對幾 %（看哪些月份難）
    acc_m = (test.cls == test.pred).groupby(test.month).mean().round(2)
    print("各月份正確率：", acc_m.to_dict())

    # ---------- 圖：混淆矩陣（KNN、基準） ----------
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("b", ["#ffffff", COLORS[0]])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, (title, pred) in zip(axes, [(f"KNN（k={k}）", test.pred), ("基準：和去年同月同一類", test.cls_lag12)]):
        cm = confusion_matrix(test.cls, pred, labels=CLASSES)
        ax.imshow(cm, cmap=cmap, vmin=0, vmax=cm.max())
        for i in range(3):
            for j in range(3):
                ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=14,
                        color="white" if cm[i, j] > cm.max() * 0.6 else "#191919")
        ax.set_xticks(range(3), CLASSES)
        ax.set_yticks(range(3), CLASSES)
        ax.set_xlabel("預測")
        ax.set_ylabel("實際")
        ax.grid(False)
        acc = accuracy_score(test.cls, pred)
        ax.set_title(f"{title}　正確率 {acc:.0%}", loc="left")
    fig.suptitle("臺中市 23 站 × 測試期每個月：旺月／平月／淡月", x=0.02, ha="left", fontsize=13)
    fig.savefig(FIG_DIR / "knn_confusion.png")
    plt.close(fig)

    # ---------- 簡報版：只畫 KNN，字放大；並算「猜錯的有幾成只差一級」 ----------
    cm = confusion_matrix(test.cls, test.pred, labels=CLASSES)
    wrong = cm.sum() - np.trace(cm)
    near = sum(cm[i, j] for i in range(3) for j in range(3) if abs(i - j) == 1)   # 旺↔平、平↔淡
    fig, ax = plt.subplots(figsize=(6.4, 5.6))
    # 顏色分三種：藍＝猜對、白＝差一級、黃＝差兩級（旺淡顛倒）
    names, fills = ["猜對", "差一級", "差兩級"], ["#BFD9F7", "#FFFFFF", "#FBE3A0"]
    for i in range(3):
        for j in range(3):
            step = abs(i - j)                      # 猜的和實際差幾級
            ax.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, facecolor=fills[step], edgecolor="#C9CED6", lw=1.2))
            ax.text(j, i - .1, cm[i, j], ha="center", va="center", fontsize=25, fontweight="bold", color="#191919")
            ax.text(j, i + .24, names[step], ha="center", va="center", fontsize=15, color="#191919")
    ax.set_xlim(-.5, 2.5)
    ax.set_ylim(2.5, -.5)
    ax.set_aspect("equal")
    ax.set_xticks(range(3), CLASSES, fontsize=15)
    ax.set_yticks(range(3), CLASSES, fontsize=15)
    ax.set_xlabel("預測", fontsize=14)
    ax.set_ylabel("實際", fontsize=14)
    ax.grid(False)
    ax.set_title(f"KNN（k={k}）：猜對 {np.trace(cm) / cm.sum():.0%}，猜錯的 {near / wrong:.0%} 只差一級", loc="left", fontsize=14)
    fig.savefig(FIG_DIR / "knn_confusion_slide.png")
    plt.close(fig)
    print(f"猜錯 {wrong} 筆，其中 {near} 筆（{near / wrong:.0%}）只差一級")

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(cv.k, cv["macro-F1"], marker="o", color=COLORS[0], ms=5)
    ax.scatter([k], [cv["macro-F1"].max()], s=120, facecolor="none", edgecolor=COLORS[1], lw=2, zorder=3)
    ax.annotate(f"k = {k}", (k, cv["macro-F1"].max()), xytext=(8, 8), textcoords="offset points")
    ax.set_xlabel("k（鄰居數）")
    ax.set_ylabel("驗證期 macro-F1")
    ax.set_title("KNN 選 k：訓練期內時間序列交叉驗證（2019～2023）", loc="left")
    fig.savefig(FIG_DIR / "knn_k_selection.png")
    plt.close(fig)


if __name__ == "__main__":
    main()
