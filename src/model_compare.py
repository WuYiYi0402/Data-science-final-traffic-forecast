"""
步驟 4b：比較多種迴歸模型，找出最適合預測每月延車公里的模型

為什麼要這支程式：
  想知道除了線性迴歸以外，KNN 迴歸、隨機森林（RF）、梯度提升（GB）等模型會不會更準。

公平比較的規則（很重要）：
  1. 只用「訓練期」挑模型和參數，挑完才看測試期成績。
     如果看測試成績挑模型，等於偷看答案，測試成績會變得過度樂觀。
  2. 挑模型用「時間序列交叉驗證」：
       用 2015～2018 訓練 → 驗證 2019
       用 2015～2019 訓練 → 驗證 2020
       …一直到 用 2015～2022 訓練 → 驗證 2023
     永遠用過去預測未來，不打散。
     驗證評分時排除三級警戒的 3 個月：在那之前從沒發生過，任何模型都不可能預測到。
  3. StandardScaler 包在 Pipeline 裡，每次都只用當次的訓練資料 fit。

兩種預測方式：
  A. 直接預測：直接預測延車公里。
  B. 相對預測：預測「這個月 ÷ 過去 12 個月平均」的比值，再乘回去。
     好處：扣掉長期成長趨勢。樹模型（RF、GB）不會外推，
     遇到比訓練期都高的數字會猜不上去，改成比值就沒這個問題。
     「過去 12 個月平均」只用到上個月為止的資料，預測當下就知道，不偷看答案。

輸出：
  - outputs/tables/model_comparison.csv
  - outputs/tables/model_comparison_predictions.csv
  - outputs/figures/model_comparison_mae.png（MAE 比較）
  - outputs/figures/model_comparison_mape.png（誤差率 MAPE 比較）
  - outputs/figures/model_overfit.png（訓練期 vs 驗證期誤差率：看有沒有過度配適）
  - outputs/figures/model_best_test.png（測試期實際 vs 選出的模型）

為什麼隨機森林（RF）、梯度提升（GB）在這份資料不適合（程式會算出下面的證據）：
  1. 過度配適：訓練期自己預測自己誤差率不到 1%，換到沒看過的年份（驗證期）就變成約 3%。
     訓練資料只有約 100 個月，幾百棵樹足夠把每個月的雜訊都背下來。
  2. 不會延續趨勢：樹模型的預測是「過去相似月份的平均」，車流逐年成長時會一直猜太低
     （看「驗證平均偏差」欄，負得越多代表越常低估）。

執行方式（在專案資料夾）：
  .venv/bin/python src/model_compare.py
"""

import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import ParameterGrid
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from common import (PROCESSED, TARGET, FEATURE_COLS, REL_FEATURE_COLS, FIG_DIR, TABLE_DIR,
                    COLORS, TEXT_2, setup_plot)

warnings.filterwarnings("ignore", category=UserWarning)
UNIT = 1e8
SEED = 42
VALID_YEARS = [2019, 2020, 2021, 2022, 2023]  # 交叉驗證：每次驗證一整年

# B. 相對預測用的特徵：日曆、疫情，加上「上個月、去年同月 ÷ 過去 12 個月平均」（定義在 common.py）
REL_FEATURES = REL_FEATURE_COLS

# 每種模型要試的參數（刻意只給少數幾組，避免在 108 筆資料上過度調參）
MODELS = {
    "線性迴歸": (lambda p: LinearRegression(), [{}]),
    "Ridge 迴歸": (lambda p: Ridge(alpha=p["alpha"]), [{"alpha": a} for a in (0.1, 1, 10, 100)]),
    "KNN 迴歸": (lambda p: KNeighborsRegressor(n_neighbors=p["k"], weights="distance"),
                 [{"k": k} for k in (3, 5, 7, 9, 11, 15)]),
    "隨機森林": (lambda p: RandomForestRegressor(n_estimators=500, min_samples_leaf=p["leaf"],
                                                random_state=SEED, n_jobs=-1),
                 [{"leaf": l} for l in (1, 3, 5)]),
    "梯度提升": (lambda p: GradientBoostingRegressor(n_estimators=300, learning_rate=0.05,
                                                    max_depth=p["depth"], subsample=0.8,
                                                    random_state=SEED),
                 [{"depth": d} for d in (2, 3)]),
}


def prepare():
    df = pd.read_csv(PROCESSED / "features.csv")  # roll12、lag1_rel、lag12_rel、rel_ratio 在 build_features.py 算好了
    df["rel_target"] = df["rel_ratio"]
    df["date"] = pd.to_datetime(df["ym"])
    return df


def fit_predict(make_model, params, mode, train, test):
    """訓練一個模型並預測。mode='直接' 或 '相對'。"""
    pipe = make_pipeline(StandardScaler(), make_model(params))
    if mode == "直接":
        pipe.fit(train[FEATURE_COLS], train[TARGET])
        return pipe.predict(test[FEATURE_COLS])
    pipe.fit(train[REL_FEATURES], train["rel_target"])
    return pipe.predict(test[REL_FEATURES]) * test["roll12"].values  # 比值乘回過去 12 個月平均


def cv_scores(make_model, params, mode, train_all):
    """
    時間序列交叉驗證（排除三級警戒月份），回傳：
      mae  ：驗證期平均絕對誤差（挑模型用）
      mape ：驗證期平均誤差率（%）
      bias ：驗證期平均偏差 = 預測 − 實際（負的代表模型習慣「猜太低」）
    """
    ys, ps = [], []
    for vy in VALID_YEARS:
        tr = train_all[train_all["date"].dt.year < vy]
        va = train_all[train_all["date"].dt.year == vy]
        pred = fit_predict(make_model, params, mode, tr, va)
        keep = (va["covid_lv3_days"] == 0).values
        ys.append(va[TARGET].values[keep])
        ps.append(pred[keep])
    y, p = np.concatenate(ys), np.concatenate(ps)
    return {"mae": np.abs(y - p).mean(), "mape": np.mean(np.abs(y - p) / y) * 100, "bias": np.mean(p - y)}


def train_mape(make_model, params, mode, train_all):
    """
    用全部訓練資料訓練後，「預測訓練資料自己」的誤差率（排除三級警戒月份）。
    這個數字和驗證期誤差率差越多，代表模型把訓練資料背得越熟、但換成沒看過的年份就不準（過度配適）。
    """
    fit_on = train_all[train_all["covid_lv3_days"] == 0]
    pred = fit_predict(make_model, params, mode, train_all, fit_on)
    y = fit_on[TARGET].values
    return np.mean(np.abs(y - pred) / y) * 100


def scores(y, p):
    return {"MAE(億)": mean_absolute_error(y, p) / UNIT,
            "RMSE(億)": np.sqrt(mean_squared_error(y, p)) / UNIT,
            "R²": r2_score(y, p),
            "MAPE(%)": np.mean(np.abs((y - p) / y)) * 100}


def main():
    plt = setup_plot()
    df = prepare()
    train = df[df["split"] == "train"].reset_index(drop=True)
    test = df[df["split"] == "test"].reset_index(drop=True)
    assert train[REL_FEATURES + ["roll12"]].notna().all().all()

    # ---------- 基準 ----------
    va_all = train[train["date"].dt.year.isin(VALID_YEARS) & (train["covid_lv3_days"] == 0)]
    tr_all = train[train["covid_lv3_days"] == 0]
    rows = [{"模型": "基準：去年同月", "預測方式": "-", "參數": "-",
             "訓練MAPE(%)": np.mean(np.abs(tr_all[TARGET] - tr_all["lag12_vkm"]) / tr_all[TARGET]) * 100,
             "驗證MAE(億)": np.abs(va_all[TARGET] - va_all["lag12_vkm"]).mean() / UNIT,
             "驗證MAPE(%)": np.mean(np.abs(va_all[TARGET] - va_all["lag12_vkm"]) / va_all[TARGET]) * 100,
             "驗證平均偏差(億)": (va_all["lag12_vkm"] - va_all[TARGET]).mean() / UNIT,
             **{f"測試{k}": v for k, v in scores(test[TARGET], test["lag12_vkm"]).items()}}]
    preds = test[["ym", TARGET, "lag12_vkm"]].rename(columns={"lag12_vkm": "基準：去年同月"})

    # ---------- 每個模型 × 兩種預測方式：用交叉驗證挑參數，再看測試 ----------
    for name, (make_model, grid) in MODELS.items():
        for mode in ("直接", "相對"):
            cv = [cv_scores(make_model, p, mode, train) for p in grid]
            i_best = int(np.argmin([c["mae"] for c in cv]))  # 用驗證 MAE 挑參數
            best, s = grid[i_best], cv[i_best]
            pred = fit_predict(make_model, best, mode, train, test)  # 用全部訓練資料重新訓練
            label = f"{name}（{mode}）"
            preds[label] = pred
            rows.append({"模型": name, "預測方式": mode, "參數": str(best) if best else "-",
                         "訓練MAPE(%)": train_mape(make_model, best, mode, train),
                         "驗證MAE(億)": s["mae"] / UNIT, "驗證MAPE(%)": s["mape"],
                         "驗證平均偏差(億)": s["bias"] / UNIT,
                         **{f"測試{k}": v for k, v in scores(test[TARGET], pred).items()}})
            print(f"  完成 {label}：參數 {best}，驗證 MAE {s['mae'] / UNIT:.3f} 億、誤差率 {s['mape']:.2f}%")

    table = pd.DataFrame(rows).sort_values("驗證MAE(億)").reset_index(drop=True)
    base_test = table.loc[table["模型"] == "基準：去年同月", "測試MAE(億)"].iloc[0]
    table["比基準進步(%)"] = (1 - table["測試MAE(億)"] / base_test) * 100
    table.to_csv(TABLE_DIR / "model_comparison.csv", index=False, encoding="utf-8-sig")
    preds.to_csv(TABLE_DIR / "model_comparison_predictions.csv", index=False, encoding="utf-8-sig")

    pd.set_option("display.width", 200)
    print("\n=== 模型比較（依「驗證 MAE」排序：這是挑模型的依據；測試欄位只是最後報告用） ===")
    print(table.round(3).to_string(index=False))
    winner = table[table["模型"] != "基準：去年同月"].iloc[0]
    print(f"\n依驗證成績選出：{winner['模型']}（{winner['預測方式']}），"
          f"測試 MAE {winner['測試MAE(億)']:.3f} 億、MAPE {winner['測試MAPE(%)']:.2f}%")

    # ---------- 圖：驗證 MAE 與測試 MAE 並排（同一個單位，同一個軸） ----------
    t = table.iloc[::-1]
    labels = [m if p == "-" else f"{m}（{p}）" for m, p in zip(t["模型"], t["預測方式"])]
    y = np.arange(len(t))
    fig, ax = plt.subplots(figsize=(8, 6.5))
    ax.barh(y + 0.2, t["驗證MAE(億)"], height=0.38, color=COLORS[0], label="驗證期 MAE（挑模型用）")
    ax.barh(y - 0.2, t["測試MAE(億)"], height=0.38, color=COLORS[1], label="測試期 MAE（113～114 年）")
    for yy, v in zip(y - 0.2, t["測試MAE(億)"]):
        ax.text(v + 0.01, yy, f"{v:.2f}", va="center", fontsize=8, color=TEXT_2)
    ax.set_yticks(y, labels)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("平均絕對誤差 MAE（億車公里，越小越好）")
    ax.set_title("各模型預測誤差比較", loc="left", fontsize=12)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    fig.savefig(FIG_DIR / "model_comparison_mae.png")
    plt.close(fig)

    # ---------- 圖：誤差率（MAPE）版，驗證期與測試期並排（做得寬一點，放簡報才看得清楚） ----------
    fig, ax = plt.subplots(figsize=(10, 5.8))
    ax.barh(y + 0.2, t["驗證MAPE(%)"], height=0.38, color=COLORS[0], label="驗證期誤差率（挑模型用）")
    ax.barh(y - 0.2, t["測試MAPE(%)"], height=0.38, color=COLORS[1], label="測試期誤差率（113～114 年）")
    for yy, v in zip(y + 0.2, t["驗證MAPE(%)"]):
        ax.text(v + 0.03, yy, f"{v:.2f}%", va="center", fontsize=10, color=TEXT_2)
    for yy, v in zip(y - 0.2, t["測試MAPE(%)"]):
        ax.text(v + 0.03, yy, f"{v:.2f}%", va="center", fontsize=10, color=TEXT_2)
    ax.set_yticks(y, labels, fontsize=11)
    ax.grid(axis="y", visible=False)
    ax.set_xlim(right=max(t["驗證MAPE(%)"].max(), t["測試MAPE(%)"].max()) * 1.18)
    ax.set_xlabel("平均誤差率 MAPE（%，越小越好）")
    ax.set_title("各模型誤差率比較（依驗證期排序，最上面最好）", loc="left", fontsize=12)
    ax.legend(loc="upper left", bbox_to_anchor=(0, -0.09), frameon=False, fontsize=9, ncol=2)  # 圖例放圖下方，不擋長條
    fig.savefig(FIG_DIR / "model_comparison_mape.png")
    plt.close(fig)

    # ---------- 圖：過度配適——訓練期 vs 驗證期誤差率（直接預測的 5 種模型） ----------
    d5 = table[table["預測方式"] == "直接"].set_index("模型").loc[list(MODELS)]
    x = np.arange(len(d5))
    fig, ax = plt.subplots(figsize=(8.5, 4.3))
    ax.bar(x - 0.2, d5["訓練MAPE(%)"], width=0.38, color=COLORS[2], label="訓練期（看過的資料）")
    ax.bar(x + 0.2, d5["驗證MAPE(%)"], width=0.38, color=COLORS[0], label="驗證期（沒看過的年份）")
    for xx, a, b in zip(x, d5["訓練MAPE(%)"], d5["驗證MAPE(%)"]):
        ax.text(xx - 0.2, a + 0.05, f"{a:.2f}%", ha="center", fontsize=8.5, color=TEXT_2)
        ax.text(xx + 0.2, b + 0.05, f"{b:.2f}%", ha="center", fontsize=8.5, color=TEXT_2)
    ax.set_xticks(x, list(d5.index))
    ax.grid(axis="x", visible=False)
    ax.set_ylim(0, d5["驗證MAPE(%)"].max() * 1.25)
    ax.set_ylabel("平均誤差率 MAPE（%）")
    ax.set_title("訓練期很準、換年份就不準＝過度配適", loc="left", fontsize=12)
    ax.legend(loc="upper left", frameon=False, fontsize=9, ncol=2)
    fig.savefig(FIG_DIR / "model_overfit.png")
    plt.close(fig)

    # ---------- 圖：測試期放大，選出的模型 vs 實際 vs 基準 ----------
    best_label = f"{winner['模型']}（{winner['預測方式']}）"
    d = pd.to_datetime(preds["ym"])
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.plot(d, preds[TARGET] / UNIT, color=COLORS[0], marker="o", markersize=6,
            markeredgecolor="white", markeredgewidth=1.2, label="實際值")
    ax.plot(d, preds[best_label] / UNIT, color=COLORS[1], marker="o", markersize=6,
            markeredgecolor="white", markeredgewidth=1.2, label=f"{best_label}預測")
    ax.plot(d, preds["基準：去年同月"] / UNIT, color=COLORS[2], ls="--", lw=1.6, label="基準：去年同月")
    err = (preds[best_label] - preds[TARGET]).abs()
    w = err.idxmax()  # 誤差最大的月份標出來
    ax.annotate(f"{preds.loc[w, 'ym']}\n誤差 {err[w] / UNIT:.1f} 億", (d[w], preds.loc[w, TARGET] / UNIT),
                xytext=(0, -42), textcoords="offset points", ha="center", fontsize=9, color=TEXT_2,
                arrowprops=dict(arrowstyle="-", color=TEXT_2, lw=0.8))
    ax.set_ylim(bottom=min(preds[TARGET].min(), preds["基準：去年同月"].min()) / UNIT - 0.8)
    ax.set_ylabel("延車公里（億車公里）")
    ax.set_title("測試期（113～114 年）：實際值與預測", loc="left", fontsize=12)
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(0, -0.12), ncol=3)
    fig.savefig(FIG_DIR / "model_best_test.png")
    plt.close(fig)
    print(f"\n已輸出 outputs/tables/model_comparison.csv、outputs/figures/model_comparison_mae.png、"
          f"model_comparison_mape.png、model_overfit.png、model_best_test.png")


if __name__ == "__main__":
    main()
