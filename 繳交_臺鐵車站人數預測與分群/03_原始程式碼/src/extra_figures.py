"""
步驟 6c：補充圖（對應課本第 13、15 章）

  1. 相關係數熱力圖（課本 13-1-3）：迴歸特徵兩兩之間、以及和目標的相關係數（只用訓練資料）。
  2. 特徵縮放比較（課本 13-2）：同樣的 KNN 特徵「不縮放／最小最大值縮放／標準化」長什麼樣子，
     以及 KNN 在模擬考（驗證期 2019～2023）的 macro-F1，說明為什麼選標準化（StandardScaler）。
  3. 殘差圖（課本 15-3-4）：脊迴歸測試期每一站每一個月的「實際 − 預測」，看誤差有沒有偏一邊、哪些站特別不準。

輸入：data/processed/features_taichung.csv（透過 common.load_model_table）、outputs/tables/regression_predictions.csv
輸出：outputs/figures/corr_heatmap.png（報告）、corr_heatmap_slide.png（簡報，只留重點特徵）、model_comparison_slide.png、knn_k_selection_slide.png（簡報版）、scaling_compare.png、regression_residuals.png
      outputs/tables/scaling_compare.csv、regression_residuals_summary.csv、ridge_vs_linear_coef.csv（線性迴歸 vs 脊迴歸係數穩定度）
執行方式：python src/extra_figures.py（要先跑 model_regression.py）
"""
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import f1_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import MinMaxScaler, StandardScaler

from model_regression import VALID_YEARS as REG_VALID_YEARS, pick_alpha

import model_knn as mk
from common import COLORS, FIG_DIR, REG_FEATURES, TABLE_DIR, TEXT_2, load_model_table, setup_plot

# 圖上用的中文名稱
ZH = {"log_entries": "當月進站人數（目標）", "log_lag1_entries": "上個月進站人數", "log_lag12_entries": "去年同月進站人數",
      "holiday_days": "當月放假天數", "holiday_days_lag12": "去年同月放假天數",
      "spring_days": "當月春節天數", "spring_days_lag12": "去年同月春節天數", "days_in_month": "當月天數",
      "covid_lv3_days": "當月三級警戒天數", "covid_lv3_days_lag1": "上月三級警戒天數", "covid_lv3_days_lag12": "去年同月三級警戒天數",
      "month": "月份", "rel_lag1": "上個月相對值", "rel_lag12": "去年同月相對值"}
# 簡報版熱力圖用的短名稱
ZH_SHORT = {"log_entries": "當月人數（目標）", "log_lag1_entries": "上個月人數", "log_lag12_entries": "去年同月人數",
            "holiday_days": "放假天數", "spring_days": "春節天數", "days_in_month": "當月天數", "covid_lv3_days": "三級警戒天數"}


def corr_heatmap(plt, train, cols=None, out="corr_heatmap.png", size=(8.2, 7.2), font=(11, 9.5), short=False):
    """圖 1：相關係數熱力圖。藍＝正相關、紅＝負相關、白＝幾乎無關（顏色以 0 為中心）。
    報告用全部特徵；簡報用 short=True，只留 7 個重點、字放大，投影時才看得清楚。"""
    cols = cols or ["log_entries"] + REG_FEATURES
    c = train[cols].corr()
    fig, ax = plt.subplots(figsize=size)
    im = ax.imshow(c.values, cmap="RdBu", vmin=-1, vmax=1)
    names = [ZH_SHORT.get(x, ZH[x]) if short else ZH[x] for x in cols]
    ax.set_xticks(range(len(cols)), names, rotation=45 if short else 50, ha="right", fontsize=font[0])
    ax.set_yticks(range(len(cols)), names, fontsize=font[0])
    ax.grid(False)
    for i in range(len(cols)):
        for j in range(len(cols)):
            v = c.values[i, j]
            ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=font[1],
                    fontweight="bold" if short else "normal",
                    color="white" if abs(v) > 0.6 else "#191919")
    ax.set_title("特徵之間的相關係數（訓練資料 2015～2023" + ("）" if short else "，人數都取 log）"),
                 loc="left", fontsize=font[0] + 2 if short else None)
    cb = fig.colorbar(im, ax=ax, shrink=0.75)
    if not short:
        cb.set_label("相關係數（−1～1）")
    fig.savefig(FIG_DIR / out)
    plt.close(fig)
    return c


def scaling_compare(plt):
    """圖 2：KNN 特徵三種縮放方式的比較，並算 KNN 模擬考成績。"""
    f = mk.add_rel(load_model_table())
    f = f[(f.split != "drop") & f[["rel", "rel_lag1", "rel_lag12"]].notna().all(axis=1)].copy()
    train = f[f.split == "train"].copy()
    cuts = train.rel.quantile([1 / 3, 2 / 3]).values          # 分界值只用訓練資料（和 model_knn.py 相同）
    train["cls"] = mk.to_class(train.rel, cuts)

    # KNN（k=5，和 model_knn.py 選出的相同）在三種縮放下的模擬考 macro-F1
    ways = {"不縮放": None, "最小最大值縮放": MinMaxScaler, "標準化（StandardScaler）": StandardScaler}
    score = {}
    for name, S in ways.items():
        yt, yp = [], []
        for vy in mk.VALID_YEARS:
            tr, va = train[train.year < vy], train[(train.year == vy) & (train.covid_lv3_days == 0)]
            m = make_pipeline(S(), KNeighborsClassifier(5)) if S else KNeighborsClassifier(5)
            yt += list(va.cls)
            yp += list(m.fit(tr[mk.FEATS], tr.cls).predict(va[mk.FEATS]))
        score[name] = f1_score(yt, yp, average="macro", labels=mk.CLASSES)
    pd.Series(score, name="KNN 驗證期 macro-F1").round(3).to_csv(TABLE_DIR / "scaling_compare.csv", encoding="utf-8-sig")

    # 畫 5 個代表特徵，看縮放前後的範圍
    show = ["month", "days_in_month", "holiday_days", "rel_lag1", "covid_lv3_days"]
    X = train[show]
    data = {"不縮放": X.values,
            "最小最大值縮放": MinMaxScaler().fit_transform(X),
            "標準化（StandardScaler）": StandardScaler().fit_transform(X)}
    fig, axes = plt.subplots(1, 3, figsize=(11, 4.4), sharey=True)
    for ax, (name, v), color in zip(axes, data.items(), [TEXT_2, COLORS[1], COLORS[0]]):
        ax.boxplot(v, orientation="horizontal", widths=0.55, showfliers=True,
                   flierprops={"marker": "o", "markersize": 2.5, "markerfacecolor": color, "markeredgecolor": "none", "alpha": 0.5},
                   boxprops={"color": color}, whiskerprops={"color": color}, capprops={"color": color},
                   medianprops={"color": color, "linewidth": 2.5})
        ax.set_yticks(range(1, len(show) + 1), [ZH[x] for x in show], fontsize=12)
        ax.set_title(f"{name}\nKNN 模擬考分數 {score[name]:.2f}", loc="left", fontsize=13, fontweight="bold")
        ax.grid(axis="y", visible=False)
    axes[0].invert_yaxis()
    axes[0].set_xlabel("原本的單位（月、天、倍）")
    axes[1].set_xlabel("全部壓到 0～1")
    axes[2].set_xlabel("平均 0、標準差 1")
    fig.suptitle("特徵縮放：不縮放時大數字說了算；最小最大值把一般月份擠在一起；標準化最好", x=0.01, ha="left", fontsize=13)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "scaling_compare.png")
    plt.close(fig)
    return score


def residual_plot(plt):
    """圖 3：殘差圖。殘差％＝（實際 − 預測）÷ 實際；越靠近 0 越準，平均分布在 0 上下代表沒有偏一邊。"""
    p = pd.read_csv(TABLE_DIR / "regression_predictions.csv")
    pred = p["脊迴歸"]
    p["res_pct"] = (p.entries - pred) / p.entries * 100
    p["pred"] = pred
    fig, ax = plt.subplots(figsize=(10, 5.2))
    ax.axhspan(-10, 10, color="#e3ecf5", zorder=0, label="±10% 以內")
    ax.axhline(0, color=TEXT_2, linewidth=1)
    # 媽祖遶境經過的海線站，在 4 月（遶境當月）和 5 月（下一個月）特別不準：
    # 4 月人數暴增模型猜不到；5 月模型參考「上個月」暴增的人數，又猜太多
    matsu = p.sta_name.isin(["大甲", "臺中港", "日南", "追分"]) & p.month.isin([4, 5])
    tc = p.sta_name == "臺中"
    LO, HI = -130, 100                                           # 縱軸範圍；超出的點畫在邊上並標出數值
    yv = p.res_pct.clip(LO + 4, HI - 4)
    ax.scatter(p.pred[~matsu & ~tc], yv[~matsu & ~tc], s=14, color="#9aa5b1", alpha=0.6, label="其他站・其他月份", edgecolors="none")
    ax.scatter(p.pred[tc], yv[tc], s=26, color=COLORS[0], label="臺中站", edgecolors="white", linewidths=0.6)
    ax.scatter(p.pred[matsu], yv[matsu], s=34, color=COLORS[1], label="海線 4 站的 4、5 月（媽祖遶境）",
               edgecolors="white", linewidths=0.6)
    for _, r in p[(p.res_pct < LO) | (p.res_pct > HI)].iterrows():   # 超出圖外的點
        ax.annotate(f"{r.sta_name} {r.year}/{r.month}：{r.res_pct:+.0f}%（超出圖外）", (r.pred, yv[_]),
                    xytext=(8, 6), textcoords="offset points", fontsize=9, color=COLORS[1])
    ax.set_xscale("log")
    ax.set_xlabel("脊迴歸預測的當月進站人數（對數刻度）")
    ax.set_ylabel("殘差（實際 − 預測）÷ 實際（%）")
    within = (p.res_pct.abs() <= 10).mean()
    top10 = int(matsu[p.res_pct.abs().nlargest(10).index].sum())   # 最大的 10 個誤差裡，有幾個是媽祖遶境的月份
    ax.set_title(f"殘差圖（測試期 23 站 × 35 個月）：{within:.0%} 的點在 ±10% 內；最大的 10 個誤差有 {top10} 個在媽祖遶境的 4、5 月",
                 loc="left")
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.13), ncol=4)
    ax.set_ylim(LO, HI)
    fig.savefig(FIG_DIR / "regression_residuals.png")
    plt.close(fig)

    # 摘要表：整體和各站的平均殘差（看有沒有偏一邊）
    s = p.groupby("sta_name").res_pct.agg(平均殘差="mean", 平均絕對殘差=lambda x: x.abs().mean()).round(1)
    s.loc["全部"] = [p.res_pct.mean().round(1), p.res_pct.abs().mean().round(1)]
    s.to_csv(TABLE_DIR / "regression_residuals_summary.csv", encoding="utf-8-sig")
    return within, p.res_pct.mean(), top10


def coef_stability(train):
    """表：為什麼選脊迴歸而不是線性迴歸？兩者誤差幾乎一樣，所以看「係數穩不穩」。
    模擬考每一年都重新訓練一次，看「上個月」「去年同月」兩個係數跳動多少（標準差越小越穩）。"""
    alpha, _ = pick_alpha(train)
    pick = ["log_lag1_entries", "log_lag12_entries"]
    rows = []
    for name, M in [("線性迴歸（課本）", LinearRegression()), (f"脊迴歸（alpha={alpha:g}）", Ridge(alpha=alpha))]:
        cs = []
        for vy in REG_VALID_YEARS:
            t = train[train.year < vy]
            m = make_pipeline(StandardScaler(), M).fit(t[REG_FEATURES], t.log_entries)
            cs.append([m[-1].coef_[REG_FEATURES.index(c)] for c in pick])
        cs = np.array(cs)
        for k, c in enumerate(pick):
            rows.append({"模型": name, "係數": ZH[c], "最小": cs[:, k].min(), "最大": cs[:, k].max(), "標準差": cs[:, k].std()})
    out = pd.DataFrame(rows).round(3)
    out.to_csv(TABLE_DIR / "ridge_vs_linear_coef.csv", index=False, encoding="utf-8-sig")
    return out


def slide_charts(plt):
    """簡報版圖（字放大、只留重點）：5 種迴歸模型比較、KNN 選 k。直接讀結果表，不重跑模型。"""
    # 圖 A：訓練期 vs 驗證期——兩條差越多＝越會背答案
    mc = pd.read_csv(TABLE_DIR / "model_comparison.csv", index_col=0).drop(index="基準：跟去年同月一樣")
    order = ["脊迴歸", "線性迴歸", "梯度提升", "隨機森林", "KNN 迴歸"]          # 由上到下
    note = {"脊迴歸": "最穩、最準", "線性迴歸": "和脊迴歸差不多", "梯度提升": "背答案", "隨機森林": "背答案", "KNN 迴歸": "誤差最大"}
    mc = mc.loc[order[::-1]]
    fig, ax = plt.subplots(figsize=(8.4, 4.5))
    yy = np.arange(len(mc)); h = 0.38
    ax.barh(yy + h / 2, mc["訓練期 MAPE（%）"], height=h - 0.04, color=COLORS[0], label="背過的資料（訓練期）")
    ax.barh(yy - h / 2, mc["驗證期 MAPE（%）"], height=h - 0.04, color=COLORS[1], label="沒看過的年份（模擬考）")
    for y, name in zip(yy, mc.index):
        v = mc.loc[name].max()
        ax.text(v + 0.4, y, note[name], va="center", fontsize=15, fontweight="bold",
                color=COLORS[1] if note[name] == "背答案" else "#191919")
    ax.set_yticks(yy, mc.index, fontsize=16)
    ax.set_xlabel("誤差率（%），越短越準", fontsize=14)
    ax.tick_params(axis="x", labelsize=12)
    ax.set_xlim(0, mc.values.max() * 1.45)
    ax.legend(loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=2, fontsize=14, frameon=False)   # 圖例放上面，不擋長條
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "model_comparison_slide.png")
    plt.close(fig)

    # 圖 B：KNN 選 k
    cv = pd.read_csv(TABLE_DIR / "knn_cv_scores.csv")
    best = cv.loc[cv["macro-F1"].idxmax()]
    fig, ax = plt.subplots(figsize=(9.6, 3.6))   # 扁長，填滿簡報右側空間
    ax.plot(cv.k, cv["macro-F1"], marker="o", color=COLORS[0], ms=6, lw=2.2)
    ax.scatter([best.k], [best["macro-F1"]], s=220, facecolor="none", edgecolor=COLORS[1], lw=3, zorder=3)
    ax.annotate(f"k = {int(best.k)} 最好", (best.k, best["macro-F1"]), xytext=(14, -6), textcoords="offset points",
                fontsize=17, fontweight="bold", color=COLORS[1])
    ax.set_xlabel("k（找幾個最像的例子）", fontsize=14)
    ax.set_ylabel("模擬考分數", fontsize=14)
    ax.tick_params(labelsize=12)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "knn_k_selection_slide.png")
    plt.close(fig)


def main():
    plt = setup_plot()
    f = load_model_table()
    train = f[f.split == "train"]
    c = corr_heatmap(plt, train)
    # 簡報版：只留目標＋6 個重點特徵，字放大
    corr_heatmap(plt, train, cols=list(ZH_SHORT), out="corr_heatmap_slide.png", size=(7.4, 6.6), font=(15, 15), short=True)
    print("和目標的相關係數：", c["log_entries"].drop("log_entries").round(2).to_dict())
    print("上個月 vs 去年同月：", round(c.loc["log_lag1_entries", "log_lag12_entries"], 3))
    print("係數穩定度（模擬考每年重訓）：\n", coef_stability(train).to_string(index=False))
    score = scaling_compare(plt)
    print("KNN 模擬考 macro-F1：", {k: round(v, 3) for k, v in score.items()})
    slide_charts(plt)
    within, bias, top10 = residual_plot(plt)
    print(f"殘差：{within:.1%} 在 ±10% 內；平均殘差 {bias:+.1f}%；最大 10 個誤差有 {top10} 個在媽祖遶境月份")


if __name__ == "__main__":
    main()
