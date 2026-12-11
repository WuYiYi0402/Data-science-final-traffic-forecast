"""
步驟 5：迴歸預測臺中市各站「下個月進站人數」，和兩個簡單基準比較

輸入：data/processed/features_taichung.csv（步驟 4）
做法：
  1. 目標取 log：y = log(當月進站人數)。原因見 common.load_model_table() 的說明。
  2. 依時間切分：2015～2023 訓練（2014 沒有前一年的日曆）、2024～2026/11 測試，不打散。
  3. StandardScaler 包在 Pipeline 裡，只用訓練資料 fit。
  4. 預測方式是「往前一個月」：預測某月時，已知上個月、去年同月的實際人數（同主題一）。
  5. 比較：
       基準 A「跟去年同月一樣」、基準 B「跟上個月一樣」、
       線性迴歸、Ridge 迴歸（脊迴歸，alpha 用訓練期的時間序列交叉驗證挑）。
  6. 評分換回「人數」：MAE（平均差幾人）、RMSE、R²，以及 MAPE（平均差幾 %）。
     因為大站小站差上百倍，另外看「每一站」的 MAPE，避免整體 R² 很高卻沒意義。

輸出：
  outputs/tables/regression_metrics.csv、regression_by_station.csv、regression_coefficients.csv、
                 regression_predictions.csv
  outputs/figures/regression_taichung_station.png（臺中站：實際 vs 預測）
  outputs/figures/regression_station_mape.png（各站 MAPE：模型 vs 去年同月）
  outputs/figures/regression_coefficients.png（標準化係數）

執行方式：python src/model_regression.py
"""
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from common import COLORS, FIG_DIR, REG_FEATURES, TABLE_DIR, TEXT_2, load_model_table, setup_plot

VALID_YEARS = [2019, 2020, 2021, 2022, 2023]   # 交叉驗證：每次用「之前的年份」訓練、驗證這一年


def scores(y, p):
    return {"MAE（人/月）": mean_absolute_error(y, p), "RMSE（人/月）": mean_squared_error(y, p) ** 0.5,
            "R²": r2_score(y, p), "MAPE（%）": float(np.mean(np.abs(p - y) / y) * 100)}


def pick_alpha(train):
    """Ridge 的 alpha：在訓練期內做時間序列交叉驗證，看 log 誤差（三級警戒月份不評分）。"""
    rows = []
    for a in (0.01, 0.1, 1, 10, 100):
        err = []
        for vy in VALID_YEARS:
            tr, va = train[train.year < vy], train[(train.year == vy) & (train.covid_lv3_days == 0)]
            m = make_pipeline(StandardScaler(), Ridge(alpha=a)).fit(tr[REG_FEATURES], tr.log_entries)
            err += list(np.abs(m.predict(va[REG_FEATURES]) - va.log_entries))
        rows.append({"alpha": a, "驗證期平均 |log 誤差|": np.mean(err)})
    cv = pd.DataFrame(rows)
    return float(cv.loc[cv["驗證期平均 |log 誤差|"].idxmin(), "alpha"]), cv


def main():
    plt = setup_plot()
    f = load_model_table()
    train, test = f[f.split == "train"].copy(), f[f.split == "test"].copy()
    print(f"訓練 {len(train)} 列（{train.year.min()}～{train.year.max()}），測試 {len(test)} 列（{test.year.min()}～{test.year.max()}）")

    alpha, cv = pick_alpha(train)
    models = {"線性迴歸": make_pipeline(StandardScaler(), LinearRegression()),
              "Ridge 迴歸（脊迴歸）": make_pipeline(StandardScaler(), Ridge(alpha=alpha))}
    pred = {"基準：跟去年同月一樣": test.lag12_entries.values, "基準：跟上個月一樣": test.lag1_entries.values}
    for name, m in models.items():
        m.fit(train[REG_FEATURES], train.log_entries)            # 只用訓練資料 fit（含縮放）
        pred[name] = np.exp(m.predict(test[REG_FEATURES]))       # log 換回人數

    y = test.entries.values
    met = pd.DataFrame({k: scores(y, p) for k, p in pred.items()}).T
    lv3 = (test.covid_lv3_days == 0).values                      # 測試期沒有三級警戒，留著當檢查
    met.round(3).to_csv(TABLE_DIR / "regression_metrics.csv", encoding="utf-8-sig")
    cv.to_csv(TABLE_DIR / "regression_ridge_cv.csv", index=False, encoding="utf-8-sig")
    print(f"\nRidge alpha（交叉驗證）＝ {alpha}\n" + cv.round(4).to_string(index=False))
    print("\n=== 測試期（2024/1～2026/11）整體 ===\n" + met.round(3).to_string())

    # 每一站的 MAPE
    best = met["MAPE（%）"].drop(["基準：跟去年同月一樣", "基準：跟上個月一樣"]).idxmin()
    for k, p in pred.items():
        test[k] = p
    ape = lambda col: (test[col] - test.entries).abs() / test.entries * 100
    by = pd.DataFrame({"站名": test.sta_name, "模型": ape(best), "去年同月": ape("基準：跟去年同月一樣"),
                       "上個月": ape("基準：跟上個月一樣")}).groupby("站名").mean()
    by["每天平均進站"] = test.groupby("sta_name").entries.sum() / test.groupby("sta_name").days_in_month.sum()
    by = by.sort_values("每天平均進站", ascending=False)
    by.round(2).to_csv(TABLE_DIR / "regression_by_station.csv", encoding="utf-8-sig")
    win = int((by["模型"] < by["去年同月"]).sum())
    print(f"\n最好的模型：{best}；23 站中有 {win} 站的 MAPE 比「去年同月」低\n" + by.round(1).to_string())

    # 係數（標準化後，比較影響大小）
    coef = pd.Series(models[best][-1].coef_, index=REG_FEATURES).sort_values(key=abs)
    coef.round(4).to_csv(TABLE_DIR / "regression_coefficients.csv", header=["標準化係數"], encoding="utf-8-sig")
    test[["sta_name", "year", "month", "entries"] + list(pred)].round(0).to_csv(
        TABLE_DIR / "regression_predictions.csv", index=False, encoding="utf-8-sig")

    # ---------- 圖 1：臺中站 實際 vs 預測 ----------
    s = f[f.sta_name == "臺中"].copy()
    s["date"] = pd.to_datetime(dict(year=s.year, month=s.month, day=1))
    st = test[test.sta_name == "臺中"].copy()
    st["date"] = pd.to_datetime(dict(year=st.year, month=st.month, day=1))
    fig, ax = plt.subplots(figsize=(11, 4.8))
    s2 = s[s.year >= 2019]
    ax.plot(s2.date, s2.entries / 1e4, color=TEXT_2, lw=1.6, label="實際")
    ax.plot(st.date, st[best] / 1e4, color=COLORS[0], lw=2, label=f"{best}（預測）")
    ax.plot(st.date, st["基準：跟去年同月一樣"] / 1e4, color=COLORS[1], lw=1.4, ls="--", label="基準：跟去年同月一樣")
    ax.axvline(pd.Timestamp("2024-01-01"), color=TEXT_2, lw=1, ls=":")
    ax.text(pd.Timestamp("2024-01-20"), ax.get_ylim()[1] * 0.97, "測試期 →", color=TEXT_2, va="top", fontsize=10)
    ax.set_title("臺中站每月進站人數（萬人）：實際 vs 預測", loc="left")
    ax.legend(frameon=False, loc="lower right")
    fig.savefig(FIG_DIR / "regression_taichung_station.png")
    plt.close(fig)

    # ---------- 圖 2：各站 MAPE ----------
    b = by.sort_values("模型")
    fig, ax = plt.subplots(figsize=(9, 7))
    yy = np.arange(len(b))
    ax.barh(yy + 0.2, b["模型"], height=0.4, color=COLORS[0], label=best)
    ax.barh(yy - 0.2, b["去年同月"], height=0.4, color=COLORS[1], label="基準：跟去年同月一樣")
    ax.set_yticks(yy, b.index)
    ax.invert_yaxis()
    ax.set_xlabel("測試期平均誤差 MAPE（%），越短越好")
    ax.set_title(f"臺中市各站預測誤差（{win}/23 站模型比去年同月準）", loc="left")
    ax.legend(frameon=False, loc="center right")
    ax.grid(axis="y", visible=False)
    fig.savefig(FIG_DIR / "regression_station_mape.png")
    plt.close(fig)

    # ---------- 圖 3：標準化係數 ----------
    zh = {"log_lag1_entries": "上個月人數(log)", "log_lag12_entries": "去年同月人數(log)",
          "holiday_days": "當月放假天數", "holiday_days_lag12": "去年同月放假天數",
          "spring_days": "當月春節天數", "spring_days_lag12": "去年同月春節天數", "days_in_month": "當月天數",
          "covid_lv3_days": "當月三級警戒天數", "covid_lv3_days_lag1": "上個月三級警戒天數",
          "covid_lv3_days_lag12": "去年同月三級警戒天數"}
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.barh([zh[c] for c in coef.index], coef.values, color=[COLORS[0] if v > 0 else COLORS[1] for v in coef.values])
    ax.axvline(0, color=TEXT_2, lw=1)
    ax.set_title(f"{best}：標準化係數（log 人數，越長影響越大）", loc="left")
    ax.grid(axis="y", visible=False)
    fig.savefig(FIG_DIR / "regression_coefficients.png")
    plt.close(fig)
    print("\n係數：\n" + coef.round(4).to_string())


if __name__ == "__main__":
    main()
