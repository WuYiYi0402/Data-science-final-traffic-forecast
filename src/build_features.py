"""
步驟 3：合併延車公里與假日資料，做出建模用的特徵表 data/processed/features.csv

輸入：
  - data/processed/monthly.csv          （步驟 1：build_monthly.py）
  - data/processed/holidays_monthly.csv （步驟 2：build_holidays.py）

做了什麼：
  1. 兩張表用（年, 月）合併，一個月一列。
  2. 做「落後值」特徵：
       lag1_vkm  = 上個月的延車公里
       lag12_vkm = 去年同一個月的延車公里
     這兩個在「這個月開始前」就已經知道，所以可以拿來預測這個月。
  3. 算車種比例（k-means 分群用）。
  4. 標記訓練／測試：103～112 年訓練、113～114 年測試（依時間，不打散）。
  5. 103 年沒有「去年同月」，lag12 會是空值 → 不能進模型，標成 split = "drop"。

注意：特徵縮放（StandardScaler）不在這裡做，要在建模時「只用訓練資料 fit」，
      不然測試資料的資訊會漏進訓練。

執行方式（在專案資料夾）：
  .venv/bin/python src/build_features.py
"""

import sys

import pandas as pd

from common import (PROCESSED, TARGET, FEATURE_COLS, REL_FEATURE_COLS, CLUSTER_COLS,
                    TRAIN_LAST_ROC_YEAR, COVID_LV3_START, COVID_LV3_END)

OUT_CSV = PROCESSED / "features.csv"
OUT_LOG = PROCESSED / "features_檢查報告.txt"

# 和目標同一個月的車流數字：只能當答案或分群用，絕對不能出現在 FEATURE_COLS
SAME_MONTH_COLS = ["vkm_total", "vkm_small", "vkm_large", "vkm_trailer", "vkm_suspend_total",
                   "share_small", "share_large", "share_trailer", "rel_ratio"]


def main():
    log = []

    def say(msg=""):
        print(msg)
        log.append(msg)

    vkm = pd.read_csv(PROCESSED / "monthly.csv")
    hol = pd.read_csv(PROCESSED / "holidays_monthly.csv")

    # ---------- 1. 合併 ----------
    df = vkm.merge(hol, on=["roc_year", "year", "month"], how="outer", validate="one_to_one",
                   indicator=True)
    if (df["_merge"] != "both").any():
        sys.exit(f"兩張表的月份對不上：\n{df[df['_merge'] != 'both'][['roc_year', 'month', '_merge']]}")
    df = df.drop(columns="_merge").sort_values(["year", "month"]).reset_index(drop=True)

    # ---------- 2. 落後值特徵 ----------
    # 先確認月份是連續的（中間沒缺），shift 才會剛好是「上個月」「去年同月」
    period = pd.PeriodIndex.from_fields(year=df["year"], month=df["month"], freq="M")
    month_no = period.asi8  # 每個月的序號（例如 2014-01 → 528），連續的話相鄰差 1
    if not (month_no[1:] - month_no[:-1] == 1).all():
        sys.exit("月份不連續，不能用 shift 做落後值")
    df["lag1_vkm"] = df[TARGET].shift(1)    # 往下移 1 列 = 上個月
    df["lag12_vkm"] = df[TARGET].shift(12)  # 往下移 12 列 = 去年同月

    # 相對版本：除以「過去 12 個月平均」（只用到上個月為止的資料，預測當下就知道）
    df["roll12"] = df[TARGET].shift(1).rolling(12).mean()
    df["lag1_rel"] = df["lag1_vkm"] / df["roll12"]
    df["lag12_rel"] = df["lag12_vkm"] / df["roll12"]
    df["rel_ratio"] = df[TARGET] / df["roll12"]  # 同月答案的相對版（KNN 分類的依據），不可當特徵

    # ---------- 2b. 疫情標記：當月有幾天落在全國三級警戒期間 ----------
    # 把三級警戒的每一天列出來，再數每個月有幾天
    lv3_days = pd.Series(pd.date_range(COVID_LV3_START, COVID_LV3_END)).dt.to_period("M").value_counts()
    df["covid_lv3_days"] = [int(lv3_days.get(p, 0)) for p in period]
    df["covid_lv3_days_lag1"] = df["covid_lv3_days"].shift(1).fillna(0).astype(int)
    df["covid_lv3_days_lag12"] = df["covid_lv3_days"].shift(12).fillna(0).astype(int)

    # ---------- 3. 車種比例（k-means 用） ----------
    df["share_small"] = df["vkm_small"] / df["vkm_total"]
    df["share_large"] = df["vkm_large"] / df["vkm_total"]
    df["share_trailer"] = df["vkm_trailer"] / df["vkm_total"]

    # ---------- 4. 切分 ----------
    df["split"] = "train"
    df.loc[df["roc_year"] > TRAIN_LAST_ROC_YEAR, "split"] = "test"
    df.loc[df[FEATURE_COLS + REL_FEATURE_COLS].isna().any(axis=1), "split"] = "drop"  # 103 年缺 lag12、roll12

    df["ym"] = period.astype(str)  # 例如 2014-01，畫圖用

    # ---------- 檢查 ----------
    say("=== 檢查 1：不偷看答案 ===")
    leak = (set(FEATURE_COLS) | set(REL_FEATURE_COLS)) & set(SAME_MONTH_COLS)
    say(f"FEATURE_COLS / REL_FEATURE_COLS 裡有同月車流欄位：{sorted(leak) if leak else '沒有'}")

    say("\n=== 檢查 2：天數一致（延車公里表 vs 日曆） ===")
    say(f"days_in_month 和日曆天數不符：{(df['days_in_month'] != pd.Series(period.days_in_month)).sum()} 個月")

    say("\n=== 檢查 3：落後值有沒有對準 ===")
    a = df.set_index("ym")
    checks = [("2015-01", "lag12_vkm", "2014-01"), ("2015-01", "lag1_vkm", "2014-12"),
              ("2024-01", "lag1_vkm", "2023-12"), ("2025-06", "lag12_vkm", "2024-06")]
    ok = all(a.loc[t, col] == a.loc[s, TARGET] for t, col, s in checks)
    for t, col, s in checks:
        say(f"  {t} 的 {col} = {a.loc[t, col]:,.1f}，{s} 的實際值 = {a.loc[s, TARGET]:,.1f}")
    say("  全部對準" if ok else "  [錯誤] 有沒對準的")

    say("\n=== 檢查 3b：疫情標記（全國三級警戒 "
        f"{COVID_LV3_START} ～ {COVID_LV3_END}） ===")
    flagged = df[df[["covid_lv3_days", "covid_lv3_days_lag1", "covid_lv3_days_lag12"]].sum(axis=1) > 0]
    for r in flagged.itertuples():
        say(f"  {r.ym}：當月 {r.covid_lv3_days:2d} 天、上個月 {r.covid_lv3_days_lag1:2d} 天、"
            f"去年同月 {r.covid_lv3_days_lag12:2d} 天，延車公里 {r.vkm_total / 1e8:.1f} 億")
    if df["covid_lv3_days"].sum() != len(pd.date_range(COVID_LV3_START, COVID_LV3_END)):
        sys.exit("三級警戒天數加總不對")

    say("\n=== 檢查 4：各組月數與缺值 ===")
    for name, g in df.groupby("split", sort=False):
        say(f"  {name:5s}：{len(g):3d} 個月（{g['ym'].iloc[0]} ～ {g['ym'].iloc[-1]}），"
            f"特徵缺值 {int(g[FEATURE_COLS].isna().sum().sum())} 個")
    usable = df[df["split"] != "drop"]
    if leak or not ok or usable[FEATURE_COLS + [TARGET]].isna().any().any():
        sys.exit("檢查沒通過")

    say("\n=== 參考：訓練資料中，各特徵和目標的相關係數 ===")
    corr = df[df["split"] == "train"][FEATURE_COLS + [TARGET]].corr()[TARGET].drop(TARGET)
    for k, v in corr.sort_values(key=abs, ascending=False).items():
        say(f"  {k:14s} {v:+.3f}")

    # ---------- 存檔 ----------
    cols = (["ym", "roc_year", "year", "month", "split", TARGET]
            + [c for c in FEATURE_COLS if c not in ("year", "month")]
            + ["spring_days", "workdays", "roll12", "lag1_rel", "lag12_rel", "rel_ratio"]
            + ["share_small", "share_large", "share_trailer"]
            + ["vkm_small", "vkm_large", "vkm_trailer", "vkm_suspend_total"])
    df[cols].to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    say(f"""
=== features.csv 欄位說明 ===
split          : train（103/104～112 年）、test（113～114 年）、drop（103 年，沒有去年同月）
vkm_total      : ★ 預測目標（當月延車公里）
特徵（FEATURE_COLS）：{', '.join(FEATURE_COLS)}
covid_lv3_days(_lag1/_lag12) : 當月／上個月／去年同月 落在全國三級警戒（{COVID_LV3_START}～{COVID_LV3_END}）的天數
                 來源：衛福部新聞稿 https://mohw.gov.tw/cp-5016-60820-1.html 、https://mohw.gov.tw/cp-5018-62355-1.html
                 限制：真的做預測時，無法事先知道會不會升三級，所以這是「事後解釋用」的標記
spring_days, workdays : 備用的假日欄位（和 has_spring、holiday_days 高度重複，預設不用）
roll12         : 過去 12 個月平均延車公里（不含當月）
lag1_rel, lag12_rel : 上個月、去年同月 ÷ roll12（相對版特徵 REL_FEATURE_COLS）
rel_ratio      : 當月 ÷ roll12（同月答案的相對版，KNN「相對」分類的依據；不可當特徵）
share_small/large/trailer : 車種比例（k-means 用；同月資料，不可當預測特徵）
vkm_small/large/trailer, vkm_suspend_total : 同月原始數字，只供參考""")
    OUT_LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    print(f"\n已輸出 {OUT_CSV.name}（{len(df)} 列）、{OUT_LOG.name}")


if __name__ == "__main__":
    main()
