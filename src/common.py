"""
共用設定：路徑、目標欄位、特徵欄位、訓練／測試切分年份。
其他程式用 `from common import ...` 取用，避免每個檔案各寫一份、改一個忘了改另一個。
"""

from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
PROCESSED = PROJECT / "data" / "processed"

# 預測目標：當月延車公里總計（表 050 / 20623-01-05 的「總計」）
TARGET = "vkm_total"

# 線性迴歸、KNN 用的特徵（都是「當月開始前就知道」的資訊，不偷看答案）
FEATURE_COLS = [
    "year",           # 年（西元）：抓長期成長趨勢
    "month",          # 月：1～12
    "days_in_month",  # 當月天數
    "holiday_days",   # 當月放假天數（人事總處辦公日曆）
    "has_spring",     # 當月是否含春節連假（1/0）
    "lag1_vkm",       # 上個月延車公里
    "lag12_vkm",      # 去年同月延車公里
    "covid_lv3_days",        # 當月有幾天在全國三級警戒
    "covid_lv3_days_lag1",   # 上個月有幾天在三級警戒（提醒模型：lag1_vkm 被疫情拉低）
    "covid_lv3_days_lag12",  # 去年同月有幾天在三級警戒（提醒模型：lag12_vkm 被疫情拉低）
]

# 「相對」版本的特徵：扣掉長期成長趨勢，用在
#   - model_compare.py 的「相對預測」
#   - model_knn.py 的「相對過去 12 個月」分類
# roll12 = 過去 12 個月平均（不含當月），lag1_rel / lag12_rel = 上個月、去年同月 ÷ roll12
REL_FEATURE_COLS = [
    "month", "days_in_month", "holiday_days", "has_spring",
    "covid_lv3_days", "covid_lv3_days_lag1", "covid_lv3_days_lag12",
    "lag1_rel", "lag12_rel",
]

# 全國 COVID-19 疫情警戒第三級期間（含頭尾），來源：衛生福利部／中央流行疫情指揮中心新聞稿
#   開始：2021-05-19「自即日起至5月28日止提升全國疫情警戒至第三級」
#         https://mohw.gov.tw/cp-5016-60820-1.html
#   結束：2021-07-23 宣布「自7月27日至8月9日調降疫情警戒標準至第二級」→ 三級最後一天是 7/26
#         https://mohw.gov.tw/cp-5018-62355-1.html
# 註：雙北在 2021-05-15 已先升三級；這裡只用「全國」三級期間。
COVID_LV3_START = "2021-05-19"
COVID_LV3_END = "2021-07-26"

# k-means 分群用：車種比例 + 車流量（同一個月的資料，只用來分群描述，不拿來預測）
# 小型車比例 = 1 - 大型車比例 - 聯結車比例，放進去等於重複計算，所以不放
CLUSTER_COLS = ["share_large", "share_trailer", "vkm_total"]

# 依時間切分：103～112 年訓練，113～114 年測試（民國年）
TRAIN_LAST_ROC_YEAR = 112

# ---------------------------------------------------------------------------
# 輸出資料夾與畫圖設定
# ---------------------------------------------------------------------------
FIG_DIR = PROJECT / "outputs" / "figures"
TABLE_DIR = PROJECT / "outputs" / "tables"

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
