"""
主題一：臺鐵運輸量預測（116 春節）（第六組：吳承誼、曾仁宥）

一次跑完整個專題：原始資料 → 整理 → 迴歸、KNN、k-means → 圖表 → 春節預測。
原始資料放在「原始資料」資料夾（只讀不改）；執行後產生 data/processed/（整理後資料）、outputs/（圖和表）、app/（小工具網頁）。

執行方式：
  1. 安裝 Python 3.12 以上，再安裝套件：python -m pip install "pandas>=3.0" numpy scikit-learn matplotlib "xlrd>=2.0"
  2. python 臺鐵運輸量預測.py
"""
import datetime as dt
import io
import json
import numpy as np
import pandas as pd
import re
import sys
import xlrd
import zipfile
from collections import Counter
from pathlib import Path
from sklearn.cluster import KMeans
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, mean_absolute_error, mean_squared_error, r2_score, silhouette_score
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import MinMaxScaler, StandardScaler
import matplotlib
matplotlib.use("Agg")          # 不開視窗，圖直接存檔
import matplotlib.pyplot as plt


# ===========================================================================
# 共用設定
# ===========================================================================
# 專案路徑、資料夾位置、圖表樣式與建模設定。
PROJECT = Path(__file__).resolve().parent          # 專案根目錄
RAW = PROJECT / "原始資料"                          # 原始資料（只讀不改）
PROCESSED = PROJECT / "data" / "processed"              # 整理好的資料
FIG_DIR = PROJECT / "outputs" / "figures"               # 圖表
TABLE_DIR = PROJECT / "outputs" / "tables"              # 表格

RAW_DAILY = RAW / "臺鐵每日各站進出站人數"              # 每日各站進出站人數原檔
RAW_STATION = RAW / "臺鐵車站基本資料"                  # 車站基本資料（代碼、站名、縣市、經緯度）
# 顏色（依序使用，不要跳號；經色盲模擬檢查過的配色）
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXT = "#191919"       # 主要文字
TEXT_2 = "#666666"     # 次要文字、座標軸
GRID = "#e5e5e5"       # 格線（淡淡的，不搶資料）


def setup_plot():
    """設定 matplotlib：中文字型、淡格線、細線條。每個畫圖程式一開始呼叫一次。"""
    import matplotlib
    matplotlib.use("Agg")  # 不開視窗，直接存檔
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    # 依序找電腦上有的中文字型（macOS 通常有 PingFang TC）
    installed = {f.name for f in font_manager.fontManager.ttflist}
    for name in ["PingFang TC", "Heiti TC", "Noto Sans CJK TC", "Microsoft JhengHei", "Arial Unicode MS"]:
        if name in installed:
            plt.rcParams["font.sans-serif"] = [name]
            break
    else:
        print("[警告] 找不到中文字型，圖上的中文可能變成方塊")
    plt.rcParams.update({
        "axes.unicode_minus": False,   # 負號正常顯示
        "figure.dpi": 150,
        "savefig.bbox": "tight",
        "axes.edgecolor": TEXT_2, "axes.labelcolor": TEXT, "text.color": TEXT,
        "xtick.color": TEXT_2, "ytick.color": TEXT_2,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
        "axes.axisbelow": True,        # 格線畫在資料後面
        "axes.spines.top": False, "axes.spines.right": False,
        "lines.linewidth": 2,
    })
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    return plt


# ===================================================================
# 建模設定
# ===================================================================
FOCUS_COUNTY = "臺中市"        # 迴歸、KNN 聚焦臺中市的車站
FIRST_YEAR = 2014             # 假日資料從民國 103 年（2014）開始，所以建模從這年開始（去年同月可用 2013 的資料）
LAST_MONTH = "2026-11"        # 最後一個完整的月份（2026/12 只有 1 天資料）
TRAIN_LAST_YEAR = 2023        # 2015～2023 年訓練（2014 缺前一年日曆，load_model_table 會排除）、2024～2026/11 測試（依時間切分，不打散）

# 全國 COVID-19 疫情警戒第三級期間（含頭尾），來源：衛生福利部／中央流行疫情指揮中心新聞稿
#   開始：2021-05-19 提升全國疫情警戒至第三級；結束：7/27 起調降為第二級 → 三級最後一天是 7/26
COVID_LV3_START = "2021-05-19"
COVID_LV3_END = "2021-07-26"

TARGET = "entries"            # 預測目標：當月進站人數
# 迴歸特徵：都是「這個月開始前就知道」的資訊（三級警戒天數除外，是事後解釋用的標記）
FEATURE_COLS = [
    "year", "month", "days_in_month", "holiday_days", "spring_days",
    "lag1_entries",            # 上個月進站人數
    "lag12_entries",           # 去年同月進站人數
    "covid_lv3_days", "covid_lv3_days_lag1", "covid_lv3_days_lag12",
]


def load_model_table():
    """讀臺中站×月特徵表，加上建模用的欄位（迴歸、KNN 共用）。

    為什麼取 log：臺中站每月約 80 萬人、臺中港站只有幾千人，差上百倍。
    直接用人數做迴歸，誤差幾乎全被大站決定；取 log 後，模型學的是「比例」關係
    （例如「比去年同月多 5%」），大站小站都適用。
    另外補上「去年同月」的放假天數、春節天數：今年春節在 1 月、去年在 2 月時，
    去年同月的人數就不能直接拿來比，模型需要知道兩年的日曆差在哪。
    """
    import numpy as np
    import pandas as pd
    f = pd.read_csv(PROCESSED / "features_taichung.csv", dtype={"sta_code": str})
    hol = pd.read_csv(PROCESSED / "holidays_monthly.csv")[["year", "month", "holiday_days", "spring_days"]]
    hol_last = hol.assign(year=hol.year + 1).rename(
        columns={"holiday_days": "holiday_days_lag12", "spring_days": "spring_days_lag12"})
    f = f.merge(hol_last, on=["year", "month"], how="left", validate="many_to_one")
    # 2014 年的「去年」是 2013，沒有辦公日曆表 → 用 2013 年的週末天數也不精確，所以 2014 不進模型
    f.loc[f.holiday_days_lag12.isna() & (f.split != "drop"), "split"] = "drop"
    for c in ("entries", "lag1_entries", "lag12_entries"):
        f[f"log_{c}"] = np.log(f[c])
    return f


# 迴歸用特徵（全部是這個月開始前就知道的；三級警戒天數是事後解釋用）
REG_FEATURES = [
    "log_lag1_entries", "log_lag12_entries",
    "holiday_days", "holiday_days_lag12", "spring_days", "spring_days_lag12", "days_in_month",
    "covid_lv3_days", "covid_lv3_days_lag1", "covid_lv3_days_lag12",
]


# ===========================================================================
# 步驟 1　前置處理：四種格式的原始檔合併成每日資料
# ===========================================================================
# 步驟 1：把臺鐵四種格式的原始檔，整理成「一天一站一列」的 tra_daily.csv.gz，並做資料檢查
#
# 原始檔有四種格式（欄位名稱、站碼寫法都不一樣），用欄位名稱判斷，不寫死檔名：
#   A. 2005～2019/4/22（zip 內 CSV）：BOARD_DATE, TKT_BEG（舊站碼）, STOP_NAME（站名）, 進站, 出站
#      → 舊站碼是另一套編號（例如 4＝台東），和現在的 4 碼站碼對不起來，所以用「站名」對應到車站基本資料
#   B. 2019/4/23～2024（zip 內 CSV）：trnOpDate, staCode（數字，前面的 0 被去掉）, gateInComingCnt, gateOutGoingCnt
#   C. 2025（zip 內 CSV）：TRN_OP_DATE, STA_CODE（4 碼字串）, GATE_IN_COMING_CNT, GATE_OUT_GOING_CNT
#   D. 2026（JSON）：trnOpDate, staCode, gateInComingCnt, gateOutGoingCnt（全部是字串）
# 原始檔只讀不改：直接從 zip 裡讀，不解壓縮。
#
# 輸出：
#   data/processed/stations.csv          車站代碼、站名、縣市、經緯度
#   data/processed/tra_daily.csv.gz      date, sta_code, sta_name, county, entries（進站）, exits（出站）
#   data/processed/tra_daily_檢查報告.txt
# 不同格式的欄位名稱 → 統一名稱
COLS = {"BOARD_DATE": "date", "trnOpDate": "date", "TRN_OP_DATE": "date",
        "TKT_BEG": "old_code", "STOP_NAME": "old_name",
        "staCode": "sta_code", "STA_CODE": "sta_code",
        "進站": "entries", "gateInComingCnt": "entries", "GATE_IN_COMING_CNT": "entries",
        "出站": "exits", "gateOutGoingCnt": "exits", "GATE_OUT_GOING_CNT": "exits"}

# 舊資料的站名和現在不同的（改名、簡寫）；左邊是舊名，右邊是車站基本資料裡的名稱
RENAME = {"長榮": "長榮大學", "科工": "科工館", "林榮新": "林榮新光"}


def norm(name):
    """站名標準化：去空白、台→臺（車站基本資料用「臺」）"""
    n = str(name).strip().replace(" ", "").replace("　", "").replace("台", "臺")
    # 2018 年底新開的站（五權、精武、松竹、栗林）在舊資料裡寫成「五權站」，把結尾的「站」拿掉
    return n[:-1] if n.endswith("站") and len(n) > 2 else n


def load_stations():
    st = pd.DataFrame(json.loads((RAW_STATION / "車站基本資料集.json").read_text(encoding="utf-8")))
    addr = st["stationAddrTw"].str.replace(" ", "")
    st["county"] = addr.str.extract(r"^(..[縣市])")[0]
    lat_lon = st["gps"].str.split(expand=True).astype(float)
    out = pd.DataFrame({"sta_code": st["stationCode"], "sta_name": st["stationName"], "county": st["county"],
                        "lat": lat_lon[0], "lon": lat_lon[1]})
    return out


def read_zip_csvs(path):
    """讀 zip 裡每一個資料 CSV（跳過 manifest、schema；zip 裡有重複的檔名，只讀一次）"""
    frames, seen = [], set()
    with zipfile.ZipFile(path) as zf:
        for info in zf.infolist():
            if info.filename in seen or info.filename.endswith(("manifest.csv", "schema.csv")):
                continue
            seen.add(info.filename)
            df = pd.read_csv(io.BytesIO(zf.read(info)), dtype=str, encoding="utf-8-sig")
            df = df.rename(columns=COLS)
            df["source"] = f"{path.name}"
            frames.append(df)
    return frames


def step01_build_daily():
    log = []
    stations = load_stations()
    log.append(f"車站基本資料：{len(stations)} 站；臺中市 {int((stations.county == '臺中市').sum())} 站")
    name_to_code = {norm(n): c for n, c in zip(stations.sta_name, stations.sta_code)}

    frames = []
    for z in sorted(RAW_DAILY.glob("*.zip")):
        frames += read_zip_csvs(z)
    for j in sorted(RAW_DAILY.glob("*.json")):
        df = pd.DataFrame(json.loads(j.read_text(encoding="utf-8"))).astype(str).rename(columns=COLS)
        df["source"] = j.name
        frames.append(df)
    raw = pd.concat(frames, ignore_index=True)
    log.append(f"原始列數：{len(raw):,}（{raw.source.nunique()} 個來源檔）")

    # --- 舊格式：用站名對應到現在的 4 碼站碼 ---
    old = raw["old_name"].notna()
    raw.loc[old, "old_name_n"] = raw.loc[old, "old_name"].map(norm).replace(RENAME)
    raw.loc[old, "sta_code"] = raw.loc[old, "old_name_n"].map(name_to_code)
    unmatched = (raw[old & raw.sta_code.isna()].groupby("old_name_n")
                 .agg(rows=("date", "size"), first=("date", "min"), last=("date", "max"),
                      entries=("entries", lambda s: pd.to_numeric(s, errors="coerce").sum())))
    log.append(f"舊格式（2005～2019/4/22）站名對不到現在車站的：{len(unmatched)} 個站名，"
               f"{int(unmatched.rows.sum()):,} 列（多半是已裁撤、改名或非營業站）")
    if len(unmatched):
        log.append(unmatched.sort_values("entries", ascending=False).to_string())

    # --- 新格式：站碼補成 4 碼 ---
    raw["sta_code"] = raw["sta_code"].where(raw["sta_code"].isna(), raw["sta_code"].str.strip().str.zfill(4))
    raw["date"] = pd.to_datetime(raw["date"].str.strip(), format="%Y%m%d")
    for c in ("entries", "exits"):
        raw[c] = pd.to_numeric(raw[c], errors="coerce")

    df = raw[raw.sta_code.notna()].copy()
    df = df.merge(stations[["sta_code", "sta_name", "county"]], on="sta_code", how="left")
    no_station = df[df.sta_name.isna()]
    log.append(f"新格式站碼在車站基本資料查不到的：{no_station.sta_code.nunique()} 個站碼，{len(no_station):,} 列"
               + (f"（站碼：{sorted(no_station.sta_code.unique())[:20]}）" if len(no_station) else ""))

    # --- 檢查 ---
    dup = df.duplicated(["date", "sta_code"], keep=False)
    log.append(f"同一天同一站重複的列：{int(dup.sum()):,}")
    if dup.any():
        log.append(df[dup].groupby("source").size().to_string())
    neg = (df.entries < 0) | (df.exits < 0)
    log.append(f"負數：{int(neg.sum())} 列（人數不可能是負的，改成缺值）；缺值（進或出）：{int(df[['entries', 'exits']].isna().any(axis=1).sum())}")
    if neg.any():
        log.append(df[neg].groupby(df[neg].date.dt.year).size().rename("負數列數").to_string())
        df.loc[df.entries < 0, "entries"] = float("nan")
        df.loc[df.exits < 0, "exits"] = float("nan")
    last = df.date.max()
    log.append(f"最後一天 {last:%Y-%m-%d} 有 {df[df.date == last].sta_code.nunique()} 站有資料"
               f"（前一天 {df[df.date == last - pd.Timedelta(days=1)].sta_code.nunique()} 站）")
    days = pd.date_range(df.date.min(), df.date.max())
    missing = days.difference(df.date.unique())
    log.append(f"日期範圍：{df.date.min():%Y-%m-%d}～{df.date.max():%Y-%m-%d}，共 {len(days):,} 天；缺日期 {len(missing)} 天"
               + (f"：{[d.strftime('%Y-%m-%d') for d in missing[:30]]}" if len(missing) else ""))

    # 格式切換處，全國每日總數有沒有跳一大段（判斷新舊資料能不能接起來）
    tot = df.groupby("date")[["entries", "exits"]].sum()
    for d in ("2019-04-22", "2019-04-23", "2024-12-31", "2025-01-01", "2025-12-31", "2026-01-01"):
        if pd.Timestamp(d) in tot.index:
            log.append(f"全國進站總數 {d}：{int(tot.loc[d, 'entries']):,}")
    yr = df.groupby(df.date.dt.year).agg(stations=("sta_code", "nunique"), entries=("entries", "sum"))
    yr["每日平均進站(萬)"] = (yr.entries / df.groupby(df.date.dt.year).date.nunique() / 1e4).round(1)
    log.append("各年：\n" + yr.to_string())

    # 去掉重複（保留第一筆），排序後輸出
    df = df.drop_duplicates(["date", "sta_code"]).sort_values(["date", "sta_code"])
    out = df[["date", "sta_code", "sta_name", "county", "entries", "exits"]]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    stations.to_csv(PROCESSED / "stations.csv", index=False, encoding="utf-8-sig")
    out.to_csv(PROCESSED / "tra_daily.csv.gz", index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
    log.append(f"輸出 tra_daily.csv.gz：{len(out):,} 列，{out.sta_code.nunique()} 站")

    tc = out[out.county == "臺中市"]
    tc_year = tc.pivot_table(index=tc.date.dt.year, columns="sta_name", values="entries", aggfunc="sum")
    log.append("臺中市各站每年進站人數（萬人）：\n" + (tc_year / 1e4).round(0).to_string())

    text = "\n\n".join(log)
    (PROCESSED / "tra_daily_檢查報告.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


# ===========================================================================
# 步驟 2　前置處理：辦公日曆表 → 假日資料
# ===========================================================================
# 步驟 2：把人事行政總處「政府行政機關辦公日曆表」整理成每日、每月的假日資料
#
# 輸入：原始資料/holidays/（來源見該資料夾的 來源說明.md）
#   - 103～105 年：Excel 月曆排版，放假日「只用儲存格底色」表示
#   - 106～116 年：CSV，欄位 西元日期、星期、是否放假（0 上班 / 2 放假）、備註
#
# 輸出：
#   - data/processed/holidays_daily.csv   一天一列
#   - data/processed/holidays_monthly.csv 一個月一列（之後做特徵時和 monthly.csv 合併）
#
# 春節的定義（每年用同一個規則）：
#   先找出「正月初一」那天，再往前、往後延伸，連在一起的放假日都算「春節連假」。
#   - Excel 年份：月曆上農曆那一列寫「正月大」或「正月小」的那天就是初一
#   - CSV 年份：備註第一次出現「春節」的那天就是初一
#   兩者都是官方檔案上的文字，不是自己算的農曆。
RAW_holi = PROJECT / "原始資料" / "holidays"
OUT_DIR_holi = PROJECT / "data" / "processed"
OUT_DAILY = OUT_DIR_holi / "holidays_daily.csv"
OUT_MONTHLY = OUT_DIR_holi / "holidays_monthly.csv"
OUT_LOG = OUT_DIR_holi / "holidays_檢查報告.txt"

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


def step02_build_holidays():
    log = []

    def say(msg=""):
        print(msg)
        log.append(msg)

    frames = []
    say("=== 檢查 1：每年讀到幾天、放假幾天、春節連假 ===")
    for roc in YEARS:
        files = sorted(RAW_holi.glob(f"{roc}年*"))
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

    OUT_DIR_holi.mkdir(parents=True, exist_ok=True)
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


# ===========================================================================
# 步驟 3　初看資料：總覽圖
# ===========================================================================
# 步驟 2（初看資料）：畫兩張總覽圖，看這份資料能回答什麼問題
#
#   1. tra_trend.png：全國與臺中主要車站，每月「平均每天進站人數」的長期趨勢（2005/1～2026/11）
#   2. tra_taichung_weekend.png：臺中市各站「假日 ÷ 平日」進站人數比 vs. 每天平均進站人數（2024～2025）
#      比值 > 1 → 假日人比較多（觀光型）；比值 < 1 → 平日人比較多（通勤型）。之後 k-means 分群的雛形。
# 2026/12 只有 1 天資料，畫月資料時排除。
def step03_eda():
    plt = setup_plot()
    d = pd.read_csv(PROCESSED / "tra_daily.csv.gz", parse_dates=["date"], dtype={"sta_code": str})
    d = d[d.date < "2026-12-01"]  # 最後一個月不完整

    # ---------- 1. 長期趨勢 ----------
    month = d.date.dt.to_period("M")
    nat = d.groupby(month).entries.sum() / d.groupby(month).date.nunique() / 1e4          # 全國：每天平均（萬人）
    tc = d[d.county == "臺中市"]
    top = tc.groupby("sta_name").entries.sum().nlargest(5).index.tolist()                  # 臺中進站最多的 5 站
    tcm = tc[tc.sta_name.isin(top)]
    tcm = tcm.groupby([tcm.date.dt.to_period("M"), "sta_name"]).entries.mean().unstack()[top] / 1e3  # 每天平均（千人）

    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True, gridspec_kw={"height_ratios": [1, 1.3]})
    x = nat.index.to_timestamp()
    a1.plot(x, nat.values, color=COLORS[0])
    a1.set_title("全國臺鐵：每月平均每天進站人數（萬人）", loc="left")
    a1.axvspan(pd.Timestamp("2021-05-19"), pd.Timestamp("2021-07-26"), color="#cccccc", alpha=.6)
    a1.annotate("三級警戒\n2021/5/19～7/26", (pd.Timestamp("2021-06-20"), nat.loc["2021-06"]), xytext=(15, -5),
                textcoords="offset points", fontsize=9, color=TEXT_2)
    for i, s in enumerate(top):
        a2.plot(tcm.index.to_timestamp(), tcm[s].values, color=COLORS[i], lw=1.6, label=s)
    a2.axvspan(pd.Timestamp("2021-05-19"), pd.Timestamp("2021-07-26"), color="#cccccc", alpha=.6)
    a2.set_title("臺中市進站人數前 5 名車站：每天平均進站（千人）", loc="left")
    a2.legend(ncol=5, frameon=False, loc="upper left")
    fig.savefig(FIG_DIR / "tra_trend.png")
    plt.close(fig)

    # ---------- 2. 臺中各站：假日 ÷ 平日 ----------
    r = tc[(tc.date >= "2024-01-01") & (tc.date < "2026-01-01")].copy()
    r["假日"] = r.date.dt.day_of_week >= 5          # 先用週六日當假日（之後會換成人事總處的放假日）
    g = r.groupby(["sta_name", "假日"]).entries.mean().unstack()
    g.columns = ["平日", "假日"]
    g["比值"] = g["假日"] / g["平日"]
    g["每天平均"] = r.groupby("sta_name").entries.mean()
    fig, ax = plt.subplots(figsize=(9, 6))
    ax.scatter(g["每天平均"], g["比值"], s=40, color=COLORS[0], edgecolor="white", linewidth=1.5, zorder=3)
    for name, row in g.iterrows():
        ax.annotate(name, (row["每天平均"], row["比值"]), xytext=(5, 3), textcoords="offset points", fontsize=9)
    ax.axhline(1, color=TEXT_2, lw=1, ls="--")
    ax.set_xscale("log")
    ax.set_xlabel("每天平均進站人數（對數刻度）")
    ax.set_ylabel("週末 ÷ 平日 進站人數")
    ax.set_title("臺中市 23 站（2024～2025）：虛線以上＝週末人比較多", loc="left")
    fig.savefig(FIG_DIR / "tra_taichung_weekend.png")
    plt.close(fig)
    print(g.sort_values("比值").round(2).to_string())

    # ---------- 3. 為什麼要取 log：臺中各站每月進站人數（訓練期 2015～2023） ----------
    mm = tc[(tc.date >= "2015-01-01") & (tc.date < "2024-01-01")]
    mm = mm.groupby([mm.date.dt.to_period("M"), "sta_name"]).entries.sum().reset_index()
    order = mm.groupby("sta_name").entries.median().sort_values().index.tolist()
    data = [mm[mm.sta_name == s].entries.values for s in order]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 6.2), sharey=True)
    for ax, logx, title in ((a1, False, "原始人數：臺中站一枝獨秀，其他站擠在左邊"),
                            (a2, True, "取 log 之後：大站小站都看得清楚")):
        ax.boxplot(data, orientation="horizontal", widths=.6, showfliers=False, patch_artist=True,
                   boxprops=dict(facecolor=COLORS[0], edgecolor=COLORS[0], alpha=.35),
                   medianprops=dict(color=COLORS[0], lw=2), whiskerprops=dict(color=TEXT_2), capprops=dict(color=TEXT_2))
        ax.set_yticks(range(1, len(order) + 1), order)
        ax.set_title(title, loc="left", fontsize=12)
        if logx:
            ax.set_xscale("log")
            ax.set_xlabel("每月進站人數（對數刻度）")
        else:
            ax.set_xlabel("每月進站人數（萬人）")
            ax.xaxis.set_major_formatter(lambda v, _: f"{v / 1e4:.0f}")
        ax.grid(axis="y", visible=False)
    fig.savefig(FIG_DIR / "eda_log.png")
    plt.close(fig)

    # ---------- 4. 有地方活動的車站（大甲、白沙屯、光復）：每天進出站人數（2024～2025），標上新聞查證過的事件 ----------
    dd = d[(d.date >= "2024-01-01") & (d.date < "2026-01-01")]
    events = [("大甲", [("2024-04-05", "大甲媽祖遶境起駕\n2024/4/5"), ("2025-04-04", "遶境起駕\n2025/4/4")]),
              ("白沙屯", [("2024-03-17", "白沙屯媽祖進香\n2024/3"), ("2025-05-01", "進香出發\n2025/5/1")]),
              ("光復", [("2025-09-28", "花蓮堰塞湖災後\n志工湧入 2025/9 底")])]
    fig, axes = plt.subplots(3, 1, figsize=(12, 7.4), sharex=True)
    for ax, (name, evs) in zip(axes, events):
        g = dd[dd.sta_name == name].set_index("date")
        tot = (g.entries + g.exits) / 1e4
        ax.plot(tot.index, tot.values, color=COLORS[0], lw=1)
        med = tot.median()
        ax.axhline(med, color=TEXT_2, lw=1, ls="--")
        for day, label in evs:
            y = tot.loc[pd.Timestamp(day) - pd.Timedelta(days=3):pd.Timestamp(day) + pd.Timedelta(days=3)].max()
            ax.annotate(label, (pd.Timestamp(day), y), xytext=(14, -6), textcoords="offset points", fontsize=10,
                        va="top", color="#191919")
        ax.set_title(f"{name}站：每天進＋出站（萬人次）　平常約 {med * 1e4:,.0f} 人次（虛線）", loc="left", fontsize=12)
        ax.set_ylim(0, tot.max() * 1.15)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "event_peaks.png")
    plt.close(fig)


# ===========================================================================
# 步驟 4　前置處理：每日加總成每月
# ===========================================================================
# 步驟 3：把每日資料加總成「一站一個月一列」的 tra_monthly.csv（全國所有車站）
#
# 輸入：data/processed/tra_daily.csv.gz（步驟 1）
# 做了什麼：
#   1. 每站每月加總進站、出站人數，並記錄「當月有幾天有資料」。
#   2. 有資料的天數 < 當月天數 → complete = 0（例如新站開幕的那個月、資料有缺值），建模時不用。
#   3. 只留到 LAST_MONTH（2026/11）；2026/12 只有 1 天。
#   4. 檢查：全國每月加總和每日加總一致、臺中各站從哪個月開始有資料。
#
# 輸出：data/processed/tra_monthly.csv、tra_monthly_檢查報告.txt
def step04_build_monthly():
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


# ===========================================================================
# 步驟 5　轉換：建立特徵
# ===========================================================================
# 步驟 4：做建模用的兩張特徵表
#
# A. features_taichung.csv：臺中市各站「一站一個月一列」（迴歸、KNN 用）
#    目標 entries＝當月進站人數。特徵都是「這個月開始前就知道」的資訊：
#      year, month, days_in_month（當月天數）, holiday_days（放假天數）, spring_days（春節連假天數）,
#      lag1_entries（上個月進站）, lag12_entries（去年同月進站）,
#      covid_lv3_days(_lag1/_lag12)（當月／上個月／去年同月有幾天在全國三級警戒；事後解釋用）
#    不可以用同一個月的「出站人數」當特徵：出站和進站幾乎一樣多，等於偷看答案。
#    切分（依時間，不打散）：2015～2023 訓練（2014 缺前一年日曆，建模時排除）、2024～2026/11 測試。
#      當月、上個月或去年同月資料不完整或沒有（例如 2018/10 新開的五權等 5 站，開站後第一年沒有去年同月）→ drop。
#
# B. station_profile.csv：全國各站一列（k-means 分群用），用 2024～2025 兩整年的每日資料：
#      avg_daily     平均每天進站（取 log，否則臺北站會把其他站全壓扁）
#      holiday_ratio 放假日 ÷ 上班日 的平均進站（> 1 觀光型、< 1 通勤型）
#      spring_ratio  春節連假 ÷ 上班日 的平均進站（返鄉站會特別高）
#      out_in_ratio  出站 ÷ 進站
#      cv_daily      上班日進站的變異係數（每天穩不穩）
#    只留兩年都有完整資料、平均每天進站 ≥ 50 人的站（太小的站比例會亂跳）。
#
# 縮放（StandardScaler）不在這裡做，建模時「只用訓練資料 fit」。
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


def step05_build_features():
    log = []
    build_taichung(log)
    build_profile(log)
    text = "\n\n".join(log)
    (PROCESSED / "features_檢查報告.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


# ===========================================================================
# 步驟 6　迴歸：預測臺中各站下個月進站人數
# ===========================================================================
# 步驟 5：迴歸預測臺中市各站「下個月進站人數」，和兩個簡單基準比較
#
# 輸入：data/processed/features_taichung.csv（步驟 4）
# 做法：
#   1. 目標取 log：y = log(當月進站人數)。原因見 common.load_model_table() 的說明。
#   2. 依時間切分：2015～2023 訓練（2014 沒有前一年的日曆）、2024～2026/11 測試，不打散。
#   3. StandardScaler 包在 Pipeline 裡，只用訓練資料 fit。
#   4. 預測方式是「往前一個月」：預測某月時，已知上個月、去年同月的實際人數。
#   5. 比較：
#        基準 A「跟去年同月一樣」、基準 B「跟上個月一樣」、
#        線性迴歸、脊迴歸（alpha 用訓練期的時間序列交叉驗證挑）。
#   6. 評分換回「人數」：MAE（平均差幾人）、RMSE、R²，以及 MAPE（平均差幾 %）。
#      因為大站小站差上百倍，另外看「每一站」的 MAPE，避免整體 R² 很高卻沒意義。
#
# 輸出：
#   outputs/tables/regression_metrics.csv、regression_by_station.csv、regression_coefficients.csv、
#                  regression_predictions.csv
#   outputs/figures/regression_taichung_station.png（臺中站：實際 vs 預測）
#   outputs/figures/regression_station_mape.png（各站 MAPE：模型 vs 去年同月）
#   outputs/figures/regression_coefficients.png（標準化係數）
VALID_YEARS_reg = [2019, 2020, 2021, 2022, 2023]   # 交叉驗證：每次用「之前的年份」訓練、驗證這一年


def scores(y, p):
    return {"MAE（人/月）": mean_absolute_error(y, p), "RMSE（人/月）": mean_squared_error(y, p) ** 0.5,
            "R²": r2_score(y, p), "MAPE（%）": float(np.mean(np.abs(p - y) / y) * 100)}


def pick_alpha(train):
    """脊迴歸的 alpha：在訓練期內做時間序列交叉驗證，看 log 誤差（三級警戒月份不評分）。"""
    rows = []
    for a in (0.01, 0.1, 1, 10, 100):
        err = []
        for vy in VALID_YEARS_reg:
            tr, va = train[train.year < vy], train[(train.year == vy) & (train.covid_lv3_days == 0)]
            m = make_pipeline(StandardScaler(), Ridge(alpha=a)).fit(tr[REG_FEATURES], tr.log_entries)
            err += list(np.abs(m.predict(va[REG_FEATURES]) - va.log_entries))
        rows.append({"alpha": a, "驗證期平均 |log 誤差|": np.mean(err)})
    cv = pd.DataFrame(rows)
    return float(cv.loc[cv["驗證期平均 |log 誤差|"].idxmin(), "alpha"]), cv


def step06_regression():
    plt = setup_plot()
    f = load_model_table()
    train, test = f[f.split == "train"].copy(), f[f.split == "test"].copy()
    print(f"訓練 {len(train)} 列（{train.year.min()}～{train.year.max()}），測試 {len(test)} 列（{test.year.min()}～{test.year.max()}）")

    alpha, cv = pick_alpha(train)
    models = {"線性迴歸": make_pipeline(StandardScaler(), LinearRegression()),
              "脊迴歸": make_pipeline(StandardScaler(), Ridge(alpha=alpha))}
    pred = {"基準：跟去年同月一樣": test.lag12_entries.values, "基準：跟上個月一樣": test.lag1_entries.values}
    for name, m in models.items():
        m.fit(train[REG_FEATURES], train.log_entries)            # 只用訓練資料 fit（含縮放）
        pred[name] = np.exp(m.predict(test[REG_FEATURES]))       # log 換回人數

    y = test.entries.values
    met = pd.DataFrame({k: scores(y, p) for k, p in pred.items()}).T
    lv3 = (test.covid_lv3_days == 0).values                      # 測試期沒有三級警戒，留著當檢查
    met.round(3).to_csv(TABLE_DIR / "regression_metrics.csv", encoding="utf-8-sig")
    cv.to_csv(TABLE_DIR / "regression_ridge_cv.csv", index=False, encoding="utf-8-sig")
    print(f"\n脊迴歸 alpha（交叉驗證）＝ {alpha}\n" + cv.round(4).to_string(index=False))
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


# ===========================================================================
# 步驟 7　比較 5 種迴歸模型
# ===========================================================================
# 步驟 5b：為什麼選脊迴歸？—— 和其他 4 種常見迴歸模型比一比
#
# 輸入：data/processed/features_taichung.csv（步驟 4，經 common.load_model_table() 讀入）
# 做法：
#   1. 5 種模型用「完全相同」的特徵、目標（log 人數）、切分方式：
#        線性迴歸、脊迴歸、KNN 迴歸、隨機森林、梯度提升。
#      每種都包在 Pipeline 裡（StandardScaler → 模型），縮放只用訓練資料 fit。
#   2. 挑模型只看「驗證期」：和 model_regression.py 一樣的時間序列交叉驗證，
#      輪流把 2019～2023 年當驗證年，每次只用「更早的年份」訓練（三級警戒月份不評分）。
#   3. 另外算「訓練期」誤差（看自己背過的資料準不準）：
#      訓練誤差很小、驗證誤差卻大很多 → 過度配適（等於把答案背起來）。
#   4. 測試期（2024～2026/11）只當參考，不拿來挑模型（否則等於偷看答案）。
#   5. 評分：MAPE（平均差幾 %），換回人數再算；基準是「跟去年同月一樣」。
#
# 輸出：
#   outputs/tables/model_comparison.csv
#   outputs/figures/model_comparison.png（訓練期 vs 驗證期誤差率）
def mape(y, p):
    """平均差幾 %（人數尺度）。"""
    return float(np.mean(np.abs(p - y) / y) * 100)


def make_models(alpha):
    """5 種模型；樹模型固定 random_state，結果才能重現。"""
    return {
        "線性迴歸": LinearRegression(),
        "脊迴歸": Ridge(alpha=alpha),
        "KNN 迴歸": KNeighborsRegressor(n_neighbors=10),
        "隨機森林": RandomForestRegressor(n_estimators=300, min_samples_leaf=2, random_state=0, n_jobs=-1),
        "梯度提升": GradientBoostingRegressor(n_estimators=300, max_depth=3, random_state=0),
    }


def step07_model_compare():
    plt = setup_plot()
    f = load_model_table()
    train, test = f[f.split == "train"].copy(), f[f.split == "test"].copy()
    alpha, _ = pick_alpha(train)                      # 和 model_regression.py 選出的 alpha 相同

    rows = []
    for name, est in make_models(alpha).items():
        # (1) 驗證期：時間序列交叉驗證
        ys, ps = [], []
        for vy in VALID_YEARS_reg:
            tr, va = train[train.year < vy], train[(train.year == vy) & (train.covid_lv3_days == 0)]
            m = make_pipeline(StandardScaler(), est).fit(tr[REG_FEATURES], tr.log_entries)
            ys += list(va.entries); ps += list(np.exp(m.predict(va[REG_FEATURES])))
        val = mape(np.array(ys), np.array(ps))
        # (2) 訓練期與測試期：用全部訓練資料 fit 一次
        m = make_pipeline(StandardScaler(), est).fit(train[REG_FEATURES], train.log_entries)
        trn = mape(train.entries.values, np.exp(m.predict(train[REG_FEATURES])))
        tst = mape(test.entries.values, np.exp(m.predict(test[REG_FEATURES])))
        rows.append({"模型": name, "訓練期 MAPE（%）": trn, "驗證期 MAPE（%）": val, "測試期 MAPE（%）": tst})

    # 基準：跟去年同月一樣（不用訓練，所以沒有訓練期誤差）
    va_all = train[(train.year.isin(VALID_YEARS_reg)) & (train.covid_lv3_days == 0)]
    rows.append({"模型": "基準：跟去年同月一樣", "訓練期 MAPE（%）": np.nan,
                 "驗證期 MAPE（%）": mape(va_all.entries.values, va_all.lag12_entries.values),
                 "測試期 MAPE（%）": mape(test.entries.values, test.lag12_entries.values)})

    res = pd.DataFrame(rows).set_index("模型")
    res.round(2).to_csv(TABLE_DIR / "model_comparison.csv", encoding="utf-8-sig")
    print(res.round(2).to_string())

    # ---- 圖：訓練期 vs 驗證期誤差率（差距大＝背答案） ----
    r = res.drop(index="基準：跟去年同月一樣").sort_values("驗證期 MAPE（%）", ascending=False)
    base = res.loc["基準：跟去年同月一樣", "驗證期 MAPE（%）"]
    fig, ax = plt.subplots(figsize=(9, 5))
    yy = np.arange(len(r)); h = 0.36
    for k, (col, lab, c) in enumerate([("訓練期 MAPE（%）", "訓練期（背過的資料）", COLORS[0]),
                                       ("驗證期 MAPE（%）", "驗證期（沒看過的年份）", COLORS[1])]):
        pos = yy + (h / 2 if k == 0 else -h / 2)
        ax.barh(pos, r[col], height=h - 0.04, color=c, label=lab)
        for p_, v in zip(pos, r[col]):
            ax.text(v + 0.15, p_, f"{v:.1f}%", va="center", fontsize=10, color=TEXT_2)
    ax.axvline(base, color="#888", ls="--", lw=1.2)
    ax.text(base + 0.3, len(r) / 2 - 0.5, f"基準：\n跟去年同月一樣\n{base:.1f}%", fontsize=10, color=TEXT_2, va="center")
    ax.set_yticks(yy, r.index); ax.set_xlabel("誤差率 MAPE（%），越小越準")
    ax.set_title("5 種迴歸模型：訓練期與驗證期誤差率（臺中 23 站，2019～2023 輪流驗證）", fontsize=12)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, frameon=False)
    ax.set_xlim(0, max(r.max().max(), base) * 1.32)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "model_comparison.png")
    print("已輸出 outputs/tables/model_comparison.csv、outputs/figures/model_comparison.png")


# ===========================================================================
# 步驟 8　KNN：預測旺月／平月／淡月
# ===========================================================================
# 步驟 6：KNN（k 鄰近演算法）預測臺中市各站「下個月是旺月、平月還是淡月」
#
# 為什麼不直接分「人多／人少」：臺中站永遠是「人多」，臺中港永遠是「人少」，那只是在分大站小站，沒用。
# 所以改看「這個月對這一站來說算不算忙」：
#   rel = 當月每天平均進站 ÷ 該站「過去 12 個月」的每天平均進站
#   rel 高 → 旺月（例如春節、連假多的月份）；低 → 淡月。
#   分界值：只用訓練資料（2015～2023）的 rel 三等分決定。
#
# 特徵（都是這個月開始前就知道的）：
#   month、days_in_month、holiday_days、spring_days、
#   rel_lag1（上個月的 rel）、rel_lag12（去年同月的 rel）、三級警戒天數（事後解釋用）
# 應用：車站排班、站務人力、清潔與保全——提前一個月知道哪些站會忙。
#
# 選 k：訓練期內的時間序列交叉驗證（驗證 2019～2023 每一年，用之前的年份訓練），看 macro-F1；
#      三級警戒月份不評分。StandardScaler 包在 Pipeline 裡，只用訓練資料 fit。
#      KNN 用「距離」找鄰居，不縮放的話天數（0～31）會蓋過比值（約 0.5～1.5）。
# 基準：直接猜「和去年同月同一類」。
#
# 輸出：outputs/tables/knn_metrics.csv、knn_cv_scores.csv、knn_thresholds.csv、knn_predictions.csv
#       outputs/figures/knn_confusion.png、knn_confusion_slide.png（簡報版）、knn_k_selection.png
CLASSES = ["淡月", "平月", "旺月"]
FEATS_knn = ["month", "days_in_month", "holiday_days", "spring_days", "rel_lag1", "rel_lag12",
         "covid_lv3_days", "covid_lv3_days_lag1", "covid_lv3_days_lag12"]
VALID_YEARS_knn = [2019, 2020, 2021, 2022, 2023]


def add_rel(f):
    """算每站每月的 rel，以及 rel 的落後值（用完整的月份網格，shift 才不會錯位）。"""
    m = pd.read_csv(PROCESSED / "tra_monthly.csv", dtype={"sta_code": str})
    m = m[m.sta_code.isin(f.sta_code.unique())]
    m["per_day"] = np.where(m.complete == 1, m.entries / m.days_in_month, np.nan)
    grid = m.pivot_table(index=["year", "month"], columns="sta_code", values="per_day")  # 列＝月份、欄＝車站
    base = grid.rolling(12, min_periods=12).mean().shift(1)   # 過去 12 個月（不含當月）都要有資料
    rel = grid / base
    out = pd.concat({"rel": rel.stack(), "rel_lag1": rel.shift(1).stack(), "rel_lag12": rel.shift(12).stack()},
                    axis=1).reset_index()
    return f.merge(out, on=["year", "month", "sta_code"], how="left")


def to_class(values, cuts):
    return pd.cut(values, [-np.inf, cuts[0], cuts[1], np.inf], labels=CLASSES).astype(str)


def knn(k):
    return make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=k))


def step08_knn():
    plt = setup_plot()
    f = add_rel(load_model_table())
    f = f[(f.split != "drop") & f[["rel", "rel_lag1", "rel_lag12"]].notna().all(axis=1)].copy()
    train, test = f[f.split == "train"].copy(), f[f.split == "test"].copy()
    cuts = train.rel.quantile([1 / 3, 2 / 3]).values                 # 分界值只用訓練資料
    for d in (train, test):
        d["cls"] = to_class(d.rel, cuts)
        d["cls_lag12"] = to_class(d.rel_lag12, cuts)
    pd.DataFrame({"分界": ["淡月／平月", "平月／旺月"], "rel": cuts}).round(4).to_csv(
        TABLE_DIR / "knn_thresholds.csv", index=False, encoding="utf-8-sig")
    print(f"訓練 {len(train)} 列、測試 {len(test)} 列；分界值 rel = {cuts.round(3)}"
          f"（低於 {cuts[0]:.3f} 淡月，高於 {cuts[1]:.3f} 旺月）")
    print("測試期各類比例：", test.cls.value_counts(normalize=True).round(2).to_dict())

    # 選 k
    rows = []
    for k in range(1, 42, 2):
        yt, yp = [], []
        for vy in VALID_YEARS_knn:
            tr, va = train[train.year < vy], train[(train.year == vy) & (train.covid_lv3_days == 0)]
            yt += list(va.cls)
            yp += list(knn(k).fit(tr[FEATS_knn], tr.cls).predict(va[FEATS_knn]))
        rows.append({"k": k, "macro-F1": f1_score(yt, yp, average="macro", labels=CLASSES)})
    cv = pd.DataFrame(rows)
    k = int(cv.loc[cv["macro-F1"].idxmax(), "k"])
    # 基準在同樣的驗證年份上的成績（公平比較）
    va = train[train.year.isin(VALID_YEARS_knn) & (train.covid_lv3_days == 0)]
    base_cv = f1_score(va.cls, va.cls_lag12, average="macro", labels=CLASSES)
    print(f"驗證期 macro-F1：KNN 最好 {cv['macro-F1'].max():.3f}；基準「和去年同月同一類」{base_cv:.3f}")
    cv.round(4).to_csv(TABLE_DIR / "knn_cv_scores.csv", index=False, encoding="utf-8-sig")
    print(f"交叉驗證選 k = {k}（macro-F1 {cv['macro-F1'].max():.3f}）")

    model = knn(k).fit(train[FEATS_knn], train.cls)
    test["pred"] = model.predict(test[FEATS_knn])
    met = pd.DataFrame({
        f"KNN（k={k}）": {"正確率": accuracy_score(test.cls, test.pred),
                         "macro-F1": f1_score(test.cls, test.pred, average="macro", labels=CLASSES)},
        "基準：和去年同月同一類": {"正確率": accuracy_score(test.cls, test.cls_lag12),
                          "macro-F1": f1_score(test.cls, test.cls_lag12, average="macro", labels=CLASSES)},
        "基準：全部猜最多的那類": {"正確率": test.cls.value_counts(normalize=True).max(), "macro-F1": np.nan},
    }).T
    met["驗證期 macro-F1（2019～2023）"] = [cv["macro-F1"].max(), base_cv, np.nan]
    met.round(3).to_csv(TABLE_DIR / "knn_metrics.csv", encoding="utf-8-sig")
    print("\n=== 測試期（2024/1～2026/11）===\n" + met.round(3).to_string())
    test[["sta_name", "year", "month", "rel", "cls", "pred", "cls_lag12"]].round(4).to_csv(
        TABLE_DIR / "knn_predictions.csv", index=False, encoding="utf-8-sig")

    # 每個月份猜對幾 %（看哪些月份難）
    acc_m = (test.cls == test.pred).groupby(test.month).mean().round(2)
    print("各月份正確率：", acc_m.to_dict())

    # ---------- 圖：混淆矩陣（KNN、基準） ----------
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("b", ["#ffffff", COLORS[0]])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, (title, pred) in zip(axes, [(f"KNN（k={k}）", test.pred), ("基準：和去年同月同一類", test.cls_lag12)]):
        cm = confusion_matrix(test.cls, pred, labels=CLASSES)
        ax.imshow(cm, cmap=cmap, vmin=0, vmax=cm.max())
        for i in range(3):
            for j in range(3):
                ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=14,
                        color="white" if cm[i, j] > cm.max() * 0.6 else "#191919")
        ax.set_xticks(range(3), CLASSES)
        ax.set_yticks(range(3), CLASSES)
        ax.set_xlabel("預測")
        ax.set_ylabel("實際")
        ax.grid(False)
        acc = accuracy_score(test.cls, pred)
        ax.set_title(f"{title}　正確率 {acc:.0%}", loc="left")
    fig.suptitle("臺中市 23 站 × 測試期每個月：旺月／平月／淡月", x=0.02, ha="left", fontsize=13)
    fig.savefig(FIG_DIR / "knn_confusion.png")
    plt.close(fig)

    # ---------- 簡報版：只畫 KNN，字放大；並算「猜錯的有幾成只差一級」 ----------
    cm = confusion_matrix(test.cls, test.pred, labels=CLASSES)
    wrong = cm.sum() - np.trace(cm)
    near = sum(cm[i, j] for i in range(3) for j in range(3) if abs(i - j) == 1)   # 旺↔平、平↔淡
    fig, ax = plt.subplots(figsize=(6.4, 5.6))
    # 顏色分三種：藍＝猜對、白＝差一級、黃＝差兩級（旺淡顛倒）
    names, fills = ["猜對", "差一級", "差兩級"], ["#BFD9F7", "#FFFFFF", "#FBE3A0"]
    for i in range(3):
        for j in range(3):
            step = abs(i - j)                      # 猜的和實際差幾級
            ax.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, facecolor=fills[step], edgecolor="#C9CED6", lw=1.2))
            ax.text(j, i - .1, cm[i, j], ha="center", va="center", fontsize=25, fontweight="bold", color="#191919")
            ax.text(j, i + .24, names[step], ha="center", va="center", fontsize=15, color="#191919")
    ax.set_xlim(-.5, 2.5)
    ax.set_ylim(2.5, -.5)
    ax.set_aspect("equal")
    ax.set_xticks(range(3), CLASSES, fontsize=15)
    ax.set_yticks(range(3), CLASSES, fontsize=15)
    ax.set_xlabel("預測", fontsize=14)
    ax.set_ylabel("實際", fontsize=14)
    ax.grid(False)
    ax.set_title(f"KNN（k={k}）：猜對 {np.trace(cm) / cm.sum():.0%}，猜錯的 {near / wrong:.0%} 只差一級", loc="left", fontsize=14)
    fig.savefig(FIG_DIR / "knn_confusion_slide.png")
    plt.close(fig)
    print(f"猜錯 {wrong} 筆，其中 {near} 筆（{near / wrong:.0%}）只差一級")

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(cv.k, cv["macro-F1"], marker="o", color=COLORS[0], ms=5)
    ax.scatter([k], [cv["macro-F1"].max()], s=120, facecolor="none", edgecolor=COLORS[1], lw=2, zorder=3)
    ax.annotate(f"k = {k}", (k, cv["macro-F1"].max()), xytext=(8, 8), textcoords="offset points")
    ax.set_xlabel("k（鄰居數）")
    ax.set_ylabel("驗證期 macro-F1")
    ax.set_title("KNN 選 k：訓練期內時間序列交叉驗證（2019～2023）", loc="left")
    fig.savefig(FIG_DIR / "knn_k_selection.png")
    plt.close(fig)


# ===========================================================================
# 步驟 9　k-means：全國車站分群
# ===========================================================================
# 步驟 7：k-means 把全國臺鐵車站分群（車站類型）
#
# 輸入：data/processed/station_profile.csv（步驟 4；2024～2025，平均每天 ≥ 50 人的 172 站）
# 特徵（4 個）：
#   log_avg_daily  每天平均進站（取 log10：臺北站 6 萬多、小站幾十人，不取 log 大站會自成一群）
#   holiday_ratio  放假日 ÷ 上班日（> 1 觀光型、< 1 通勤型）
#   spring_ratio   春節連假 ÷ 上班日（返鄉、進香）
#   cv_daily       上班日每天人數的變異係數（每天穩不穩）
#   不放 out_in_ratio：大部分站都接近 1，少數極端值（例如只進不出的站）會自己成一群，沒有解釋力。
# 縮放：4 個特徵單位不同，k-means 用距離分群，先用 StandardScaler 縮放。
#      k-means 在這裡是「描述」車站，不預測未來，所以不切訓練／測試。
# 選 k：k = 2～8，看手肘法（inertia）和輪廓係數。
#      規則（事先定好）：輪廓係數和最高值差不到 0.02 的 k 裡，選手肘位置（inertia 下降開始變慢）的那個；
#      手肘不在這些 k 裡時，選其中最大的 k。
#      只選輪廓係數最高的 k=2，通常只會分出「大站／小站」，看不出車站類型。
#
# 輸出：outputs/tables/kmeans_k_selection.csv、kmeans_clusters.csv、kmeans_summary.csv
#       outputs/figures/kmeans_k_selection.png、kmeans_scatter.png、kmeans_map.png
FEATS_km = ["log_avg_daily", "holiday_ratio", "spring_ratio", "cv_daily"]


def step09_kmeans():
    plt = setup_plot()
    p = pd.read_csv(PROCESSED / "station_profile.csv", dtype={"sta_code": str})
    st = pd.read_csv(PROCESSED / "stations.csv", dtype={"sta_code": str})[["sta_code", "lat", "lon"]]
    p = p.merge(st, on="sta_code", how="left")
    X = StandardScaler().fit_transform(p[FEATS_km])

    rows = []
    for k in range(2, 9):
        km = KMeans(n_clusters=k, n_init=20, random_state=0).fit(X)
        rows.append({"k": k, "inertia": km.inertia_, "輪廓係數": silhouette_score(X, km.labels_)})
    ks = pd.DataFrame(rows)
    ks.round(4).to_csv(TABLE_DIR / "kmeans_k_selection.csv", index=False, encoding="utf-8-sig")
    print(ks.round(3).to_string(index=False))

    # 手肘：每多一群，inertia 少掉多少；下降量第一次小於前一次的一半 → 手肘
    ks["下降"] = -ks.inertia.diff()
    near = ks[ks["輪廓係數"] >= ks["輪廓係數"].max() - 0.02].k
    drops = ks.set_index("k")["下降"]
    elbow = next((k for k in range(3, 8) if drops.get(k + 1, 0) < drops[k] / 2), 4)
    k = elbow if elbow in set(near) else int(near.max())
    print(f"輪廓係數接近最高的 k：{list(near)}；手肘 k = {elbow} → 選 k = {k}")

    km = KMeans(n_clusters=k, n_init=20, random_state=0).fit(X)
    p["cluster"] = km.labels_
    summ = p.groupby("cluster").agg(站數=("sta_name", "size"), 每天平均進站中位數=("avg_daily", "median"),
                                    假日比=("holiday_ratio", "mean"), 春節比=("spring_ratio", "mean"),
                                    變異係數=("cv_daily", "mean"))
    summ["代表車站"] = p.sort_values("avg_daily", ascending=False).groupby("cluster").sta_name.apply(
        lambda s: "、".join(s.head(6)))
    print(summ.round(2).to_string())
    print("臺中市各站：\n" + p[p.county == "臺中市"].sort_values("cluster")[["sta_name", "cluster"]]
          .groupby("cluster").sta_name.apply("、".join).to_string())

    # 依特徵替每一群取名字（k=4 時）：最大站那群、變異最大那群、假日比最低那群、剩下那群
    if k == 4:
        names = {}
        names[summ["每天平均進站中位數"].idxmax()] = "大型轉運站"
        names[summ.drop(index=list(names))["變異係數"].idxmax()] = "活動尖峰站"
        names[summ.drop(index=list(names))["假日比"].idxmin()] = "通勤站"
        names[summ.drop(index=list(names)).index[0]] = "假日／返鄉站"
    else:
        names = {c: f"第 {c + 1} 群" for c in summ.index}
    p["群名"] = p.cluster.map(names)
    summ.insert(0, "群名", summ.index.map(names))
    summ.round(3).to_csv(TABLE_DIR / "kmeans_summary.csv", encoding="utf-8-sig")
    p.round(4).to_csv(TABLE_DIR / "kmeans_clusters.csv", index=False, encoding="utf-8-sig")
    order = ["大型轉運站", "通勤站", "假日／返鄉站", "活動尖峰站"] if k == 4 else list(names.values())
    color = {n: COLORS[i] for i, n in enumerate(order)}

    # ---------- 圖 1：選 k ----------
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4))
    a1.plot(ks.k, ks.inertia, marker="o", color=COLORS[0])
    a1.set_title("手肘法：群內距離平方和", loc="left")
    a2.plot(ks.k, ks["輪廓係數"], marker="o", color=COLORS[0])
    a2.set_title("輪廓係數（越高分得越清楚）", loc="left")
    for ax in (a1, a2):
        ax.axvline(k, color=COLORS[1], ls="--", lw=1.2)
        ax.set_xlabel("k（群數）")
    a1.annotate(f"選 k = {k}", (k, ks.set_index("k").inertia[k]), xytext=(8, 8), textcoords="offset points")
    fig.savefig(FIG_DIR / "kmeans_k_selection.png")
    plt.close(fig)

    # ---------- 圖 2：分群散佈圖 ----------
    fig, ax = plt.subplots(figsize=(10, 6.5))
    for n in order:
        g = p[p["群名"] == n]
        ax.scatter(g.avg_daily, g.holiday_ratio, s=46, color=color[n], edgecolor="white", linewidth=1.2,
                   label=f"{n}（{len(g)} 站）", zorder=3)
    label = set(p.nlargest(6, "avg_daily").sta_name) | set(p.nlargest(6, "cv_daily").sta_name) \
        | set(p.nsmallest(3, "holiday_ratio").sta_name) | set(p.nlargest(3, "holiday_ratio").sta_name)
    for _, r in p[p.sta_name.isin(label)].iterrows():
        ax.annotate(r.sta_name, (r.avg_daily, r.holiday_ratio), xytext=(5, 3), textcoords="offset points", fontsize=9)
    ax.axhline(1, color=TEXT_2, lw=1, ls="--")
    ax.set_xscale("log")
    ax.set_xlabel("每天平均進站人數（對數刻度）")
    ax.set_ylabel("放假日 ÷ 上班日 進站人數")
    ax.set_title(f"k-means 把 {len(p)} 個車站分成 {k} 群（2024～2025）", loc="left")
    ax.legend(frameon=False, loc="upper right")
    fig.savefig(FIG_DIR / "kmeans_scatter.png")
    plt.close(fig)

    # ---------- 圖 3：分群地圖（經緯度散佈，不需要底圖套件） ----------
    fig, ax = plt.subplots(figsize=(6.2, 8.6))
    for n in order:
        g = p[p["群名"] == n]
        ax.scatter(g.lon, g.lat, s=np.clip(g.avg_daily / 300, 12, 260), color=color[n], alpha=.85,
                   edgecolor="white", linewidth=.8, label=n, zorder=3)
    ax.set_aspect(1 / np.cos(np.radians(23.7)))
    ax.set_xticks([])
    ax.set_yticks([])
    ax.grid(False)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_title("車站類型分布（點越大＝人越多）", loc="left")
    # 圖例的點用同樣大小（不然會跟著第一個站的大小變）
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], marker="o", ls="", color=color[n], markersize=9, label=n) for n in order]
    ax.legend(handles=handles, frameon=False, loc="lower right")
    fig.savefig(FIG_DIR / "kmeans_map.png")
    plt.close(fig)
    print(summ.round(2).to_string())


# ===========================================================================
# 步驟 10　相關分析、特徵縮放、殘差圖
# ===========================================================================
# 步驟 6c：補充圖（對應課本第 13、15 章）
#
#   1. 相關係數熱力圖（課本 13-1-3）：迴歸特徵兩兩之間、以及和目標的相關係數（只用訓練資料）。
#   2. 特徵縮放比較（課本 13-2）：同樣的 KNN 特徵「不縮放／最小最大值縮放／標準化」長什麼樣子，
#      以及 KNN 在模擬考（驗證期 2019～2023）的 macro-F1，說明為什麼選標準化（StandardScaler）。
#   2b. 相關分析：每個特徵和目標的皮爾森相關係數 r、決定係數 R²（＝r²）、正負與強弱判讀、白話原因；
#       另外算「同一站自己比」（扣掉大站小站的差別）。
#   2c. 前處理前後：標準化（Z-score）與正規化（最小最大值）前後的平均、標準差、最小、最大；
#       以「上個月進站人數」畫出 原始 → log → 標準化 → 正規化 的分布。
#   3. 殘差圖（課本 15-3-4）：脊迴歸測試期每一站每一個月的「實際 − 預測」，看誤差有沒有偏一邊、哪些站特別不準。
#
# 輸入：data/processed/features_taichung.csv（透過 common.load_model_table）、outputs/tables/regression_predictions.csv
# 輸出：outputs/figures/corr_heatmap.png（報告）、corr_heatmap_slide.png（簡報，只留重點特徵）、model_comparison_slide.png、knn_k_selection_slide.png（簡報版）、scaling_compare.png、regression_residuals.png、preprocess_steps.png（報告）、preprocess_slide.png（簡報）
#       outputs/tables/correlation_r_r2.csv（皮爾森 r 與 R²）、scaling_before_after.csv（縮放前後）、scaling_compare.csv、regression_residuals_summary.csv、ridge_vs_linear_coef.csv（線性迴歸 vs 脊迴歸係數穩定度）
# 圖上用的中文名稱
ZH = {"log_entries": "當月進站人數（目標）", "log_lag1_entries": "上個月進站人數", "log_lag12_entries": "去年同月進站人數",
      "holiday_days": "當月放假天數", "holiday_days_lag12": "去年同月放假天數",
      "spring_days": "當月春節天數", "spring_days_lag12": "去年同月春節天數", "days_in_month": "當月天數",
      "covid_lv3_days": "當月三級警戒天數", "covid_lv3_days_lag1": "上月三級警戒天數", "covid_lv3_days_lag12": "去年同月三級警戒天數",
      "month": "月份", "rel_lag1": "上個月相對值", "rel_lag12": "去年同月相對值"}
# 簡報版熱力圖用的短名稱
ZH_SHORT = {"log_entries": "當月人數（目標）", "log_lag1_entries": "上個月人數", "log_lag12_entries": "去年同月人數",
            "holiday_days": "放假天數", "spring_days": "春節天數", "days_in_month": "當月天數", "covid_lv3_days": "三級警戒天數"}


def corr_heatmap(plt, train, cols=None, out="corr_heatmap.png", size=(8.2, 7.2), font=(11, 9.5), short=False):
    """圖 1：相關係數熱力圖。藍＝正相關、紅＝負相關、白＝幾乎無關（顏色以 0 為中心）。
    報告用全部特徵；簡報用 short=True，只留 7 個重點、字放大，投影時才看得清楚。"""
    cols = cols or ["log_entries"] + REG_FEATURES
    c = train[cols].corr()
    fig, ax = plt.subplots(figsize=size)
    im = ax.imshow(c.values, cmap="RdBu", vmin=-1, vmax=1)
    names = [ZH_SHORT.get(x, ZH[x]) if short else ZH[x] for x in cols]
    ax.set_xticks(range(len(cols)), names, rotation=45 if short else 50, ha="right", fontsize=font[0])
    ax.set_yticks(range(len(cols)), names, fontsize=font[0])
    ax.grid(False)
    for i in range(len(cols)):
        for j in range(len(cols)):
            v = c.values[i, j]
            ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=font[1],
                    fontweight="bold" if short else "normal",
                    color="white" if abs(v) > 0.6 else "#191919")
    ax.set_title("特徵之間的相關係數（訓練資料 2015～2023" + ("）" if short else "，人數都取 log）"),
                 loc="left", fontsize=font[0] + 2 if short else None)
    cb = fig.colorbar(im, ax=ax, shrink=0.75)
    if not short:
        cb.set_label("相關係數（−1～1）")
    fig.savefig(FIG_DIR / out)
    plt.close(fig)
    return c


def scaling_compare(plt):
    """圖 2：KNN 特徵三種縮放方式的比較，並算 KNN 模擬考成績。"""
    f = add_rel(load_model_table())
    f = f[(f.split != "drop") & f[["rel", "rel_lag1", "rel_lag12"]].notna().all(axis=1)].copy()
    train = f[f.split == "train"].copy()
    cuts = train.rel.quantile([1 / 3, 2 / 3]).values          # 分界值只用訓練資料（和 model_knn.py 相同）
    train["cls"] = to_class(train.rel, cuts)

    # KNN（k=5，和 model_knn.py 選出的相同）在三種縮放下的模擬考 macro-F1
    ways = {"不縮放": None, "最小最大值縮放": MinMaxScaler, "標準化（StandardScaler）": StandardScaler}
    score = {}
    for name, S in ways.items():
        yt, yp = [], []
        for vy in VALID_YEARS_knn:
            tr, va = train[train.year < vy], train[(train.year == vy) & (train.covid_lv3_days == 0)]
            m = make_pipeline(S(), KNeighborsClassifier(5)) if S else KNeighborsClassifier(5)
            yt += list(va.cls)
            yp += list(m.fit(tr[FEATS_knn], tr.cls).predict(va[FEATS_knn]))
        score[name] = f1_score(yt, yp, average="macro", labels=CLASSES)
    pd.Series(score, name="KNN 驗證期 macro-F1").round(3).to_csv(TABLE_DIR / "scaling_compare.csv", encoding="utf-8-sig")

    # 畫 5 個代表特徵，看縮放前後的範圍
    show = ["month", "days_in_month", "holiday_days", "rel_lag1", "covid_lv3_days"]
    X = train[show]
    data = {"不縮放": X.values,
            "最小最大值縮放": MinMaxScaler().fit_transform(X),
            "標準化（StandardScaler）": StandardScaler().fit_transform(X)}
    fig, axes = plt.subplots(1, 3, figsize=(11, 4.4), sharey=True)
    for ax, (name, v), color in zip(axes, data.items(), [TEXT_2, COLORS[1], COLORS[0]]):
        ax.boxplot(v, orientation="horizontal", widths=0.55, showfliers=True,
                   flierprops={"marker": "o", "markersize": 2.5, "markerfacecolor": color, "markeredgecolor": "none", "alpha": 0.5},
                   boxprops={"color": color}, whiskerprops={"color": color}, capprops={"color": color},
                   medianprops={"color": color, "linewidth": 2.5})
        ax.set_yticks(range(1, len(show) + 1), [ZH[x] for x in show], fontsize=12)
        ax.set_title(f"{name}\nKNN 模擬考分數 {score[name]:.2f}", loc="left", fontsize=13, fontweight="bold")
        ax.grid(axis="y", visible=False)
    axes[0].invert_yaxis()
    axes[0].set_xlabel("原本的單位（月、天、倍）")
    axes[1].set_xlabel("全部壓到 0～1")
    axes[2].set_xlabel("平均 0、標準差 1")
    fig.suptitle("特徵縮放：不縮放時大數字說了算；最小最大值把一般月份擠在一起；標準化最好", x=0.01, ha="left", fontsize=13)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "scaling_compare.png")
    plt.close(fig)
    return score


def residual_plot(plt):
    """圖 3：殘差圖。殘差％＝（實際 − 預測）÷ 實際；越靠近 0 越準，平均分布在 0 上下代表沒有偏一邊。"""
    p = pd.read_csv(TABLE_DIR / "regression_predictions.csv")
    pred = p["脊迴歸"]
    p["res_pct"] = (p.entries - pred) / p.entries * 100
    p["pred"] = pred
    fig, ax = plt.subplots(figsize=(10, 5.2))
    ax.axhspan(-10, 10, color="#e3ecf5", zorder=0, label="±10% 以內")
    ax.axhline(0, color=TEXT_2, linewidth=1)
    # 媽祖遶境經過的海線站，在 4 月（遶境當月）和 5 月（下一個月）特別不準：
    # 4 月人數暴增模型猜不到；5 月模型參考「上個月」暴增的人數，又猜太多
    matsu = p.sta_name.isin(["大甲", "臺中港", "日南", "追分"]) & p.month.isin([4, 5])
    tc = p.sta_name == "臺中"
    LO, HI = -130, 100                                           # 縱軸範圍；超出的點畫在邊上並標出數值
    yv = p.res_pct.clip(LO + 4, HI - 4)
    ax.scatter(p.pred[~matsu & ~tc], yv[~matsu & ~tc], s=14, color="#9aa5b1", alpha=0.6, label="其他站・其他月份", edgecolors="none")
    ax.scatter(p.pred[tc], yv[tc], s=26, color=COLORS[0], label="臺中站", edgecolors="white", linewidths=0.6)
    ax.scatter(p.pred[matsu], yv[matsu], s=34, color=COLORS[1], label="海線 4 站的 4、5 月（媽祖遶境）",
               edgecolors="white", linewidths=0.6)
    for _, r in p[(p.res_pct < LO) | (p.res_pct > HI)].iterrows():   # 超出圖外的點
        ax.annotate(f"{r.sta_name} {r.year}/{r.month}：{r.res_pct:+.0f}%（超出圖外）", (r.pred, yv[_]),
                    xytext=(8, 6), textcoords="offset points", fontsize=9, color=COLORS[1])
    ax.set_xscale("log")
    ax.set_xlabel("脊迴歸預測的當月進站人數（對數刻度）")
    ax.set_ylabel("殘差（實際 − 預測）÷ 實際（%）")
    within = (p.res_pct.abs() <= 10).mean()
    top10 = int(matsu[p.res_pct.abs().nlargest(10).index].sum())   # 最大的 10 個誤差裡，有幾個是媽祖遶境的月份
    ax.set_title(f"殘差圖（測試期 23 站 × 35 個月）：{within:.0%} 的點在 ±10% 內；最大的 10 個誤差有 {top10} 個在媽祖遶境的 4、5 月",
                 loc="left")
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.13), ncol=4)
    ax.set_ylim(LO, HI)
    fig.savefig(FIG_DIR / "regression_residuals.png")
    plt.close(fig)

    # 摘要表：整體和各站的平均殘差（看有沒有偏一邊）
    s = p.groupby("sta_name").res_pct.agg(平均殘差="mean", 平均絕對殘差=lambda x: x.abs().mean()).round(1)
    s.loc["全部"] = [p.res_pct.mean().round(1), p.res_pct.abs().mean().round(1)]
    s.to_csv(TABLE_DIR / "regression_residuals_summary.csv", encoding="utf-8-sig")
    return within, p.res_pct.mean(), top10


def coef_stability(train):
    """表：為什麼選脊迴歸而不是線性迴歸？兩者誤差幾乎一樣，所以看「係數穩不穩」。
    模擬考每一年都重新訓練一次，看「上個月」「去年同月」兩個係數跳動多少（標準差越小越穩）。"""
    alpha, _ = pick_alpha(train)
    pick = ["log_lag1_entries", "log_lag12_entries"]
    rows = []
    for name, M in [("線性迴歸（課本）", LinearRegression()), (f"脊迴歸（alpha={alpha:g}）", Ridge(alpha=alpha))]:
        cs = []
        for vy in VALID_YEARS_reg:
            t = train[train.year < vy]
            m = make_pipeline(StandardScaler(), M).fit(t[REG_FEATURES], t.log_entries)
            cs.append([m[-1].coef_[REG_FEATURES.index(c)] for c in pick])
        cs = np.array(cs)
        for k, c in enumerate(pick):
            rows.append({"模型": name, "係數": ZH[c], "最小": cs[:, k].min(), "最大": cs[:, k].max(), "標準差": cs[:, k].std()})
    out = pd.DataFrame(rows).round(3)
    out.to_csv(TABLE_DIR / "ridge_vs_linear_coef.csv", index=False, encoding="utf-8-sig")
    return out


def slide_charts(plt):
    """簡報版圖（字放大、只留重點）：5 種迴歸模型比較、KNN 選 k。直接讀結果表，不重跑模型。"""
    # 圖 A：訓練期 vs 驗證期——兩條差越多＝越會背答案
    mc = pd.read_csv(TABLE_DIR / "model_comparison.csv", index_col=0).drop(index="基準：跟去年同月一樣")
    order = ["脊迴歸", "線性迴歸", "梯度提升", "隨機森林", "KNN 迴歸"]          # 由上到下
    note = {"脊迴歸": "最穩、最準", "線性迴歸": "和脊迴歸差不多", "梯度提升": "背答案", "隨機森林": "背答案", "KNN 迴歸": "誤差最大"}
    mc = mc.loc[order[::-1]]
    fig, ax = plt.subplots(figsize=(8.4, 4.5))
    yy = np.arange(len(mc)); h = 0.38
    ax.barh(yy + h / 2, mc["訓練期 MAPE（%）"], height=h - 0.04, color=COLORS[0], label="背過的資料（訓練期）")
    ax.barh(yy - h / 2, mc["驗證期 MAPE（%）"], height=h - 0.04, color=COLORS[1], label="沒看過的年份（模擬考）")
    for y, name in zip(yy, mc.index):
        v = mc.loc[name].max()
        ax.text(v + 0.4, y, note[name], va="center", fontsize=15, fontweight="bold",
                color=COLORS[1] if note[name] == "背答案" else "#191919")
    ax.set_yticks(yy, mc.index, fontsize=16)
    ax.set_xlabel("誤差率（%），越短越準", fontsize=14)
    ax.tick_params(axis="x", labelsize=12)
    ax.set_xlim(0, mc.values.max() * 1.45)
    ax.legend(loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=2, fontsize=14, frameon=False)   # 圖例放上面，不擋長條
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "model_comparison_slide.png")
    plt.close(fig)

    # 圖 B：KNN 選 k
    cv = pd.read_csv(TABLE_DIR / "knn_cv_scores.csv")
    best = cv.loc[cv["macro-F1"].idxmax()]
    fig, ax = plt.subplots(figsize=(9.6, 3.6))   # 扁長，填滿簡報右側空間
    ax.plot(cv.k, cv["macro-F1"], marker="o", color=COLORS[0], ms=6, lw=2.2)
    ax.scatter([best.k], [best["macro-F1"]], s=220, facecolor="none", edgecolor=COLORS[1], lw=3, zorder=3)
    ax.annotate(f"k = {int(best.k)} 最好", (best.k, best["macro-F1"]), xytext=(14, -6), textcoords="offset points",
                fontsize=17, fontweight="bold", color=COLORS[1])
    ax.set_xlabel("k（找幾個最像的例子）", fontsize=14)
    ax.set_ylabel("模擬考分數", fontsize=14)
    ax.tick_params(labelsize=12)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "knn_k_selection_slide.png")
    plt.close(fig)


# ---------- 相關分析：皮爾森相關係數 r 與決定係數 R² ----------
def strength(r):
    """相關強度的判讀（常用的經驗法則）：|r| ≥ 0.7 強、0.4～0.7 中度、0.1～0.4 弱、< 0.1 幾乎無相關。"""
    a = abs(round(r, 2))
    if a < 0.1:
        return "幾乎無相關"
    level = "強" if a >= 0.7 else ("中度" if a >= 0.4 else "弱")
    return f"{level}{'正' if r > 0 else '負'}相關"


# 每個特徵「為什麼」是這樣的關係（白話）
WHY = {
    "log_lag1_entries": "人潮有慣性：這個月人多，下個月通常也多。整體的 r 有一部分來自「大站一直大、小站一直小」，"
                        "同一站自己比仍是強正相關",
    "log_lag12_entries": "寒暑假、連假等季節規律每年重複；但疫情前後幾年人數變化大，同一站自己比就降到中度",
    "holiday_days": "放假多的月份，返鄉、觀光站人多，但通勤站人少，兩者互相抵銷，所以關係很弱",
    "holiday_days_lag12": "去年的放假天數本身不影響今年人數；它的用處是和今年比，校正「去年同月人數」",
    "spring_days": "春節時返鄉站人多、通勤站人少，互相抵銷",
    "spring_days_lag12": "用處是告訴模型「去年同月有沒有春節」，讓「去年同月人數」可以校正",
    "days_in_month": "每月只差 1～3 天（約 3～10%），比站與站、月與月的差別小太多",
    "covid_lv3_days": "2021 年三級警戒時大家不出門，人數掉一半以上；但只有 3 個月，全部一起看不明顯，"
                      "同一站自己比就看得出是負相關",
    "covid_lv3_days_lag1": "上個月在三級警戒，這個月剛解封，人數還沒回來",
    "covid_lv3_days_lag12": "去年同月在三級警戒的月份（2022 年 5～7 月），人數也還沒完全恢復",
}


def corr_r2_table(train):
    """皮爾森相關係數 r 和決定係數 R²（＝r²）：每個特徵 vs 目標（log 當月進站人數），只用訓練資料。

    r：兩個變數「一起變」的程度，-1～+1；正＝一個多另一個也多，負＝一個多另一個少，0＝沒有直線關係。
    R²：只用這一個特徵畫一條直線，能解釋目標變化的幾成（0～1）。
    「同一站自己比」：每一站先減掉自己的平均（扣掉大站、小站的差別），看的是同一站裡面的關係。
    """
    y = "log_entries"
    w = train.copy()
    for c in [y] + REG_FEATURES:
        w[c] = train[c] - train.groupby("sta_name")[c].transform("mean")   # 減掉每站自己的平均
    rows = []
    for c in REG_FEATURES:
        r = train[c].corr(train[y])                 # pandas 的 corr 預設就是皮爾森相關係數
        rw = w[c].corr(w[y])
        rows.append({"特徵": ZH[c], "r": round(r, 3), "R²": round(r * r, 3), "判讀": strength(r),
                     "同一站自己比 r": round(rw, 3), "同一站自己比 R²": round(rw * rw, 3), "同一站判讀": strength(rw),
                     "為什麼": WHY[c]})
    out = pd.DataFrame(rows)
    out.to_csv(TABLE_DIR / "correlation_r_r2.csv", index=False, encoding="utf-8-sig")
    return out


# ---------- 前處理：標準化（Z-score）與正規化（最小最大值）前後的數字 ----------
def scaling_before_after(f):
    """縮放前後的平均、標準差、最小、最大。只用訓練資料 fit，測試資料用同一把尺轉換。

    標準化（Standardization，Z-score）：z ＝（x − 訓練資料平均）÷ 訓練資料標準差 → 平均 0、標準差 1
    正規化（Normalization，最小最大值縮放）：x' ＝（x − 最小）÷（最大 − 最小）→ 訓練資料落在 0～1
    """
    cols = ["log_lag1_entries", "holiday_days", "days_in_month", "covid_lv3_days"]
    tr, te = f[f.split == "train"], f[f.split == "test"]
    z, mm = StandardScaler().fit(tr[cols]), MinMaxScaler().fit(tr[cols])      # 只看訓練資料
    ztr, zte, mtr, mte = z.transform(tr[cols]), z.transform(te[cols]), mm.transform(tr[cols]), mm.transform(te[cols])
    rows = []
    for i, c in enumerate(cols):
        x = tr[c]
        rows.append({"特徵": ZH[c] + ("（log）" if c.startswith("log") else ""),
                     "原始 平均": x.mean(), "原始 標準差": x.std(ddof=0), "原始 最小": x.min(), "原始 最大": x.max(),
                     "標準化後 平均": ztr[:, i].mean(), "標準化後 標準差": ztr[:, i].std(),
                     "標準化後 最小": ztr[:, i].min(), "標準化後 最大": ztr[:, i].max(),
                     "正規化後 最小": mtr[:, i].min(), "正規化後 最大": mtr[:, i].max(), "正規化後 平均": mtr[:, i].mean(),
                     "測試資料標準化後 平均": zte[:, i].mean(), "測試資料正規化後 最大": mte[:, i].max()})
    out = pd.DataFrame(rows).round(2)
    out = out.replace(-0.0, 0.0)
    out.to_csv(TABLE_DIR / "scaling_before_after.csv", index=False, encoding="utf-8-sig")
    return out


def preprocess_figure(plt, f, slide=False):
    """以「上個月進站人數」為例：原始 → 取 log → 標準化（Z-score）→ 正規化（0～1），每一步分布長怎樣。"""
    tr = f[f.split == "train"]
    raw = tr.lag1_entries.values
    lg = np.log(raw)
    zz = (lg - lg.mean()) / lg.std()                       # 標準化：平均 0、標準差 1
    mm = (lg - lg.min()) / (lg.max() - lg.min())           # 正規化：0～1
    panels = [(raw / 1e4, f"① 原始（萬人）：大多擠在左邊", f"最少 {raw.min():,.0f} 人、最多 {raw.max() / 1e4:.0f} 萬人\n差約 {round(raw.max() / raw.min(), -2):,.0f} 倍"),
              (lg, "② 取 log：大小站拉近", f"範圍 {lg.min():.1f}～{lg.max():.1f}"),
              (zz, "③ 標準化（Z-score）", f"平均 {abs(zz.mean()):.0f}、標準差 {zz.std():.0f}\n形狀和 ② 一樣"),
              (mm, "④ 正規化（Min-Max）", "壓到 0～1\n形狀和 ② 一樣")]
    if slide:
        fig, axes = plt.subplots(2, 2, figsize=(9.2, 6.4)); axes = axes.ravel(); fs, ts, ns = 13, 16, 14
    else:
        fig, axes = plt.subplots(1, 4, figsize=(13, 3.4)); fs, ts, ns = 10, 11.5, 10
    for i, (ax, (v, title, note)) in enumerate(zip(axes, panels)):
        ax.hist(v, bins=40, color=COLORS[0] if i < 2 else COLORS[1], edgecolor="white", linewidth=0.4)
        ax.set_title(title, loc="left", fontsize=ts, fontweight="bold" if slide else None)
        left = i > 0                                   # ②～④ 左上角是空的，說明放左邊才不會蓋到長條
        ax.text(0.02 if left else 0.97, 0.95, note, transform=ax.transAxes, ha="left" if left else "right", va="top",
                fontsize=ns, color=TEXT_2)
        ax.tick_params(labelsize=fs); ax.set_yticks([])
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
    if not slide:
        fig.suptitle("前處理：以「上個月進站人數」為例（訓練資料 2015～2023，臺中 23 站）", fontsize=12, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(FIG_DIR / ("preprocess_slide.png" if slide else "preprocess_steps.png"))
    plt.close(fig)


def step10_extra():
    plt = setup_plot()
    f = load_model_table()
    train = f[f.split == "train"]
    c = corr_heatmap(plt, train)
    # 簡報版：只留目標＋6 個重點特徵，字放大
    corr_heatmap(plt, train, cols=list(ZH_SHORT), out="corr_heatmap_slide.png", size=(7.4, 6.6), font=(15, 15), short=True)
    print("和目標的相關係數：", c["log_entries"].drop("log_entries").round(2).to_dict())
    print("上個月 vs 去年同月：", round(c.loc["log_lag1_entries", "log_lag12_entries"], 3))
    print("皮爾森 r 與 R²：\n", corr_r2_table(train).drop(columns="為什麼").to_string(index=False))
    print("縮放前後：\n", scaling_before_after(f).to_string(index=False))
    preprocess_figure(plt, f); preprocess_figure(plt, f, slide=True)
    print("係數穩定度（模擬考每年重訓）：\n", coef_stability(train).to_string(index=False))
    score = scaling_compare(plt)
    print("KNN 模擬考 macro-F1：", {k: round(v, 3) for k, v in score.items()})
    slide_charts(plt)
    within, bias, top10 = residual_plot(plt)
    print(f"殘差：{within:.1%} 在 ±10% 內；平均殘差 {bias:+.1f}%；最大 10 個誤差有 {top10} 個在媽祖遶境月份")


# ===========================================================================
# 步驟 11　應用：連假與 116 年春節預測
# ===========================================================================
# 步驟 11：連假預測——用前一年的連續假期，預測下一年每個連續假期每天的進站人數
#
# 三組預測（民國年 → 西元年）：
#   1. 用 113 年（2024）的連假 → 預測 114 年（2025）所有連續假期，和實際比對（回測）
#   2. 用 114 年（2025）的連假 → 預測 115 年（2026）所有連續假期，和實際比對（回測）
#      （2026/12/25～27 行憲紀念日連假還沒發生，只有預測）
#   3. 用 115 年（2026）的連假 → 預測 116 年（2027）春節（還沒發生，純預測）
#
# 做法（白話）：
#   - 連續假期＝連放 3 天以上；每個連假多看「前一天」和「後一天」（返鄉、收假人潮）。
#   - 每一天的人數 ÷「平常水準」＝倍數。例如平常一天 65 萬人、連假某天 85 萬人 → 倍數 1.31。
#   - 平常水準＝連假開始前至少 60 天、最近一個完整月份的每天平均進站人數。
#     （116 年春節 2027/2/4 開始，現在只有到 2026/11 的資料，所以回測也用同一條規則，公平比較）
#   - 用脊迴歸學「哪一種日子是幾倍」：前一天／第一天／中間／最後一天／後一天、
#     春節的除夕／初一／初二～初三、放假天數、是不是週末。只用前一年的連假訓練。
#   - 預測人數＝預測倍數 × 新一年的平常水準。
#   - 比較基準：「照抄去年同一個連假」＝每一天找去年同名連假同位置那天的倍數（春節對齊除夕）× 新一年的平常水準。
#   - 116 年春節的最後預測＝兩種方法的平均：114、115 年回測時，春節「每天誤差」平均法最小（事先定好的選法）。
#
# 範圍：全臺鐵（全國）和臺中市各站合計，各訓練一個模型。
LAST_DATE = pd.Timestamp("2026-11-30")          # 最後一天完整資料（2026/12 只有 12/1 一天）
LEAD_DAYS = 60                                  # 平常水準要在連假開始前至少 60 天就知道
SCOPES = {"全國": None, "臺中市": "臺中市"}
ALPHAS = [0.3, 1, 3, 10, 30, 100]               # 脊迴歸懲罰強度候選（只用訓練年挑）
# 颱風造成的異常日（查證：中央社 2026/10/22 報導，臺鐵 23 日對號列車全線停駛）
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
        ax.plot(x, g.pred / unit, color=COLORS[1], lw=2, marker="o", ms=5, label="脊迴歸預測")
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
    """116 年春節：最後預測＝脊迴歸和「照抄去年（對齊除夕）」的平均（回測時春節每天誤差最小）。"""
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.8))
    for ax, scope in zip(axes, SCOPES):
        unit, uname = (1e4, "萬") if scope == "全國" else (1e3, "千")
        f = daily[(daily.test_year == 2027) & (daily.scope == scope)].reset_index(drop=True)
        back = summary[(summary.範圍 == scope) & (summary.連假 == "春節") & (summary.預測年 < 2027)]["平均法每天誤差%"].mean() / 100
        x = np.arange(len(f))
        ax.fill_between(x, f.avg * (1 - back) / unit, f.avg * (1 + back) / unit, color=COLORS[1], alpha=0.15,
                        label=f"參考範圍 ±{back*100:.0f}%（114、115 年回測的每天誤差）")
        ax.plot(x, f.pred / unit, color=COLORS[1], lw=1.2, ls=":", label="脊迴歸")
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


def step11_holiday():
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


# ===========================================================================
# 步驟 12　應用：春節疏運小工具的資料
# ===========================================================================
# 步驟 13（資料部分）：替「116 年春節臺鐵疏運小工具」準備資料
#
# 1. 臺中 23 站每天的進站、出站預測（2027/2/3 前一天～2/11 後一天）
#    - 臺中市每天合計：沿用 holiday_forecast.py 的最後預測（脊迴歸和照抄去年的平均）
#    - 分到各站：用「去年春節同位置那天」各站佔臺中市的比例（春節對齊除夕；前一天對前一天、後一天對後一天）
#    - 出站：預測進站 × 去年同位置那天該站的「出站 ÷ 進站」
#    - 回測：同樣做法用 114 年預測 115 年，算臺中站與各站的每天誤差
# 2. 平常水準：2026 年 11 月每天平均（和連假預測同一條規則），人潮倍數＝預測 ÷ 平常
# 3. 時刻表：各站每小時到站班次（對號列車／區間車），以及全國每天開出的班次、加開班次
# 4. 加開班次粗估：照 115 年臺鐵實際加開的比例換算
#    - 115 年春節「比平常多出來的人次」（每天實際 − 平常一天，只加正的）÷ 115 年加開 271 班
#      ＝ 平均每多幾人次加開 1 班
#    - 116 年預測多出來的人次 ÷ 這個比例 ＝ 116 年粗估加開班次（每天分開算）
#    - 範圍：預測每天全部偏高或偏低 8%（114、115 年回測的平均誤差）時的結果
#    - 回測：用 114 年加開班次換算，猜 115 年，和實際 271 班比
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


# ===========================================================================
# 步驟 12　應用：產生春節疏運小工具網頁
# ===========================================================================
# 步驟 13：產生「116 年春節臺鐵疏運小工具」網頁 app/春節疏運小工具.html
#
# 回答兩個應用問題：
#   1. 臺鐵春節要不要加開班次？→ 全國每天預測進站人數 ÷ 平常一天（2026/11 平均），對照已公布時刻表的班次數
#   2. 臺中各站（預設臺中站）春節每天出站多少人？哪個時段最需要加強接駁？
#      → 每天出站預測；時段用「時刻表每小時到站班次」代替（臺鐵沒有公開每小時人數，這點在網頁上寫清楚）
#
# 資料全部來自前面的結果（holiday_forecast.py、app_data.py），不另外訓練模型。
# 網頁是單一 HTML 檔，資料直接寫在檔案裡，雙擊就能用（字型從 Google Fonts 載入，離線時會改用系統字型）。
OUT_DIR_web = PROJECT / "app"
OUT = OUT_DIR_web / "春節疏運小工具.html"

HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>116 年春節 臺鐵疏運小工具</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Noto+Sans+TC:wght@400;500;700;900&display=swap" rel="stylesheet">
<style>
/* ===== 顏色與字型（和簡報同一套：藍色站牌、米白底、黃色警示） ===== */
:root {
  --bg: #F5F3EE; --card: #fff; --ink: #1D2321; --muted: #5D6661; --line: #D9D5CB;
  --sign: #1F4E8C; --sign-soft: #E3ECF5; --lane: #F2B705; --rail: #6F6A62; --sleeper: #B7AD99;
  --lv0: #7C858C; --lv1: #2E8B57; --lv2: #D99A00; --lv3: #D64545;
  --res: #1F4E8C; --loc: #A9C1DE;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--ink); font: 400 17px/1.6 'Noto Sans TC', 'PingFang TC', 'Microsoft JhengHei', sans-serif; }
.wrap { max-width: 1180px; margin: 0 auto; padding: 36px 28px 40px; }
.num { font-family: 'Barlow Condensed', 'Noto Sans TC', sans-serif; font-weight: 700; letter-spacing: .01em; }

/* ===== 標題站牌 ===== */
.plate { display: inline-block; background: var(--sign); border-radius: 18px; padding: 8px; box-shadow: 0 3px 0 rgba(0,0,0,.08); }
.plate h1 { border: 4px solid #fff; border-radius: 11px; padding: 10px 30px; color: #fff; font: 900 40px/1.2 'Noto Sans TC'; letter-spacing: .04em; display: flex; align-items: center; gap: 16px; }
.plate svg { flex: none; }
.lead { margin: 18px 0 6px; font-size: 18px; color: var(--muted); }
.lead b { color: var(--ink); }
.rails { height: 34px; margin: 18px 0 26px; position: relative;
  background: repeating-linear-gradient(90deg, var(--sleeper) 0 14px, transparent 14px 52px) 0 4px / 100% 26px no-repeat; }
.rails::before, .rails::after { content: ""; position: absolute; left: 0; right: 0; height: 5px; background: var(--rail); border-radius: 3px; }
.rails::before { top: 8px; } .rails::after { top: 21px; }

/* ===== 卡片 ===== */
.card { background: var(--card); border: 3px solid var(--line); border-radius: 18px; padding: 26px 30px; margin-bottom: 22px; }
.step { display: flex; align-items: center; gap: 14px; margin-bottom: 16px; }
.step i { flex: none; width: 40px; height: 40px; border-radius: 50%; background: var(--sign); color: #fff; font: 700 24px/40px 'Barlow Condensed'; text-align: center; font-style: normal; }
.step h2 { font: 700 23px/1.35 'Noto Sans TC'; }
.step small { display: block; font: 400 15px 'Noto Sans TC'; color: var(--muted); }

/* ===== 日期條 ===== */
.days { display: grid; grid-template-columns: repeat(9, 1fr); gap: 10px; }
.day { border: 3px solid var(--line); border-radius: 14px; background: #fff; padding: 10px 4px 12px; text-align: center; cursor: pointer; transition: transform .12s, border-color .12s; font: inherit; color: inherit; }
.day:hover { transform: translateY(-2px); border-color: #b9c6d8; }
.day.hol { background: #FFFBEA; }
.day.on { border-color: var(--ink); box-shadow: 0 0 0 2px var(--ink) inset; }
.day .md { font: 700 26px/1.1 'Barlow Condensed'; display: block; }
.day .dw { font-size: 13px; color: var(--muted); display: block; }
.day .tg { font: 700 15px 'Noto Sans TC'; display: block; margin: 2px 0 6px; }
.chip { display: inline-block; padding: 2px 10px; border-radius: 7px; color: #fff; font: 700 14px/1.6 'Noto Sans TC'; white-space: nowrap; }
.chip.l0 { background: var(--lv0); } .chip.l1 { background: var(--lv1); } .chip.l2 { background: var(--lv2); } .chip.l3 { background: var(--lv3); }
.holbar { margin: 8px 0 0; height: 18px; position: relative; }
.holbar span { position: absolute; top: 0; border-top: 4px dashed var(--lane); text-align: center; font-size: 13px; color: var(--muted); padding-top: 2px; }

/* ===== 結果區 ===== */
.result { display: grid; grid-template-columns: 1.05fr 1fr; gap: 28px; margin-top: 22px; }
.big { display: flex; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin: 8px 0 6px; }
.big .badge { font: 900 30px/1 'Noto Sans TC'; color: #fff; padding: 12px 18px; border-radius: 12px; }
.big .v { font: 700 72px/0.9 'Barlow Condensed'; color: var(--sign); }
.big .u { font-size: 16px; color: var(--muted); padding-bottom: 4px; }
.delta { font: 700 20px 'Noto Sans TC'; margin: 6px 0 12px; }
.delta .up { color: var(--lv3); } .delta .dn { color: var(--lv1); }
.facts { list-style: none; display: grid; gap: 8px; margin: 10px 0 14px; }
.facts li { display: flex; justify-content: space-between; gap: 12px; border-bottom: 1px dashed var(--line); padding: 4px 0; font-size: 16px; }
.facts li b { font-family: 'Barlow Condensed', 'Noto Sans TC'; font-size: 21px; }
.advice { border-left: 8px solid var(--lane); background: #F7F5EF; border-radius: 10px; padding: 14px 18px; font-size: 17px; }
.advice b { color: var(--sign); }
.note { font-size: 14px; color: var(--muted); margin-top: 10px; }

/* ===== 長條圖（每天） ===== */
.bars { display: grid; grid-template-columns: repeat(9, 1fr); gap: 8px; align-items: end; height: 220px; position: relative; padding-top: 18px; border-bottom: 2px solid var(--ink); }
.bars .b { position: relative; border-radius: 6px 6px 0 0; background: var(--loc); cursor: pointer; }
.bars .b.on { background: var(--sign); }
.bars .b em { position: absolute; top: -21px; left: 50%; transform: translateX(-50%); background: #fff; padding: 0 4px; border-radius: 4px; line-height: 1.25; text-align: center; font: 700 15px 'Barlow Condensed'; font-style: normal; color: var(--ink); z-index: 2; text-shadow: 0 0 3px #fff, 0 0 3px #fff, 0 0 3px #fff; }
.bars .ref { position: absolute; left: 0; right: 0; border-top: 2px dashed var(--muted); pointer-events: none; }
.bars .ref span { position: absolute; right: 0; top: 3px; font-size: 12px; color: var(--muted); background: #fff; padding: 0 4px; }
.blabels { display: grid; grid-template-columns: repeat(9, 1fr); gap: 8px; text-align: center; font-size: 13px; color: var(--muted); margin-top: 4px; }

/* ===== 車站選擇 ===== */
.stations { display: flex; flex-wrap: wrap; gap: 8px; }
.st { border: 2px solid var(--line); background: #fff; border-radius: 999px; padding: 5px 14px; font: 500 15px 'Noto Sans TC'; cursor: pointer; color: var(--ink); }
.st:hover { border-color: #b9c6d8; }
.st.on { background: var(--sign); border-color: var(--sign); color: #fff; }
.st small { opacity: .7; margin-left: 4px; font-size: 12px; }

/* ===== 每小時到站 ===== */
.hours { display: grid; grid-template-columns: repeat(19, 1fr); gap: 4px; align-items: end; height: 190px; border-bottom: 2px solid var(--ink); padding-top: 22px; }
.hc { display: flex; flex-direction: column-reverse; height: 100%; justify-content: flex-start; position: relative; cursor: default; }
.hc i { display: block; width: 100%; }
.hc i.r { background: var(--res); border-radius: 0 0 0 0; }
.hc i.l { background: var(--loc); border-radius: 4px 4px 0 0; border-bottom: 2px solid #fff; }
.hc b.mk { display: block; text-align: center; color: var(--lane); font-size: 16px; line-height: 18px; -webkit-text-stroke: 1px var(--ink); }
.hlabels { display: grid; grid-template-columns: repeat(19, 1fr); gap: 4px; text-align: center; font: 600 13px 'Barlow Condensed'; color: var(--muted); margin-top: 4px; }
.legend { display: flex; gap: 18px; flex-wrap: wrap; font-size: 14px; color: var(--muted); margin: 4px 0 10px; }
.legend span::before { content: ""; display: inline-block; width: 14px; height: 14px; border-radius: 3px; margin-right: 6px; vertical-align: -2px; background: var(--c); }
.warnbox { display: flex; gap: 14px; align-items: flex-start; background: var(--sign-soft); border-radius: 12px; padding: 12px 16px; font-size: 15px; margin-bottom: 14px; }
.warnbox i { flex: none; width: 26px; height: 26px; border-radius: 6px; background: var(--lane); border: 2px solid var(--ink); transform: rotate(45deg); margin-top: 4px; position: relative; }
.warnbox i::after { content: "!"; position: absolute; inset: 0; transform: rotate(-45deg); font: 900 15px/22px 'Noto Sans TC'; text-align: center; font-style: normal; }

/* ===== 提示框（滑過長條） ===== */
#tip { position: fixed; pointer-events: none; background: var(--ink); color: #fff; font-size: 14px; padding: 6px 10px; border-radius: 8px; opacity: 0; transition: opacity .1s; z-index: 9; white-space: nowrap; }

details { margin-top: 6px; }
details summary { cursor: pointer; font-weight: 700; color: var(--sign); }
details ul { margin: 10px 0 0 20px; font-size: 15px; color: var(--muted); display: grid; gap: 6px; }
footer { font-size: 13px; color: var(--muted); text-align: center; margin-top: 18px; }

@media (max-width: 820px) {
  .result { grid-template-columns: 1fr; }
  .bars, .blabels { gap: 4px; }
  /* 手機：日期條改成左右滑動，連假虛線對不齊就先藏起來 */
  .days { grid-template-columns: repeat(9, 74px); overflow-x: auto; padding-bottom: 6px; scroll-snap-type: x mandatory; }
  .day { scroll-snap-align: start; }
  .holbar { display: none; }
  .bars em { font-size: 12px !important; }
  .day .md { font-size: 20px; } .day .tg { font-size: 13px; } .chip { font-size: 12px; padding: 1px 6px; }
  .plate h1 { font-size: 28px; padding: 8px 16px; }
  .hlabels { font-size: 11px; }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
</style>
</head>
<body>
<div class="wrap">

  <!-- ===== 標題 ===== -->
  <div class="plate"><h1>
    <svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true"><rect x="7" y="3" width="30" height="33" rx="9" fill="#fff"/><rect x="11" y="8" width="22" height="12" rx="3" fill="#1F4E8C"/><circle cx="15" cy="28" r="3" fill="#F2B705"/><circle cx="29" cy="28" r="3" fill="#F2B705"/><path d="M12 36 7 42M32 36l5 6" stroke="#fff" stroke-width="3" stroke-linecap="round"/></svg>
    116 年春節 臺鐵疏運小工具</h1></div>
  <p class="lead">春節連假 <b>2027/02/04（小年夜）～02/10（初五），共 7 天</b>。依臺鐵每日各站進出站人數（資料到 <span id="dataEnd"></span>）預測，
    全國前一天到後一天 9 天合計約 <b id="natTotal"></b> 人次。</p>
  <div class="rails" aria-hidden="true"></div>

  <!-- ===== ① 全國：要不要加開 ===== -->
  <section class="card">
    <div class="step"><i>1</i><h2>臺鐵春節哪幾天要加開班次？<small>全國每天進站人數 vs 平常一天；點日期看細節</small></h2></div>
    <div class="days" id="natDays"></div>
    <div class="holbar" id="holbar1"></div>
    <div class="result">
      <div>
        <div class="step" style="margin:0"><h2 id="natTitle"></h2></div>
        <div class="big"><span class="badge" id="natBadge"></span><span class="v num" id="natVal"></span><span class="u">萬人次進站<br>（全國、全天）</span></div>
        <div class="delta" id="natDelta"></div>
        <ul class="facts" id="natFacts"></ul>
        <div class="advice" id="natAdvice"></div>
      </div>
      <div>
        <div class="step" style="margin:0 0 6px"><h2 style="font-size:19px">9 天全國進站預測（萬人次）</h2></div>
        <div class="bars" id="natBars"></div>
        <div class="blabels" id="natLabels"></div>
        <p class="note">虛線＝平常一天（<span id="natNormal"></span> 萬，2026 年 11 月每天平均）。誤差約 ±<span id="band"></span>%（114、115 年回測）。</p>
        <div class="advice" id="natExtra"></div>
      </div>
    </div>
  </section>

  <!-- ===== ② 選車站 ===== -->
  <section class="card">
    <div class="step"><i>2</i><h2>選一個臺中市的車站<small>依平常進站人數排序；括號是 115 年回測時出站的每天誤差</small></h2></div>
    <div class="stations" id="stations"></div>
  </section>

  <!-- ===== ③ 車站 × 日期 ===== -->
  <section class="card">
    <div class="step"><i>3</i><h2 id="stTitle"></h2></div>
    <div class="days" id="stDays"></div>
    <div class="holbar" id="holbar2"></div>
    <div class="result">
      <div>
        <div class="big"><span class="badge" id="stBadge"></span><span class="v num" id="stVal"></span><span class="u">人次出站<br>（預測，全天）</span></div>
        <div class="delta" id="stDelta"></div>
        <ul class="facts" id="stFacts"></ul>
        <div class="advice" id="stAdvice"></div>
      </div>
      <div>
        <div class="step" style="margin:0 0 6px"><h2 style="font-size:19px" id="hrTitle"></h2></div>
        <div class="warnbox"><i></i><div>臺鐵<b>沒有公開每小時的進出站人數</b>，所以這裡改看<b>時刻表每小時有幾班車到站</b>。
          對號列車（自強、莒光）載的多半是長途、帶行李的返鄉旅客，最需要公車、計程車接駁；▼ 是對號列車到站最多的時段。</div></div>
        <div class="legend"><span style="--c:var(--res)">對號列車（自強、莒光）</span><span style="--c:var(--loc)">區間車</span><span>▼ 對號列車最多</span></div>
        <div class="hours" id="hours"></div>
        <div class="hlabels" id="hlabels"></div>
        <p class="note" id="hrNote"></p>
      </div>
    </div>
  </section>

  <!-- ===== ④ 方法與限制 ===== -->
  <section class="card">
    <div class="step"><i>4</i><h2>怎麼算的？可以信多少？</h2></div>
    <details open>
      <summary>做法</summary>
      <ul>
        <li><b>全國、臺中市每天人數</b>：用 115 年的連續假期訓練脊迴歸，再和「照抄 115 年春節（對齊除夕）」取平均（114、115 年回測時，春節每天誤差最小的做法）。</li>
        <li><b>各車站</b>：臺中市每天合計 × 去年春節同位置那天該站所佔的比例；出站＝預測進站 × 該站那天的「出站 ÷ 進站」。</li>
        <li><b>平常一天</b>：2026 年 11 月每天平均（連假開始前至少 60 天的最近完整月份）。</li>
        <li><b>人潮等級</b>（預測 ÷ 平常）：<span class="chip l0">比平常少</span> 0.95 以下、<span class="chip l1">差不多</span> 0.95～1.10、<span class="chip l2">人多</span> 1.10～1.25、<span class="chip l3">爆量</span> 1.25 以上。</li>
        <li><b>加開班次（粗估）</b>：每天「預測 − 平常一天」多出來的人次，除以 115 年的比例（115 年春節多出約 60 萬人次、臺鐵加開 271 班，約每 2,200 人次 1 班）。範圍＝每天預測全部偏低或偏高 8% 時的結果。</li>
        <li><b>班次</b>：臺鐵開放資料「鐵路時刻表」2026/12/11 下載的版本；當時只公布到 2/8，而且還沒有任何加開班次（115 年是 2026/1/9 才公布加開 271 班）。</li>
      </ul>
    </details>
    <details>
      <summary>限制</summary>
      <ul>
        <li>人數是閘門計數，不一定等於實際旅客數；也沒有起訖站，不知道旅客要去哪裡。</li>
        <li>沒有每小時人數，時段只能看到站班次；真正的尖峰時段要靠臺鐵內部票證資料。</li>
        <li>加開班次是臺鐵的決策，不完全照需求比例：114 年約每 2,900～3,200 人次加 1 班、115 年約每 2,200 人次 1 班，每年不同；回測 115 年會多估 24～34%。所以「約 190 班」只是量級參考。</li>
        <li>「每班平均要多載多少」是全國平均，不代表每班車都滿；有些長途車本來就滿、區間車可能還有空位。</li>
        <li>小站人數少，比例容易跳動（例如成功、臺中港、泰安、日南的回測誤差超過 20%）。</li>
        <li>2026/12 以後的颱風、寒流、新班次、票價調整，模型都不知道。</li>
      </ul>
    </details>
  </section>
  <footer>資料科學期末報告・臺鐵車站人數預測與分群｜資料來源：政府資料開放平臺「臺鐵每日各站點進出站人數」「鐵路時刻表」、行政院人事行政總處辦公日曆表</footer>
</div>
<div id="tip"></div>

<script>
/* ===== 資料（由 src/make_app.py 寫入） ===== */
const DATA = __DATA__;

/* ===== 小工具 ===== */
const $ = id => document.getElementById(id);
const fmt = n => n.toLocaleString('zh-TW');
const wan = n => (n / 1e4).toFixed(1);
const LV = [[0.95, '比平常少'], [1.10, '差不多'], [1.25, '人多'], [Infinity, '爆量']];
const level = r => LV.findIndex(([cut]) => r < cut);
const chip = r => { const k = level(r); return `<span class="chip l${k}">${LV[k][1]}</span>`; };
const pct = r => { const v = Math.round((r - 1) * 100); return v >= 0 ? `<span class="up">+${v}%</span>` : `<span class="dn">${v}%</span>`; };
const tip = $('tip');
function hover(el, html) {
  el.addEventListener('mousemove', e => { tip.innerHTML = html; tip.style.opacity = 1; tip.style.left = (e.clientX + 14) + 'px'; tip.style.top = (e.clientY - 34) + 'px'; });
  el.addEventListener('mouseleave', () => tip.style.opacity = 0);
}

const S = { day: DATA.days.findIndex(d => d.tag === '初三'), st: 0 };   // 預設：初三、臺中站（人最多）
const days = DATA.days;
const DAYLABEL = d => `${d.md}（週${d.dow}・${d.tag}）`;

/* ===== 連假範圍的黃色虛線 ===== */
function holbar(id) {
  const first = days.findIndex(d => d.holiday), last = days.length - 1 - [...days].reverse().findIndex(d => d.holiday);
  const w = 100 / days.length;
  $(id).innerHTML = `<span style="left:${first * w + 1}%; width:${(last - first + 1) * w - 2}%">春節連假 7 天</span>`;
}

/* ===== ① 全國 ===== */
function renderNat() {
  $('natDays').innerHTML = days.map((d, i) => {
    const r = d.nat_pred / d.nat_normal;
    return `<button class="day ${d.holiday ? 'hol' : ''} ${i === S.day ? 'on' : ''}" data-i="${i}"><span class="md">${d.md}</span><span class="dw">週${d.dow}</span><span class="tg">${d.tag}</span>${chip(r)}</button>`;
  }).join('');
  $('natDays').querySelectorAll('.day').forEach(b => b.onclick = () => { S.day = +b.dataset.i; render(); });

  const d = days[S.day], r = d.nat_pred / d.nat_normal, k = level(r);
  $('natTitle').textContent = DAYLABEL(d) + '　全國';
  $('natBadge').textContent = LV[k][1]; $('natBadge').className = 'badge chip l' + k;
  $('natVal').textContent = wan(d.nat_pred);
  $('natDelta').innerHTML = `比平常一天（${wan(d.nat_normal)} 萬）${pct(r)}`;
  const tt = d.tt_stand_in ? `尚未公布（一般平日 ${fmt(DATA.meta.normal_trains_weekday)} 班）` : `${fmt(d.trains)} 班（加開 ${d.extra} 班）`;
  $('natFacts').innerHTML = `
    <li><span>粗估要加開（照 115 年比例）</span><b>${d.extra_est ? '約 ' + d.extra_est + ' 班' : '不用加開'}</b></li>
    <li><span>已公布時刻表的班次</span><b>${tt}</b></li>
    <li><span>一般平日／週六班次</span><b>${fmt(DATA.meta.normal_trains_weekday)}／${fmt(DATA.meta.normal_trains_sat)} 班</b></li>
    <li><span>班次不變時，每班平均要多載</span><b>${r > 1 ? '+' + Math.round((r - 1) * 100) + '%' : '不用多載'}</b></li>`;
  const peak = days.reduce((a, b, i) => b.nat_pred > days[a].nat_pred ? i : a, 0);
  const busy = days.filter(x => x.nat_pred / x.nat_normal >= 1.10).map(x => `${x.md} ${x.tag}`);
  let adv;
  if (k >= 2) adv = `<b>建議加開約 ${d.extra_est} 班</b>（粗估）：這天全國人數比平常多 ${Math.round((r - 1) * 100)}%，但目前時刻表班次和平常一樣。優先加開<b>對號列車</b>或<b>加掛車廂</b>（長途返鄉、收假人潮）。`;
  else if (k === 1) adv = `<b>維持班次、留意長途車</b>：全國人數和平常差不多，但返鄉方向的對號列車仍可能客滿${d.extra_est ? `（粗估可加開約 ${d.extra_est} 班）` : ''}。`;
  else adv = `<b>可以維持平常班次</b>：這天全國人數比平常少（${d.tag === '除夕' ? '除夕大家都在家吃年夜飯' : '多數人已經到家'}）。`;
  $('natAdvice').innerHTML = adv + `<br><span class="note">全期「人多」以上的日子：${busy.join('、') || '無'}；最多是 ${days[peak].md} ${days[peak].tag}。115 年臺鐵在 2/12～2/23 加開 271 班（2026/1/9 公布），之後又再加開。</span>`;

  // 長條圖
  const max = Math.max(...days.map(x => x.nat_pred)) * 1.12;
  $('natBars').innerHTML = days.map((x, i) => `<div class="b ${i === S.day ? 'on' : ''}" data-i="${i}" style="height:${x.nat_pred / max * 100}%"><em>${wan(x.nat_pred)}</em></div>`).join('')
    + `<div class="ref" style="bottom:${days[0].nat_normal / max * 100}%"></div>`;
  $('natBars').querySelectorAll('.b').forEach(b => {
    const x = days[+b.dataset.i];
    hover(b, `${DAYLABEL(x)}<br>預測 ${wan(x.nat_pred)} 萬人次（${Math.round((x.nat_pred / x.nat_normal - 1) * 100)}%）<br>粗估加開 ${x.extra_est} 班`);
    b.onclick = () => { S.day = +b.dataset.i; render(); };
  });
  $('natLabels').innerHTML = days.map(x => `<span>${x.md}<br>${x.tag}</span>`).join('');

  // 加開班次粗估（全期）
  const E = DATA.meta.extra, eb = days.filter(x => x.extra_est > 0).map(x => `${x.tag} ${x.extra_est}`);
  $('natExtra').innerHTML = `<b>9 天粗估共加開約 ${Math.round(E.total / 10) * 10} 班</b>（範圍 ${E.lo}～${E.hi} 班）：${eb.join('、')}。`
    + `<br><span class="note">照 115 年比例換算：多出約 ${Math.round(E.excess_115 / 1e4)} 萬人次、臺鐵加開 ${E.extra_115} 班 → 每多約 ${fmt(Math.round(E.per_train / 100) * 100)} 人次加開 1 班。`
    + `用同樣方法回測 115 年會多估 ${Math.min(...E.backtest_err)}～${Math.max(...E.backtest_err)}%，只能當量級參考。</span>`;
}

/* ===== ② 車站按鈕 ===== */
function renderStations() {
  $('stations').innerHTML = DATA.stations.map((s, i) => `<button class="st ${i === S.st ? 'on' : ''}" data-i="${i}">${s.name}<small>${s.err_out}%</small></button>`).join('');
  $('stations').querySelectorAll('.st').forEach(b => b.onclick = () => { S.st = +b.dataset.i; render(); });
}

/* ===== ③ 車站 × 日期 ===== */
function renderStation() {
  const s = DATA.stations[S.st], d = days[S.day];
  $('stTitle').innerHTML = `${s.name}站：春節每天出站人數<small>出站＝到這一站下車的人，最需要公車、YouBike、計程車接駁；點日期切換</small>`;
  $('stDays').innerHTML = days.map((x, i) => {
    const r = s.pred_out[i] / s.normal_out;
    return `<button class="day ${x.holiday ? 'hol' : ''} ${i === S.day ? 'on' : ''}" data-i="${i}"><span class="md">${x.md}</span><span class="dw">${fmt(s.pred_out[i])} 人</span><span class="tg">${x.tag}</span>${chip(r)}</button>`;
  }).join('');
  $('stDays').querySelectorAll('.day').forEach(b => b.onclick = () => { S.day = +b.dataset.i; render(); });

  const out = s.pred_out[S.day], inn = s.pred_in[S.day], r = out / s.normal_out, k = level(r);
  $('stBadge').textContent = LV[k][1]; $('stBadge').className = 'badge chip l' + k;
  $('stVal').textContent = fmt(out);
  $('stDelta').innerHTML = `${DAYLABEL(d)}　比平常一天（${fmt(s.normal_out)} 人）${pct(r)}`;

  // 到站班次
  const key = d.tt_stand_in ? DATA.meta.tt_days[0] : d.key;
  const a = s.arr[key], H = [...Array(19).keys()].map(h => h + 5);      // 5～23 點
  const res = H.map(h => a.res[h]), loc = H.map(h => a.loc[h]);
  const totalArr = a.res.reduce((p, c) => p + c, 0) + a.loc.reduce((p, c) => p + c, 0);
  const resTotal = a.res.reduce((p, c) => p + c, 0);
  const basis = resTotal > 0 ? res : res.map((v, i) => v + loc[i]);
  const mx = Math.max(...basis);
  const tops = H.filter((h, i) => basis[i] === mx && mx > 0);
  const peakOut = s.pred_out.reduce((p, v, i) => v > s.pred_out[p] ? i : p, 0);

  $('stFacts').innerHTML = `
    <li><span>預測進站（離開這站的人）</span><b>${fmt(inn)} 人</b></li>
    <li><span>去年春節同位置那天（${d.src}）實際出站</span><b>${fmt(s.last_out[S.day] ?? 0)} 人</b></li>
    <li><span>這天到站列車（時刻表）</span><b>${totalArr} 班（對號 ${resTotal}）</b></li>
    <li><span>平均每班到站約有幾人下車</span><b>${totalArr ? fmt(Math.round(out / totalArr)) : '—'} 人</b></li>`;
  const spans = [];                                   // 連續的小時合併：18、19 點 → 18:00～20:00
  tops.forEach(h => { const l = spans[spans.length - 1]; if (l && l[1] === h) l[1] = h + 1; else spans.push([h, h + 1]); });
  const hrs = spans.map(([a, b]) => `${a}:00～${b}:00`).join('、');
  let adv;
  if (k >= 2) adv = `<b>需要加強接駁</b>：${s.name}站這天下車人數比平常多 ${Math.round((r - 1) * 100)}%。公車、計程車排班與 YouBike 調度可對準 <b>${hrs}</b>（${resTotal ? '對號列車' : '列車'}到站最多）。`;
  else if (k === 1) adv = `<b>大致維持平常運量</b>：下車人數和平常差不多；${hrs} ${resTotal ? '對號列車' : '列車'}到站較多，可稍微加密班距。`;
  else adv = `<b>運量可以比照平常或略減</b>：這天${s.name}站下車的人比平常少。`;
  $('stAdvice').innerHTML = adv + `<br><span class="note">${s.name}站春節期間下車最多的是 ${days[peakOut].md} ${days[peakOut].tag}（約 ${fmt(s.pred_out[peakOut])} 人）。115 年回測時這站出站每天誤差約 ${s.err_out}%。</span>`;

  // 每小時到站圖
  $('hrTitle').textContent = `${s.name}站 ${d.md} 每小時到站班次`;
  const hmax = Math.max(...res.map((v, i) => v + loc[i]), 1) * 1.1;
  $('hours').innerHTML = H.map((h, i) => `<div class="hc ${tops.includes(h) ? 'top' : ''}" data-i="${i}">
      <i class="r" style="height:${res[i] / hmax * 100}%"></i><i class="l" style="height:${loc[i] / hmax * 100}%"></i>${tops.includes(h) ? '<b class="mk">▼</b>' : ''}</div>`).join('');
  $('hours').querySelectorAll('.hc').forEach(c => { const i = +c.dataset.i; hover(c, `${H[i]}:00～${H[i] + 1}:00<br>對號列車 ${res[i]} 班、區間車 ${loc[i]} 班`); });
  $('hlabels').innerHTML = H.map(h => `<span>${h}</span>`).join('');
  $('hrNote').innerHTML = (d.tt_stand_in ? `⚠ ${d.md} 的時刻表還沒公布，暫用 1/13（一般週三）的時刻表。` : `時刻表：${d.md} 當天公布的版本（尚無加開班次）。`) + ' 橫軸是幾點。';
}

function render() { renderNat(); renderStations(); renderStation(); }

/* ===== 開始 ===== */
$('dataEnd').textContent = DATA.meta.data_end;
$('band').textContent = DATA.meta.nat_band;
$('natNormal').textContent = wan(days[0].nat_normal);
$('natTotal').textContent = wan(days.reduce((p, d) => p + d.nat_pred, 0)).replace(/\.\d$/, '') + ' 萬';
holbar('holbar1'); holbar('holbar2');
render();
</script>
</body>
</html>
"""


def step12_make_app():
    data = build_data()
    OUT_DIR_web.mkdir(exist_ok=True)
    OUT.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False)), encoding="utf-8")
    print(f"已輸出 {OUT.relative_to(PROJECT)}（{len(data['stations'])} 站、{len(data['days'])} 天）")


# ===========================================================================
# 主程式：依順序執行每一步
# ===========================================================================
if __name__ == "__main__":
    PROCESSED.mkdir(parents=True, exist_ok=True)
    for name, step in [
        ("步驟 1　前置處理：四種格式的原始檔合併成每日資料", step01_build_daily),
        ("步驟 2　前置處理：辦公日曆表 → 假日資料", step02_build_holidays),
        ("步驟 3　初看資料：總覽圖", step03_eda),
        ("步驟 4　前置處理：每日加總成每月", step04_build_monthly),
        ("步驟 5　轉換：建立特徵", step05_build_features),
        ("步驟 6　迴歸：預測臺中各站下個月進站人數", step06_regression),
        ("步驟 7　比較 5 種迴歸模型", step07_model_compare),
        ("步驟 8　KNN：預測旺月／平月／淡月", step08_knn),
        ("步驟 9　k-means：全國車站分群", step09_kmeans),
        ("步驟 10　相關分析、特徵縮放、殘差圖", step10_extra),
        ("步驟 11　應用：連假與 116 年春節預測", step11_holiday),
        ("步驟 12　應用：產生春節疏運小工具網頁", step12_make_app),
    ]:
        print(f"\n{'=' * 20} {name} {'=' * 20}", flush=True)
        step()
    print("\n全部完成！圖在 outputs/figures/，表在 outputs/tables/")
