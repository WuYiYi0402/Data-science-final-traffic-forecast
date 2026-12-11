"""
步驟 13（資料部分）：替「116 年春節臺鐵疏運小工具」準備資料

1. 臺中 23 站每天的進站、出站預測（2027/2/3 前一天～2/11 後一天）
   - 臺中市每天合計：沿用 holiday_forecast.py 的最後預測（Ridge 和照抄去年的平均）
   - 分到各站：用「去年春節同位置那天」各站佔臺中市的比例（春節對齊除夕；前一天對前一天、後一天對後一天）
   - 出站：預測進站 × 去年同位置那天該站的「出站 ÷ 進站」
   - 回測：同樣做法用 114 年預測 115 年，算臺中站與各站的每天誤差
2. 平常水準：2026 年 11 月每天平均（和連假預測同一條規則），人潮倍數＝預測 ÷ 平常
3. 時刻表：各站每小時到站班次（對號列車／區間車），以及全國每天開出的班次、加開班次
4. 加開班次粗估：照 115 年臺鐵實際加開的比例換算
   - 115 年春節「比平常多出來的人次」（每天實際 − 平常一天，只加正的）÷ 115 年加開 271 班
     ＝ 平均每多幾人次加開 1 班
   - 116 年預測多出來的人次 ÷ 這個比例 ＝ 116 年粗估加開班次（每天分開算）
   - 範圍：預測每天全部偏高或偏低 8%（114、115 年回測的平均誤差）時的結果
   - 回測：用 114 年加開班次換算，猜 115 年，和實際 271 班比

執行方式：python src/app_data.py（要先跑 holiday_forecast.py；make_app.py 會呼叫這裡）
"""
import json
from collections import Counter

import numpy as np
import pandas as pd

from common import PROCESSED, RAW, TABLE_DIR
from holiday_forecast import find_runs

TT_DIR = RAW / "臺鐵時刻表_116春節"
NORMAL_WEEKDAY, NORMAL_SAT = "20270113", "20270116"       # 一般日的時刻表（比較用）
# 春節加開班次（臺鐵公告，新聞轉載；只用來換算比例）
EXTRA_115 = 271   # 115 年春節首波公布加開 271 班（2026/1/9，工商時報 https://www.ctee.com.tw/news/20260109700885-431401）
EXTRA_114 = {"326 班（交通部，新頭殼轉載）": 326,   # https://newtalk.tw/news/view/2025-01-16/953326
             "302 班（生活資訊網站）": 302}          # https://applealmond.com/posts/260279 ；兩個來源不一致，兩個都試
LUNAR = {-2: "除夕前二天", -1: "小年夜", 0: "除夕", 1: "初一", 2: "初二", 3: "初三", 4: "初四", 5: "初五", 6: "初六"}


def spring_window(runs, year):
    """回傳某年春節「前一天～後一天」每天的 (日期, 位置, 離除夕幾天)。"""
    r = runs[(runs.year == year) & (runs.is_spring == 1)].iloc[0]
    days = pd.date_range(r.start - pd.Timedelta(days=1), r.end + pd.Timedelta(days=1))
    out = []
    for d in days:
        pos = "前一天" if d == days[0] else "後一天" if d == days[-1] else "放假"
        out.append({"date": d, "pos": pos, "off": (d - r.eve).days})
    return pd.DataFrame(out)


def map_source(target, source):
    """每個目標日對到去年春節「同位置」的那天：前一天↔前一天、後一天↔後一天、放假日對離除夕天數相同的那天。"""
    hol = source[source.pos == "放假"]
    src = []
    for _, t in target.iterrows():
        if t.pos != "放假":
            src.append(source.loc[source.pos == t.pos, "date"].iloc[0])
        elif (hol.off == t.off).any():
            src.append(hol.loc[hol.off == t.off, "date"].iloc[0])
        else:   # 去年沒有這一天：太前面用第一天、太後面用最後一天
            src.append(hol.date.iloc[0] if t.off < hol.off.min() else hol.date.iloc[-1])
    return target.assign(src=src)


def station_forecast(daily, tc_total, target, source):
    """臺中市每天合計 → 各站進站、出站。daily：臺中各站每天資料；tc_total：Series(日期 → 臺中市預測)。"""
    m = map_source(target, source)
    pv_in = daily.pivot_table(index="date", columns="sta_name", values="entries")
    pv_out = daily.pivot_table(index="date", columns="sta_name", values="exits")
    share = pv_in.div(pv_in.sum(axis=1), axis=0)          # 各站佔臺中市的比例
    ratio = pv_out / pv_in                                 # 出站 ÷ 進站
    ent = share.loc[m.src].values * tc_total.loc[m.date].values[:, None]
    ext = ent * ratio.loc[m.src].values
    cols = share.columns
    return (pd.DataFrame(ent, index=m.date, columns=cols), pd.DataFrame(ext, index=m.date, columns=cols), m)


def timetable_stats(path, codes):
    """一天的時刻表 → 全國開出班次、加開班次、各站每小時到站班次（對號／區間）。"""
    trains = json.loads(path.read_text(encoding="utf-8"))["TrainInfos"]
    arr = {c: {"res": Counter(), "loc": Counter()} for c in codes}
    for t in trains:
        reserved = t["CarClass"][:3] in ("110", "111") and t["CarClass"] != "1106"   # 自強、莒光（不含觀光列車）
        stops = t["TimeInfos"]
        for k, s in enumerate(stops):
            if k > 0 and s["Station"] in arr:                                        # 起站不算「到站」
                arr[s["Station"]]["res" if reserved else "loc"][int(s["ARRTime"][:2]) % 24] += 1
    return {"trains": len(trains), "extra": sum(t["ExtraTrain"] == "Y" for t in trains),
            "arr": {c: {"res": [v["res"][h] for h in range(24)], "loc": [v["loc"][h] for h in range(24)]} for c, v in arr.items()}}


def extra_train_estimate(hd):
    """加開班次粗估：照 115 年「多出來的人次 ÷ 加開班次」的比例，換算 116 年要加開幾班。"""
    def excess(year, col, scale=1.0):
        g = hd[(hd.test_year == year) & (hd.scope == "全國") & (hd.holiday == "春節")]
        return g.date, (g[col] * scale - g.level).clip(lower=0)      # 比平常少的日子不算（不用加開）

    _, ex26 = excess(2026, "actual")
    per = ex26.sum() / EXTRA_115                                     # 115 年：每多幾人次加開 1 班
    dates, ex27 = excess(2027, "avg")
    by_day = {f"{d:%Y%m%d}": int(round(v / per)) for d, v in zip(dates, ex27)}
    lo = excess(2027, "avg", 0.92)[1].sum() / per                    # 預測全部偏低 8%
    hi = excess(2027, "avg", 1.08)[1].sum() / per                    # 預測全部偏高 8%
    # 回測：用 114 年的比例 × 115 年的「預測」多出人次，猜 115 年加開幾班
    _, ex25 = excess(2025, "actual")
    _, ex26p = excess(2026, "avg")
    bt = {k: int(round(ex26p.sum() / (ex25.sum() / n))) for k, n in EXTRA_114.items()}
    per_114 = {k: int(round(ex25.sum() / n)) for k, n in EXTRA_114.items()}
    return {"per_train": int(round(per)), "by_day": by_day, "total": int(sum(by_day.values())),
            "lo": int(round(lo, -1)), "hi": int(round(hi, -1)), "excess_115": int(ex26.sum()), "excess_116": int(ex27.sum()),
            "extra_115": EXTRA_115, "backtest": bt, "per_114": per_114,
            "excess_114": int(ex25.sum()), "excess_115_pred": int(ex26p.sum()),
            "backtest_err": [int(round((v / EXTRA_115 - 1) * 100)) for v in bt.values()]}


def build_data():
    d = pd.read_csv(PROCESSED / "tra_daily.csv.gz", parse_dates=["date"], dtype={"sta_code": str})
    d = d[d.date >= "2024-10-01"]
    tc = d[d.county == "臺中市"]
    codes = dict(zip(tc.sta_name, tc.sta_code))
    cal = pd.read_csv(PROCESSED / "holidays_daily.csv", parse_dates=["date"])
    runs = find_runs(cal[(cal.date >= "2023-12-01") & (cal.date <= "2027-12-31")].reset_index(drop=True))
    w25, w26, w27 = (spring_window(runs, y) for y in (2025, 2026, 2027))
    hd = pd.read_csv(TABLE_DIR / "holiday_forecast_daily.csv", parse_dates=["date"])

    # ---------- 回測：用 114 年的比例分 115 年 ----------
    tc26 = hd[(hd.test_year == 2026) & (hd.scope == "臺中市") & (hd.holiday == "春節")].set_index("date").avg
    e26, x26, _ = station_forecast(tc, tc26, w26, w25)
    act_in = tc.pivot_table(index="date", columns="sta_name", values="entries").loc[w26.date]
    act_out = tc.pivot_table(index="date", columns="sta_name", values="exits").loc[w26.date]
    err_out = (np.abs(x26 - act_out) / act_out).mean() * 100          # 各站出站每天誤差（%）
    err_in = (np.abs(e26 - act_in) / act_in).mean() * 100

    # ---------- 116 年預測 ----------
    tc27 = hd[(hd.test_year == 2027) & (hd.scope == "臺中市")].set_index("date").avg
    nat27 = hd[(hd.test_year == 2027) & (hd.scope == "全國")].set_index("date")
    e27, x27, m27 = station_forecast(tc, tc27, w27, w26)
    nov = tc[(tc.date >= "2026-11-01") & (tc.date <= "2026-11-30")]
    normal_in, normal_out = nov.groupby("sta_name").entries.mean(), nov.groupby("sta_name").exits.mean()
    last_spring_out = tc.pivot_table(index="date", columns="sta_name", values="exits").loc[w26.date]

    # ---------- 時刻表 ----------
    tt = {}
    for f in sorted(TT_DIR.glob("*.json")):
        tt[f.stem] = timetable_stats(f, set(codes.values()))

    est = extra_train_estimate(hd)
    days = []
    for (_, t), dt in zip(m27.iterrows(), m27.date):
        key = f"{dt:%Y%m%d}"
        stand_in = key not in tt
        src_tt = tt[key] if not stand_in else tt[NORMAL_WEEKDAY]
        days.append({"key": key, "md": f"{dt.month}/{dt.day}", "dow": "一二三四五六日"[dt.day_of_week],
                     "tag": t.pos if t.pos != "放假" else LUNAR.get(t.off, ""), "holiday": t.pos == "放假",
                     "nat_pred": round(float(nat27.loc[dt, "avg"])), "nat_normal": round(float(nat27.loc[dt, "level"])),
                     "trains": src_tt["trains"], "extra": src_tt["extra"], "tt_stand_in": stand_in,
                     "src": f"{t.src.month}/{t.src.day}", "extra_est": est["by_day"][key]})
    stations = []
    order = normal_in.sort_values(ascending=False).index
    for s in order:
        stations.append({
            "name": s, "code": codes[s],
            "normal_in": round(float(normal_in[s])), "normal_out": round(float(normal_out[s])),
            "pred_in": [round(float(v)) for v in e27[s]], "pred_out": [round(float(v)) for v in x27[s]],
            "last_out": [int(v) for v in last_spring_out[s]],
            "err_out": round(float(err_out[s]), 1), "err_in": round(float(err_in[s]), 1),
            "arr": {k: tt[k]["arr"][codes[s]] for k in tt},
        })
    meta = {"normal_trains_weekday": tt[NORMAL_WEEKDAY]["trains"], "normal_trains_sat": tt[NORMAL_SAT]["trains"],
            "tt_days": sorted(tt), "err_out_median": round(float(err_out.median()), 1),
            "err_out_tc": round(float(err_out["臺中"]), 1), "nat_band": 8, "data_end": "2026/11/30",
            "extra": est}
    return {"days": days, "stations": stations, "meta": meta}


if __name__ == "__main__":
    data = build_data()
    pd.set_option("display.width", 200)
    print(pd.DataFrame(data["days"]).to_string(index=False))
    s = {x["name"]: x for x in data["stations"]}["臺中"]
    print("臺中站 出站預測", s["pred_out"], "平常", s["normal_out"], "115 實際", s["last_out"])
    print("回測誤差 出站：臺中", s["err_out"], "各站中位數", data["meta"]["err_out_median"])
    print(sorted(((x["err_out"], x["name"]) for x in data["stations"]), reverse=True)[:6])
    print("加開班次粗估", data["meta"]["extra"])
