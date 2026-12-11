"""
步驟 3：把每日資料加總成「一站一個月一列」的 tra_monthly.csv（全國所有車站）

輸入：data/processed/tra_daily.csv.gz（步驟 1）
做了什麼：
  1. 每站每月加總進站、出站人數，並記錄「當月有幾天有資料」。
  2. 有資料的天數 < 當月天數 → complete = 0（例如新站開幕的那個月、資料有缺值），建模時不用。
  3. 只留到 LAST_MONTH（2026/11）；2026/12 只有 1 天。
  4. 檢查：全國每月加總和每日加總一致、臺中各站從哪個月開始有資料。

輸出：data/processed/tra_monthly.csv、tra_monthly_檢查報告.txt
執行方式：python src/build_monthly.py
"""
import pandas as pd

from common import FOCUS_COUNTY, LAST_MONTH, PROCESSED


def main():
    log = []
    d = pd.read_csv(PROCESSED / "tra_daily.csv.gz", parse_dates=["date"], dtype={"sta_code": str})
    d = d[d.date.dt.to_period("M") <= pd.Period(LAST_MONTH)]
    d["ym"] = d.date.dt.to_period("M")

    m = d.groupby(["sta_code", "sta_name", "county", "ym"], dropna=False).agg(  # dropna=False：縣市空白的站也要留著
        entries=("entries", "sum"), exits=("exits", "sum"),
        days_reported=("entries", "count"),            # 有進站數字的天數（缺值不算）
    ).reset_index()
    m["days_in_month"] = m.ym.dt.days_in_month
    m["complete"] = (m.days_reported == m.days_in_month).astype(int)
    m["year"], m["month"] = m.ym.dt.year, m.ym.dt.month

    # 檢查 1：全國每月加總，月表和日表要一樣
    a = d.groupby("ym").entries.sum()
    b = m.groupby("ym").entries.sum()
    log.append(f"檢查 1：全國每月進站加總，月表 vs 日表最大差距 = {float((a - b).abs().max()):.0f}（應為 0）")
    log.append(f"共 {len(m):,} 列（{m.sta_code.nunique()} 站 × 最多 {m.ym.nunique()} 個月，"
               f"{m.ym.min()}～{m.ym.max()}）；不完整的月份 {int((m.complete == 0).sum()):,} 列")

    # 檢查 2：臺中市各站從哪個月開始有資料、有幾個不完整的月
    tc = m[m.county == FOCUS_COUNTY]
    info = tc.groupby("sta_name").agg(first=("ym", "min"), last=("ym", "max"), months=("ym", "size"),
                                      incomplete=("complete", lambda s: int((s == 0).sum())),
                                      avg_daily=("entries", lambda s: 0))
    daily_avg = tc.groupby("sta_name").apply(lambda g: g.entries.sum() / g.days_reported.sum(), include_groups=False)
    info["avg_daily"] = daily_avg.round(0).astype(int)
    log.append(f"檢查 2：{FOCUS_COUNTY} {len(info)} 站（avg_daily＝整段期間平均每天進站）\n"
               + info.sort_values("avg_daily", ascending=False).to_string())

    out = m[["sta_code", "sta_name", "county", "year", "month", "entries", "exits",
             "days_in_month", "days_reported", "complete"]]
    out.to_csv(PROCESSED / "tra_monthly.csv", index=False, encoding="utf-8-sig")
    log.append(f"已輸出 tra_monthly.csv（{len(out):,} 列）")
    text = "\n\n".join(log)
    (PROCESSED / "tra_monthly_檢查報告.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
