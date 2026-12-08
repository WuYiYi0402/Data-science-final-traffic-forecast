"""
步驟 2b：把高公局「百萬車公里統計」每日 CSV 整理成一天一列 data/processed/daily_mvk.csv

輸入：data/raw/百萬車公里統計_每日/<民國年>/<民國年>年<月>月.csv（用 download_mvk_daily.py 下載）
  - 每個檔案是一個月，每天一列，欄位是各條國道的百萬車公里，最後一欄「合計」
  - 編碼大多是 Big5，少數是 UTF-8；有的檔案第一列是標題「xxx年x月份百萬車公里」，
    有的第一列就是欄名，第二列是英文欄名 → 用「以日期開頭的列」來找資料，不寫死列號
  - 欄名每幾年改一次（國道１號 / 國1），所以只用「合計」這個欄名找總量

輸出：data/processed/daily_mvk.csv（date, mvk：當天全部國道的百萬車公里；south / north：南向、北向）
檢查：每個月天數正確、沒有重複日期、合計≈各路段加總、每月加總和 ETC 月報表（monthly.csv）比較

執行方式：.venv/bin/python src/build_daily_mvk.py
"""
import calendar
import csv
import io
import re

import pandas as pd

from common import PROJECT

RAW = PROJECT / "data" / "raw" / "百萬車公里統計_每日"
OUT = PROJECT / "data" / "processed" / "daily_mvk.csv"
LOG = PROJECT / "data" / "processed" / "daily_mvk_檢查報告.txt"


def decode(b):
    """先試 UTF-8，不行再用 Big5（高公局舊檔多為 Big5）。"""
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("big5", errors="replace")


def read_month(path):
    lines = decode(path.read_bytes()).splitlines()
    # 一個檔案裡有三個表：①各路線每日 ②北中南區×方向每日 ③各路線×分區月合計。
    # 只取第一個表：從第一個「日期」欄名列開始，到第一個「總計」（舊檔叫「合計」）列為止。
    start = next(i for i, l in enumerate(lines) if l.startswith("日期"))
    end = next(i for i in range(start, len(lines)) if lines[i].startswith(("總計", "合計")))
    header = lines[start]
    rows = [l for l in lines[start:end] if re.match(r"\d{4}/\d{1,2}/\d{1,2},", l)]  # 以日期開頭的資料列
    # 總計列的數字可能有千分位逗號（例如 "2,937.8"），要用 csv 模組正確切欄位
    head_cells = next(csv.reader([header]))
    total_idx = next(i for i, c in enumerate(head_cells) if "合計" in c)
    month_total = float(next(csv.reader([lines[end]]))[total_idx].replace(",", ""))
    df = pd.read_csv(io.StringIO("\n".join([header] + rows)), dtype=str, thousands=",")
    df = df.loc[:, [c for c in df.columns if not c.startswith("Unnamed")]]
    total_col = next(c for c in df.columns if "合計" in c)
    out = pd.DataFrame({"date": pd.to_datetime(df["日期"], format="%Y/%m/%d"),
                        "mvk": pd.to_numeric(df[total_col].str.replace(",", ""))})
    # 各路段加總（用來檢查「合計」有沒有打錯）
    parts = df.drop(columns=["日期", total_col]).apply(lambda c: pd.to_numeric(c.str.replace(",", ""), errors="coerce"))
    out["parts_sum"] = parts.sum(axis=1)
    out.attrs["month_total"] = month_total  # 表格最下面的「總計」，用來核對每日加總

    # 第 ② 個表：北中南區 × 方向。欄位依序是 日期、北區(南向,北向,雙向)、中區(…)、南區(…)、總計(南向,北向,雙向)，
    # 所以全國「南向、北向、雙向」在第 10、11、12 欄（舊檔叫 南(東)向、北(西)向、小計，位置相同）
    start2 = next(i for i in range(end, len(lines)) if lines[i].startswith("日期"))
    end2 = next(i for i in range(start2, len(lines)) if lines[i].startswith(("總計", "合計")))
    dir_rows = [next(csv.reader([l])) for l in lines[start2:end2] if re.match(r"\d{4}/\d{1,2}/\d{1,2},", l)]
    num = lambda x: float(x.replace(",", ""))
    if len(dir_rows) == len(out):
        out["south"] = [num(r[10]) for r in dir_rows]   # 南向（往南、往東）
        out["north"] = [num(r[11]) for r in dir_rows]   # 北向（往北、往西）
        out["both"] = [num(r[12]) for r in dir_rows]    # 雙向，應該等於「合計」
    return out


def main():
    log = []
    say = lambda s="": (print(s), log.append(s))
    frames = []
    say("=== 檢查 1：每個檔案的天數與月份 ===")
    for ydir in sorted(RAW.iterdir(), key=lambda p: int(p.name) if p.name.isdigit() else 0):
        if not ydir.name.isdigit():
            continue
        roc = int(ydir.name)
        for m in range(1, 13):
            f = ydir / f"{roc}年{m}月.csv"
            if not f.exists():
                continue
            d = read_month(f)
            y = roc + 1911
            # 官方檔案偶爾年份打錯（例如 114年7月.csv 裡寫成 2024/7/x，但數字和 113 年 7 月不同、
            # 7/6～7/7 剛好是颱風造成的低點）→ 月份對、只有年份錯時，以檔名的年份為準並記錄下來
            wrong_year = d["date"].dt.month.eq(m) & d["date"].dt.year.ne(y)
            if wrong_year.all():
                say(f"  ※ {f.name}：日期寫成 {d.date.dt.year.iloc[0]} 年，依檔名改為 {y} 年")
                d["date"] = d["date"].apply(lambda t: t.replace(year=y))
            ok_month = (d["date"].dt.year.eq(y) & d["date"].dt.month.eq(m)).all()
            ok_days = len(d) == calendar.monthrange(y, m)[1]
            ok_sum = abs(d["mvk"].sum() - d.attrs["month_total"]) < 1
            if not (ok_month and ok_days and ok_sum):
                bad = d.loc[~(d["date"].dt.year.eq(y) & d["date"].dt.month.eq(m)), "date"].dt.strftime("%Y-%m-%d").tolist()
                say(f"  ！{f.name}：{len(d)} 天，日期不在本月：{bad}，每日加總 {d.mvk.sum():.1f} vs 總計 {d.attrs['month_total']}")
            frames.append(d)
    daily = pd.concat(frames).sort_values("date").reset_index(drop=True)
    say(f"  共 {len(daily)} 天，{daily.date.min():%Y-%m-%d} ～ {daily.date.max():%Y-%m-%d}")
    full = pd.date_range(daily.date.min(), daily.date.max())
    say(f"  重複日期 {daily.date.duplicated().sum()} 個；缺少日期 {len(full.difference(daily.date))} 個")

    say("\n=== 檢查 2：「合計」和各路段加總差多少（四捨五入誤差應在 1 以內）===")
    diff = (daily["mvk"] - daily["parts_sum"]).abs()
    say(f"  最大差 {diff.max():.1f} 百萬車公里；差超過 1 的天數 {int((diff > 1).sum())}")

    say("\n=== 檢查 2b：方向表的「雙向」和「合計」是否一致、南向＋北向＝雙向 ===")
    has_dir = daily["both"].notna()
    say(f"  有方向資料的天數 {int(has_dir.sum())} / {len(daily)}")
    say(f"  |雙向 − 合計| 最大 {(daily.both - daily.mvk).abs().max():.1f}；|南向＋北向 − 雙向| 最大 "
        f"{(daily.south + daily.north - daily.both).abs().max():.1f}")

    say("\n=== 檢查 3：每月加總 vs. ETC 月報表延車公里（monthly.csv）===")
    monthly = pd.read_csv(PROJECT / "data" / "processed" / "monthly.csv")
    mm = daily.groupby([daily.date.dt.year.rename("year"), daily.date.dt.month.rename("month")])["mvk"].sum().reset_index()
    cmp = mm.merge(monthly[["year", "month", "vkm_total"]], on=["year", "month"])
    cmp["ratio"] = cmp["mvk"] * 1e6 / cmp["vkm_total"]
    odd = cmp[(cmp.ratio - cmp.ratio.median()).abs() > 0.1]
    say("  比值特別不同的月份：" + ("、".join(f"{r.year}-{r.month:02d}（{r.ratio:.2f}）" for r in odd.itertuples()) or "無"))
    say(f"  可比對 {len(cmp)} 個月；每日資料 ÷ 月報表 的比值：平均 {cmp.ratio.mean():.3f}，"
        f"最小 {cmp.ratio.min():.3f}，最大 {cmp.ratio.max():.3f}")
    say(f"  兩者相關係數 {cmp['mvk'].corr(cmp['vkm_total']):.4f}")
    say("  （兩份資料統計口徑不完全相同，所以春節預測只用每日資料本身，不和月報表混用）")

    daily[["date", "mvk", "south", "north"]].to_csv(OUT, index=False, encoding="utf-8-sig")
    LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    say(f"\n已輸出 {OUT.relative_to(PROJECT)}")


if __name__ == "__main__":
    main()
