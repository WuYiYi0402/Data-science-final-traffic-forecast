"""
步驟 1：把高公局電子收費月報整理成「一個月一列」的 data/processed/monthly.csv

做了什麼：
  1. 走訪 data/raw/<年>年/<年月>/ 每個月份資料夾（跳過月份 00 的全年表）。
  2. 在資料夾裡「用報表標題文字」找出要的表，不靠檔名（檔名有新舊兩套、還有打錯的）。
       - 「高速公路通過收費區位延車公里」          → 預測目標（總計＋三種車）
       - 「高速公路暫停收費期間通過收費區位延車公里」→ 暫停收費期間的延車公里（只當參考／標記用）
       - 「高速公路延車公里與車輛數─以每車按日歸戶統計」→ 取「天數」兩欄
  3. 用欄位標題文字定位（例如找「總計」那一列、「小型車」那一欄），不寫死儲存格位置。
  4. 檢查：月份有沒有缺、有沒有重複；總計＝三種車相加；12 個月加總＝全年表。

執行方式（在專案資料夾）：
  .venv/bin/python src/build_monthly.py
"""

import re
import sys
from pathlib import Path

import pandas as pd
import xlrd

# ---------- 路徑設定 ----------
PROJECT = Path(__file__).resolve().parent.parent
RAW = PROJECT / "data" / "raw" / "103-114年電子收費公務統計報表（含通行費收入）"
OUT_DIR = PROJECT / "data" / "processed"
OUT_CSV = OUT_DIR / "monthly.csv"
OUT_LOG = OUT_DIR / "monthly_檢查報告.txt"

# ---------- 要找的報表（用標題文字辨認） ----------
TITLE_VKM = "高速公路通過收費區位延車公里"                 # 舊 252201050 / 新 20623-01-05
TITLE_VKM_SUSPEND = "高速公路暫停收費期間通過收費區位延車公里"  # 舊 252201051 / 新 20623-01-06
TITLE_DAILY = "高速公路延車公里與車輛數─以每車按日歸戶統計"    # 舊 252201070 / 新 20623-01-09
WANTED = [TITLE_VKM, TITLE_VKM_SUSPEND, TITLE_DAILY]

# 備援：標題列壞掉時才用檔名代碼辨認（例如 114年/11400 的全年表，標題列只剩「23」）
# 舊代碼有些檔案少了開頭的 1（107 年 3~10 月），所以兩種都列
FILE_CODES = {
    TITLE_VKM: ("1252201050", "252201050", "20623-01-05"),
    TITLE_VKM_SUSPEND: ("1252201051", "252201051", "20623-01-06"),
    TITLE_DAILY: ("1252201070", "252201070", "20623-01-09"),
}

# 三種車的欄位標題 → 輸出欄名
VEHICLE_COLS = {"總計": "total", "小型車": "small", "大型車": "large", "聯結車": "trailer"}


def clean(text):
    """把儲存格內容轉成字串，去掉全形空白、換行和前後空白。"""
    return str(text).replace("　", "").replace("\n", "").strip()


def read_title(sheet, wanted):
    """報表標題在前幾列的第一欄（例如第 5 列），回傳第一個符合 wanted 的標題。"""
    for r in range(min(8, sheet.nrows)):
        t = clean(sheet.cell_value(r, 0))
        if t in wanted:
            return t
    return None


def index_folder(folder, wanted):
    """
    打開資料夾裡每個 .xls，回傳 {標題: 檔案路徑}，只找 wanted 裡的標題。
    同一個標題出現兩次就報錯（避免同一個月被算兩次）。
    注意：111年/11100 全年資料夾有 1252201070.xls（月報累計）和 1252201070_.xls（年報），
    標題相同但內容不同；全年資料夾只需要 050/051，所以不會找 070，不受影響。
    """
    found = {}
    for f in sorted(folder.iterdir()):
        if f.suffix.lower() != ".xls":  # 跳過 .DS_Store、csv、htm、jpg 等雜檔
            continue
        try:
            book = xlrd.open_workbook(str(f))
        except Exception as e:  # 不是正常的 xls 就略過，但記下來
            print(f"  [略過] 讀不了 {f.relative_to(RAW)}：{e}")
            continue
        title = read_title(book.sheet_by_index(0), wanted)
        if title is None:
            # 標題找不到 → 試試檔名代碼
            by_code = [t for t in wanted if f.name.startswith(FILE_CODES[t])]
            if not by_code:
                continue
            title = by_code[0]
            print(f"  [提示] {f.relative_to(RAW)} 標題列沒有標題文字，改用檔名判斷為「{title}」")
        if title in found:
            raise ValueError(f"{folder.name} 有兩個檔案都是「{title}」：{found[title].name}、{f.name}")
        found[title] = f
    return found


def read_vkm_table(path, year, month):
    """
    讀「延車公里」類的表（050 / 051），回傳 總計列 的 {total, small, large, trailer}。
    做法：先找有「國道別」的標題列，記下每種車在哪一欄；再找第一欄是「總計」的那一列。
    """
    sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)

    # 核對報表上印的年月和資料夾一致（例如「中華民國103年 1月」）
    period_ok = False
    for r in range(min(8, sheet.nrows)):
        m = re.search(r"中華民國\s*(\d+)\s*年\s*(\d+)\s*月", clean(sheet.cell_value(r, 0)))
        if m:
            period_ok = (int(m.group(1)), int(m.group(2))) == (year, month)
            break
    if not period_ok:
        raise ValueError(f"{path.name} 報表上的年月和資料夾 {year}/{month} 對不上")

    # 找標題列（第一欄是「國道別」）
    header_row = next(r for r in range(sheet.nrows) if clean(sheet.cell_value(r, 0)) == "國道別")
    col_of = {}
    for c in range(sheet.ncols):
        name = clean(sheet.cell_value(header_row, c))
        if name in VEHICLE_COLS:
            col_of[VEHICLE_COLS[name]] = c

    # 找「總計」列（在標題列下面）
    total_row = next(r for r in range(header_row + 1, sheet.nrows)
                     if clean(sheet.cell_value(r, 0)) == "總計")
    # 新版數字有浮點誤差（例如 ...253.7999997），原始資料是小數一位，所以四捨五入到 0.1
    return {k: round(float(sheet.cell_value(total_row, c)), 1) for k, c in col_of.items()}


def read_days(path, month):
    """
    讀 070 / 20623-01-09 的「(續)」工作表，取當月的兩個天數欄位：
      - 計程收費天數
      - 未取消 20 公里以下免費之天數
    舊版是「當年累計表」（12 月的檔案列出 1~12 月），新版只有當月一列，
    所以用列標題的「N月」找出當月那一列。
    """
    book = xlrd.open_workbook(str(path))
    sheet = next(s for s in book.sheets() if "續" in s.name)

    # 在前幾列找含「計程」、「未取消」的欄位
    col_toll = col_free = None
    for r in range(min(9, sheet.nrows)):
        for c in range(sheet.ncols):
            t = clean(sheet.cell_value(r, c))
            if "計程" in t and "天數" in t:
                col_toll = c
            if "未取消" in t:
                col_free = c
    if col_toll is None or col_free is None:
        raise ValueError(f"{path.name} 找不到天數欄位")

    # 找第一欄結尾是「<month>月」的列，例如「　　  2月」「民國103年 1月」「114年 5月」
    for r in range(sheet.nrows):
        m = re.search(r"(?<!\d)(\d{1,2})月$", clean(sheet.cell_value(r, 0)))
        if m and int(m.group(1)) == month:
            return int(sheet.cell_value(r, col_toll)), int(sheet.cell_value(r, col_free))
    raise ValueError(f"{path.name} 找不到 {month} 月那一列")


def main():
    log = []  # 檢查結果，最後寫進檢查報告

    def say(msg):
        print(msg)
        log.append(msg)

    rows = []          # 每個月一列
    annual = {}        # 全年表（月份 00），只拿來核對

    year_dirs = sorted(d for d in RAW.iterdir() if d.is_dir() and re.fullmatch(r"\d{3}年", d.name))
    for ydir in year_dirs:
        year = int(ydir.name[:3])
        for mdir in sorted(ydir.iterdir()):
            if not (mdir.is_dir() and re.fullmatch(rf"{year}\d\d", mdir.name)):
                continue
            month = int(mdir.name[-2:])
            if month == 0:  # 全年表：只核對用，不放進月資料
                tables = index_folder(mdir, [TITLE_VKM, TITLE_VKM_SUSPEND])
                annual[year] = {
                    "vkm": read_vkm_table_annual(tables[TITLE_VKM], year),
                    "vkm_suspend": read_vkm_table_annual(tables[TITLE_VKM_SUSPEND], year),
                }
                continue

            tables = index_folder(mdir, WANTED)
            missing = [t for t in WANTED if t not in tables]
            if missing:
                raise ValueError(f"{mdir.name} 缺少報表：{missing}")

            vkm = read_vkm_table(tables[TITLE_VKM], year, month)
            sus = read_vkm_table(tables[TITLE_VKM_SUSPEND], year, month)
            toll_days, free20_days = read_days(tables[TITLE_DAILY], month)

            rows.append({
                "roc_year": year,              # 民國年
                "year": year + 1911,           # 西元年
                "month": month,
                "vkm_total": vkm["total"],     # ★ 預測目標：當月延車公里總計
                "vkm_small": vkm["small"],
                "vkm_large": vkm["large"],
                "vkm_trailer": vkm["trailer"],
                "vkm_suspend_total": sus["total"],  # 暫停收費期間延車公里（已含在 vkm_total 裡）
                "toll_days": toll_days,             # 計程收費天數
                "free20_kept_days": free20_days,    # 未取消 20 公里以下免費之天數
                "source_file": str(tables[TITLE_VKM].relative_to(RAW)),
            })

    df = pd.DataFrame(rows).sort_values(["year", "month"]).reset_index(drop=True)

    # ---------- 檢查 1：缺月份、重複 ----------
    say("=== 檢查 1：月份是否齊全、有無重複 ===")
    dup = df.duplicated(["year", "month"]).sum()
    expected = pd.MultiIndex.from_product([sorted(df["year"].unique()), range(1, 13)])
    have = pd.MultiIndex.from_frame(df[["year", "month"]])
    missing = expected.difference(have)
    say(f"共 {len(df)} 個月（{df['roc_year'].min()}年{df['month'].iloc[0]}月 ~ "
        f"{df['roc_year'].max()}年{df['month'].iloc[-1]}月），重複 {dup} 筆，缺少 {len(missing)} 個月"
        + (f"：{list(missing)}" if len(missing) else ""))

    # ---------- 檢查 2：總計 = 小型車 + 大型車 + 聯結車 ----------
    say("\n=== 檢查 2：總計 = 小型車 + 大型車 + 聯結車（誤差 < 1 車公里） ===")
    diff = (df["vkm_total"] - df[["vkm_small", "vkm_large", "vkm_trailer"]].sum(axis=1)).abs()
    say(f"最大誤差 {diff.max():.2f}，不符的月份數：{(diff >= 1).sum()}")

    # ---------- 檢查 3：12 個月加總 = 全年表 ----------
    say("\n=== 檢查 3：每年 12 個月加總 vs 全年表（月份 00） ===")
    all_ok = True
    for year, ann in annual.items():
        sub = df[df["roc_year"] == year]
        for key, prefix in [("vkm", "vkm_"), ("vkm_suspend", None)]:
            if prefix:
                sums = {k: sub[f"vkm_{k}"].sum() for k in ["total", "small", "large", "trailer"]}
            else:
                sums = {"total": sub["vkm_suspend_total"].sum()}
            for k, s in sums.items():
                gap = abs(s - ann[key][k])
                if gap >= 1:
                    all_ok = False
                    say(f"  [不符] {year}年 {key}.{k}：月加總 {s:,.1f}，全年表 {ann[key][k]:,.1f}，差 {gap:,.1f}")
        say(f"  {year}年：延車公里總計 月加總 {sub['vkm_total'].sum():,.0f} / 全年表 {ann['vkm']['total']:,.0f}")
    say("全部年份都對得上" if all_ok else "有年份對不上，請看上面 [不符]")

    # ---------- 檢查 4：天數欄位合不合理（只提醒，不擋） ----------
    say("\n=== 檢查 4：天數欄位（原始報表數字照抄，只提醒） ===")
    days_in_month = pd.to_datetime(dict(year=df["year"], month=df["month"], day=1)).dt.days_in_month
    odd = df[(df["toll_days"] > days_in_month) | (df["free20_kept_days"] > df["toll_days"])]
    for _, r in odd.iterrows():
        say(f"  [注意] {r.roc_year}年{r.month}月 計程收費天數 {r.toll_days}，"
            f"但當月只有 {days_in_month[_]} 天 → 原始報表的錯，保留原值，之後不要直接拿來當特徵")
    if odd.empty:
        say("  沒有異常")

    # ---------- 欄位說明 ----------
    say("""
=== monthly.csv 欄位說明 ===
roc_year / year / month : 民國年 / 西元年 / 月
vkm_total          : ★ 預測目標。當月通過收費區位延車公里「總計」（表 050 / 20623-01-05），
                     單位：車公里；已包含暫停收費期間的車流
vkm_small/large/trailer : 小型車 / 大型車 / 聯結車 延車公里（三者相加 = vkm_total）
vkm_suspend_total  : 暫停收費期間的延車公里（表 051 / 20623-01-06），已包含在 vkm_total 裡。
                     ⚠ 和目標同一個月的車流，不可當預測特徵（等於偷看答案），只能用來標記／說明
toll_days          : 計程收費天數（表 070 / 20623-01-09 續頁）
free20_kept_days   : 未取消 20 公里以下免費之天數（同上）；當月天數減掉它 ≈ 取消優惠的連假天數，
                     但這是高公局的收費措施，不等於「假日天數」，假日仍要另找行事曆來源
source_file        : 目標值來自哪個原始檔""")

    # ---------- 存檔 ----------
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")  # utf-8-sig 讓 Excel 開中文不亂碼
    OUT_LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    print(f"\n已輸出 {OUT_CSV.relative_to(PROJECT)}（{len(df)} 列）")
    print(f"檢查報告 {OUT_LOG.relative_to(PROJECT)}")

    if dup or len(missing) or (diff >= 1).any() or not all_ok:
        sys.exit("檢查沒有全部通過，請看上面訊息")


def read_vkm_table_annual(path, year):
    """全年表的格式和月表一樣，只是表頭寫「中華民國103年」沒有月份，所以另外讀。"""
    sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)
    header_row = next(r for r in range(sheet.nrows) if clean(sheet.cell_value(r, 0)) == "國道別")
    col_of = {VEHICLE_COLS[clean(sheet.cell_value(header_row, c))]: c
              for c in range(sheet.ncols) if clean(sheet.cell_value(header_row, c)) in VEHICLE_COLS}
    total_row = next(r for r in range(header_row + 1, sheet.nrows)
                     if clean(sheet.cell_value(r, 0)) == "總計")
    return {k: round(float(sheet.cell_value(total_row, c)), 1) for k, c in col_of.items()}


if __name__ == "__main__":
    main()
