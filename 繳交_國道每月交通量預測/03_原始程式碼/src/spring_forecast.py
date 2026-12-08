"""
步驟 10：春節連假車流預測（回測 114、115 年春節，再預測還沒發生的 116 年春節）

資料：
  - data/processed/daily_mvk.csv：高公局「百萬車公里統計」每天的全國道車公里（build_daily_mvk.py 產生）
  - 春節連假日期：人事總處辦公日曆表
      103～114 年用 data/processed/holidays_daily.csv（build_holidays.py 產生）
      115、116 年直接讀 data/raw/holidays/115年辦公日曆表.csv、116年辦公日曆表.csv（同一套規則）
  春節連假＝正月初一往前、往後連在一起的放假日（和 build_holidays.py 同一個定義）

要預測什麼：
  春節連假期間「平均每天」跑多少百萬車公里（日均）。
  連假天數每年不同（6～10 天），所以先預測日均，再 × 天數得到整個連假的總量。

「真實預測」的規則（不偷看答案）：
  預測第 Y 年的春節時，只能用「前一年 10 月底以前」的資料，
  也就是在前一年 11 月就做得出來的預測。116 年春節（2027 年 2 月）用到 115 年 10 月底為止。

三種做法（每一年都只用「比它早的年份」來學，叫做滾動回測）：
  A 照抄去年：今年春節日均 ＝ 去年春節日均
  B 倍數法　：先算「去年春節是平常日的幾倍」，再 × 今年的平常日均
              平常日均＝春節前一年 11 月～當年 10 月（往前 12 個月）的每日平均
  C 線性迴歸：用 平常日均、連假天數、年份 三個特徵預測春節日均（StandardScaler 只用訓練年份 fit）
  用 108～113 年的回測誤差挑做法（驗證期），114、115 年當測試，最後用同一個做法預測 116 年。

執行方式：.venv/bin/python src/spring_forecast.py
"""
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from build_holidays import mark_spring, read_calendar_csv
from common import COLORS, FIG_DIR, PROCESSED, PROJECT, TABLE_DIR, TEXT_2, setup_plot

VAL_YEARS = range(108, 114)   # 驗證：用來挑做法
TEST_YEARS = [114, 115]       # 測試：114 是作業要的，115（2026 年 2 月）也已經發生
FORECAST_YEAR = 116           # 還沒發生，真正的預測
NAMES = {"A": "照抄去年", "B": "倍數法", "C": "線性迴歸"}
DAY_NAMES = {-3: "連假第1天", -2: "前2天", -1: "小年夜", 0: "除夕", 1: "初一", 2: "初二", 3: "初三",
             4: "初四", 5: "初五", 6: "初六", 7: "初七"}


def spring_periods():
    """回傳每年春節連假：民國年、開始、結束、除夕（除夕＝正月初一前一天）。"""
    hd = pd.read_csv(PROCESSED / "holidays_daily.csv", parse_dates=["date"])
    rows = []
    for roc, g in hd[hd.is_spring == 1].groupby("roc_year"):
        first_day = g.loc[g["note"].fillna("").eq("春節"), "date"]          # CSV 年份：備註第一次寫春節
        if first_day.empty:                                                    # Excel 年份：農曆寫「正月」
            first_day = g.loc[g["lunar"].fillna("").str.contains("正月"), "date"]
        rows.append((roc, g.date.min(), g.date.max(), first_day.iloc[0] - pd.Timedelta(days=1)))
    for roc in (115, 116):
        df, new_year = read_calendar_csv(PROJECT / "data" / "raw" / "holidays" / f"{roc}年辦公日曆表.csv")
        sp = mark_spring(df, new_year)
        sp = sp[sp.is_spring == 1]
        rows.append((roc, pd.Timestamp(sp.date.min()), pd.Timestamp(sp.date.max()),
                     pd.Timestamp(new_year) - pd.Timedelta(days=1)))
    return pd.DataFrame(rows, columns=["roc", "start", "end", "eve"])


def build_table(daily, per):
    """每年一列：天數、春節日均與總量（實際）、平常日均（前一年 11 月～當年 10 月）。"""
    t = per.copy()
    t["days"] = (t.end - t.start).dt.days + 1
    t["avg"] = [daily.loc[a:b].mean() if b <= daily.index.max() else np.nan for a, b in zip(t.start, t.end)]
    t["total"] = t["avg"] * t["days"]
    # 平常日均：只用到「前一年 10 月底」→ 前一年 11 月就算得出來
    t["normal"] = [daily.loc[pd.Timestamp(s.year - 2, 11, 1):pd.Timestamp(s.year - 1, 10, 31)].mean() for s in t.start]
    t["ratio"] = t["avg"] / t["normal"]   # 春節是平常日的幾倍
    return t.set_index("roc")


def predict(train, row):
    """只用 train（比 row 早的年份）預測 row 那一年的春節日均。"""
    last = train.iloc[-1]
    out = {"A": last.avg, "B": last.ratio * row.normal}
    feats = ["normal", "days", "year"]
    X = train.assign(year=train.index)[feats]
    model = make_pipeline(StandardScaler(), LinearRegression()).fit(X, train.avg)
    out["C"] = model.predict(pd.DataFrame([[row.normal, row.days, row.name]], columns=feats))[0]
    return out


def main():
    plt = setup_plot()
    daily = pd.read_csv(PROCESSED / "daily_mvk.csv", parse_dates=["date"]).set_index("date")["mvk"]
    per = spring_periods()
    t = build_table(daily, per)

    # ---------- 滾動回測：每一年都只用之前的年份 ----------
    first = t.index.min() + 3          # 至少要有 3 年歷史才開始預測
    for roc in range(first, FORECAST_YEAR + 1):
        p = predict(t.loc[:roc - 1], t.loc[roc])
        for k, v in p.items():
            t.loc[roc, f"pred_{k}"] = v
            t.loc[roc, f"err_{k}"] = (v - t.loc[roc, "avg"]) / t.loc[roc, "avg"] * 100

    # ---------- 用驗證期挑做法 ----------
    val_mape = {k: t.loc[VAL_YEARS, f"err_{k}"].abs().mean() for k in NAMES}
    best = min(val_mape, key=val_mape.get)
    # 預測範圍：被選中做法在 116 年以前所有回測年份的平均絕對誤差
    band = t.loc[first:FORECAST_YEAR - 1, f"err_{best}"].abs().mean()

    lines = ["=== 春節連假：實際值（百萬車公里／天）===",
             t[["start", "end", "days", "avg", "total", "normal", "ratio"]].assign(start=t.start.dt.strftime("%Y-%m-%d"), end=t.end.dt.strftime("%Y-%m-%d")).round(3).to_string(), "",
             "=== 滾動回測誤差（%，正＝高估）===",
             t[[f"err_{k}" for k in NAMES]].round(2).to_string(), "",
             "驗證期 108～113 年平均誤差率：" + "、".join(f"{NAMES[k]} {v:.2f}%" for k, v in val_mape.items()),
             f"→ 選 {NAMES[best]}", ""]
    for roc in TEST_YEARS:
        r = t.loc[roc]
        e = r[f"err_{best}"]
        lines.append(f"{roc} 年春節（{r.start:%m/%d}～{r.end:%m/%d}，{r.days} 天）：預測日均 {r[f'pred_{best}']:.1f}、"
                     f"實際 {r.avg:.1f}，誤差 {e:+.1f}%，準確率 {100 - abs(e):.1f}%；"
                     f"連假總量 預測 {r[f'pred_{best}'] * r.days / 100:.2f} 億、實際 {r.total / 100:.2f} 億車公里")
    f = t.loc[FORECAST_YEAR]
    pf = f[f"pred_{best}"]
    lines += ["", f"116 年春節（{f.start:%Y-%m-%d}～{f.end:%Y-%m-%d}，{f.days} 天）預測：",
              f"  日均 {pf:.1f} 百萬車公里（約 ±{band:.1f}% → {pf * (1 - band / 100):.1f}～{pf * (1 + band / 100):.1f}）",
              f"  連假總量 {pf * f.days / 100:.2f} 億車公里（{pf * f.days * (1 - band / 100) / 100:.2f}～{pf * f.days * (1 + band / 100) / 100:.2f}）",
              "  其他做法：" + "、".join(f"{NAMES[k]} {f[f'pred_{k}']:.1f}" for k in NAMES if k != best)]

    # ---------- 116 年每日預測：用「連假結構相同」的年份（同樣天數、同樣從除夕前幾天開始）的每日形狀 ----------
    f_offsets = list(range((f.start - f.eve).days, (f.end - f.eve).days + 1))
    same = [roc for roc in t.index[:-1]
            if t.loc[roc, "days"] == f.days and (t.loc[roc, "start"] - t.loc[roc, "eve"]).days == f_offsets[0]]
    shapes = []
    for roc in same:
        r = t.loc[roc]
        s = daily.loc[r.start:r.end].to_numpy() / r.avg   # 每天 ÷ 連假日均 → 形狀
        shapes.append(s)
    shape = np.mean(shapes, axis=0)
    daily_pred = pd.DataFrame({"date": pd.date_range(f.start, f.end), "offset": f_offsets,
                               "label": [DAY_NAMES[o] for o in f_offsets], "pred": shape * pf})
    lines += ["", f"每日形狀參考年份（{f.days} 天、從小年夜開始）：{same}",
              daily_pred.assign(date=daily_pred.date.dt.strftime("%m/%d")).round(1).to_string(index=False)]

    report = "\n".join(lines)
    print(report)
    (TABLE_DIR / "spring_forecast_報告.txt").write_text(report + "\n", encoding="utf-8")
    t.reset_index().to_csv(TABLE_DIR / "spring_forecast.csv", index=False, encoding="utf-8-sig")
    daily_pred.to_csv(TABLE_DIR / "spring_116_daily.csv", index=False, encoding="utf-8-sig")

    # ---------- 圖 1：歷年春節日均（實際 vs. 回測預測）＋ 116 年預測 ----------
    fig, ax = plt.subplots(figsize=(11, 5))
    yrs = list(t.index)
    x = np.arange(len(yrs))
    actual = t["avg"].to_numpy()
    ax.bar(x[:-1], actual[:-1], width=0.62, color=COLORS[0], label="實際春節日均", zorder=2)
    pred = t[f"pred_{best}"].to_numpy()
    ax.plot(x[~np.isnan(pred)][:-1], pred[~np.isnan(pred)][:-1], "o-", color=COLORS[1], lw=2, ms=7,
            label=f"{NAMES[best]}的預測（只用之前年份）", zorder=3)
    ax.bar(x[-1], pf, width=0.62, color="white", edgecolor=COLORS[1], hatch="///", lw=1.5, zorder=2,
           label="116 年預測（還沒發生）")
    ax.errorbar(x[-1], pf, yerr=pf * band / 100, color=TEXT_2, capsize=6, lw=1.5, zorder=4)
    for roc in TEST_YEARS:
        i = yrs.index(roc)
        e = t.loc[roc, f"err_{best}"]
        ax.text(x[i], 92, f"準確率\n{100 - abs(e):.1f}%\n\n誤差\n{e:+.1f}%", ha="center", va="bottom",
                fontsize=9, color="white", fontweight="bold", zorder=5)  # 寫在長條裡面，避免和折線重疊
    ax.annotate(f"{pf:.1f}", (x[-1], pf * (1 + band / 100) + 1.5), ha="center", va="bottom", fontsize=11,
                fontweight="bold", color=COLORS[1])
    ax.axvspan(yrs.index(TEST_YEARS[0]) - 0.45, yrs.index(TEST_YEARS[-1]) + 0.45, color=COLORS[1], alpha=0.07, zorder=0)
    ax.set_xticks(x, [f"{y}\n({d}天)" for y, d in zip(yrs, t["days"])], fontsize=9)
    ax.set_ylim(90, 140)
    ax.set_ylabel("春節連假日均（百萬車公里／天）")
    ax.set_title("春節連假每天平均車公里：實際 vs. 預測（淺橘底＝測試年）", fontsize=12, loc="left")
    h, l = ax.get_legend_handles_labels()
    order = [l.index("實際春節日均")] + [i for i in range(len(l)) if l[i] != "實際春節日均"]
    ax.legend([h[i] for i in order], [l[i] for i in order], loc="upper center", bbox_to_anchor=(0.5, -0.17),
              ncol=3, frameon=False, fontsize=10)
    fig.savefig(FIG_DIR / "spring_backtest.png")
    plt.close(fig)

    # ---------- 圖 2：116 年春節每日預測 ----------
    fig, ax = plt.subplots(figsize=(10, 4.6))
    xi = np.arange(len(daily_pred))
    ax.bar(xi, daily_pred["pred"], width=0.6, color=COLORS[1], alpha=0.85, label="116 年預測", zorder=2)
    for j, roc in enumerate(same):
        r = t.loc[roc]
        scaled = shapes[j] * pf          # 把參考年份的形狀放大縮小到 116 年的水準，只看起伏
        ax.plot(xi, scaled, "o--", color=[COLORS[0], COLORS[2], COLORS[6]][j % 3], lw=1.3, ms=4,
                label=f"{roc} 年的起伏（縮放到 116 年水準）", zorder=3)
    for i, v in enumerate(daily_pred["pred"]):
        ax.text(i, 63, f"{v:.0f}", ha="center", va="bottom", fontsize=11, fontweight="bold", color="white", zorder=5)
    ax.set_xticks(xi, [f"{d:%m/%d}\n{l}" for d, l in zip(daily_pred.date, daily_pred.label)], fontsize=9.5)
    ax.set_ylim(60, max(daily_pred["pred"].max(), max(s.max() for s in shapes) * pf) + 15)
    ax.set_ylabel("百萬車公里／天")
    ax.set_title(f"116 年春節每日預測（{f.start:%Y/%m/%d}～{f.end:%m/%d}，共 {f.days} 天）", fontsize=12, loc="left")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2, frameon=False, fontsize=9.5)
    fig.savefig(FIG_DIR / "spring_116_daily.png")
    plt.close(fig)
    print("\n已輸出 outputs/figures/spring_backtest.png、spring_116_daily.png 與 outputs/tables/spring_forecast*.csv")


if __name__ == "__main__":
    main()
