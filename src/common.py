"""
共用設定：專案路徑、資料夾位置。其他程式都從這裡 import。
"""
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]          # 專案根目錄
RAW = PROJECT / "data" / "raw"                          # 原始資料（只讀不改）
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
# 建模設定（和主題一國道專案同樣的原則）
# ===================================================================
FOCUS_COUNTY = "臺中市"        # 迴歸、KNN 聚焦臺中市的車站
FIRST_YEAR = 2014             # 假日資料從民國 103 年（2014）開始，所以建模從這年開始（去年同月可用 2013 的資料）
LAST_MONTH = "2026-11"        # 最後一個完整的月份（2026/12 只有 1 天資料）
TRAIN_LAST_YEAR = 2023        # 2015～2023 年訓練（2014 缺前一年日曆，load_model_table 會排除）、2024～2026/11 測試（依時間切分，不打散）

# 全國 COVID-19 疫情警戒第三級期間（含頭尾），來源：衛生福利部／中央流行疫情指揮中心新聞稿（同主題一）
#   開始：2021-05-19 提升全國疫情警戒至第三級；結束：7/27 起調降為第二級 → 三級最後一天是 7/26
COVID_LV3_START = "2021-05-19"
COVID_LV3_END = "2021-07-26"

TARGET = "entries"            # 預測目標：當月進站人數
# 迴歸特徵：都是「這個月開始前就知道」的資訊（三級警戒天數除外，是事後解釋用的標記，同主題一）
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


# 迴歸用特徵（全部是這個月開始前就知道的；三級警戒天數是事後解釋用，同主題一）
REG_FEATURES = [
    "log_lag1_entries", "log_lag12_entries",
    "holiday_days", "holiday_days_lag12", "spring_days", "spring_days_lag12", "days_in_month",
    "covid_lv3_days", "covid_lv3_days_lag1", "covid_lv3_days_lag12",
]
