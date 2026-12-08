"""
步驟 4：線性迴歸預測每月延車公里，並和「直接用去年同月」的基準比較

輸入：data/processed/features.csv（步驟 3：build_features.py）
輸出：
  - outputs/tables/regression_metrics.csv       各方法的 MAE、RMSE、R²、MAPE
  - outputs/tables/regression_coefficients.csv  標準化係數（哪個特徵影響大）
  - outputs/tables/regression_predictions.csv   每個月的實際值與預測值
  - outputs/figures/regression_timeseries.png   實際 vs 預測（時間折線）
  - outputs/figures/regression_scatter.png      實際 vs 預測（散佈圖）
  - outputs/figures/regression_coefficients.png 標準化係數長條圖

重點：
  1. 依時間切分：訓練 104～112 年、測試 113～114 年（103 年沒有去年同月，不用）。
  2. StandardScaler 只用訓練資料 fit，再拿去轉換測試資料（避免偷看測試資料）。
     用 Pipeline 把「縮放 → 迴歸」包在一起，fit 時自動只用訓練資料。
  3. 預測方式是「往前一個月」：預測某月時，已知上個月和去年同月的實際值。

執行方式（在專案資料夾）：
  .venv/bin/python src/model_regression.py
"""

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from common import (PROCESSED, TARGET, FEATURE_COLS, FIG_DIR, TABLE_DIR,
                    COLORS, TEXT_2, setup_plot)

UNIT = 1e8  # 報表和圖上用「億車公里」，數字比較好讀
COVID_COLS = ["covid_lv3_days", "covid_lv3_days_lag1", "covid_lv3_days_lag12"]


def metrics(y_true, y_pred):
    """回傳 MAE、RMSE、R²、MAPE（單位：億車公里；MAPE 是百分比）。"""
    return {
        "MAE(億)": mean_absolute_error(y_true, y_pred) / UNIT,
        "RMSE(億)": np.sqrt(mean_squared_error(y_true, y_pred)) / UNIT,
        "R²": r2_score(y_true, y_pred),
        "MAPE(%)": np.mean(np.abs((y_true - y_pred) / y_true)) * 100,
    }


def main():
    plt = setup_plot()
    df = pd.read_csv(PROCESSED / "features.csv")
    train = df[df["split"] == "train"].reset_index(drop=True)
    test = df[df["split"] == "test"].reset_index(drop=True)
    print(f"訓練 {len(train)} 個月（{train.ym.iloc[0]}～{train.ym.iloc[-1]}），"
          f"測試 {len(test)} 個月（{test.ym.iloc[0]}～{test.ym.iloc[-1]}）")

    # ---------- 1. 線性迴歸（全部特徵） ----------
    model = make_pipeline(StandardScaler(), LinearRegression())
    model.fit(train[FEATURE_COLS], train[TARGET])  # 縮放器也只看到訓練資料
    train["pred_lr"] = model.predict(train[FEATURE_COLS])
    test["pred_lr"] = model.predict(test[FEATURE_COLS])

    # ---------- 2. 對照：不含疫情標記的線性迴歸 ----------
    no_covid = [c for c in FEATURE_COLS if c not in COVID_COLS]
    model_nc = make_pipeline(StandardScaler(), LinearRegression())
    model_nc.fit(train[no_covid], train[TARGET])
    train["pred_lr_nocovid"] = model_nc.predict(train[no_covid])
    test["pred_lr_nocovid"] = model_nc.predict(test[no_covid])

    # ---------- 3. 基準：不用模型，直接拿去年同月／上個月的值當預測 ----------
    for d in (train, test):
        d["pred_lag12"] = d["lag12_vkm"]
        d["pred_lag1"] = d["lag1_vkm"]

    # ---------- 4. 成績 ----------
    methods = {
        "基準：去年同月": "pred_lag12",
        "基準：上個月": "pred_lag1",
        "線性迴歸（不含疫情標記）": "pred_lr_nocovid",
        "線性迴歸（全部特徵）": "pred_lr",
    }
    rows = []
    for name, col in methods.items():
        for part, d in (("訓練", train), ("測試", test)):
            rows.append({"方法": name, "資料": part, **metrics(d[TARGET], d[col])})
    table = pd.DataFrame(rows)
    table.to_csv(TABLE_DIR / "regression_metrics.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 120)
    print("\n=== 成績（數字越小越好；R² 越接近 1 越好） ===")
    print(table.round(3).to_string(index=False))

    # ---------- 5. 標準化係數：特徵都縮放成平均 0、標準差 1，係數大小可以互相比較 ----------
    lr = model.named_steps["linearregression"]
    coef = pd.DataFrame({"特徵": FEATURE_COLS, "標準化係數(億)": lr.coef_ / UNIT})
    coef = coef.reindex(coef["標準化係數(億)"].abs().sort_values(ascending=False).index)
    coef.to_csv(TABLE_DIR / "regression_coefficients.csv", index=False, encoding="utf-8-sig")
    print("\n=== 標準化係數：特徵增加 1 個標準差，延車公里變化多少億 ===")
    print(coef.round(3).to_string(index=False))

    pred = pd.concat([train, test])[["ym", "split", TARGET, "pred_lr", "pred_lr_nocovid", "pred_lag12", "pred_lag1"]]
    pred.to_csv(TABLE_DIR / "regression_predictions.csv", index=False, encoding="utf-8-sig")

    # 測試期誤差最大的幾個月（報告裡可以解釋原因）
    t = test.assign(err=(test["pred_lr"] - test[TARGET]) / UNIT)
    print("\n=== 測試期誤差最大的 5 個月（預測 - 實際，億） ===")
    print(t.reindex(t["err"].abs().sort_values(ascending=False).index)[["ym", "err"]].head(5).round(2).to_string(index=False))

    # ---------- 6. 圖 1：時間折線 ----------
    full = pd.concat([train, test]).reset_index(drop=True)
    x = pd.to_datetime(full["ym"])
    fig, ax = plt.subplots(figsize=(11, 4.5))
    split_x = pd.to_datetime(test["ym"].iloc[0])
    ax.axvspan(split_x, x.iloc[-1] + pd.Timedelta(days=20), color="#f2f2f2", zorder=0)
    ax.text(split_x + pd.Timedelta(days=20), 30.4, "測試期（113～114 年）", color=TEXT_2, fontsize=9, va="top")
    ax.plot(x, full[TARGET] / UNIT, color=COLORS[0], label="實際值", zorder=3)
    ax.plot(x, full["pred_lr"] / UNIT, color=COLORS[1], label="線性迴歸預測", zorder=4)
    xt = pd.to_datetime(test["ym"])
    ax.plot(xt, test["pred_lag12"] / UNIT, color=COLORS[2], linestyle="--", label="基準：去年同月", zorder=2)
    ax.annotate("110 年 6 月\n三級警戒", xy=(pd.Timestamp("2021-06-01"), full.set_index("ym").loc["2021-06", TARGET] / UNIT),
                xytext=(pd.Timestamp("2019-06-01"), 18.6), color=TEXT_2, fontsize=9,
                arrowprops=dict(arrowstyle="-", color=TEXT_2, lw=0.8))
    ax.set_ylabel("延車公里（億車公里）")
    ax.set_ylim(17, 30.5)
    ax.set_title("每月延車公里：實際值與線性迴歸預測", loc="left", fontsize=13)
    ax.legend(loc="upper left", frameon=False, ncol=3)
    fig.savefig(FIG_DIR / "regression_timeseries.png")
    plt.close(fig)

    # ---------- 7. 圖 2：測試期 實際 vs 預測 散佈圖（越靠近對角線越準） ----------
    fig, ax = plt.subplots(figsize=(5.5, 5.5))
    lo, hi = 25, 30
    ax.plot([lo, hi], [lo, hi], color=TEXT_2, linewidth=1, linestyle=":", label="完全準確（預測＝實際）")
    ax.scatter(test[TARGET] / UNIT, test["pred_lag12"] / UNIT, s=40, color=COLORS[2],
               edgecolor="white", linewidth=1.5, label="基準：去年同月", zorder=3)
    ax.scatter(test[TARGET] / UNIT, test["pred_lr"] / UNIT, s=40, color=COLORS[1],
               edgecolor="white", linewidth=1.5, label="線性迴歸", zorder=4)
    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_aspect("equal")
    ax.set_xlabel("實際值（億車公里）")
    ax.set_ylabel("預測值（億車公里）")
    ax.set_title("測試期（113～114 年）實際 vs 預測", loc="left", fontsize=12)
    ax.legend(loc="upper left", frameon=False, fontsize=9)
    fig.savefig(FIG_DIR / "regression_scatter.png")
    plt.close(fig)

    # ---------- 8. 圖 3：標準化係數 ----------
    names = {"year": "年", "month": "月", "days_in_month": "當月天數", "holiday_days": "假日天數",
             "has_spring": "含春節", "lag1_vkm": "上個月延車公里", "lag12_vkm": "去年同月延車公里",
             "covid_lv3_days": "當月三級警戒天數", "covid_lv3_days_lag1": "上個月三級警戒天數",
             "covid_lv3_days_lag12": "去年同月三級警戒天數"}
    c = coef.iloc[::-1]  # 由小到大，畫出來最大的在最上面
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.barh([names[f] for f in c["特徵"]], c["標準化係數(億)"], color=COLORS[0], height=0.6)
    ax.axvline(0, color=TEXT_2, linewidth=0.8)
    for y, v in enumerate(c["標準化係數(億)"]):
        ax.text(v + (0.03 if v >= 0 else -0.03), y, f"{v:+.2f}", va="center",
                ha="left" if v >= 0 else "right", fontsize=8.5, color=TEXT_2)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("特徵增加 1 個標準差時，延車公里的變化（億車公里）")
    ax.set_title("線性迴歸的標準化係數", loc="left", fontsize=12)
    lim = c["標準化係數(億)"].abs().max() * 1.3
    ax.set_xlim(-lim, lim)
    fig.savefig(FIG_DIR / "regression_coefficients.png")
    plt.close(fig)

    print(f"\n圖已存到 {FIG_DIR.relative_to(FIG_DIR.parent.parent)}/，表格存到 {TABLE_DIR.relative_to(TABLE_DIR.parent.parent)}/")


if __name__ == "__main__":
    main()
