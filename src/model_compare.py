"""
步驟 5b：為什麼選 Ridge 迴歸？—— 和其他 4 種常見迴歸模型比一比

輸入：data/processed/features_taichung.csv（步驟 4，經 common.load_model_table() 讀入）
做法：
  1. 5 種模型用「完全相同」的特徵、目標（log 人數）、切分方式：
       線性迴歸、Ridge 迴歸（脊迴歸）、KNN 迴歸、隨機森林、梯度提升。
     每種都包在 Pipeline 裡（StandardScaler → 模型），縮放只用訓練資料 fit。
  2. 挑模型只看「驗證期」：和 model_regression.py 一樣的時間序列交叉驗證，
     輪流把 2019～2023 年當驗證年，每次只用「更早的年份」訓練（三級警戒月份不評分）。
  3. 另外算「訓練期」誤差（看自己背過的資料準不準）：
     訓練誤差很小、驗證誤差卻大很多 → 過度配適（等於把答案背起來）。
  4. 測試期（2024～2026/11）只當參考，不拿來挑模型（否則等於偷看答案）。
  5. 評分：MAPE（平均差幾 %），換回人數再算；基準是「跟去年同月一樣」。

輸出：
  outputs/tables/model_comparison.csv
  outputs/figures/model_comparison.png（訓練期 vs 驗證期誤差率）

執行方式：python src/model_compare.py
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from common import COLORS, FIG_DIR, REG_FEATURES, TABLE_DIR, TEXT_2, load_model_table, setup_plot
from model_regression import VALID_YEARS, pick_alpha


def mape(y, p):
    """平均差幾 %（人數尺度）。"""
    return float(np.mean(np.abs(p - y) / y) * 100)


def make_models(alpha):
    """5 種模型；樹模型固定 random_state，結果才能重現。"""
    return {
        "線性迴歸": LinearRegression(),
        "Ridge 迴歸": Ridge(alpha=alpha),
        "KNN 迴歸": KNeighborsRegressor(n_neighbors=10),
        "隨機森林": RandomForestRegressor(n_estimators=300, min_samples_leaf=2, random_state=0, n_jobs=-1),
        "梯度提升": GradientBoostingRegressor(n_estimators=300, max_depth=3, random_state=0),
    }


def main():
    plt = setup_plot()
    f = load_model_table()
    train, test = f[f.split == "train"].copy(), f[f.split == "test"].copy()
    alpha, _ = pick_alpha(train)                      # 和 model_regression.py 選出的 alpha 相同

    rows = []
    for name, est in make_models(alpha).items():
        # (1) 驗證期：時間序列交叉驗證
        ys, ps = [], []
        for vy in VALID_YEARS:
            tr, va = train[train.year < vy], train[(train.year == vy) & (train.covid_lv3_days == 0)]
            m = make_pipeline(StandardScaler(), est).fit(tr[REG_FEATURES], tr.log_entries)
            ys += list(va.entries); ps += list(np.exp(m.predict(va[REG_FEATURES])))
        val = mape(np.array(ys), np.array(ps))
        # (2) 訓練期與測試期：用全部訓練資料 fit 一次
        m = make_pipeline(StandardScaler(), est).fit(train[REG_FEATURES], train.log_entries)
        trn = mape(train.entries.values, np.exp(m.predict(train[REG_FEATURES])))
        tst = mape(test.entries.values, np.exp(m.predict(test[REG_FEATURES])))
        rows.append({"模型": name, "訓練期 MAPE（%）": trn, "驗證期 MAPE（%）": val, "測試期 MAPE（%）": tst})

    # 基準：跟去年同月一樣（不用訓練，所以沒有訓練期誤差）
    va_all = train[(train.year.isin(VALID_YEARS)) & (train.covid_lv3_days == 0)]
    rows.append({"模型": "基準：跟去年同月一樣", "訓練期 MAPE（%）": np.nan,
                 "驗證期 MAPE（%）": mape(va_all.entries.values, va_all.lag12_entries.values),
                 "測試期 MAPE（%）": mape(test.entries.values, test.lag12_entries.values)})

    res = pd.DataFrame(rows).set_index("模型")
    res.round(2).to_csv(TABLE_DIR / "model_comparison.csv", encoding="utf-8-sig")
    print(res.round(2).to_string())

    # ---- 圖：訓練期 vs 驗證期誤差率（差距大＝背答案） ----
    r = res.drop(index="基準：跟去年同月一樣").sort_values("驗證期 MAPE（%）", ascending=False)
    base = res.loc["基準：跟去年同月一樣", "驗證期 MAPE（%）"]
    fig, ax = plt.subplots(figsize=(9, 5))
    yy = np.arange(len(r)); h = 0.36
    for k, (col, lab, c) in enumerate([("訓練期 MAPE（%）", "訓練期（背過的資料）", COLORS[0]),
                                       ("驗證期 MAPE（%）", "驗證期（沒看過的年份）", COLORS[1])]):
        pos = yy + (h / 2 if k == 0 else -h / 2)
        ax.barh(pos, r[col], height=h - 0.04, color=c, label=lab)
        for p_, v in zip(pos, r[col]):
            ax.text(v + 0.15, p_, f"{v:.1f}%", va="center", fontsize=10, color=TEXT_2)
    ax.axvline(base, color="#888", ls="--", lw=1.2)
    ax.text(base + 0.3, len(r) / 2 - 0.5, f"基準：\n跟去年同月一樣\n{base:.1f}%", fontsize=10, color=TEXT_2, va="center")
    ax.set_yticks(yy, r.index); ax.set_xlabel("誤差率 MAPE（%），越小越準")
    ax.set_title("5 種迴歸模型：訓練期與驗證期誤差率（臺中 23 站，2019～2023 輪流驗證）", fontsize=12)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, frameon=False)
    ax.set_xlim(0, max(r.max().max(), base) * 1.32)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "model_comparison.png")
    print("已輸出 outputs/tables/model_comparison.csv、outputs/figures/model_comparison.png")


if __name__ == "__main__":
    main()
