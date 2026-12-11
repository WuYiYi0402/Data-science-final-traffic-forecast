"""
步驟 11：連假預測——用前一年的連續假期，預測下一年每個連續假期每天的進站人數

三組預測（民國年 → 西元年）：
  1. 用 113 年（2024）的連假 → 預測 114 年（2025）所有連續假期，和實際比對（回測）
  2. 用 114 年（2025）的連假 → 預測 115 年（2026）所有連續假期，和實際比對（回測）
     （2026/12/25～27 行憲紀念日連假還沒發生，只有預測）
  3. 用 115 年（2026）的連假 → 預測 116 年（2027）春節（還沒發生，純預測）

做法（白話）：
  - 連續假期＝連放 3 天以上；每個連假多看「前一天」和「後一天」（返鄉、收假人潮）。
  - 每一天的人數 ÷「平常水準」＝倍數。例如平常一天 65 萬人、連假某天 85 萬人 → 倍數 1.31。
  - 平常水準＝連假開始前至少 60 天、最近一個完整月份的每天平均進站人數。
    （116 年春節 2027/2/4 開始，現在只有到 2026/11 的資料，所以回測也用同一條規則，公平比較）
  - 用 Ridge 迴歸學「哪一種日子是幾倍」：前一天／第一天／中間／最後一天／後一天、
    春節的除夕／初一／初二～初三、放假天數、是不是週末。只用前一年的連假訓練。
  - 預測人數＝預測倍數 × 新一年的平常水準。
  - 比較基準：「照抄去年同一個連假」＝每一天找去年同名連假同位置那天的倍數（春節對齊除夕）× 新一年的平常水準。
  - 116 年春節的最後預測＝兩種方法的平均：114、115 年回測時，春節「每天誤差」平均法最小（事先定好的選法）。

範圍：全臺鐵（全國）和臺中市各站合計，各訓練一個模型。
執行方式：python src/holiday_forecast.py
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from common import PROCESSED, FIG_DIR, TABLE_DIR, COLORS, TEXT, TEXT_2, setup_plot

LAST_DATE = pd.Timestamp("2026-11-30")          # 最後一天完整資料（2026/12 只有 12/1 一天）
LEAD_DAYS = 60                                  # 平常水準要在連假開始前至少 60 天就知道
SCOPES = {"全國": None, "臺中市": "臺中市"}
ALPHAS = [0.3, 1, 3, 10, 30, 100]               # Ridge 懲罰強度候選（只用訓練年挑）
# 颱風造成的異常日（查證：中央社 2026/10/22「颱風薔琵來襲 台鐵23日對號列車全線停駛」）
TYPHOON_DAYS = {pd.Timestamp("2026-10-23"): "薔琵颱風", pd.Timestamp("2026-10-24"): "薔琵颱風"}
TASKS = [(2024, 2025, "all"), (2025, 2026, "all"), (2026, 2027, "spring")]   # (訓練年, 預測年, 範圍)

# 連假名稱：依備註裡出現的節日決定（補假、小年夜不算名字）
NAME_RULES = [("農曆除夕", "春節"), ("開國紀念日", "元旦"), ("和平紀念日", "二二八"), ("兒童節", "清明"),
              ("清明節", "清明"), ("勞動節", "勞動節"), ("端午節", "端午"), ("中秋節", "中秋"),
              ("孔子誕辰", "教師節"), ("國慶日", "國慶"), ("光復", "光復節"), ("行憲紀念日", "行憲紀念日")]

POS_LIST = ["前一天", "第一天", "中間", "最後一天", "後一天"]
SPRING_LIST = ["除夕前", "除夕", "初一", "初二～初三", "初四以後"]
FEATURES = [f"pos_{p}" for p in POS_LIST] + [f"sp_{s}" for s in SPRING_LIST] + ["is_spring", "days_off", "weekend"]


# ---------------------------------------------------------------
# 1. 讀資料：每天全國、臺中市的進站總數，以及辦公日曆
# ---------------------------------------------------------------
def load_daily():
    d = pd.read_csv(PROCESSED / "tra_daily.csv.gz", parse_dates=["date"], usecols=["date", "county", "entries"])
    d = d[(d.date >= "2023-06-01") & (d.date <= LAST_DATE)]
    out = {"全國": d.groupby("date").entries.sum()}
    out["臺中市"] = d[d.county == "臺中市"].groupby("date").entries.sum()
    return out


def find_runs(cal):
    """找出連放 3 天以上的連續假期，回傳每個連假的起訖、天數、名稱、除夕日期。"""
    cal = cal.copy()
    cal["run"] = (cal.is_holiday != cal.is_holiday.shift()).cumsum()
    runs = []
    for _, g in cal[cal.is_holiday == 1].groupby("run"):
        if len(g) < 3:
            continue
        notes = " ".join(g.note.fillna(""))
        names = []
        for key, name in NAME_RULES:
            if key in notes and name not in names:
                names.append(name)
        eve = g.loc[g.note.fillna("").str.contains("農曆除夕"), "date"]
        runs.append({"start": g.date.min(), "end": g.date.max(), "days_off": len(g),
                     "name": "＋".join(names) if names else "連假",
                     "is_spring": int("春節" in names),
                     "eve": eve.iloc[0] if len(eve) else pd.NaT,
                     "year": g.date.max().year})       # 跨年的元旦連假算在元旦那一年
    return pd.DataFrame(runs)


def normal_level(series, start):
    """平常水準：連假開始前至少 LEAD_DAYS 天、最近一個完整月份的每天平均進站人數。"""
    cutoff = start - pd.Timedelta(days=LEAD_DAYS)
    month = cutoff.to_period("M") - 1                 # cutoff 之前「已經結束」的最後一個完整月份
    vals = series[str(month)]
    return float(vals.mean()), str(month)


def window_rows(run, series):
    """把一個連假展開成每天一列（前一天＋放假日＋後一天），並做特徵。"""
    days = pd.date_range(run.start - pd.Timedelta(days=1), run.end + pd.Timedelta(days=1))
    level, month = normal_level(series, run.start)
    rows = []
    for day in days:
        if day == days[0]:
            pos = "前一天"
        elif day == days[-1]:
            pos = "後一天"
        elif day == run.start:
            pos = "第一天"
        elif day == run.end:
            pos = "最後一天"
        else:
            pos = "中間"
        r = {"date": day, "holiday": run["name"], "days_off": run.days_off, "is_spring": run.is_spring,
             "pos": pos, "weekend": int(day.day_of_week >= 5), "level": level, "level_month": month,
             "actual": series.get(day, np.nan)}
        for p in POS_LIST:
            r[f"pos_{p}"] = int(pos == p)
        sp = None
        if run.is_spring and pos not in ("前一天", "後一天"):
            off = (day - run.eve).days
            sp = "除夕前" if off < 0 else "除夕" if off == 0 else "初一" if off == 1 else "初二～初三" if off <= 3 else "初四以後"
        for s in SPRING_LIST:
            r[f"sp_{s}"] = int(sp == s)
        r["spring_day"] = sp or ""
        r["eve_off"] = (day - run.eve).days if run.is_spring else np.nan   # 離除夕幾天
        rows.append(r)
    out = pd.DataFrame(rows)
    out["ratio"] = out.actual / out.level
    hit = [TYPHOON_DAYS[t] for t in out.date if t in TYPHOON_DAYS]
    out["note"] = f"{hit[0]}（{len(hit)} 天停班停課、對號列車停駛）" if hit else ""
    return out


def build_table(runs, series, year, spring_only=False):
    rs = runs[(runs.year == year) & ((runs.is_spring == 1) | (not spring_only))]
    parts = []
    for i, run in rs.iterrows():
        w = window_rows(run, series)
        w["run_id"] = i
        w["start"], w["end"] = run.start, run.end
        parts.append(w)
    return pd.concat(parts, ignore_index=True)


# ---------------------------------------------------------------
# 2. 訓練＋預測
# ---------------------------------------------------------------
def fit_predict(train, test):
    """只用訓練年挑 alpha（每次留一個連假當驗證），再用整個訓練年訓練、預測新一年。"""
    X, y, groups = train[FEATURES].values, train.ratio.values, train.run_id.values
    # 驗證時「春節一定留在訓練組」：每年都只有一個春節，把它拿去驗證等於要模型沒看過春節就猜春節，
    # 和真正預測時的情況不同；其他連假輪流拿出來當驗證。
    spring_ids = set(train.loc[train.is_spring == 1, "run_id"])
    folds = [(np.where(groups != rid)[0], np.where(groups == rid)[0]) for rid in np.unique(groups) if rid not in spring_ids]
    cv = {}
    for a in ALPHAS:
        errs = []
        for tr, va in folds:
            sc = StandardScaler().fit(X[tr])
            m = Ridge(alpha=a).fit(sc.transform(X[tr]), y[tr])
            errs.append(np.mean(np.abs(m.predict(sc.transform(X[va])) - y[va]) / y[va]))
        cv[a] = np.mean(errs)
    best = min(cv, key=cv.get)
    sc = StandardScaler().fit(X)                      # 縮放只用訓練資料 fit
    model = Ridge(alpha=best).fit(sc.transform(X), y)
    test = test.copy()
    test["ratio_pred"] = model.predict(sc.transform(test[FEATURES].values))
    test["pred"] = test.ratio_pred * test.level
    return test, best


def baseline_daily(train, g):
    """照抄去年同一個連假（逐日）：每一天找去年同名連假「同位置」那天的倍數 × 今年平常水準。
    位置怎麼對：前一天對前一天、後一天對後一天；春節放假日對「離除夕幾天」相同的那天
    （去年沒有那一天就用第一天／最後一天）；其他連假第一天對第一天、最後一天對最後一天、中間對中間的平均。"""
    last = train[train.holiday == g.holiday.iloc[0]]
    if last.empty:
        return pd.Series(np.nan, index=g.index)
    out = []
    for _, r in g.iterrows():
        if r.pos in ("前一天", "後一天", "第一天", "最後一天") and not (r.is_spring and r.pos in ("第一天", "最後一天")):
            m = last[last.pos == r.pos]
        if r.pos == "中間" and not r.is_spring:
            m = last[last.pos == "中間"]
            if m.empty:
                m = last[last.pos.isin(["第一天", "最後一天"])]
        if r.is_spring and r.pos not in ("前一天", "後一天"):
            hol = last[~last.pos.isin(["前一天", "後一天"])]
            m = hol[hol.eve_off == r.eve_off]
            if m.empty:
                m = hol[hol.pos == ("第一天" if r.eve_off < hol.eve_off.min() else "最後一天")]
        out.append(m.ratio.mean() * r.level)
    return pd.Series(out, index=g.index)


def run_all():
    daily = load_daily()
    cal = pd.read_csv(PROCESSED / "holidays_daily.csv", parse_dates=["date"])
    cal = cal[(cal.date >= "2023-12-01") & (cal.date <= "2027-12-31")].reset_index(drop=True)
    runs = find_runs(cal)

    all_daily, summary, alphas = [], [], []
    for train_year, test_year, kind in TASKS:
        for scope, series in daily.items():
            train = build_table(runs, series, train_year)
            train = train.dropna(subset=["ratio"])   # 還沒發生的連假（2026/12/25）不能拿來訓練
            train = train[train.note == ""]          # 遇到颱風的連假不拿來訓練（不是正常的連假型態）
            test = build_table(runs, series, test_year, spring_only=(kind == "spring"))
            test, alpha = fit_predict(train, test)
            alphas.append({"訓練年": train_year, "預測年": test_year, "範圍": scope, "alpha": alpha})
            test["train_year"], test["test_year"], test["scope"] = train_year, test_year, scope
            all_daily.append(test)
            test["base"] = np.nan
            for rid, g in test.groupby("run_id", sort=False):
                test.loc[g.index, "base"] = baseline_daily(train, g)
            test["avg"] = (test.pred + test.base) / 2          # 兩種方法平均（去年沒有同名連假就只用模型）
            test["avg"] = test.avg.fillna(test.pred)
            all_daily[-1] = test
            for rid, g in test.groupby("run_id", sort=False):
                has_actual = g.actual.notna().all()
                act = g.actual.sum() if has_actual else np.nan
                base = g.base.sum(min_count=len(g))
                summary.append({
                    "預測年": test_year, "範圍": scope, "連假": g.holiday.iloc[0],
                    "放假日期": f"{g.start.iloc[0]:%m/%d}～{g.end.iloc[0]:%m/%d}", "放假天數": int(g.days_off.iloc[0]),
                    "看幾天（含前後各一天）": len(g), "平常水準月份": g.level_month.iloc[0],
                    "平常一天（人次）": round(g.level.iloc[0]),
                    "預測總人次": round(g.pred.sum()), "實際總人次": act,
                    "誤差%": round((g.pred.sum() - act) / act * 100, 1) if has_actual else np.nan,
                    "基準（照抄去年）誤差%": round((base - act) / act * 100, 1) if has_actual and base == base else np.nan,
                    "每天平均誤差%": round((np.abs(g.pred - g.actual) / g.actual).mean() * 100, 1) if has_actual else np.nan,
                    "照抄去年總人次": round(base) if base == base else np.nan,
                    "平均法總人次": round(g.avg.sum()), "平均法尖峰日": f"{g.loc[g.avg.idxmax(), 'date']:%m/%d}",
                    "平均法尖峰人次": round(g.avg.max()),
                    "基準每天平均誤差%": round((np.abs(g.base - g.actual) / g.actual).mean() * 100, 1) if has_actual and base == base else np.nan,
                    "平均法誤差%": round((g.avg.sum() - act) / act * 100, 1) if has_actual and base == base else np.nan,
                    "平均法每天誤差%": round((np.abs(g.avg - g.actual) / g.actual).mean() * 100, 1) if has_actual and base == base else np.nan,
                    "照抄去年尖峰日": f"{g.loc[g.base.idxmax(), 'date']:%m/%d}" if base == base else "",
                    "預測尖峰日": f"{g.loc[g.pred.idxmax(), 'date']:%m/%d}", "預測尖峰人次": round(g.pred.max()),
                    "實際尖峰日": f"{g.loc[g.actual.idxmax(), 'date']:%m/%d}" if has_actual else "尚未發生",
                    "實際尖峰人次": g.actual.max() if has_actual else np.nan,
                    "備註": g.note.iloc[0],
                })
    return pd.concat(all_daily, ignore_index=True), pd.DataFrame(summary), pd.DataFrame(alphas)


# ---------------------------------------------------------------
# 3. 圖表
# ---------------------------------------------------------------
def panel_chart(daily, year, scope, fname, title):
    d = daily[(daily.test_year == year) & (daily.scope == scope)]
    groups = list(d.groupby("run_id", sort=False))
    n = len(groups)
    cols = 3
    rows = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(12, 3.0 * rows), squeeze=False)
    unit = 1e4
    ymax = max(d.pred.max(), d.actual.max(skipna=True)) / unit * 1.12
    ymin = min(d.pred.min(), d.actual.min(skipna=True)) / unit * 0.75
    for ax, (rid, g) in zip(axes.flat, groups):
        x = np.arange(len(g))
        hol = g.pos.isin(["第一天", "中間", "最後一天"]).values
        ax.bar(x, g.actual / unit, color=np.where(hol, COLORS[0], "#b9cde6"), width=0.72, label="實際")
        ax.plot(x, g.pred / unit, color=COLORS[1], lw=2, marker="o", ms=5, label="Ridge 迴歸預測")
        if g.base.notna().all():
            ax.plot(x, g.base / unit, color=TEXT_2, lw=1.4, ls="--", marker="s", ms=3.5, label="照抄去年同連假")
        ax.axhline(g.level.iloc[0] / unit, color=TEXT_2, lw=1, ls="--")
        ax.set_xticks(x, [f"{t:%m/%d}" for t in g.date], fontsize=9, rotation=0 if len(g) <= 7 else 50)
        ax.set_ylim(ymin, ymax)
        err = (g.pred.sum() - g.actual.sum()) / g.actual.sum() * 100 if g.actual.notna().all() else None
        sub = f"  誤差 {err:+.1f}%" if err is not None else "  尚未發生"
        if g.note.iloc[0]:
            sub += "｜颱風"
            ax.text(0.98, 0.94, g.note.iloc[0].split("（")[0] + "：停班停課", transform=ax.transAxes, ha="right", va="top", fontsize=10, color=COLORS[7])
        ax.set_title(f"{g.holiday.iloc[0]}（放 {int(g.days_off.iloc[0])} 天）{sub}", fontsize=14, loc="left", color=TEXT, fontweight="bold")
        if g.actual.isna().all():
            ax.text(0.5, 0.5, "尚未發生", transform=ax.transAxes, ha="center", va="center", fontsize=14, color=TEXT_2)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    # 圖例放在整張圖右上角，不蓋住長條；去年沒有同名連假（新放的假）就沒有灰色虛線
    h, l = axes.flat[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper right", ncol=3, fontsize=12, frameon=False, bbox_to_anchor=(0.995, 0.995))
    fig.suptitle(title, fontsize=14, x=0.01, ha="left", color=TEXT)
    fig.text(0.01, 0.005, "深藍＝放假日、淺藍＝前一天／後一天；虛線＝平常一天的人數；單位：萬人次", fontsize=10, color=TEXT_2)
    fig.tight_layout(rect=(0, 0.02, 1, 0.97))
    fig.savefig(FIG_DIR / fname, dpi=160)
    plt.close(fig)


def spring_2027_chart(daily, summary):
    """116 年春節：最後預測＝Ridge 和「照抄去年（對齊除夕）」的平均（回測時春節每天誤差最小）。"""
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.8))
    for ax, scope in zip(axes, SCOPES):
        unit, uname = (1e4, "萬") if scope == "全國" else (1e3, "千")
        f = daily[(daily.test_year == 2027) & (daily.scope == scope)].reset_index(drop=True)
        back = summary[(summary.範圍 == scope) & (summary.連假 == "春節") & (summary.預測年 < 2027)]["平均法每天誤差%"].mean() / 100
        x = np.arange(len(f))
        ax.fill_between(x, f.avg * (1 - back) / unit, f.avg * (1 + back) / unit, color=COLORS[1], alpha=0.15,
                        label=f"參考範圍 ±{back*100:.0f}%（114、115 年回測誤差）")
        ax.plot(x, f.pred / unit, color=COLORS[1], lw=1.2, ls=":", label="Ridge 迴歸")
        ax.plot(x, f.base / unit, color=TEXT_2, lw=1.2, ls="--", label="照抄 115 年春節（對齊除夕）")
        ax.plot(x, f.avg / unit, color=COLORS[1], lw=2.6, marker="o", ms=6, label="最後預測（兩者平均）")
        ax.axhline(f.level.iloc[0] / unit, color=TEXT_2, lw=1, ls=":")
        ax.text(4.5, f.level.iloc[0] / unit, "平常一天", fontsize=9, color=TEXT_2, va="top", ha="center")
        lunar = {-1: "小年夜", 0: "除夕", 1: "初一", 2: "初二", 3: "初三", 4: "初四", 5: "初五", 6: "初六"}
        labels = [f"{d:%m/%d}\n{p if p in ('前一天', '後一天') else lunar.get(int(o), p)}" for d, o, p in zip(f.date, f.eve_off, f.pos)]
        ax.set_xticks(x, labels, fontsize=9)
        ax.set_title(f"{scope}：每天進站人數（{uname}人次）", fontsize=13, loc="left", color=TEXT)
        ax.legend(fontsize=9, frameon=False, loc="lower right")
        k = f.avg.idxmax()
        ax.annotate(f"預測尖峰 {f.date[k]:%m/%d}\n約 {f.avg[k]/unit:.1f} {uname}", (k, f.avg[k] / unit), xytext=(-60, 22),
                    textcoords="offset points", ha="center", fontsize=10, color=TEXT)
        lo = min(f.pred.min(), f.base.min(), f.avg.min() * (1 - back)) / unit
        ax.set_ylim(lo * 0.85, f.avg.max() * (1 + back) / unit * 1.12)
    fig.suptitle("116 年（2027）春節預測：放 7 天（2/4 小年夜～2/10），尚未發生", fontsize=15, x=0.01, ha="left", color=TEXT)
    fig.text(0.01, 0.01, "用 115 年（2026）的連假訓練；平常水準＝2026 年 11 月每天平均（點線）；陰影＝回測時的平均誤差範圍，不是保證",
             fontsize=10, color=TEXT_2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(FIG_DIR / "holiday_spring_2027.png", dpi=160)
    plt.close(fig)


def main():
    setup_plot()
    daily, summary, alphas = run_all()
    keep = ["test_year", "train_year", "scope", "holiday", "date", "pos", "spring_day", "days_off", "weekend",
            "eve_off", "level_month", "level", "ratio_pred", "pred", "base", "avg", "actual", "note"]
    daily[keep].round({"level": 0, "ratio_pred": 3, "pred": 0, "base": 0, "avg": 0}).to_csv(TABLE_DIR / "holiday_forecast_daily.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(TABLE_DIR / "holiday_forecast_summary.csv", index=False, encoding="utf-8-sig")
    alphas.to_csv(TABLE_DIR / "holiday_forecast_alpha.csv", index=False, encoding="utf-8-sig")

    panel_chart(daily, 2025, "全國", "holiday_backtest_2025.png", "113→114 年｜全臺鐵每天進站（萬人次）")
    panel_chart(daily, 2026, "全國", "holiday_backtest_2026.png", "114→115 年｜全臺鐵每天進站（萬人次）")
    spring_2027_chart(daily, summary)

    pd.set_option("display.width", 250)
    print(alphas.to_string(index=False))
    cols = ["預測年", "範圍", "連假", "放假日期", "放假天數", "平常水準月份", "預測總人次", "實際總人次", "誤差%", "基準（照抄去年）誤差%", "每天平均誤差%", "預測尖峰日", "實際尖峰日", "備註"]
    print(summary[cols].to_string(index=False))
    # 整體成績：總量誤差的絕對值平均（有基準可比的連假另外算一次）
    ev = summary.dropna(subset=["誤差%"]).copy()
    ev["abs"], ev["base_abs"] = ev["誤差%"].abs(), ev["基準（照抄去年）誤差%"].abs()
    rows = []
    for (y, sc), g in ev.groupby(["預測年", "範圍"]):
        ok = g[g.備註 == ""]
        both = ok.dropna(subset=["base_abs"])
        rows.append({"預測年": y, "範圍": sc, "連假數": len(g), "模型平均誤差%": round(g["abs"].mean(), 1),
                     "扣掉颱風": round(ok["abs"].mean(), 1), "可比連假數": len(both),
                     "可比：模型%": round(both["abs"].mean(), 1), "可比：照抄去年%": round(both.base_abs.mean(), 1),
                     "尖峰日猜中": int((ok.預測尖峰日 == ok.實際尖峰日).sum()), "尖峰日總數": len(ok)})
    score = pd.DataFrame(rows)
    score.to_csv(TABLE_DIR / "holiday_forecast_score.csv", index=False, encoding="utf-8-sig")
    print(score.to_string(index=False))


if __name__ == "__main__":
    main()
