"""
步驟 4：做建模用的兩張特徵表

A. features_taichung.csv：臺中市各站「一站一個月一列」（迴歸、KNN 用）
   目標 entries＝當月進站人數。特徵都是「這個月開始前就知道」的資訊：
     year, month, days_in_month（當月天數）, holiday_days（放假天數）, spring_days（春節連假天數）,
     lag1_entries（上個月進站）, lag12_entries（去年同月進站）,
     covid_lv3_days(_lag1/_lag12)（當月／上個月／去年同月有幾天在全國三級警戒；事後解釋用，同主題一）
   不可以用同一個月的「出站人數」當特徵：出站和進站幾乎一樣多，等於偷看答案。
   切分（依時間，不打散）：2015～2023 訓練（2014 缺前一年日曆，建模時排除）、2024～2026/11 測試。
     當月、上個月或去年同月資料不完整或沒有（例如 2018/10 新開的五權等 5 站，開站後第一年沒有去年同月）→ drop。

B. station_profile.csv：全國各站一列（k-means 分群用），用 2024～2025 兩整年的每日資料：
     avg_daily     平均每天進站（取 log，否則臺北站會把其他站全壓扁）
     holiday_ratio 放假日 ÷ 上班日 的平均進站（> 1 觀光型、< 1 通勤型）
     spring_ratio  春節連假 ÷ 上班日 的平均進站（返鄉站會特別高）
     out_in_ratio  出站 ÷ 進站
     cv_daily      上班日進站的變異係數（每天穩不穩）
   只留兩年都有完整資料、平均每天進站 ≥ 50 人的站（太小的站比例會亂跳）。

縮放（StandardScaler）不在這裡做，建模時「只用訓練資料 fit」。
執行方式：python src/build_features.py
"""
import sys

import numpy as np
import pandas as pd

from common import (COVID_LV3_END, COVID_LV3_START, FEATURE_COLS, FIRST_YEAR, FOCUS_COUNTY,
                    LAST_MONTH, PROCESSED, TRAIN_LAST_YEAR)


def build_taichung(log):
    m = pd.read_csv(PROCESSED / "tra_monthly.csv", dtype={"sta_code": str})
    hol = pd.read_csv(PROCESSED / "holidays_monthly.csv")[["year", "month", "holiday_days", "spring_days"]]
    m = m[(m.county == FOCUS_COUNTY)].copy()
    m["ym"] = pd.PeriodIndex.from_fields(year=m.year, month=m.month, freq="M")
    m.loc[m.complete == 0, "entries"] = np.nan          # 不完整的月份不能當目標，也不能當落後值

    # 落後值：同一站往前 1 個月、12 個月。用「月份對月份」合併，不用 shift（中間缺月時 shift 會錯位）
    base = m[["sta_code", "ym", "entries"]]
    for k in (1, 12):
        lag = base.assign(ym=base.ym + k).rename(columns={"entries": f"lag{k}_entries"})
        m = m.merge(lag, on=["sta_code", "ym"], how="left")

    # 三級警戒天數：當月、上個月、去年同月
    lv3 = pd.Series(pd.date_range(COVID_LV3_START, COVID_LV3_END)).dt.to_period("M").value_counts()
    m["covid_lv3_days"] = m.ym.map(lv3).fillna(0).astype(int)
    m["covid_lv3_days_lag1"] = (m.ym - 1).map(lv3).fillna(0).astype(int)
    m["covid_lv3_days_lag12"] = (m.ym - 12).map(lv3).fillna(0).astype(int)
    if m.drop_duplicates("ym").covid_lv3_days.sum() != len(pd.date_range(COVID_LV3_START, COVID_LV3_END)):
        sys.exit("三級警戒天數加總不對")

    m = m[(m.year >= FIRST_YEAR) & (m.ym <= pd.Period(LAST_MONTH))]
    m = m.merge(hol, on=["year", "month"], how="left", validate="many_to_one")
    if m.holiday_days.isna().any():
        sys.exit("有月份對不到假日資料")

    usable = m[["entries", "lag1_entries", "lag12_entries"]].notna().all(axis=1)
    m["split"] = np.where(~usable, "drop", np.where(m.year <= TRAIN_LAST_YEAR, "train", "test"))

    log.append(f"=== A. {FOCUS_COUNTY} 站×月特徵表 ===")
    log.append(f"共 {len(m):,} 列（{m.sta_name.nunique()} 站，{m.ym.min()}～{m.ym.max()}）")
    log.append(m.groupby("split").agg(rows=("ym", "size"), stations=("sta_code", "nunique"),
                                      first=("ym", "min"), last=("ym", "max")).to_string())
    why = m[m.split == "drop"]
    log.append(f"drop {len(why)} 列：新站開幕後第一年沒有去年同月、或當月／落後月份資料不完整")
    log.append("每站的 train / test 列數：\n" +
               m.pivot_table(index="sta_name", columns="split", values="ym", aggfunc="size", fill_value=0)
               .sort_values("train").to_string())

    # 相關係數（只用訓練資料，報告「關聯性」一節用）
    tr = m[m.split == "train"]
    corr = tr[FEATURE_COLS + ["entries"]].corr()["entries"].drop("entries").sort_values(key=abs, ascending=False)
    log.append("和當月進站人數的相關係數（訓練資料）：\n" + corr.round(3).to_string())
    log.append("注意：lag1、lag12 相關很高，主要是因為「大站本來就大」；不同站規模差上百倍，"
               "建模時可考慮改預測「和去年同月相比的成長率」或分站看誤差。")

    cols = ["sta_code", "sta_name", "year", "month"] + [c for c in FEATURE_COLS if c not in ("year", "month")] \
        + ["entries", "split"]
    out = m[cols].sort_values(["sta_code", "year", "month"])
    out.to_csv(PROCESSED / "features_taichung.csv", index=False, encoding="utf-8-sig")
    log.append(f"已輸出 features_taichung.csv（{len(out):,} 列）")


def build_profile(log):
    d = pd.read_csv(PROCESSED / "tra_daily.csv.gz", parse_dates=["date"], dtype={"sta_code": str})
    hol = pd.read_csv(PROCESSED / "holidays_daily.csv", parse_dates=["date"])[["date", "is_holiday", "is_spring"]]
    d = d[(d.date >= "2024-01-01") & (d.date < "2026-01-01")].merge(hol, on="date", how="left")
    if d.is_holiday.isna().any():
        sys.exit("有日期對不到假日資料")

    full_days = d.date.nunique()
    g = d.groupby(["sta_code", "sta_name", "county"], dropna=False)
    work = d[d.is_holiday == 0].groupby("sta_code").entries
    p = pd.DataFrame({
        "days": g.entries.count(),
        "avg_daily": g.entries.mean(),
    }).reset_index().set_index("sta_code")
    p["holiday_ratio"] = d[(d.is_holiday == 1) & (d.is_spring == 0)].groupby("sta_code").entries.mean() / work.mean()
    p["spring_ratio"] = d[d.is_spring == 1].groupby("sta_code").entries.mean() / work.mean()
    p["out_in_ratio"] = g.exits.sum().droplevel([1, 2]) / g.entries.sum().droplevel([1, 2])
    p["cv_daily"] = work.std() / work.mean()
    keep = (p.days == full_days) & (p.avg_daily >= 50)
    p.loc[keep, "log_avg_daily"] = np.log10(p.loc[keep, "avg_daily"])
    log.append("\n=== B. 全國車站特徵（2024～2025，k-means 用） ===")
    log.append(f"共 {len(p)} 站；兩年每天都有資料且平均每天 ≥ 50 人的：{int(keep.sum())} 站（其餘不分群）")
    p = p[keep].reset_index()
    log.append(p.drop(columns=["sta_code", "days"]).describe().round(2).to_string())
    log.append("假日比最高 5 站：\n" + p.nlargest(5, "holiday_ratio")[["sta_name", "county", "avg_daily", "holiday_ratio"]].round(2).to_string(index=False))
    log.append("假日比最低 5 站：\n" + p.nsmallest(5, "holiday_ratio")[["sta_name", "county", "avg_daily", "holiday_ratio"]].round(2).to_string(index=False))
    log.append("春節比最高 5 站：\n" + p.nlargest(5, "spring_ratio")[["sta_name", "county", "avg_daily", "spring_ratio"]].round(2).to_string(index=False))
    p.round(4).to_csv(PROCESSED / "station_profile.csv", index=False, encoding="utf-8-sig")
    log.append(f"已輸出 station_profile.csv（{len(p)} 站）")


def main():
    log = []
    build_taichung(log)
    build_profile(log)
    text = "\n\n".join(log)
    (PROCESSED / "features_檢查報告.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
