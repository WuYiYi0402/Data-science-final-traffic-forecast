"""
步驟 2：把人事行政總處「政府行政機關辦公日曆表」整理成每日、每月的假日資料

輸入：data/raw/holidays/（來源見該資料夾的 來源說明.md）
  - 103～105 年：Excel 月曆排版，放假日「只用儲存格底色」表示
  - 106～116 年：CSV，欄位 西元日期、星期、是否放假（0 上班 / 2 放假）、備註

輸出：
  - data/processed/holidays_daily.csv   一天一列
  - data/processed/holidays_monthly.csv 一個月一列（之後做特徵時和 monthly.csv 合併）

春節的定義（每年用同一個規則）：
  先找出「正月初一」那天，再往前、往後延伸，連在一起的放假日都算「春節連假」。
  - Excel 年份：月曆上農曆那一列寫「正月大」或「正月小」的那天就是初一
  - CSV 年份：備註第一次出現「春節」的那天就是初一
  兩者都是官方檔案上的文字，不是自己算的農曆。

這支程式從主題一（國道）專案複製過來，只把年份延長到 116 年。

執行方式（在專案資料夾）：
  python src/build_holidays.py
"""

import re
import sys
import datetime as dt
from pathlib import Path

import pandas as pd
import xlrd

PROJECT = Path(__file__).resolve().parent.parent
RAW = PROJECT / "data" / "raw" / "holidays"
OUT_DIR = PROJECT / "data" / "processed"
OUT_DAILY = OUT_DIR / "holidays_daily.csv"
OUT_MONTHLY = OUT_DIR / "holidays_monthly.csv"
OUT_LOG = OUT_DIR / "holidays_檢查報告.txt"

YEARS = range(103, 117)  # 民國 103～116 年（臺鐵資料到 2026 年，116 年先備著）
WEEK_HEADER = ["日", "一", "二", "三", "四", "五", "六"]
CN_MONTH = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
            "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}


def text(sheet, r, c):
    """儲存格轉成字串並去掉空白（含全形空白）。"""
    return str(sheet.cell_value(r, c)).replace("　", "").strip()


# ---------------------------------------------------------------------------
# 103～105 年：Excel 月曆
# ---------------------------------------------------------------------------
def read_calendar_xls(path, roc_year):
    """
    讀月曆排版的 Excel，回傳 DataFrame（date, is_holiday, lunar）。

    月曆長這樣（每個月佔 7 欄）：
        列 r   ：  一 | 月            ← 月份標題
        列 r+1 ：日 一 二 三 四 五 六  ← 星期標題
        列 r+2 ：日期數字（例如 1, 2, 3 …）
        列 r+3 ：農曆（例如 初二、立春、正月小）
        …每週兩列，一直往下
    放假日的日期格有填色，顏色和最下面圖例「放假日」旁邊的色塊相同。
    """
    book = xlrd.open_workbook(str(path), formatting_info=True)  # 要讀顏色必須開 formatting_info
    sheet = book.sheet_by_index(0)
    year = roc_year + 1911

    # 標題要是這一年
    title = "".join(text(sheet, r, c) for r in range(3) for c in range(sheet.ncols))
    if f"中華民國{roc_year}年" not in title:
        raise ValueError(f"{path.name} 標題不是 {roc_year} 年：{title[:40]}")

    def fill(r, c):
        """回傳 (是否有填滿, 填色顏色編號)。"""
        bg = book.xf_list[sheet.cell_xf_index(r, c)].background
        return bg.fill_pattern, bg.pattern_colour_index

    # 1) 從圖例找出「放假日」的顏色：文字「放假日」左邊 1～3 格內有填色的那格
    holiday_colour = None
    for r in range(sheet.nrows):
        for c in range(sheet.ncols):
            if text(sheet, r, c) == "放假日":
                for k in range(c - 1, max(c - 4, -1), -1):
                    pattern, colour = fill(r, k)
                    if pattern == 1:
                        holiday_colour = colour
                        break
    if holiday_colour is None:
        raise ValueError(f"{path.name} 找不到「放假日」圖例的顏色")

    # 2) 找每個月的區塊：某一列連續 7 格是「日 一 二 三 四 五 六」，上一列是月份標題
    records = {}
    for r in range(1, sheet.nrows):
        for c0 in range(sheet.ncols - 6):
            if [text(sheet, r, c) for c in range(c0, c0 + 7)] != WEEK_HEADER:
                continue
            label = "".join(text(sheet, r - 1, c) for c in range(c0, c0 + 7)).replace("月", "")
            month = CN_MONTH[label]

            # 3) 往下每兩列一週：日期列＋農曆列，最多 6 週
            for rr in range(r + 1, min(r + 13, sheet.nrows - 1), 2):
                for k, c in enumerate(range(c0, c0 + 7)):
                    v = sheet.cell_value(rr, c)
                    if not (isinstance(v, float) and 1 <= v <= 31):
                        continue
                    day = dt.date(year, month, int(v))
                    # 欄位是星期日～六，要和真實日期的星期一致，不一致代表讀錯位置
                    if day.isoweekday() % 7 != k:
                        raise ValueError(f"{path.name} {day} 星期對不上（第 {k} 欄）")
                    if day in records:
                        raise ValueError(f"{path.name} {day} 出現兩次")
                    pattern, colour = fill(rr, c)
                    records[day] = {
                        "date": day,
                        "is_holiday": int(pattern == 1 and colour == holiday_colour),
                        "note": "",
                        "lunar": text(sheet, rr + 1, c),
                    }

    df = pd.DataFrame(sorted(records.values(), key=lambda x: x["date"]))

    # 4) 春節錨點：農曆寫「正月大」或「正月小」的那天＝正月初一
    first_day = df[df["lunar"].str.contains("正月")]
    if len(first_day) != 1:
        raise ValueError(f"{path.name} 找到 {len(first_day)} 個「正月」，應該只有 1 個")
    return df, first_day["date"].iloc[0]


# ---------------------------------------------------------------------------
# 106～114 年：CSV
# ---------------------------------------------------------------------------
def read_calendar_csv(path):
    """讀 CSV。106～113 年是 UTF-8，114 年更新版是 Big5（cp950），兩種都試。"""
    for enc in ("utf-8-sig", "cp950"):
        try:
            raw = pd.read_csv(path, encoding=enc, dtype=str).fillna("")
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"{path.name} 讀不出來（不是 UTF-8 也不是 Big5）")

    df = pd.DataFrame({
        "date": pd.to_datetime(raw["西元日期"], format="%Y%m%d").dt.date,
        "is_holiday": (raw["是否放假"].str.strip() == "2").astype(int),
        "note": raw["備註"].str.strip(),
        "lunar": "",
    })
    bad = set(raw["是否放假"].str.strip()) - {"0", "2"}
    if bad:
        raise ValueError(f"{path.name}「是否放假」出現 0、2 以外的值：{bad}")

    # 春節錨點：備註第一次寫「春節」的那天＝正月初一（前一天是「農曆除夕」）
    spring = df[df["note"] == "春節"]
    if spring.empty:
        raise ValueError(f"{path.name} 備註找不到「春節」")
    return df, spring["date"].iloc[0]


def mark_spring(df, new_year_day):
    """從正月初一往前、往後，把連在一起的放假日都標成春節連假。"""
    df = df.sort_values("date").reset_index(drop=True)
    i = df.index[df["date"] == new_year_day][0]
    if df.loc[i, "is_holiday"] != 1:
        raise ValueError(f"{new_year_day} 是正月初一卻不是放假日，請檢查")
    start = end = i
    while start - 1 >= 0 and df.loc[start - 1, "is_holiday"] == 1:
        start -= 1
    while end + 1 < len(df) and df.loc[end + 1, "is_holiday"] == 1:
        end += 1
    df["is_spring"] = 0
    df.loc[start:end, "is_spring"] = 1
    return df


def main():
    log = []

    def say(msg=""):
        print(msg)
        log.append(msg)

    frames = []
    say("=== 檢查 1：每年讀到幾天、放假幾天、春節連假 ===")
    for roc in YEARS:
        files = sorted(RAW.glob(f"{roc}年*"))
        files = [f for f in files if f.suffix.lower() in (".xls", ".csv")]
        if len(files) != 1:
            raise ValueError(f"{roc} 年應該剛好有 1 個日曆檔，實際找到：{[f.name for f in files]}")
        path = files[0]
        if path.suffix.lower() == ".xls":
            df, new_year = read_calendar_xls(path, roc)
        else:
            df, new_year = read_calendar_csv(path)

        year = roc + 1911
        # 日期要從 1/1 到 12/31，一天不少、一天不多
        expected = pd.date_range(f"{year}-01-01", f"{year}-12-31").date
        if list(df["date"].sort_values()) != list(expected):
            raise ValueError(f"{path.name} 日期不完整或有重複（{len(df)} 天）")

        df = mark_spring(df, new_year)
        df["source"] = path.name
        frames.append(df)

        sp = df[df["is_spring"] == 1]["date"]
        wd = pd.to_datetime(df["date"]).dt.day_of_week  # 0=週一 … 6=週日
        say(f"{roc}年：{len(df)} 天，放假 {df['is_holiday'].sum()} 天"
            f"（週末上班 {int(((wd >= 5) & (df['is_holiday'] == 0)).sum())} 天、"
            f"平日放假 {int(((wd < 5) & (df['is_holiday'] == 1)).sum())} 天）；"
            f"正月初一 {new_year}，春節連假 {sp.min()}～{sp.max()} 共 {len(sp)} 天")

    daily = pd.concat(frames, ignore_index=True)
    daily["year"] = pd.to_datetime(daily["date"]).dt.year
    daily["month"] = pd.to_datetime(daily["date"]).dt.month
    daily["roc_year"] = daily["year"] - 1911
    daily = daily[["date", "roc_year", "year", "month", "is_holiday", "is_spring", "note", "lunar", "source"]]

    # ---------- 每月彙總 ----------
    monthly = daily.groupby(["roc_year", "year", "month"]).agg(
        days_in_month=("date", "size"),        # 當月天數
        holiday_days=("is_holiday", "sum"),     # 假日天數（含週末、國定假日、補假）
        spring_days=("is_spring", "sum"),       # 當月有幾天屬於春節連假
    ).reset_index()
    monthly["workdays"] = monthly["days_in_month"] - monthly["holiday_days"]
    monthly["has_spring"] = (monthly["spring_days"] > 0).astype(int)  # 是否含春節

    say("\n=== 檢查 2：每年剛好 12 個月、春節落在 1 或 2 月 ===")
    say(f"共 {len(monthly)} 個月；春節所在月份：" +
        ", ".join(f"{r.roc_year}/{r.month}({r.spring_days}天)"
                  for r in monthly[monthly.has_spring == 1].itertuples()))
    if len(monthly) != 12 * len(YEARS) or not monthly.loc[monthly.has_spring == 1, "month"].isin([1, 2]).all():
        sys.exit("檢查 2 沒通過")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    daily.to_csv(OUT_DAILY, index=False, encoding="utf-8-sig")
    monthly.to_csv(OUT_MONTHLY, index=False, encoding="utf-8-sig")
    say(f"""
=== 欄位說明 ===
holidays_daily.csv
  is_holiday : 1＝政府機關放假（週末、國定假日、補假、調整放假），0＝上班（含週六補班）
  is_spring  : 1＝屬於春節連假（含正月初一、且連在一起的放假日）
  note       : 106 年起 CSV 的「備註」原文；lunar：103～105 年月曆上的農曆文字
holidays_monthly.csv
  days_in_month : 當月天數
  holiday_days  : 當月放假天數
  workdays      : 當月上班天數（= days_in_month - holiday_days）
  spring_days   : 當月屬於春節連假的天數
  has_spring    : 當月是否含春節連假（1/0）
注意：這是「政府行政機關」的辦公日曆，民間企業不一定相同，但國定假日與連假和一般大眾大致一致。""")
    OUT_LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    print(f"\n已輸出 {OUT_DAILY.relative_to(PROJECT)}（{len(daily)} 列）、"
          f"{OUT_MONTHLY.relative_to(PROJECT)}（{len(monthly)} 列）")


if __name__ == "__main__":
    main()
