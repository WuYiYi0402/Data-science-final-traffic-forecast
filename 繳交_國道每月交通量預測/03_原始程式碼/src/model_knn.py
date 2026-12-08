"""
步驟 5：KNN（k 鄰近演算法）分類每個月是「高／中／低」車流

兩種分界方式（分界值都「只用訓練資料」的三等分決定）：
  A. 相對版（主要）：類別依據＝當月延車公里 ÷ 過去 12 個月平均
       → 這個月比最近一年的平常水準高、差不多、還是低。扣掉長期成長趨勢。
       特徵用 REL_FEATURE_COLS（日曆、疫情、上個月與去年同月的相對值）。
  B. 絕對版（對照）：類別依據＝當月延車公里本身
       → 因為車流逐年成長，測試期大多會落在「高」，用來說明為什麼要用相對版。
       特徵用 FEATURE_COLS。

選 k 的方法：在訓練期內做時間序列交叉驗證（驗證 2019～2023 每一年，
永遠用過去預測未來），用 macro-F1 挑 k；三級警戒 3 個月不列入評分。
StandardScaler 包在 Pipeline 裡，只用訓練資料 fit。KNN 靠「距離」找鄰居，
不縮放的話數值大的特徵（例如延車公里，幾十億）會完全蓋過其他特徵，所以一定要縮放。

基準：直接猜「和去年同月同一類」。

輸出：
  - outputs/tables/knn_metrics.csv、knn_cv_scores.csv、knn_predictions.csv、knn_thresholds.csv
  - outputs/figures/knn_confusion.png（兩種版本的混淆矩陣）
  - outputs/figures/knn_k_selection.png（不同 k 的驗證成績）

執行方式（在專案資料夾）：
  .venv/bin/python src/model_knn.py
"""

import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from common import (PROCESSED, TARGET, FEATURE_COLS, REL_FEATURE_COLS, FIG_DIR, TABLE_DIR,
                    COLORS, TEXT, TEXT_2, setup_plot)

CLASSES = ["低", "中", "高"]
K_GRID = [1, 3, 5, 7, 9, 11, 15, 21]
VALID_YEARS = [2019, 2020, 2021, 2022, 2023]
VERSIONS = {
    # 名稱: (分類依據欄位, 特徵欄位)
    "相對版（和過去 12 個月平均比）": ("rel_ratio", REL_FEATURE_COLS),
    "絕對版（延車公里本身）": (TARGET, FEATURE_COLS),
}


def to_class(values, cuts):
    """依兩個分界值把數字分成 低／中／高。"""
    return pd.cut(values, [-np.inf, cuts[0], cuts[1], np.inf], labels=CLASSES).astype(str)


def knn(k):
    return make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=k))


def cv_f1(k, feats, train):
    """時間序列交叉驗證的 macro-F1（排除三級警戒月份）。"""
    y_true, y_pred = [], []
    for vy in VALID_YEARS:
        tr = train[train["year"] < vy]
        va = train[(train["year"] == vy) & (train["covid_lv3_days"] == 0)]
        model = knn(min(k, len(tr))).fit(tr[feats], tr["cls"])
        y_true += list(va["cls"])
        y_pred += list(model.predict(va[feats]))
    return f1_score(y_true, y_pred, average="macro", labels=CLASSES)


def main():
    plt = setup_plot()
    df = pd.read_csv(PROCESSED / "features.csv")

    metric_rows, cv_rows, thr_rows = [], [], []
    confusions = {}
    pred_out = df.loc[df["split"] == "test", ["ym", TARGET, "rel_ratio"]].reset_index(drop=True)

    for name, (basis, feats) in VERSIONS.items():
        d = df.copy()
        train_mask = d["split"] == "train"
        # 1) 分界值：只用訓練資料的 1/3、2/3 分位數
        cuts = d.loc[train_mask, basis].quantile([1 / 3, 2 / 3]).values
        d["cls"] = to_class(d[basis], cuts)
        d.loc[d[basis].isna(), "cls"] = np.nan
        d["cls_lag12"] = d["cls"].shift(12)  # 基準：去年同月的類別
        train = d[train_mask].reset_index(drop=True)
        test = d[d["split"] == "test"].reset_index(drop=True)
        unit = "（億車公里）" if basis == TARGET else "（倍）"
        show = cuts / 1e8 if basis == TARGET else cuts
        thr_rows.append({"版本": name, "低/中 分界": show[0], "中/高 分界": show[1], "單位": unit})

        # 2) 用交叉驗證挑 k
        scores = {k: cv_f1(k, feats, train) for k in K_GRID}
        best_k = max(K_GRID, key=lambda k: (round(scores[k], 6), -k))  # 同分時選小的 k
        cv_rows += [{"版本": name, "k": k, "驗證 macro-F1": s} for k, s in scores.items()]

        # 3) 用全部訓練資料訓練，預測測試期
        model = knn(best_k).fit(train[feats], train["cls"])
        test["pred"] = model.predict(test[feats])
        pred_out[f"{name}_實際"] = test["cls"]
        pred_out[f"{name}_KNN"] = test["pred"]

        for method, col in ((f"KNN（k={best_k}）", "pred"), ("基準：去年同月的類別", "cls_lag12")):
            metric_rows.append({
                "版本": name, "方法": method,
                "驗證 macro-F1": scores[best_k] if col == "pred" else np.nan,
                "測試 正確率": accuracy_score(test["cls"], test[col]),
                "測試 macro-F1": f1_score(test["cls"], test[col], average="macro", labels=CLASSES),
                "測試期各類月數": "/".join(f"{c}{(test['cls'] == c).sum()}" for c in CLASSES),
            })
        confusions[name] = (confusion_matrix(test["cls"], test["pred"], labels=CLASSES), best_k)

    metrics = pd.DataFrame(metric_rows)
    pd.set_option("display.width", 200)
    print("=== 分界值（只用訓練資料決定） ===")
    print(pd.DataFrame(thr_rows).round(4).to_string(index=False))
    print("\n=== 成績（正確率、macro-F1 越接近 1 越好；隨便猜約 0.33） ===")
    print(metrics.round(3).to_string(index=False))
    for name, (cm, k) in confusions.items():
        print(f"\n{name} 混淆矩陣（列＝實際、欄＝預測，順序 低/中/高）：\n{cm}")

    metrics.to_csv(TABLE_DIR / "knn_metrics.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(cv_rows).to_csv(TABLE_DIR / "knn_cv_scores.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(thr_rows).to_csv(TABLE_DIR / "knn_thresholds.csv", index=False, encoding="utf-8-sig")
    pred_out.to_csv(TABLE_DIR / "knn_predictions.csv", index=False, encoding="utf-8-sig")

    # ---------- 圖 1：混淆矩陣（單一藍色，由淺到深＝月數少到多） ----------
    cmap = LinearSegmentedColormap.from_list("blue", ["#f4f8fe", "#9dc8f7", "#257de0", "#0e3d7e"])
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6))
    vmax = max(cm.max() for cm, _ in confusions.values())
    for ax, (name, (cm, k)) in zip(axes, confusions.items()):
        ax.imshow(cm, cmap=cmap, vmin=0, vmax=vmax)
        ax.grid(False)
        for i in range(3):
            for j in range(3):
                ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=14,
                        color="white" if cm[i, j] > vmax * 0.55 else TEXT)
        ax.set_xticks(range(3), CLASSES)
        ax.set_yticks(range(3), CLASSES)
        ax.set_xlabel("KNN 預測")
        ax.set_ylabel("實際類別")
        acc = np.trace(cm) / cm.sum()
        ax.set_title(f"{name}\nk={k}，測試期正確率 {acc:.0%}", loc="left", fontsize=11)
        for s in ax.spines.values():
            s.set_visible(False)
    fig.suptitle("KNN 分類高／中／低車流：測試期（113～114 年，24 個月）混淆矩陣",
                 x=0.02, ha="left", fontsize=12)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "knn_confusion.png")
    plt.close(fig)

    # ---------- 圖 2：k 值選擇 ----------
    cv = pd.DataFrame(cv_rows)
    fig, ax = plt.subplots(figsize=(7, 4))
    for color, (name, g) in zip(COLORS, cv.groupby("版本", sort=False)):
        ax.plot(g["k"], g["驗證 macro-F1"], color=color, marker="o", markersize=7,
                markeredgecolor="white", markeredgewidth=1.5, label=name)
        best = g.loc[g["驗證 macro-F1"].idxmax()]
        ax.annotate(f"選 k={int(best['k'])}", (best["k"], best["驗證 macro-F1"]),
                    xytext=(0, 10), textcoords="offset points", ha="center", fontsize=9, color=TEXT_2)
    ax.axhline(1 / 3, color=TEXT_2, linewidth=0.8, linestyle=":")
    ax.text(K_GRID[-1], 1 / 3 + 0.01, "隨便猜 ≈ 0.33", ha="right", fontsize=8.5, color=TEXT_2)
    ax.set_ylim(top=cv["驗證 macro-F1"].max() + 0.06)  # 上方留空間給「選 k」標註
    ax.set_xticks(K_GRID)
    ax.set_xlabel("k（找幾個最近的鄰居）")
    ax.set_ylabel("驗證期 macro-F1")
    ax.set_title("用時間序列交叉驗證選 k", loc="left", fontsize=12)
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(0, -0.16), ncol=2)
    fig.savefig(FIG_DIR / "knn_k_selection.png")
    plt.close(fig)
    print("\n已輸出 outputs/figures/knn_confusion.png、knn_k_selection.png 與 outputs/tables/knn_*.csv")


if __name__ == "__main__":
    main()
