"""
主題二：臺電預測明天的最大用電負載（第六組：章惟善、林冠廷）

由 Jupyter 筆記本「台灣用電尖峰_機器學習期末專題.ipynb」轉成的單一程式檔。
原始資料放在「原始資料」資料夾；執行後會產生整理好的資料 data/ 和 24 張圖 figs/，數字印在畫面上。

執行方式：
  1. 安裝 Python 3.12 以上，再安裝套件：python -m pip install "pandas>=3.0" numpy scikit-learn matplotlib scipy seaborn
  2. python 臺電用電分析.py
"""
import os
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)      # 不管從哪裡執行，都以這個檔案所在的資料夾為準
Path("data").mkdir(exist_ok=True)
Path("figs").mkdir(exist_ok=True)


def display(x):
    """筆記本用 display() 顯示表格；一般 .py 沒有這個功能，改成印在畫面上。"""
    print(x.to_string() if hasattr(x, "to_string") else x)
    print()


# =====================================================================
# 0. 原始資料 原始資料/ → 整理好的每日資料 data/（原本的 scripts/build_data.py）
# =====================================================================
def build_data():
    """把臺電 #19995 原始 CSV（萬瓩）與人事行政總處辦公日曆整理成 data/daily_power.csv（MW）；並把 Open-Meteo 日氣溫原始 JSON（原始資料/openmeteo_*.json）整理成 data/daily_weather.csv。"""
    import re, unicodedata, pandas as pd, numpy as np
    RAW = "原始資料"
    df = pd.read_csv(f"{RAW}/taipower_19995_001.csv", encoding="utf-8-sig", dtype=str)
    df.columns = [re.sub(r"\s+", "", unicodedata.normalize("NFKC", c)) for c in df.columns]
    num = lambda s: pd.to_numeric(s.str.replace(",", "", regex=False), errors="coerce")
    out = pd.DataFrame({"date": pd.to_datetime(df["日期"], format="%Y%m%d")})
    W = 10  # 1 萬瓩 = 10 MW
    out["supply_mw"] = num(df["淨尖峰供電能力(萬瓩)"]) * W
    out["peak_mw"] = num(df["尖峰負載(萬瓩)"]) * W
    out["reserve_mw"] = num(df["備轉容量(萬瓩)"]) * W
    out["reserve_pct"] = num(df["備轉容量率(%)"])
    out["industrial_gwh"] = num(df["工業用電(百萬度)"])     # 百萬度 = GWh
    out["residential_gwh"] = num(df["民生用電(百萬度)"])
    out["solar_mw"] = num(df["太陽能發電(萬瓩)"]) * W
    out["wind_mw"] = num(df["風力發電(萬瓩)"]) * W
    nuc = [c for c in df.columns if c.startswith("核")]
    out["nuclear_mw"] = df[nuc].apply(num).sum(axis=1) * W
    out["n_unit_cols"] = len(df.columns) - 7
    cal = []
    for f, enc in [("dgpa_114_1141020.csv", "cp950"), ("dgpa_115.csv", "utf-8-sig")]:
        c = pd.read_csv(f"{RAW}/{f}", encoding=enc, dtype=str); cal.append(c)
    cal = pd.concat(cal); cal["date"] = pd.to_datetime(cal["西元日期"], format="%Y%m%d")
    cal = cal.rename(columns={"是否放假": "dgpa_off", "備註": "dgpa_note"})[["date", "dgpa_off", "dgpa_note"]]
    cal["dgpa_off"] = (cal.dgpa_off == "2").astype(int)
    out = out.merge(cal, on="date", how="left")
    out["dgpa_note"] = out.dgpa_note.fillna("")
    # 2025 年勞動節（5/1）不在行政機關日曆中，但依勞動基準法勞工放假；2026 年起已列入日曆
    out["labor_day_2025"] = (out.date == "2025-05-01").astype(int)
    out.to_csv("data/daily_power.csv", index=False, float_format="%.3f")
    print(out.shape, out.date.min().date(), out.date.max().date())

    # ── Open-Meteo 日氣溫（原始資料/openmeteo_*.json，由 scripts/fetch_weather.py 下載）→ data/daily_weather.csv ──
    import json
    CITY = {"taipei": "台北", "taichung": "台中", "kaohsiung": "高雄"}
    w = pd.DataFrame({"date": out.date})
    for c in CITY:
        js = json.load(open(f"{RAW}/openmeteo_{c}.json", encoding="utf-8"))
        t = pd.DataFrame(js["daily"]).rename(columns={"time": "date"}); t["date"] = pd.to_datetime(t.date)
        t = t.rename(columns={"temperature_2m_max": f"tmax_{c}", "temperature_2m_mean": f"tmean_{c}", "temperature_2m_min": f"tmin_{c}"})
        w = w.merge(t, on="date", how="left")
    for k in ["tmax", "tmean", "tmin"]:
        w[f"{k}_tw"] = w[[f"{k}_{c}" for c in CITY]].mean(axis=1)   # 三都等權平均
    assert len(w) == len(out) and w.isna().sum().sum() == 0, "氣溫資料有缺漏日"
    w.to_csv("data/daily_weather.csv", index=False, float_format="%.2f")
    print("daily_weather:", w.shape, w.date.min().date(), w.date.max().date(), "缺值", int(w.isna().sum().sum()))


build_data()

# %% [說明]
# # 隔日尖峰用電預測與核電回歸情境分析
# ### 機器學習期末專題（迴歸／k 鄰近演算法／k-means）
#
# **資料**：台灣電力公司「過去電力供需資訊」開放資料（政府資料開放平臺 [#19995](https://data.gov.tw/dataset/19995)），2025/01/01–2026/11/29 共 698 天的每日瞬時尖峰負載、淨尖峰供電能力、備轉容量、工業／民生用電量與各機組尖峰出力。另外使用行政院人事行政總處的「政府行政機關辦公日曆表」標記國定假日，以及 Open-Meteo Historical Weather API 的台北／台中／高雄日氣溫（第 7.5 節氣溫對照實驗）。本專題延續組員的 GitHub 專案 [`ymhs0208/Taiwan-Next-Day-Peak-Forecast`](https://github.com/ymhs0208/Taiwan-Next-Day-Peak-Forecast)：預測目標與口徑都和原專案相同，資料期間則從原本的 4 個月延長到約 23 個月，並逐筆核對兩份資料是否一致（見 3.4 節）。
#
# | 章節 | 對應課程要求 |
# |---|---|
# | 1. 定義主題 | 定義主題 |
# | 2. 介紹資料集（2.4 相關性、2.5 特徵縮放） | 介紹資料集（含關聯性及特徵縮放） |
# | 3. 資料集整理 | 資料集整理 |
# | 4. 迴歸預測（基準、線性迴歸、Ridge、KNN 迴歸、與原 repo 對照）<br>5. KNN 分類<br>6. k-means 分群 | 機器學習預測（迴歸、k 鄰近演算法、k-means） |
# | 7. 視覺化分析預測結果（7.5 延伸實驗：氣溫變數對照 W1／W2＋統計檢定） | 視覺化分析預測結果 |
# | 8. 核電回歸情境試算（結合隔日尖峰預測；8.6 容量因數敏感度、8.7 45 天大修排程掃描） | — |
# | 9. 結論、限制與實際應用 | — |
#
# ## 1. 定義主題
#
# 本專題的題目是「**隔日尖峰用電預測與核電回歸情境分析**」，分成兩個互相銜接的部分：
#
# - **前半：隔日尖峰用電預測（第 2–7 節）**。用機器學習（線性迴歸／Ridge、KNN 迴歸、KNN 分類、k-means）預測台灣**隔日的瞬時尖峰負載**，並分析每日用電型態。
# - **後半：核電回歸情境試算（第 8 節）**。把前半得到的隔日預測，接到備轉容量的計算上，模擬「如果核電機組回歸供電」，2026 年的備轉容量率、供電燈號天數，以及隔日低備轉預警會如何變化。這是一種**反事實（counterfactual）情境分析**：在其他條件不變的假設下，只改變供電能力。
#
# 臺電每天都要預先安排「明天要開哪些機組」。如果明天的**尖峰負載**（全天用電功率的最高點，單位 MW）估得太低，備轉容量就會不夠，可能亮起供電黃燈甚至限電；估得太高，則會多開機組，造成浪費。因此「明天的尖峰負載是多少」是電力調度最基本的問題。
#
# > 注意：本專題的預測目標是 **瞬時尖峰負載（MW，功率）**，不是當日總用電量（度、GWh，能量），這和原 repo 的定義相同。
#
# 本專題要回答以下問題：
#
# 1. **迴歸**：只用「今天以前已經知道的資料」加上明天的日曆資訊，能把明天的尖峰負載預測得多準？能否贏過「沿用昨天」「沿用上週同一天」這類簡單基準，以及原 repo 的 28 日滾動線性迴歸？
# 2. **KNN 分類**：(a) 預測明天的尖峰負載屬於高、中、低哪一級；(b) 只看某一天的用電與供電數字，能否判斷那天是上班日還是放假日。
# 3. **k-means 分群**：把每天的供需特徵拿來分群，台灣的用電日可以自然分成哪幾種型態？各型態對應什麼季節與星期？
# 4. **核電回歸情境**：在 2026 年的實際尖峰與模型預測尖峰下，若核三 1 部機、核三 2 部機、或核二加核三共 4 部機回歸，備轉容量率與低備轉（黃燈以下）天數會如何改變？隔日預測能否提前一天預警低備轉？若考慮機組可用率與 45 天大修，結論是否仍成立？
# 5. **氣溫變數（延伸實驗）**：加入「今日已知氣溫」或「明日氣溫」後，隔日尖峰預測能進步多少？改善是否具統計顯著性？
#
# **環境設定**：載入套件，設定中文字型（Noto Sans CJK TC），圖檔輸出到 `figs/`。訓練期固定為 2025 年，測試期為 2026/01/01–11/29。

# %% [程式]
import json, warnings
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")                          # 不開視窗，圖直接存到 figs/
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import seaborn as sns
from sklearn.preprocessing import StandardScaler, MinMaxScaler
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.neighbors import KNeighborsRegressor, KNeighborsClassifier
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import (mean_absolute_error, mean_squared_error, r2_score, accuracy_score, f1_score,
                             confusion_matrix, classification_report, silhouette_score, adjusted_mutual_info_score)
from sklearn.model_selection import TimeSeriesSplit, GridSearchCV
from sklearn.pipeline import make_pipeline
warnings.filterwarnings("ignore")
from matplotlib import font_manager
_has = {f.name for f in font_manager.fontManager.ttflist}   # 選電腦裡有的中文字型（Windows／Mac 都可以）
_font = [n for n in ["Noto Sans CJK TC", "Microsoft JhengHei", "PingFang TC", "Heiti TC", "Arial Unicode MS"] if n in _has]
if not _font: print("[警告] 找不到中文字型，圖上的中文可能變成方塊")
plt.rcParams["font.family"] = (_font[:1] or []) + ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 110
pd.set_option("display.width", 160); pd.set_option("display.max_columns", 30)
DATA = "data"; RAW = "原始資料"; FIG = "figs"; RS = 42
from pathlib import Path
def repo_file(rel):
    """原 repo 的比對檔案：GitHub 版位於 repo 根目錄（final_project 的上一層 ../data、../results）；
    若單獨執行且 repo 根目錄沒有該檔，改讀本機參考副本 原始資料/repo/。"""
    gh = Path("..") / rel
    return gh if gh.exists() else Path(RAW) / "repo" / rel
def show_dash(df):
    """僅用於顯示表格：缺值／不適用的格子顯示為「—」，其他格子維持 pandas 原本的顯示格式；不影響 df 本身的數值與後續計算。"""
    return df.to_string(na_rep="—")
TRAIN_END, TEST_START = "2025-12-31", "2026-01-01"
DOW = ["一", "二", "三", "四", "五", "六", "日"]
def savefig(name):
    plt.tight_layout(); plt.savefig(f"{FIG}/{name}.png", dpi=150, bbox_inches="tight"); plt.close("all")

# %% [說明]
# ## 2. 介紹資料集
#
# ### 2.1 資料來源、口徑與授權
#
# | 項目 | 內容 |
# |---|---|
# | 主要資料 | 台灣電力公司〈台灣電力公司過去電力供需資訊〉，政府資料開放平臺 [dataset 19995](https://data.gov.tw/dataset/19995)，CSV 下載點 `https://service.taipower.com.tw/data/opendata/apply/file/d006005/001.csv`（伺服器標示最後修改 2026/12/02，本專題於 2026/12/12 下載，存於 `原始資料/taipower_19995_001.csv`） |
# | 內容說明 | 平臺描述：「提供上一年度及今年度至上月份為止，每日電力供需資訊及機組發電量對尖峰備轉容量率之影響」，每月更新 |
# | 期間／筆數 | 2025/01/01–2026/11/29，**698 天、71 欄**，日期連續、沒有缺日 |
# | 口徑 | 「尖峰負載」是每天的**瞬時**最高負載，和臺電簡明月報表 3-2 相同，也就是原 repo `data/sources.md` 列為「同口徑」的候選來源。3.4 節會逐日核對。 |
# | 日曆資料 | 行政院人事行政總處〈中華民國政府行政機關辦公日曆表〉（[dataset 14718](https://data.gov.tw/dataset/14718)）：114 年（1141020 更新版）與 115 年 CSV |
# | 授權 | 兩者都採 **政府資料開放授權條款第 1 版**，可自由利用，需註明出處 |
# | 原 repo 檔案 | `data/official_2025_aug_nov.csv`（2025/08–11 月報抄錄，122 天，kW）、`data/official_check.csv`（12 天供需），這 3 個比對檔（前兩者與 `results/validation.json`）位於本 repo 根目錄的 `data/`、`results/`，notebook 在 `final_project/` 執行時讀取 `../data/` 與 `../results/` |
#
# > 另外有一份 Internet Archive 在 2024/07/03 保存的舊版 #19995 檔（2023/01–2024/05，存於 `原始資料/`）。它和現行檔之間缺了 2024/06–12 共 7 個月，會破壞 lag 特徵的連續性，所以**沒有用於建模**，只保留作為參考。

# %% [程式]
src = pd.read_csv(f"{RAW}/taipower_19995_001.csv", encoding="utf-8-sig", dtype=str)
print("臺電 #19995 原始檔：", src.shape, "｜日期：", src["日期"].iloc[0], "～", src["日期"].iloc[-1])
print("前 7 欄：", list(src.columns[:7]))
print(f"其餘 {src.shape[1]-7} 欄為各機組／電源在尖峰時段的出力（萬瓩），例如：", list(src.columns[7:10]), "…", list(src.columns[-2:]))
display(src.iloc[:5, :7])

# %% [說明]
# ### 2.2 欄位說明與單位
#
# | 原始欄位 | 本專題欄位 | 單位換算 | 說明 |
# |---|---|---|---|
# | 日期 | `date` | YYYYMMDD → 日期 | 台灣日曆日 |
# | 尖峰負載(萬瓩) | `peak_mw` | ×10 → MW | **預測目標**：當日瞬時最高負載 |
# | 淨尖峰供電能力(萬瓩) | `supply_mw` | ×10 → MW | 尖峰時可調度的總供電能力 |
# | 備轉容量(萬瓩) | `reserve_mw` | ×10 → MW | 供電能力 − 尖峰負載 |
# | 備轉容量率(%) | `reserve_pct` | — | 備轉容量 ÷ 尖峰負載 × 100 |
# | 工業用電、民生用電(百萬度) | `industrial_gwh`、`residential_gwh` | 1 百萬度 = 1 GWh | 當日用電量（見 3.1 節的重要發現） |
# | 太陽能發電、風力發電(萬瓩) | `solar_mw`、`wind_mw` | ×10 → MW | **尖峰時刻**的出力 |
# | 核一～核三各機組(萬瓩) | `nuclear_mw` | 加總 ×10 → MW | 尖峰時刻核能出力 |
#
# 1 萬瓩 = 10,000 kW = 10 MW。原 repo 的 CSV 用 kW，所以要 ÷1000 才是 MW。程式最後一段先建立衍生欄位（日曆旗標、日用電量、負載率、預測特徵），第 3 節會逐項說明與檢查。

# %% [程式]
d = pd.read_csv(f"{DATA}/daily_power.csv", parse_dates=["date"]).set_index("date")
d["dgpa_note"] = d.dgpa_note.fillna("")
chk_sum = (d.supply_mw - d.peak_mw - d.reserve_mw).abs().max()
chk_pct = (100 * d.reserve_mw / d.peak_mw - d.reserve_pct).abs().max()
print(f"單位換算：1 萬瓩 = 10 MW、1 百萬度 = 1 GWh")
print(f"恆等式檢查｜淨尖峰供電能力 − 尖峰負載 − 備轉容量 的最大誤差 = {chk_sum:.1f} MW（原始檔精度 0.1 萬瓩 = 1 MW）")
print(f"恆等式檢查｜備轉容量率 = 備轉容量 ÷ 尖峰負載 × 100 的最大誤差 = {chk_pct:.3f} 個百分點")
COLS = {"supply_mw": "淨尖峰供電能力(MW)", "peak_mw": "尖峰負載(MW)", "reserve_mw": "備轉容量(MW)", "reserve_pct": "備轉容量率(%)",
        "industrial_gwh": "工業用電(GWh)", "residential_gwh": "民生用電(GWh)", "solar_mw": "太陽能尖峰出力(MW)",
        "wind_mw": "風力尖峰出力(MW)", "nuclear_mw": "核能尖峰出力(MW)"}
# ── 衍生欄位（第 3 節會逐項說明與檢查）──
d["energy_gwh"] = d.industrial_gwh + d.residential_gwh
d["load_factor"] = d.energy_gwh * 1000 / (d.peak_mw * 24) * 100       # 日平均負載 ÷ 尖峰負載（%）
d["offday"] = ((d.dgpa_off == 1) | (d.labor_day_2025 == 1)).astype(int)
d["holiday_wkday"] = ((d.offday == 1) & (d.index.day_of_week < 5)).astype(int)   # 平日放假
run = (d.offday != d.offday.shift()).cumsum()
d["off_run_len"] = d.groupby(run).offday.transform("size") * d.offday
d["long_holiday"] = (d.off_run_len >= 3).astype(int) * (d.holiday_wkday.groupby(run).transform("max"))  # 含平日放假的 3 天以上連假
d["pre_off"] = ((d.offday == 0) & (d.offday.shift(-1) == 1)).astype(int)   # 放假前一個上班日
d["post_off"] = ((d.offday == 0) & (d.offday.shift(1) == 1)).astype(int)   # 收假後第一個上班日
d["day_type"] = np.select([d.long_holiday == 1, d.holiday_wkday == 1, d.offday == 1], ["連假", "單日國定假日", "一般週末"], "上班日")
s = d.peak_mw
F = pd.DataFrame(index=d.index)
F["y"] = s
F["lag1"] = s.shift(1); F["lag7"] = s.shift(7); F["lag14"] = s.shift(14)
F["mean7"] = s.shift(1).rolling(7).mean()
# 最近一個「同日型」（上班日／放假日）的尖峰負載：只用目標日之前的資料
last_work = s.where(d.offday == 0).shift(1).ffill(); last_off = s.where(d.offday == 1).shift(1).ffill()
F["last_same_type"] = np.where(d.offday == 1, last_off, last_work)
F["lag1_reserve_pct"] = d.reserve_pct.shift(1)
F["offday"] = d.offday; F["holiday_wkday"] = d.holiday_wkday; F["long_holiday"] = d.long_holiday
F["pre_off"] = d.pre_off; F["post_off"] = d.post_off; F["lag1_offday"] = d.offday.shift(1)
for i in range(1, 7): F[f"dow_{i}"] = (d.index.day_of_week == i).astype(int)
ph = 2 * np.pi * (d.index.day_of_year - 1) / 365.25
F["year_sin"] = np.sin(ph); F["year_cos"] = np.cos(ph)
F = F.dropna()
FEATS = [c for c in F.columns if c != "y"]
CONT = ["lag1", "lag7", "lag14", "mean7", "last_same_type", "lag1_reserve_pct", "year_sin", "year_cos"]
NAME = {"y": "明日尖峰", "lag1": "前一日尖峰", "lag7": "上週同日尖峰", "lag14": "兩週前同日", "mean7": "前 7 日平均", "last_same_type": "最近同日型尖峰",
        "lag1_reserve_pct": "前一日備轉率", "offday": "放假日", "holiday_wkday": "平日放假", "long_holiday": "連假", "pre_off": "放假前一日",
        "post_off": "收假首日", "lag1_offday": "前一日放假", "year_sin": "年週期sin", "year_cos": "年週期cos",
        **{f"dow_{i}": f"週{DOW[i]}" for i in range(1, 7)}}
display(d[list(COLS)].rename(columns=COLS).describe().T.round(1))

# %% [說明]
# **檢查結果**：「供電能力 − 尖峰負載 = 備轉容量」在 698 天中的最大誤差只有 1 MW，正好是原始檔的最小單位 0.1 萬瓩；備轉容量率的定義也吻合，誤差不到 0.05 個百分點。這表示單位換算正確，三個欄位彼此一致。尖峰負載平均 33,351 MW，範圍 23,336–41,431 MW；備轉容量率平均 20.4%，最低 6.08%。
#
# ### 2.3 資料概覽

# %% [程式]
fig, ax = plt.subplots(figsize=(14, 4.2))
ax.plot(d.index, d.peak_mw / 1000, lw=0.9, color="#33658A", label="尖峰負載")
ax.plot(d.index, d.supply_mw / 1000, lw=0.7, color="#86BBD8", alpha=0.9, label="淨尖峰供電能力")
off = d[d.dgpa_off == 1]
ax.scatter(off.index, off.peak_mw / 1000, s=6, color="#F26419", zorder=3, label="放假日（週末＋國定假日）")
ax.axvspan(d.index.min(), pd.Timestamp(TRAIN_END), color="#F6AE2D", alpha=0.10, label="訓練期 2025")
ax.axvspan(pd.Timestamp(TEST_START), d.index.max(), color="#2F9C95", alpha=0.10, label="測試期 2026/01–11")
ax.axvline(pd.Timestamp("2025-05-17"), color="#8F4556", ls="--", lw=1); ax.text(pd.Timestamp("2025-05-20"), 51.5, "核三 2 號機停機", color="#8F4556", fontsize=9)
ax.set_ylabel("GW（千 MW）"); ax.legend(ncol=5, fontsize=8.5, loc="upper left"); ax.set_ylim(20, 56)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
ax.set_title("圖 1　台灣每日瞬時尖峰負載與淨尖峰供電能力（2025/01/01–2026/11/29）"); savefig("01_overview")

# %% [說明]
# 圖 1 有三個明顯的規律：
# - **季節**：夏季（6–9 月）尖峰約 37–41 GW，冬季約 27–30 GW，相差超過 10 GW，主要來自冷氣用電。
# - **星期**：橘點（放假日）幾乎都落在波谷，每週形成「平日高、週末低」的鋸齒形。
# - **春節**：2025/01 底和 2026/02 中都有一段很深的低谷，是全年最低點，約 23.3 GW。
# - 2025/05/17 核三 2 號機停機後，台灣進入非核狀態，但尖峰負載本身沒有因此出現斷層，所以不需要分段建模。

# %% [程式]
t = d.assign(月=d.index.month, 星期=[DOW[i] for i in d.index.day_of_week], GW=d.peak_mw / 1000)
fig, axes = plt.subplots(1, 2, figsize=(14, 4), gridspec_kw={"width_ratios": [1.6, 1]})
sns.boxplot(data=t, x="月", y="GW", ax=axes[0], color="#86BBD8"); axes[0].set_title("各月份尖峰負載（GW）")
sns.boxplot(data=t, x="星期", y="GW", order=DOW, ax=axes[1], color="#F6AE2D"); axes[1].set_title("星期幾尖峰負載（GW）")
plt.suptitle("圖 2　尖峰負載的季節與星期型態"); savefig("02_season_box")
print("各月份尖峰負載平均（MW）："); print(d.peak_mw.groupby(d.index.month).mean().round(0).to_dict())

# %% [說明]
# 圖 2：各月平均尖峰從 2 月的 28,592 MW 上升到 7 月的 37,537 MW。週一到週五差不多，週六明顯下降，週日最低。這說明模型一定要有**季節**和**星期／放假**這兩類資訊。
#
# ### 2.4 關聯性分析（Pearson 相關係數）
#
# (a) 使用 3.5 節建立的預測特徵，只計算訓練期（2025 年）的相關係數，避免看到測試期的資訊。(b) 則是同一天各供需指標之間的關係。

# %% [程式]
Ftr = F.loc[:TRAIN_END]
cc = ["y", "lag1", "lag7", "lag14", "mean7", "last_same_type", "lag1_reserve_pct", "offday", "holiday_wkday", "pre_off", "post_off", "year_cos", "year_sin"]
C = Ftr[cc].corr().rename(index=NAME, columns=NAME)
fig, axes = plt.subplots(1, 2, figsize=(16, 6.2), gridspec_kw={"width_ratios": [1.45, 1]})
sns.heatmap(C, annot=True, fmt=".2f", cmap="RdBu_r", vmin=-1, vmax=1, ax=axes[0], annot_kws={"size": 7.5}, cbar_kws={"shrink": .8})
axes[0].set_title("(a) 預測特徵與明日尖峰（訓練期 2025）")
CB_ = ["supply_mw", "peak_mw", "reserve_mw", "reserve_pct", "energy_gwh", "load_factor", "solar_mw", "wind_mw", "nuclear_mw"]
COLS2 = {**COLS, "energy_gwh": "日用電量(GWh)", "load_factor": "負載率(%)"}
dd = d.dropna(subset=["energy_gwh"])[CB_].rename(columns=COLS2)
sns.heatmap(dd.corr(), annot=True, fmt=".2f", cmap="RdBu_r", vmin=-1, vmax=1, ax=axes[1], annot_kws={"size": 7.5}, cbar=False)
axes[1].set_title("(b) 同日供需指標之間")
plt.suptitle("圖 3　Pearson 相關係數熱圖"); savefig("03_corr_heatmap")
display(Ftr[cc].corr()["y"].drop("y").rename(index=NAME).sort_values(key=abs, ascending=False).round(3).to_frame("與明日尖峰的 r"))

# %% [說明]
# **解讀**：
# - **最近同日型尖峰（r = 0.94）**是最強的特徵，比「前一日尖峰」（0.84）更好。它的意思是：如果明天放假，就拿最近一個放假日的尖峰；如果明天上班，就拿最近一個上班日的尖峰。這樣可以避免「週一的前一天是週日」造成低估。
# - 上週同日、兩週前同日、前 7 日平均都在 0.81–0.83，彼此之間也高度相關（0.70–0.85），有**共線性**，所以 4.3 節會用 Ridge 正則化。
# - **年週期 cos = −0.69**：cos 在 1 月為 +1、7 月為 −1，負相關代表夏天尖峰高。
# - **放假日 = −0.49**：放假的那天尖峰明顯較低。
# - (b) 圖中，尖峰負載與日用電量相關 0.91、與太陽能尖峰出力相關 0.73（夏天日照強、冷氣也多）。備轉容量率和尖峰負載幾乎無關（−0.06），代表臺電會隨著負載調整供電能力。
#
# ### 2.5 特徵縮放（Feature Scaling）
#
# 各特徵的單位差距很大：尖峰負載是好幾萬 MW，標準差約 4,250；備轉率是百分比；年週期介於 −1 到 1；放假日只有 0 和 1。KNN 和 k-means 都用**歐氏距離**，如果不縮放，距離幾乎完全由 MW 欄位決定。
#
# - **StandardScaler**：(x − 平均) ÷ 標準差，縮放後平均 0、標準差 1。本專題的 KNN、k-means 和 Ridge 都用這種方法。
# - **MinMaxScaler**：(x − 最小值) ÷ (最大值 − 最小值)，縮放到 0–1，對極端值比較敏感。
#
# 縮放器都只用**訓練資料**擬合（放在 `Pipeline` 裡面，交叉驗證時每一折也只用該折的訓練部分）。

# %% [程式]
X_demo = Ftr[["lag1", "mean7", "lag1_reserve_pct", "year_cos", "offday"]].rename(columns=NAME)
std = pd.DataFrame(StandardScaler().fit_transform(X_demo), columns=X_demo.columns)
mm = pd.DataFrame(MinMaxScaler().fit_transform(X_demo), columns=X_demo.columns)
print("縮放前的範圍與標準差："); display(X_demo.agg(["min", "max", "mean", "std"]).T.round(2))
fig, axes = plt.subplots(1, 3, figsize=(16, 4.2))
for ax, dat, tl in [(axes[0], X_demo, "縮放前（原始單位，symlog 座標）"), (axes[1], std, "StandardScaler（平均 0、標準差 1）"), (axes[2], mm, "MinMaxScaler（0–1）")]:
    sns.boxplot(data=dat, ax=ax, palette="Set2"); ax.set_title(tl); ax.tick_params(axis="x", rotation=25)
axes[0].set_yscale("symlog")
plt.suptitle("圖 4　特徵縮放前後的分布比較（訓練期 2025）"); savefig("04_scaling_box")
# 縮放對距離的影響：兩天只差在「明天是否放假」
a = Ftr.iloc[[0]][FEATS].copy(); b = a.copy(); b["offday"] = 1 - a.offday.values; c2 = a.copy(); c2["lag1"] += 1000
sc = StandardScaler().fit(Ftr[FEATS])
dist = lambda u, v, f=lambda x: x: float(np.linalg.norm(f(u) - f(v)))
print("距離示範（KNN／k-means 都用歐氏距離）：")
print(f"  只差『放假/上班』：未縮放距離 = {dist(a.values, b.values):.2f}；標準化後 = {dist(a, b, sc.transform):.2f}")
print(f"  只差『前一日尖峰 +1,000 MW』：未縮放距離 = {dist(a.values, c2.values):.0f}；標準化後 = {dist(a, c2, sc.transform):.2f}")

# %% [說明]
# **解讀**：圖 4 左邊是原始單位（symlog 座標），MW 欄位比其他欄位大了好幾個數量級。經過 StandardScaler 或 MinMaxScaler 之後，所有特徵都落在相近的範圍。距離示範更直接：
# - 未縮放時，「明天放假或上班」只讓距離變化 1，「前一日尖峰多 1,000 MW」卻讓距離變化 1,000。KNN 會把「放假日」和「上班日」當成鄰居，只因為它們的 MW 數字接近。
# - 標準化後，放假與否的距離是 2.14，前一日差 1,000 MW 只有 0.24，日型資訊才能真正發揮作用。
#
# 不過縮放並不保證一定更好。4.4 節會看到，如果把 14 個 0/1 日曆旗標全部丟進 KNN 又做標準化，這些旗標反而會蓋過負載資訊。**縮放和特徵選擇要一起考慮。**
#
# ## 3. 資料集整理
#
# ### 3.1 缺值、重複值、單位與合理範圍

# %% [程式]
print("日期數：", len(d), "｜應有日曆日：", len(pd.date_range(d.index.min(), d.index.max())), "｜重複日期：", d.index.duplicated().sum())
print("各欄缺值數：", d[list(COLS)].isna().sum().to_dict())
miss = d[d.industrial_gwh.isna()].index
print(f"工業／民生用電缺值期間：{miss.min().date()}～{miss.max().date()}（{len(miss)} 天，臺電尚未公布當月用電量）")
sh = d.residential_gwh / (d.industrial_gwh + d.residential_gwh) * 100
shm = sh.groupby(d.index.to_period("M")).agg(["min", "max"])
print(f"民生用電占比在同一個月內的最大變動：{(shm['max']-shm['min']).max():.4f} 個百分點（各月占比 {shm['min'].min():.1f}%–{shm['max'].max():.1f}%）")
print("→ 每日的工業／民生用電是『當日總用電量 × 當月固定比例』拆出來的，不是逐日實測的分類用電；以下改用兩者合計的『日用電量』與『負載率』。")
print("尖峰負載是否都在 10,000–70,000 MW 的合理範圍（repo 的檢查規則）：", d.peak_mw.between(10000, 70000).all())
cal = d[["dgpa_off", "dgpa_note", "labor_day_2025"]].copy()
cal["dow"] = d.index.day_of_week
print("週末卻要上班（補行上班）：", cal[(cal.dow >= 5) & (cal.dgpa_off == 0)].dgpa_note.to_dict())
light = pd.cut(d.reserve_pct, [-np.inf, 6, 10, np.inf], right=False, labels=["橘燈 <6%", "黃燈 6–10%", "綠燈 ≥10%"])
print("供電燈號（依備轉容量率；臺電定義）：", light.value_counts().reindex(["綠燈 ≥10%", "黃燈 6–10%", "橘燈 <6%"]).to_dict(),
      f"｜備轉容量最低 {d.reserve_mw.min():,.0f} MW（> 紅燈門檻 900 MW）")
print("黃燈日：", ", ".join(f"{t:%Y/%m/%d}({DOW[t.day_of_week]}) {v:.2f}%" for t, v in d.reserve_pct[d.reserve_pct < 10].items()))
print("平日放假（國定假日／補假）：", ((cal.dow < 5) & (cal.dgpa_off == 1)).sum(), "天；另將 2025/05/01 勞動節標為放假（勞基法規定勞工放假，但不在行政機關日曆）")

# %% [說明]
# **檢查結果**：
# - **缺值**：只有工業／民生用電在 2026/11 這 29 天是空的，因為臺電還沒公布當月用電量。尖峰負載、供電能力、備轉等欄位完全沒有缺值，日期也沒有重複或缺日。迴歸只用尖峰負載與日曆，所以可以使用全部 698 天；用到用電量的 5.3 節和第 6 節則只用到 2026/10/31。
# - **重要發現（資料口徑）**：同一個月內，每天的「民生用電 ÷（工業＋民生）」比例完全相同，最大變動只有 0.0002 個百分點。換句話說，臺電公布的每日工業／民生用電，是「當日總用電量 × 當月固定比例」推算出來的，**不是逐日實測的分類用電**。如果直接把「民生用電占比」當特徵，它其實只是月份的代號。因此本專題只使用兩者合計的**日用電量（GWh）**，以及由它算出的**負載率**（日平均負載 ÷ 尖峰負載）。
# - **合理範圍**：尖峰負載都落在 10,000–70,000 MW 之間，符合原 repo `forecast.py` 的檢查規則。
# - **供電燈號**：依臺電定義，綠燈（備轉容量率 ≥10%）有 663 天，黃燈（6–10%）有 35 天，沒有橘燈。35 天黃燈日中有 21 天是週末，2025 年 9 月就有 9 天。備轉容量最低 2,045 MW，遠高於紅燈門檻 900 MW。
#
# ### 3.2 台灣國定假日與連假標記
#
# 人事行政總處的辦公日曆中，「是否放假 = 2」代表放假（包含週末、國定假日、補假）。本專題據此建立以下旗標：
#
# | 旗標 | 定義 |
# |---|---|
# | `offday` 放假日 | 日曆為放假，另加 2025/05/01 勞動節（勞基法規定勞工放假，但 114 年行政機關日曆沒有列入；115 年起已列入） |
# | `holiday_wkday` 平日放假 | 放假日且落在週一到週五（國定假日或補假） |
# | `long_holiday` 連假 | 連續 3 天以上的放假，而且其中包含平日放假 |
# | `pre_off`／`post_off` | 放假前一個上班日／收假後第一個上班日 |
# | `day_type` 日型 | 連假、單日國定假日、一般週末、上班日 |
#
# 2025/02/08（週六）是「補行上班」，所以標成上班日。

# %% [程式]
lh = d[d.long_holiday == 1]
blocks = lh.groupby((lh.index.to_series().diff().dt.days != 1).cumsum()).apply(lambda g: f"{g.index.min():%Y/%m/%d}–{g.index.max():%m/%d}（{len(g)}天）")
print("日型分布：", d.day_type.value_counts().to_dict())
print("連假（3 天以上、含平日放假）：", "、".join(blocks))

# %% [說明]
# 2025–2026 年共有 16 段連假，包括兩次 9 天的春節，以及 2025 年 10 月的三次三天連假（中秋、國慶、光復節補假）。
#
# ### 3.3 異常值檢查
#
# 尖峰負載本身就有季節和星期的變化，所以不能直接用全期平均判斷異常。本專題把每天的尖峰，拿去和「前後 7 天內、同為上班日或同為放假日」的中位數比較，算出偏離百分比，再用**穩健 z 分數**（以中位數絕對偏差 MAD 估計標準差）標出 |z| > 3.5 的日子。
#
# > 這個參考值用到了「未來 7 天」的資料，所以**只用於資料檢查，不會當作模型特徵**。

# %% [程式]
# 異常值：與「前後 7 天內、同為上班日或同為放假日」的中位數比較（僅用於資料檢查，不作為模型特徵）
ref = pd.Series(index=d.index, dtype=float)
for tt in d.index:
    w = d.loc[tt - pd.Timedelta(days=7): tt + pd.Timedelta(days=7)]
    w = w[(w.offday == d.at[tt, "offday"]) & (w.index != tt)]
    ref[tt] = w.peak_mw.median()
d["dev_pct"] = (d.peak_mw / ref - 1) * 100
z = (d.dev_pct - d.dev_pct.median()) / (1.4826 * (d.dev_pct - d.dev_pct.median()).abs().median())
d["anomaly"] = (z.abs() > 3.5).astype(int)
A = d[d.anomaly == 1][["peak_mw", "dev_pct", "day_type", "dgpa_note"]].rename(columns={"peak_mw": "尖峰負載MW", "dev_pct": "偏離同日型中位數%"})
print(f"穩健 z 分數 |z| > 3.5 的日子：{len(A)} 天（佔 {len(A)/len(d)*100:.1f}%）")
fig, ax = plt.subplots(figsize=(14, 3.6))
ax.plot(d.index, d.dev_pct, lw=0.7, color="#555"); ax.scatter(A.index, A["偏離同日型中位數%"], color="red", s=18, zorder=3, label="異常日（|穩健 z|>3.5）")
for tt, r in A.iterrows():
    if abs(r["偏離同日型中位數%"]) > 12: ax.annotate(f"{tt:%m/%d}", (tt, r["偏離同日型中位數%"]), fontsize=7.5, xytext=(2, -10 if r["偏離同日型中位數%"] < 0 else 4), textcoords="offset points")
ax.axhline(0, color="k", lw=0.5); ax.set_ylabel("偏離 %"); ax.legend(fontsize=9)
ax.set_title("圖 5　每日尖峰負載相對前後 7 天同日型中位數的偏離（異常值檢查）"); savefig("05_anomaly")
display(A.round(1))

# %% [說明]
# **解讀**：共有 17 天（2.4%）被標成異常。查證後，偏離最大的幾天都和**颱風停班停課**有關：
#
# | 日期 | 偏離 | 原因（已查證） |
# |---|---|---|
# | 2025/07/07（一） | −20.6% | 丹娜絲颱風，13 縣市＋桃園 4 區停班停課（[中央社](https://www.cna.com.tw/news/ahel/202507065002.aspx)） |
# | 2026/07/11（六） | −15.4% | 巴威颱風，20 縣市停班停課（[中央社](https://www.cna.com.tw/news/ahel/202607115001.aspx)） |
# | 2026/10/23（五） | −17.3% | 薔琵颱風，北北基桃竹苗、中彰投雲、宜蘭停班停課（[中央社](https://www.cna.com.tw/news/ahel/202610235002.aspx)） |
#
# 其他異常日，例如 2025/05/26、2026/06/26 偏低，或 2025/04/12、2026/07/04 這類週末偏高，可能和天氣（梅雨、高溫）有關，但沒有查證。
#
# **處理方式**：這些都是**真實發生的用電**，不是資料錯誤，所以**不刪除也不修改**，模型照樣要面對它們。不過模型沒有「颱風停班」這個特徵，這些日子會是誤差最大的地方（見 7.4 節），這點寫在限制中。
#
# ### 3.4 與原 repo `data/official_2025_aug_nov.csv` 的一致性核對

# %% [程式]
o = pd.read_csv(repo_file("data/official_2025_aug_nov.csv"), parse_dates=["date"]).set_index("date")
o["repo_peak_mw"] = o.official_peak_kw / 1000
cmp = o.join(d.peak_mw)
cmp["差異_MW"] = cmp.peak_mw - cmp.repo_peak_mw
print(f"repo 月報抄錄（kW）{len(o)} 天：{o.index.min().date()}～{o.index.max().date()}，全部對到 #19995：{cmp.peak_mw.notna().all()}")
print(f"差異（#19995 − repo）：平均 {cmp.差異_MW.mean():+.3f} MW｜絕對值最大 {cmp.差異_MW.abs().max():.1f} MW｜"
      f"相對誤差最大 {(cmp.差異_MW.abs()/cmp.repo_peak_mw).max()*100:.4f}%")
print("差異的分布（MW）：", cmp.差異_MW.round(1).value_counts().sort_index().to_dict())
print("※ #19995 以 0.1 萬瓩（1 MW）為最小單位，repo 月報抄錄到 0.1 kW；差異全部 ≤ 0.5 MW，就是四捨五入造成的。")
oc = pd.read_csv(repo_file("data/official_check.csv"), parse_dates=["date"]).set_index("date")
oc2 = oc.join(d[["supply_mw", "peak_mw", "reserve_mw", "reserve_pct"]])
print(f"\nrepo official_check.csv（{len(oc)} 天，含供電能力與備轉）比對：")
print({"供電能力最大差 MW": round((oc2.official_supply_mw - oc2.supply_mw).abs().max(), 3),
       "備轉容量最大差 MW": round((oc2.official_reserve_mw - oc2.reserve_mw).abs().max(), 3),
       "備轉容量率最大差 百分點": round((oc2.official_reserve_pct - oc2.reserve_pct).abs().max(), 3)})
display(cmp[["repo_peak_mw", "peak_mw", "差異_MW"]].head(6))

# %% [說明]
# **核對結果：兩份資料完全一致**。
# - repo 的 122 天（2025/08/01–11/30）全部都能在 #19995 找到對應日期。差異都在 ±0.5 MW 以內，平均 +0.07 MW，相對誤差最大 0.0017%。原因是 #19995 只記到 0.1 萬瓩（1 MW），repo 的月報抄錄則記到 0.1 kW，差異完全來自四捨五入。
# - repo `official_check.csv` 的 12 天：供電能力最大差 0.51 MW、備轉容量最大差 0.83 MW、備轉容量率完全相同。
#
# 所以 #19995 和原 repo 是**同一個口徑**，可以把原專案延伸到更長的期間。4.6 節會用兩份資料各重算一次 repo 的 61 日回測，確認結果相同。
#
# > 原 repo README 另外提到一組「24TW 整點最大值代理資料」（MAE 1,012 MW）。那是整點取樣的最大值，和瞬時尖峰的口徑不同，而且資料方不允許轉載，所以本專題**沒有使用**，也不拿來和本專題的數字比較。
#
# ### 3.5 特徵工程與時間序列防資料洩漏
#
# 目標日 t 的特徵只能用「t−1 日結束時已經知道」的資訊，加上 t 日的日曆（政府日曆事先公布）：
#
# | 類型 | 特徵 |
# |---|---|
# | 落後值（lag） | 前一日尖峰 `lag1`、上週同日 `lag7`、兩週前同日 `lag14`、前 7 日平均 `mean7`、前一日備轉率 |
# | 同日型 | `last_same_type`：t 日之前最近一個與 t 同日型（上班或放假）的尖峰 |
# | 日曆（t 日） | 放假日、平日放假、連假、放假前一日、收假首日、前一日放假、星期（週二～週日 6 個虛擬變數） |
# | 季節 | 年週期 sin／cos（以一年中的第幾天換算成角度） |
#
# **防資料洩漏的做法**：
# 1. 所有 lag 都用 `shift(≥1)`，只看過去。
# 2. 依時間切分：訓練 2025、測試 2026，**不隨機打亂**。
# 3. 選超參數（K、alpha）一律用 `TimeSeriesSplit`，驗證折永遠在訓練折之後。
# 4. 縮放器包在 `Pipeline` 中，只用訓練折擬合。
# 5. 分類的「高／中／低」門檻只用訓練期決定。
# 6. 3.3 節的異常值參考值用到未來資料，但只拿來檢查，不當特徵。
#
# 前 14 天因為 lag14 沒有完整歷史而捨去，剩下 684 天。

# %% [程式]
print(f"特徵表：{F.shape[0]} 天 × {len(FEATS)} 個特徵（{F.index.min().date()} 起；前 14 天因 lag14 沒有完整歷史而捨去）")
display(pd.DataFrame({"特徵": FEATS, "中文": [NAME[c] for c in FEATS],
              "類型": ["連續" if c in CONT else "0/1" for c in FEATS]}).T)

# %% [說明]
# ## 4. 機器學習預測（一）：迴歸，預測明日尖峰負載（MW）
#
# ### 4.1 時間序列切分與評估指標
#
# - **訓練集**：2025/01/15–12/31（351 天），涵蓋完整一年的季節。
# - **測試集**：2026/01/01–11/29（333 天），完全在訓練期之後，其中包含春節、清明、端午、中秋等 32 天連假。
# - **選超參數**：在訓練集內用 `TimeSeriesSplit`（5 折，每折驗證 30 天），驗證期依序是 2025 年 8 月到 12 月。
# - **指標**：MAE（平均絕對誤差，MW）、RMSE（對大誤差較敏感）、R²、MAPE（平均絕對百分比誤差），另外列出平均偏差，以及誤差在 ±5% 內的天數比例。

# %% [程式]
pal = {"上班日": "#2F6690", "一般週末": "#F6AE2D", "單日國定假日": "#8F4556", "連假": "#D7263D"}
colr = lambda i: "#999999" if "基準" in i else ("#E2913F" if "KNN" in i else ("#8F4556" if "repo" in i else "#2F6690"))
tr, te = F.loc[:TRAIN_END], F.loc[TEST_START:]
print(f"訓練集：{tr.index.min().date()}～{tr.index.max().date()}，{len(tr)} 天")
print(f"測試集：{te.index.min().date()}～{te.index.max().date()}，{len(te)} 天（2026 年 1–11 月，完全在訓練期之後）")
print("測試期日型：", d.loc[te.index, "day_type"].value_counts().to_dict())
def metrics(y, p, name):
    y, p = np.asarray(y, float), np.asarray(p, float)
    return {"模型": name, "MAE": mean_absolute_error(y, p), "RMSE": mean_squared_error(y, p) ** 0.5,
            "R²": r2_score(y, p), "MAPE(%)": np.mean(np.abs(p - y) / y) * 100, "偏差": np.mean(p - y),
            "±5%內天數比例(%)": np.mean(np.abs(p - y) / y <= .05) * 100}
results, P = [], pd.DataFrame({"實際": te.y})
tscv = TimeSeriesSplit(n_splits=5, test_size=30)
for i, (a_, b_) in enumerate(tscv.split(tr)):
    print(f"  CV 第 {i+1} 折：訓練 {tr.index[a_[0]]:%m/%d}–{tr.index[a_[-1]]:%m/%d}（{len(a_)} 天）→ 驗證 {tr.index[b_[0]]:%m/%d}–{tr.index[b_[-1]]:%m/%d}")

# %% [說明]
# ### 4.2 基準模型（不用機器學習）
# - **前一日**：明天 = 今天。
# - **上週同日**：明天 = 7 天前。
#
# 機器學習模型至少要贏過這兩個基準，才算有價值。

# %% [程式]
for k, col in [("基準：前一日", "lag1"), ("基準：上週同日", "lag7")]:
    P[k] = te[col]; results.append(metrics(te.y, P[k], k))
display(pd.DataFrame(results).set_index("模型").round(2))

# %% [說明]
# 兩個基準的 MAE 都約 1,700 MW（MAPE 約 5%），R² 只有 0.64。前一日基準在週一（前一天是週日）和收假日的誤差特別大；上週同日基準則會錯過連假，以及季節轉換時的升降。
#
# ### 4.3 線性迴歸與 Ridge 迴歸
#
# - **線性迴歸**：直接用全部 20 個特徵做最小平方法。
# - **Ridge 迴歸**：先標準化，再加 L2 懲罰，用來處理 lag 特徵之間的共線性；alpha 用 TimeSeriesSplit 選擇。

# %% [程式]
lr = LinearRegression().fit(tr[FEATS], tr.y)
P["線性迴歸"] = lr.predict(te[FEATS]); results.append(metrics(te.y, P["線性迴歸"], "線性迴歸"))
alphas = [0.01, 0.1, 1, 3, 10, 30, 100]
gr = GridSearchCV(make_pipeline(StandardScaler(), Ridge()), {"ridge__alpha": alphas}, cv=tscv, scoring="neg_mean_absolute_error").fit(tr[FEATS], tr.y)
ridge = gr.best_estimator_
P["Ridge 迴歸"] = ridge.predict(te[FEATS]); results.append(metrics(te.y, P["Ridge 迴歸"], "Ridge 迴歸"))
print("Ridge：TimeSeriesSplit 選出 alpha =", gr.best_params_["ridge__alpha"])
coef = pd.Series(ridge[-1].coef_, index=[NAME[c] for c in FEATS]).sort_values(key=abs, ascending=False)
print("Ridge 標準化係數（特徵增加 1 個標準差，明日尖峰變化幾 MW）：")
display(coef.round(0).to_frame("係數 MW").T)

# %% [說明]
# **解讀**：Ridge 標準化係數最大的是「前一日尖峰」（+2,021 MW／標準差）和「最近同日型尖峰」（+1,163），接著是「放假日」（−774）和「年週期 cos」（−644）。這表示模型的邏輯是：以最近的水準為基礎，再依據明天放不放假、現在是什麼季節做修正。「收假首日」為 +290、「前一日放假」為 +255，代表收假後的週一要往上修正。
#
# ### 4.4 KNN 迴歸（有縮放 vs 無縮放）
#
# KNN 會找出特徵空間中最相近的 K 天，再取它們尖峰的平均。KNN 對**不相關或過多的維度**很敏感（維度詛咒），所以這裡分兩步做：
# 1. 先在幾組候選特徵之間，用 TimeSeriesSplit 的 CV MAE 挑出最適合 KNN 的組合（只用訓練期，不看測試集）。
# 2. 再對同一組特徵比較「StandardScaler vs 未縮放」，並用 TimeSeriesSplit 同時選 K 和權重方式（uniform／distance）。

# %% [程式]
KS = [1, 3, 5, 7, 10, 15, 20, 30, 50]
GRID = {"kneighborsregressor__n_neighbors": KS, "kneighborsregressor__weights": ["uniform", "distance"]}
def knn_cv(cols, scaled, X=tr, y=None, cv=tscv):
    pipe = make_pipeline(StandardScaler(), KNeighborsRegressor()) if scaled else make_pipeline(KNeighborsRegressor())
    return GridSearchCV(pipe, GRID, cv=cv, scoring="neg_mean_absolute_error").fit(X[cols], X.y if y is None else y)
# (1) 先用 CV 從幾組候選特徵中挑出 KNN 用的特徵（KNN 對不相關的維度很敏感）
CAND = {"全部 20 個特徵": FEATS,
        "精簡 4 個：前一日、最近同日型、放假日、前一日放假": ["lag1", "last_same_type", "offday", "lag1_offday"],
        "5 個：前一日、最近同日型、放假日、前一日放假、年週期cos": ["lag1", "last_same_type", "offday", "lag1_offday", "year_cos"],
        "6 個：前一日、最近同日型、前7日平均、放假日、年週期sin/cos": ["lag1", "last_same_type", "mean7", "offday", "year_cos", "year_sin"],
        "5 個：最近同日型、前7日平均、放假日、年週期sin/cos": ["last_same_type", "mean7", "offday", "year_cos", "year_sin"]}
sel = []
for nm, cols in CAND.items():
    g = knn_cv(cols, True); sel.append({"特徵組合": nm, "特徵數": len(cols), "最佳 K": g.best_params_["kneighborsregressor__n_neighbors"], "CV_MAE（標準化）": -g.best_score_})
SEL = pd.DataFrame(sel).set_index("特徵組合").sort_values("CV_MAE（標準化）")
KNN_FEATS = CAND[SEL.index[0]]
print("KNN 特徵用 CV 選出：", SEL.index[0], "→", [NAME[c] for c in KNN_FEATS]); display(SEL.round(1))
# (2) 同一組特徵：標準化 vs 未縮放；另外列出『全部 20 特徵』的對照
cv_rows = []
for cols, tag in [(KNN_FEATS, "精簡"), (FEATS, "全部20特徵")]:
    for scaled in [True, False]:
        g = knn_cv(cols, scaled)
        name = f"KNN 迴歸（{tag}、{'標準化' if scaled else '未縮放'}）"
        P[name] = g.best_estimator_.predict(te[cols]); results.append(metrics(te.y, P[name], name))
        bp = g.best_params_; print(f"{name}：K = {bp['kneighborsregressor__n_neighbors']}、weights = {bp['kneighborsregressor__weights']}，CV MAE = {-g.best_score_:.0f} MW")
        if tag == "精簡":
            for _, r in pd.DataFrame(g.cv_results_).iterrows():
                cv_rows.append({"縮放": "標準化" if scaled else "未縮放", "K": r.param_kneighborsregressor__n_neighbors, "權重": r.param_kneighborsregressor__weights, "CV_MAE": -r.mean_test_score})
            if scaled: K_REG, knn_reg = bp["kneighborsregressor__n_neighbors"], g.best_estimator_
KNN_BEST = "KNN 迴歸（精簡、標準化）"
CVK = pd.DataFrame(cv_rows)
fig, ax = plt.subplots(figsize=(8, 3.8))
for (sc_, w), g_ in CVK.groupby(["縮放", "權重"]):
    ax.plot(g_.K, g_.CV_MAE, marker="o", ls="-" if sc_ == "標準化" else "--", label=f"{sc_}／{w}")
ax.axvline(K_REG, color="red", ls=":", label=f"選出 K={K_REG}"); ax.set_xscale("log"); ax.set_xticks(KS); ax.set_xticklabels(KS)
ax.set_xlabel("K（鄰居數）"); ax.set_ylabel("時間序列 CV 的 MAE（MW）"); ax.legend(fontsize=8)
ax.set_title("圖 6　KNN 迴歸（精簡 4 特徵）：用 TimeSeriesSplit（5 折）選 K"); savefig("06_knn_reg_k")

# %% [說明]
# **解讀**：
# - CV 選出的 KNN 特徵是**精簡 4 個**：前一日、最近同日型、放假日、前一日放假。全部 20 個特徵的 CV MAE 最差（1,102 MW）。
# - 用同一組精簡特徵時，**標準化（K=7）的 CV MAE 是 798 MW，未縮放（K=10）是 828 MW**。未縮放時，0/1 的「放假日」和 MW 相比小到可以忽略，等於只靠 MW 找鄰居。
# - 反過來，如果用全部 20 個特徵，**標準化反而比未縮放差**（1,102 vs 839）。標準化後，14 個 0/1 日曆旗標的影響力和 MW 一樣大，距離被日曆主導。這就是 2.5 節提醒的：**縮放要搭配合理的特徵選擇**。
# - 圖 6：K 太小（1–3）會過度配適雜訊；K 太大（≥30）會把不同季節的日子混進來平均，所以 MAE 曲線呈 U 形。
#
# ### 4.5 逐日重訓（擴展視窗）與原 repo 的 28 日滾動線性迴歸
#
# 實際上線時，每天都會多一筆新資料，所以這裡再加上三種「逐日重訓」的做法，在 2026 年測試期的每一天，都只用到前一天為止的資料重新訓練：
# - **Ridge（逐日擴展重訓）**：使用到前一天為止的全部資料，沿用 4.3 節選出的 alpha。
# - **KNN 標準化（逐日擴展重訓）**：同上，沿用 4.4 節選出的 K。
# - **repo 方法：28 日滾動線性**：完全照原 repo `forecast.py`，只用最近 28 天、特徵為前一日、上週同日與星期幾。
#
# 下表是**迴歸結果總表**，依 MAE 由小到大排序。

# %% [程式]
# 實務作法：每天都用「到昨天為止」的全部資料重新訓練（擴展視窗），以及 repo 的 28 日滾動線性迴歸
REPO_COLS = ["lag1", "lag7"] + [f"dow_{i}" for i in range(1, 7)]
wf_r, wf_k, roll28 = [], [], []
a_r = gr.best_params_["ridge__alpha"]
for tt in te.index:
    hist = F.loc[F.index < tt]
    wf_r.append(make_pipeline(StandardScaler(), Ridge(alpha=a_r)).fit(hist[FEATS], hist.y).predict(F.loc[[tt], FEATS])[0])
    wf_k.append(make_pipeline(StandardScaler(), KNeighborsRegressor(K_REG, weights=knn_reg[-1].weights)).fit(hist[KNN_FEATS], hist.y).predict(F.loc[[tt], KNN_FEATS])[0])
    z28 = hist.tail(28); roll28.append(LinearRegression().fit(z28[REPO_COLS], z28.y).predict(F.loc[[tt], REPO_COLS])[0])
for k, v in [("Ridge（逐日擴展重訓）", wf_r), ("KNN 標準化（逐日擴展重訓）", wf_k), ("repo 方法：28 日滾動線性", roll28)]:
    P[k] = v; results.append(metrics(te.y, P[k], k))
R = pd.DataFrame(results).set_index("模型").sort_values("MAE")
display(R.round(2))

# %% [說明]
# **迴歸結論（測試集 2026/01–11，333 天）**：
#
# | 排名 | 模型 | MAE（MW） | MAPE | R² |
# |---|---|---|---|---|
# | 1 | **Ridge（逐日擴展重訓）** | **739** | **2.20%** | **0.940** |
# | 2 | 線性迴歸 | 753 | 2.25% | 0.939 |
# | 3 | Ridge 迴歸（2025 年擬合一次） | 757 | 2.25% | 0.939 |
# | 4 | KNN 標準化（逐日擴展重訓） | 780 | 2.32% | 0.925 |
# | 5 | KNN 迴歸（精簡、標準化，K=7） | 785 | 2.33% | 0.925 |
# | 6 | KNN 迴歸（精簡、未縮放，K=10） | 892 | 2.65% | 0.908 |
# | — | repo 方法：28 日滾動線性 | 1,129 | 3.38% | 0.859 |
# | — | 基準：前一日 | 1,698 | 5.04% | 0.642 |
# | — | 基準：上週同日 | 1,752 | 5.28% | 0.644 |
#
# - 最好的 Ridge（逐日重訓）**比前一日基準少 56% 的誤差，比原 repo 的 28 日滾動方法少 35%**，有 93% 的日子誤差在 ±5% 以內。
# - 線性類模型略優於 KNN。尖峰負載和「最近的水準」大致呈線性關係，而 KNN 只能在見過的範圍內取平均，無法外推。例如 2026 年夏季尖峰比 2025 年略高時，KNN 就會偏低。
# - 縮放讓 KNN 的 MAE 從 892 降到 785（**改善 12%**）。
#
# ### 4.6 與原 repo 61 日回測對照
#
# **(1) 重現原 repo `validate.py`**：照原程式的邏輯（2025/08–09 訓練 54 天，2025/10/01–11/30 測試 61 天），分別用 repo 的 CSV 和 #19995 資料重算。

# %% [程式]
# 1) 逐字重現 repo validate.py：資料 = repo 月報抄錄 2025/08–11（kW→MW），訓練 8–9 月、測試 10–11 月 61 天
def comp(series):
    a1 = pd.DataFrame({"y": series, "lag1": series.shift(1), "lag7": series.shift(7)})
    for i in range(6): a1["day" + str(i)] = (series.index.dayofweek == i).astype(int)
    f = a1.dropna(); train_, test_ = f.loc[:"2025-09-30"], f.loc["2025-10-01":]
    cols = list(f.columns[1:]); q = pd.DataFrame({"yesterday": test_.lag1, "weekly": test_.lag7}, index=test_.index)
    q["linear"] = LinearRegression().fit(train_[cols], train_.y).predict(test_[cols])
    q["knn5"] = make_pipeline(StandardScaler(), KNeighborsRegressor(5)).fit(train_[cols], train_.y).predict(test_[cols])
    q["linear_rolling28"] = [float(LinearRegression().fit(z[cols], z.y).predict(test_.loc[[t], cols])[0]) for t in test_.index for z in [f.loc[f.index < t].tail(28)]]
    return q, test_.y, len(train_)
repo_s = (o.official_peak_kw / 1000).asfreq("D")
q_repo, y_repo, ntr = comp(repo_s)
q_195, y_195, _ = comp(d.peak_mw.loc["2025-08-01":"2025-11-30"].asfreq("D"))
val = json.load(open(repo_file("results/validation.json")))["official"]["all"]
lab = {"yesterday": "前一日基準", "weekly": "上週同日基準", "linear": "固定線性（8–9 月擬合）", "knn5": "KNN K=5（8–9 月擬合）", "linear_rolling28": "28 日滾動線性"}
RB = pd.DataFrame({"方法": [lab[c] for c in q_repo],
                   "repo validation.json MAE": [val[c]["mae"] for c in q_repo],
                   "本專題重算（repo CSV）MAE": [mean_absolute_error(y_repo, q_repo[c]) for c in q_repo],
                   "本專題重算（#19995）MAE": [mean_absolute_error(y_195, q_195[c]) for c in q_195],
                   "MAPE(%)": [np.mean(np.abs(q_repo[c] - y_repo) / y_repo) * 100 for c in q_repo]}).set_index("方法")
print(f"repo 設定：訓練 {ntr} 天（2025/08/08–09/30）、測試 {len(y_repo)} 天（2025/10/01–11/30）")
print("與 repo validation.json 的最大差異：", round((RB.iloc[:, 0] - RB.iloc[:, 1]).abs().max(), 6), "MW")
display(RB.round(1))

# %% [說明]
# **重現結果**：用 repo 的 CSV 重算，5 種方法的 MAE 和 repo 的 `results/validation.json` **完全相同**（差 0.0 MW）。28 日滾動線性的 MAE 是 1,334.5 MW，和 README 的「約 1,335 MW」一致。改用 #19995 資料重算，差異也在 0.1 MW 以內，再次證明兩份資料同口徑。
#
# 可以看到，repo 的「固定線性（只用 8–9 月擬合）」在 10–11 月表現很差（MAE 4,052 MW）。原因是 8–9 月都是夏季高峰，模型沒看過秋季的下降，所以一路高估，平均偏差 +4,000 MW。28 日滾動視窗靠著不斷更新，才把誤差降到 1,335 MW。
#
# **(2) 同一段 61 天，改用本專題的模型**：只用 2025/09/30 以前的 #19995 資料（2025/01–09），以 TimeSeriesSplit 選擇超參數。

# %% [程式]
# 2) 同一段 61 天，用本專題的特徵與模型（只用 2025/09/30 以前的 #19995 資料訓練）
cut = "2025-09-30"; tr61, te61 = F.loc[:cut], F.loc["2025-10-01":"2025-11-30"]
g61 = GridSearchCV(make_pipeline(StandardScaler(), Ridge()), {"ridge__alpha": alphas}, cv=TimeSeriesSplit(5, test_size=30), scoring="neg_mean_absolute_error").fit(tr61[FEATS], tr61.y)
k61 = knn_cv(KNN_FEATS, True, X=tr61)
Q = pd.DataFrame({"實際": te61.y, "前一日基準": te61.lag1, "上週同日基準": te61.lag7, "repo 28 日滾動線性": q_195.linear_rolling28,
                  "本專題 Ridge（2025/01–09 擬合）": g61.predict(te61[FEATS]), "本專題 KNN 標準化（2025/01–09 擬合）": k61.predict(te61[KNN_FEATS])})
R61 = pd.DataFrame([metrics(Q.實際, Q[c], c) for c in Q.columns[1:]]).set_index("模型")
print(f"本專題在 61 天的設定：Ridge alpha={g61.best_params_['ridge__alpha']}；KNN K={k61.best_params_['kneighborsregressor__n_neighbors']}")
fig, axes = plt.subplots(1, 2, figsize=(16, 4.3), gridspec_kw={"width_ratios": [2.2, 1]})
ax = axes[0]; ax.plot(Q.index, Q.實際 / 1000, "k-o", ms=3, lw=1.5, label="實際")
for c, col in [("前一日基準", "#999"), ("repo 28 日滾動線性", "#8F4556"), ("本專題 Ridge（2025/01–09 擬合）", "#2F6690"), ("本專題 KNN 標準化（2025/01–09 擬合）", "#E2913F")]:
    ax.plot(Q.index, Q[c] / 1000, lw=1, color=col, ls="--" if "基準" in c else "-", label=c)
ax.set_ylabel("GW"); ax.set_ylim(26, 44); ax.legend(fontsize=8, ncol=3, loc="upper right"); ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d")); ax.set_title("(a) 2025/10/01–11/30 逐日")
v = R61.MAE.sort_values(); axes[1].barh(v.index, v.values, color=[colr(i) for i in v.index]); axes[1].invert_yaxis()
for i, x in enumerate(v.values): axes[1].text(x, i, f" {x:,.0f}", va="center", fontsize=8)
axes[1].set_title("(b) MAE（MW）")
plt.suptitle("圖 7　與原 repo 61 日回測對照（同一段測試期）"); savefig("07_repo_backtest")
display(R61.round(2))

# %% [說明]
# **解讀**：在同一段 61 天，本專題的 **KNN（MAE 797 MW）和 Ridge（818 MW），比 repo 的 28 日滾動線性（1,335 MW）少了約 39–40% 的誤差**。主要原因有兩個：
# 1. **訓練期更長**：2025/01–09 包含春季，模型看過「天氣轉涼、負載下降」的型態。
# 2. **日曆特徵**：10 月有中秋、國慶、光復節補假三次連假，repo 只用星期幾，會把 10/6（中秋節，週一）、10/10（國慶，週五）、10/24（光復節補假，週五）當成一般上班日，嚴重高估，分別多估了 6,482、4,752、4,588 MW，在圖 7 的紫線上可以看到這三個突起。
#
# ## 5. 機器學習預測（二）：KNN 分類
#
# ### 5.1 目標：明日尖峰負載等級（高／中／低）
#
# 調度人員常常不需要精確到 MW，只想知道「明天是不是高負載日」。這裡用**訓練期 2025 年尖峰的三分位數**當門檻，把每天分成低、中、高三級，測試期沿用同一組門檻。

# %% [程式]
q1, q2 = tr.y.quantile([1/3, 2/3])
LV = ["低", "中", "高"]
lev = lambda y: pd.Series(np.select([y < q1, y < q2], ["低", "中"], "高"), index=y.index)
ytr_c, yte_c = lev(tr.y), lev(te.y)
print(f"等級門檻（用訓練期 2025 的三分位數決定）：低 < {q1:,.0f} MW ≤ 中 < {q2:,.0f} MW ≤ 高")
display(pd.DataFrame({"訓練期 2025": ytr_c.value_counts(), "測試期 2026": yte_c.value_counts()}).reindex(LV))

# %% [說明]
# 訓練期三級各 117 天（依三分位數定義，所以平均分配）。2026 年測試期的「高」比較多（128 天），反映 2026 年的整體負載略高於 2025 年。
#
# ### 5.2 KNN 分類模型
#
# 特徵沿用 4.4 節用 CV 選出的 KNN 精簡 4 特徵。K（1–50）和權重方式用 `TimeSeriesSplit`（5 折）依 **macro-F1** 選擇。比較對象包括：
# - 標準化與未縮放兩種 KNN；
# - 兩種基準：沿用前一日的等級、沿用上週同日的等級；
# - Ridge 迴歸的預測值套用同一組門檻，作為參考。

# %% [程式]
CF = []; clf_best = {}
for scaled in [True, False]:
    pipe = make_pipeline(StandardScaler(), KNeighborsClassifier()) if scaled else make_pipeline(KNeighborsClassifier())
    g = GridSearchCV(pipe, {"kneighborsclassifier__n_neighbors": KS, "kneighborsclassifier__weights": ["uniform", "distance"]},
                     cv=tscv, scoring="f1_macro").fit(tr[KNN_FEATS], ytr_c)
    nm = "標準化" if scaled else "未縮放"; clf_best[nm] = g
    cr = pd.DataFrame(g.cv_results_)
    for _, r in cr.iterrows(): CF.append({"縮放": nm, "K": r.param_kneighborsclassifier__n_neighbors, "權重": r.param_kneighborsclassifier__weights, "CV macro-F1": r.mean_test_score})
CF = pd.DataFrame(CF)
rows = []
naive = lev(te.lag1)
rows.append({"模型": "基準：沿用前一日等級", "K": "-", "Accuracy": accuracy_score(yte_c, naive), "macro-F1": f1_score(yte_c, naive, average="macro")})
naive7 = lev(te.lag7)
rows.append({"模型": "基準：沿用上週同日等級", "K": "-", "Accuracy": accuracy_score(yte_c, naive7), "macro-F1": f1_score(yte_c, naive7, average="macro")})
for nm, g in clf_best.items():
    p = g.predict(te[KNN_FEATS]); clf_best[nm].pred = p
    rows.append({"模型": f"KNN 分類（{nm}）", "K": g.best_params_["kneighborsclassifier__n_neighbors"], "權重": g.best_params_["kneighborsclassifier__weights"],
                 "CV macro-F1": g.best_score_, "Accuracy": accuracy_score(yte_c, p), "macro-F1": f1_score(yte_c, p, average="macro")})
# 迴歸轉等級：用 Ridge 預測值套同一組門檻
pr = lev(P["Ridge 迴歸"]); rows.append({"模型": "對照：Ridge 迴歸預測值再分級", "K": "-", "Accuracy": accuracy_score(yte_c, pr), "macro-F1": f1_score(yte_c, pr, average="macro")})
RC = pd.DataFrame(rows).set_index("模型")
K_CLF = clf_best["標準化"].best_params_["kneighborsclassifier__n_neighbors"]
fig, axes = plt.subplots(1, 3, figsize=(17, 4.4), gridspec_kw={"width_ratios": [1.3, 1, 1]})
for (sc_, w), g_ in CF.groupby(["縮放", "權重"]):
    axes[0].plot(g_.K, g_["CV macro-F1"], marker="o", ls="-" if sc_ == "標準化" else "--", label=f"{sc_}／{w}")
axes[0].axvline(K_CLF, color="red", ls=":"); axes[0].set_xscale("log"); axes[0].set_xticks(KS); axes[0].set_xticklabels(KS)
axes[0].set_xlabel("K"); axes[0].set_ylabel("CV macro-F1"); axes[0].legend(fontsize=8); axes[0].set_title("(a) TimeSeriesSplit 選 K")
for ax, nm in zip(axes[1:], ["標準化", "未縮放"]):
    cm = confusion_matrix(yte_c, clf_best[nm].pred, labels=LV)
    sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", xticklabels=LV, yticklabels=LV, ax=ax, cbar=False)
    ax.set_xlabel("預測等級"); ax.set_ylabel("實際等級")
    ax.set_title(f"({'b' if nm=='標準化' else 'c'}) {nm} K={clf_best[nm].best_params_['kneighborsclassifier__n_neighbors']}｜Acc {accuracy_score(yte_c, clf_best[nm].pred):.3f}")
plt.suptitle("圖 8　KNN 分類：預測明日尖峰負載等級（測試集 2026）"); savefig("08_knn_clf")
display(show_dash(RC.round(3)))

# %% [說明]
# **解讀**：
# - **標準化 KNN（K=7）：Accuracy 0.850、macro-F1 0.848**；未縮放（K=5）是 0.817／0.819，標準化好約 3 個百分點。CV 的結果也一致（0.832 vs 0.796）。
# - 兩種基準只有 0.69 和 0.73，KNN 多猜對約 12–16 個百分點。
# - 混淆矩陣（圖 8）中，錯誤幾乎都發生在**相鄰等級**（低↔中、中↔高），沒有把「低」錯成「高」，或把「高」錯成「低」。
# - Ridge 預測值再分級可以達到 0.865，略高於 KNN。這表示如果已經有不錯的迴歸模型，直接把預測值分級也是可行的做法；KNN 分類的好處是不需要假設線性關係。
#
# 各等級的 precision／recall：

# %% [程式]
print(classification_report(yte_c, clf_best["標準化"].pred, labels=LV, digits=3))

# %% [說明]
# 「高」等級的 F1 最高（0.902），「中」最低（0.795），因為中間等級的兩側都可能被誤判。
#
# ### 5.3 依當日用電與供電指標判斷上班日／放假日
#
# 這是另一種 KNN 分類應用：**只看某一天的用電數字**，判斷那天是上班日還是放假日。例如用來檢查資料是否異常，或在缺少日曆資訊時自動標記。
#
# 只用絕對數值時，夏季週末（約 35 GW）會比冬季上班日（約 30 GW）還高，很難區分。所以這裡加入兩個**相對指標**：當天的尖峰／用電量，除以「含當天在內最近 7 天的最高值」，再搭配負載率。訓練期為 2025，測試期為 2026/01–10（11 月還沒有用電量）。

# %% [程式]
# 5.3 只看「當天」的用電與供電指標，判斷這天是上班日還是放假日
# 相對指標：當天 ÷ 含當天在內最近 7 天的最大值（扣掉季節水準，只留「這天比這週高峰低多少」）
for c in ["peak_mw", "energy_gwh"]: d[c.split("_")[0] + "_rel7"] = d[c] / d[c].rolling(7, min_periods=7).max() * 100
DF = d.dropna(subset=["energy_gwh", "peak_rel7", "energy_rel7"]).copy()
OC = ["peak_mw", "energy_gwh", "load_factor", "peak_rel7", "energy_rel7"]
ONAME = {"peak_mw": "尖峰負載", "energy_gwh": "日用電量", "load_factor": "負載率%", "peak_rel7": "尖峰/近7日最高%", "energy_rel7": "用電/近7日最高%",
         "reserve_pct": "備轉容量率", "supply_mw": "淨尖峰供電能力"}
otr, ote = DF.loc[:TRAIN_END], DF.loc[TEST_START:]
rows2, oc_pred = [], {}
for scaled in [True, False]:
    pipe = make_pipeline(StandardScaler(), KNeighborsClassifier()) if scaled else make_pipeline(KNeighborsClassifier())
    g = GridSearchCV(pipe, {"kneighborsclassifier__n_neighbors": [1, 3, 5, 7, 11, 15, 21]}, cv=tscv, scoring="f1_macro").fit(otr[OC], otr.offday)
    nm = "標準化" if scaled else "未縮放"; p = g.predict(ote[OC]); oc_pred[nm] = p
    rows2.append({"模型": f"KNN（{nm}）", "K": g.best_params_["kneighborsclassifier__n_neighbors"], "CV macro-F1": g.best_score_,
                  "Accuracy": accuracy_score(ote.offday, p), "macro-F1": f1_score(ote.offday, p, average="macro")})
RO = pd.DataFrame(rows2).set_index("模型")
print("特徵：", [ONAME[c] for c in OC])
print(f"訓練 {otr.index.min().date()}～{otr.index.max().date()}（{len(otr)} 天）；測試 {ote.index.min().date()}～{ote.index.max().date()}（{len(ote)} 天，11 月尚無工業/民生用電）")
display(RO.round(3))
wrong = ote[oc_pred["標準化"] != ote.offday][OC + ["day_type", "dgpa_note"]]
print("標準化 KNN 判錯的日子："); display(wrong.round(1))

# %% [說明]
# **解讀**：
# - **標準化 KNN（K=3）準確率 96.1%、macro-F1 0.955；未縮放只有 78.0%／0.719**。未縮放時，距離被「尖峰負載」（幾萬 MW）和「日用電量」（幾百 GWh）主導，兩個百分比特徵幾乎沒有作用，模型等於只看負載高低，所以會把冬季上班日誤判成放假日。**這是本專題中縮放效果最明顯的例子（差 18 個百分點）。**
# - 標準化 KNN 只錯 12 天，而且大多可以解釋：
#   - 9 天把放假日判成上班日，多半是**夏季週六**，尖峰仍有近 7 日最高的 87–90%。
#   - 2026/10/23 把上班日判成放假日，那天其實是**薔琵颱風停班停課**，用電型態確實像放假日。
#   - 2026/02/13 是春節連假前最後一個上班日，用電也提早下降。

# %% [程式]
fig, axes = plt.subplots(1, 2, figsize=(13, 4.2))
for k, c in pal.items():
    m_ = DF.day_type == k; axes[0].scatter(DF.peak_rel7[m_], DF.load_factor[m_], s=9, alpha=.7, color=c, label=k)
axes[0].set_xlabel("尖峰負載 ÷ 近 7 日最高（%）"); axes[0].set_ylabel("負載率（%）"); axes[0].legend(fontsize=8); axes[0].set_title("(a) 相對尖峰 vs 負載率（2025/01–2026/10）")
cm = confusion_matrix(ote.offday, oc_pred["標準化"], labels=[0, 1])
sns.heatmap(cm, annot=True, fmt="d", cmap="Greens", xticklabels=["上班日", "放假日"], yticklabels=["上班日", "放假日"], ax=axes[1], cbar=False)
axes[1].set_xlabel("預測"); axes[1].set_ylabel("實際"); axes[1].set_title(f"(b) 標準化 KNN 混淆矩陣（測試 2026/01–10）")
plt.suptitle("圖 9　依當日用電與供電指標判斷上班日／放假日"); savefig("09_offday_clf")

# %% [說明]
# ## 6. 機器學習預測（三）：k-means 分群
#
# ### 6.1 特徵與選 k
#
# 每天用 4 個供需特徵描述（2025/01/07–2026/10/31，共 663 天）：
# - **尖峰負載**（MW）：負載水準，主要反映季節。
# - **尖峰／近 7 日最高（%）**：這天相對本週高峰的位置，主要反映放假與否。
# - **尖峰時太陽能占比（%）**：尖峰時刻太陽光電出力 ÷ 尖峰負載。如果接近 0，代表尖峰出現在**日落後**（夜尖峰），這是近年太陽光電增加後的新現象。下方的輸出顯示，1 月有 70% 的日子是夜尖峰，9 月只有 10%。
# - **備轉容量率（%）**：供電端的餘裕。
#
# 先標準化，再對 k = 2–10 計算 Elbow（組內平方和）與輪廓係數（Silhouette）。

# %% [程式]
DF["solar_share"] = DF.solar_mw / DF.peak_mw * 100      # 尖峰時刻太陽光電占比；≈0 代表尖峰出現在日落後（夜尖峰）
KM_COLS = ["peak_mw", "peak_rel7", "solar_share", "reserve_pct"]
KNAME = {**ONAME, "solar_share": "尖峰時太陽能占比%"}
print("夜尖峰（尖峰時太陽能 < 100 MW）比例，依月份：", (DF.solar_mw < 100).groupby(DF.index.month).mean().mul(100).round(0).to_dict())
Xk_raw = DF[KM_COLS].values; Xk = StandardScaler().fit_transform(Xk_raw)
rows3 = []
for k in range(2, 11):
    for nm, X_ in [("標準化", Xk), ("未縮放", Xk_raw)]:
        km_ = KMeans(k, n_init=20, random_state=RS).fit(X_)
        rows3.append({"縮放": nm, "k": k, "SSE（慣性）": km_.inertia_, "輪廓係數": silhouette_score(X_, km_.labels_)})
KC = pd.DataFrame(rows3)
ks_ = KC[KC.縮放 == "標準化"]
fig, axes = plt.subplots(1, 2, figsize=(13, 3.9))
axes[0].plot(ks_.k, ks_["SSE（慣性）"], "o-"); axes[0].set_title("(a) Elbow：組內平方和（標準化）"); axes[0].set_xlabel("k")
for nm, g_ in KC.groupby("縮放"): axes[1].plot(g_.k, g_.輪廓係數, "o-" if nm == "標準化" else "s--", label=nm)
axes[1].set_title("(b) 輪廓係數（越高越好）"); axes[1].set_xlabel("k"); axes[1].legend()
plt.suptitle(f"圖 10　k-means 選 k（{len(DF)} 天 × {len(KM_COLS)} 個每日供需特徵）"); savefig("10_kmeans_choose")
display(KC.pivot(index="k", columns="縮放", values="輪廓係數").round(3).T)

# %% [說明]
# **選擇 k = 4**：
# - **Elbow**（圖 10a）：SSE 從 k=2 到 4 下降很快（1,575 → 1,153 → 930），k=4 之後明顯變平緩，**k=4 是手肘**。
# - **輪廓係數**（圖 10b，標準化）：k=2 最高（0.386），但它只是把資料粗略分成「上班／放假」兩群；k=3–6 都在 0.353–0.361 之間，差異很小。k=4 兼顧手肘位置和可解釋性。
# - 未縮放的輪廓係數看起來比較高（0.59–0.62），但那是在原始 MW 空間計算的。那時距離幾乎只由尖峰負載決定，等於在一條數線上切段，數字自然好看，**不能和標準化的輪廓係數直接比較**（見 6.3 節）。
# - 輪廓係數約 0.35，代表各群之間有一定程度的重疊；用電型態是連續變化的，不是截然分開的類別。

# %% [程式]
K_KM = 4
km = KMeans(K_KM, n_init=50, random_state=RS).fit(Xk)
DF["cluster"] = km.labels_
# 依平均尖峰負載排序群號，讓 0→3 由低到高
order_ = DF.groupby("cluster").peak_mw.mean().sort_values().index
DF["cluster"] = DF.cluster.map({c: i for i, c in enumerate(order_)})
CNAME = {0: "放假日夜尖峰型", 1: "冷季上班日型", 2: "高備轉日間尖峰型", 3: "夏季上班日高峰型"}
prof = DF.groupby("cluster")[KM_COLS].mean().rename(columns=KNAME)
prof.insert(0, "天數", DF.cluster.value_counts().sort_index())
prof["放假日比例%"] = DF.groupby("cluster").offday.mean() * 100
prof["夜尖峰比例%"] = DF.groupby("cluster").solar_mw.apply(lambda x: (x < 100).mean() * 100)
prof["日用電量GWh"] = DF.groupby("cluster").energy_gwh.mean()
prof.insert(0, "名稱", [CNAME[c] for c in prof.index])
print(f"k = {K_KM}｜輪廓係數 = {silhouette_score(Xk, km.labels_):.3f}")
display(prof.round(1))

# %% [說明]
# ### 6.2 各群剖面與意涵
#
# | 群 | 名稱 | 天數 | 尖峰負載 | 主要特徵 | 解讀 |
# |---|---|---|---|---|---|
# | 0 | **放假日夜尖峰型** | 165 | 29.6 GW | 尖峰只有近 7 日最高的 86%、夜尖峰 87%、**備轉率最低（15.6%）** | 週末與連假。白天工廠和辦公室停工，尖峰移到晚上回家時段，太陽能幫不上忙，所以備轉率反而最低。2026 年的黃燈日多半落在這類週日。 |
# | 1 | **冷季上班日型** | 132 | 31.0 GW | 接近本週高峰（98%）、太陽能占比低（6.8%）、夜尖峰 31% | 11 月到 3 月的上班日，冷氣少，部分日子的尖峰在傍晚。 |
# | 2 | **高備轉日間尖峰型** | 154 | 32.9 GW | **備轉率最高（29.0%）**、太陽能占比 19%、放假日占 38% | 春秋季（3–5、9–10 月）的上班日與夏季週末。尖峰在白天，有太陽能支撐，供電最充裕。 |
# | 3 | **夏季上班日高峰型** | 212 | 38.4 GW | 尖峰最高、100% 上班日、太陽能占比 17.5%、無夜尖峰 | 5–10 月的上班日，冷氣加上產業用電。全年的負載高點都在這一群，備轉率 18.5%。 |

# %% [程式]
zp = pd.DataFrame(Xk, columns=[KNAME[c] for c in KM_COLS], index=DF.index).groupby(DF.cluster).mean()
CL = {0: "#2F6690", 1: "#2F9C95", 2: "#F6AE2D", 3: "#D7263D"}
fig, axes = plt.subplots(1, 3, figsize=(18, 4.4), gridspec_kw={"width_ratios": [1.5, 1, 1]})
zp.T.plot(kind="bar", ax=axes[0], color=[CL[c] for c in zp.index], width=.8, legend=False); axes[0].axhline(0, color="k", lw=.6)
axes[0].set_title("(a) 各群特徵剖面（標準化後平均，單位：標準差）"); axes[0].tick_params(axis="x", rotation=20); axes[0].legend(axes[0].containers, [f"群 {c} {CNAME[c]}" for c in zp.index], fontsize=8)
ct = pd.crosstab(DF.index.month, DF.cluster, normalize="index") * 100
ct.plot(kind="bar", stacked=True, ax=axes[1], color=[CL[c] for c in ct.columns], width=.85, legend=False); axes[1].set_title("(b) 各月份的群組成（%）"); axes[1].set_xlabel("月"); axes[1].tick_params(axis="x", rotation=0)
cw = pd.crosstab([DOW[i] for i in DF.index.day_of_week], DF.cluster, normalize="index").reindex(DOW) * 100
cw.plot(kind="bar", stacked=True, ax=axes[2], color=[CL[c] for c in cw.columns], width=.85); axes[2].set_title("(c) 星期幾的群組成（%）"); axes[2].set_xlabel("星期"); axes[2].tick_params(axis="x", rotation=0)
axes[2].legend(axes[2].containers, [f"群 {c}" for c in cw.columns], fontsize=8, loc="lower right")
plt.suptitle(f"圖 11　k-means（k={K_KM}）各群剖面與季節／星期分布"); savefig("11_kmeans_profile")

# %% [說明]
# **解讀**：
# - 圖 11(b) 的月份組成：夏季上班日高峰型（紅）集中在 5–10 月；冷季上班日型（青綠）集中在 11–3 月；放假日夜尖峰型（藍）全年都有，冬季比例更高。
# - 圖 11(c) 的星期組成：週日約 90% 是群 0，週六一半是群 0、一半是群 2；週一到週五主要是群 1、2、3，只有少數國定假日屬於群 0。
# - 分群**沒有拿到任何日曆或月份資訊**，卻自己找出「季節 × 上班/放假」的結構，還發現了「放假日備轉率反而最低」這種供電端的型態。

# %% [程式]
fig, ax = plt.subplots(figsize=(15, 3.6))
for c in range(K_KM):
    m_ = DF.cluster == c; ax.scatter(DF.index[m_], DF.peak_mw[m_] / 1000, s=10, color=CL[c], label=f"群 {c} {CNAME[c]}")
ax.set_ylabel("尖峰負載 GW"); ax.legend(ncol=4, fontsize=9); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
ax.set_title("圖 12　每日群別在時間軸上的分布（2025/01–2026/10）"); savefig("12_kmeans_timeline")
display(pd.crosstab(DF.cluster, DF.day_type).reindex(columns=["上班日", "一般週末", "單日國定假日", "連假"]))

# %% [說明]
# 圖 12：依時間排列，可以看到夏季紅點形成一條高帶，下方的藍點就是每週的週末。冬季主要是深綠與藍交替。春秋兩季則混合黃色（高備轉）。交叉表確認：群 3 的 212 天全是上班日；群 0 的 165 天中，有 153 天是週末、國定假日或連假。
#
# ### 6.3 特徵縮放對 k-means 的影響
#
# 用同樣的 4 個特徵和 k=4，但**不做縮放**，再比較兩者的結果。

# %% [程式]
km_raw = KMeans(K_KM, n_init=50, random_state=RS).fit(Xk_raw)
raw_lab = pd.Series(km_raw.labels_, index=DF.index); raw_lab = raw_lab.map({c: i for i, c in enumerate(DF.peak_mw.groupby(raw_lab).mean().sort_values().index)})
print("未縮放 k-means 各群的尖峰負載範圍（MW）：", DF.peak_mw.groupby(raw_lab).agg(["min", "max"]).astype(int).to_dict("index"))
season = pd.Series(np.select([DF.index.month.isin([6, 7, 8, 9]), DF.index.month.isin([12, 1, 2])], ["夏", "冬"], "春秋"), index=DF.index)
cmpk = pd.DataFrame({"分群": ["標準化", "未縮放"],
                     "與『上班/放假』的 AMI": [adjusted_mutual_info_score(DF.offday, km.labels_), adjusted_mutual_info_score(DF.offday, km_raw.labels_)],
                     "與『季節』的 AMI": [adjusted_mutual_info_score(season, km.labels_), adjusted_mutual_info_score(season, km_raw.labels_)]}).set_index("分群")
# 未縮放時各特徵對總變異的貢獻
var_share = pd.Series(Xk_raw.var(axis=0) / Xk_raw.var(axis=0).sum() * 100, index=[KNAME[c] for c in KM_COLS])
print("未縮放時，各特徵占總變異（歐氏距離平方）的比例 %：", var_share.round(2).to_dict())
pc = PCA(2, random_state=RS).fit(Xk); Z = pc.transform(Xk)
fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), sharex=True, sharey=True)
for ax, lab_, t_ in [(axes[0], DF.cluster.values, "標準化後 k-means"), (axes[1], raw_lab.values, "未縮放 k-means（等於只依尖峰負載切 4 段）")]:
    for c in range(K_KM): ax.scatter(Z[lab_ == c, 0], Z[lab_ == c, 1], color=CL[c], s=10, alpha=.8, label=f"群 {c}")
    ax.set_title(t_); ax.legend(fontsize=8)
    ax.set_xlabel(f"PC1（{pc.explained_variance_ratio_[0]*100:.0f}%）")
axes[0].set_ylabel(f"PC2（{pc.explained_variance_ratio_[1]*100:.0f}%）")
plt.suptitle("圖 13　特徵縮放對 k-means 的影響（同一張標準化 PCA 平面上著色）"); savefig("13_kmeans_scaling")
display(cmpk.round(3))
display(pd.crosstab(DF.cluster.map(lambda c: f"{c} {CNAME[c]}"), raw_lab, rownames=["標準化群"], colnames=["未縮放群（依尖峰由低到高）"]))

# %% [說明]
# **解讀**：
# - 未縮放時，「尖峰負載」占了總變異的 **100.00%**，其餘三個百分比特徵的變異比它小了 5 個數量級以上。k-means 等於只依尖峰負載切成 4 段：23.3–29.0、29.1–32.6、32.7–36.9、37.0–41.4 GW。
# - 所以未縮放的群和「季節」比較相關（AMI 0.292），和「上班/放假」的關聯較弱（0.234）。標準化後，與上班/放假的 AMI 提高到 **0.375**，而且能分出「放假日夜尖峰型」和「高備轉型」這種**不只是負載高低**的型態。
# - 圖 13 在同一張 PCA 平面上著色：標準化的群在平面上分成清楚的區塊；未縮放的群則沿著負載方向交錯混在一起。
#
# **結論：k-means 一定要先縮放，否則分群只會反映單位最大的那個特徵。**
#
# ## 7. 視覺化分析預測結果
#
# 這一節把第 4 節迴歸模型在 2026 年測試期的預測結果畫出來，從幾個角度檢查：
# - 模型比較
# - 預測 vs 實際
# - 時間序列走勢
# - 殘差分析
# - 延伸實驗：加入氣溫變數的對照實驗（7.5）
#
# ### 7.1 模型比較長條圖

# %% [程式]
show = R.copy()
fig, axes = plt.subplots(1, 3, figsize=(16, 4.4))
for ax, m in zip(axes, ["MAE", "MAPE(%)", "R²"]):
    v = show[m]; ax.barh(v.index, v.values, color=[colr(i) for i in v.index]); ax.invert_yaxis(); ax.set_title(m + ("（MW）" if m == "MAE" else ""))
    for i, x in enumerate(v.values): ax.text(x, i, f" {x:.3f}" if m == "R²" else (f" {x:,.0f}" if m == "MAE" else f" {x:.2f}"), va="center", fontsize=8)
    if m == "R²": ax.set_xlim(max(0, v.min() - 0.05), 1.0); ax.tick_params(labelleft=False)
    if m == "MAPE(%)": ax.tick_params(labelleft=False)
plt.suptitle(f"圖 14　測試集（2026/01/01–11/29，{len(te)} 天）各模型比較"); savefig("14_model_compare")

# %% [說明]
# 圖 14：三個指標的排序一致。藍色是線性類模型，橘色是 KNN，紫色是原 repo 方法，灰色是基準。線性類模型的 MAE 約 740–760 MW，KNN 標準化約 780 MW，都遠低於 repo 方法（1,129 MW）和兩個基準（約 1,700 MW）。
#
# ### 7.2 預測 vs 實際

# %% [程式]
SHOW = ["基準：前一日", "線性迴歸", "Ridge 迴歸", KNN_BEST]
dt_te = d.loc[te.index, "day_type"]
fig, axes = plt.subplots(1, 4, figsize=(18, 4.6), sharex=True, sharey=True)
for ax, m in zip(axes, SHOW):
    for k, c in pal.items():
        msk = dt_te == k; ax.scatter(P.實際[msk] / 1000, P[m][msk] / 1000, s=10, alpha=.7, color=c, label=k)
    lo, hi = P.實際.min() / 1000 - 1, P.實際.max() / 1000 + 1; ax.plot([lo, hi], [lo, hi], "k--", lw=1)
    ax.set_title(f"{m}\nMAE {R.at[m,'MAE']:,.0f} MW｜R² {R.at[m,'R²']:.3f}", fontsize=10); ax.set_xlabel("實際（GW）")
axes[0].set_ylabel("預測（GW）"); axes[0].legend(fontsize=8)
plt.suptitle("圖 15　預測 vs 實際（測試集，顏色＝日型）"); savefig("15_pred_vs_actual")

# %% [說明]
# 圖 15：
# - 前一日基準的點散得很開，而且有兩條明顯偏離的斜帶：一條是「明天上班、今天放假」造成的低估（對角線下方），另一條是相反情況造成的高估。
# - 線性迴歸、Ridge 和 KNN 的點都集中在對角線附近，週末（黃點）和連假（紅點）也能被正確預測。
# - KNN 在最高負載區（>40 GW）有點被「壓平」，因為它只能在訓練期見過的鄰居之間取平均，無法外推到更高的值。
#
# ### 7.3 測試期間時間序列走勢

# %% [程式]
BEST = R.drop(index=[i for i in R.index if "基準" in i or "未縮放" in i or "repo" in i]).MAE.idxmin()
fig, axes = plt.subplots(2, 1, figsize=(15, 7.4))
ax = axes[0]
ax.plot(P.index, P.實際 / 1000, color="k", lw=1.4, label="實際")
ax.plot(P.index, P[BEST] / 1000, color="#E2913F", lw=1, label=BEST)
ax.plot(P.index, P["基準：前一日"] / 1000, color="#999", lw=.8, ls="--", label="基準：前一日")
for tt in te.index[d.loc[te.index, "long_holiday"] == 1]: ax.axvspan(tt - pd.Timedelta(hours=12), tt + pd.Timedelta(hours=12), color="#D7263D", alpha=.12, lw=0)
ax.set_ylabel("GW"); ax.legend(ncol=3, fontsize=9); ax.set_title("(a) 2026/01–11 全測試期（紅底＝連假）")
ax = axes[1]; w = P.loc["2026-07-01":"2026-08-31"]
for m, c in [("實際", "k"), ("基準：前一日", "#999"), ("Ridge 迴歸", "#2F6690"), (KNN_BEST, "#E2913F")]:
    ax.plot(w.index, w[m] / 1000, marker="o" if m == "實際" else None, ms=3, lw=1.5 if m == "實際" else 1, color=c, ls="--" if "基準" in m else "-", label=m)
ax.set_ylabel("GW"); ax.legend(ncol=4, fontsize=9); ax.set_title("(b) 放大 2026/07–08 夏季尖峰期")
for a_ in axes: a_.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
plt.suptitle("圖 16　測試期間預測與實際的時間序列走勢"); savefig("16_timeseries")

# %% [說明]
# 圖 16：
# - (a) 全測試期，最佳模型幾乎貼著實際值，包括 2026/02 春節連假的深谷和 6–9 月的夏季高原。
# - (b) 7–8 月的放大圖中，前一日基準（灰虛線）總是**晚一天**反映週末下降與週一回升，Ridge 和 KNN 則能同步。最大的落差在 **7/11（巴威颱風）**：模型預測約 34.8 GW，實際只有 30.0 GW；隔天 7/12 又因為「前一天很低」而低估。這正是缺少颱風資訊造成的。
#
# ### 7.4 殘差分布與按日型／星期／月份的誤差
#
# **殘差分析（Ridge 逐日擴展重訓）**：
# - 殘差大致以 0 為中心，平均 −106 MW（輕微低估），分布接近常態，只有少數幾天的長尾超過 ±4,000 MW。
# - **按星期**：週一（2.8%）和週五（2.7%）的 MAPE 最高，週三最低（1.6%）。週一要從週末的低點「跳回」上班水準；週五則常遇到連假前一天或颱風（10/23）。
# - **按月份**：6 月（2.8%）和 10 月（2.6%）較高，分別是梅雨／升溫期，以及颱風加上秋季降溫期；3 月最低（1.5%）。
# - **按日型**：上班日 MAPE 2.1%、一般週末 2.4%、連假 2.0%。只有一天的單日國定假日（2026/01/01）是 5.1%。連假表現不差，是因為「最近同日型尖峰」會自動拿上一個放假日來參考。
# - **誤差最大的日子**：10/23 薔琵颱風（高估 5,142 MW，17.4%）、7/11 巴威颱風（高估 4,768 MW）、7/12 颱風隔天（低估 4,381 MW）。前三名全都和颱風有關。

# %% [程式]
res = (P[BEST] - P.實際)
E = pd.DataFrame({"殘差": res, "絕對百分比誤差": res.abs() / P.實際 * 100, "日型": dt_te, "星期": [DOW[i] for i in te.index.day_of_week], "月": te.index.month})
fig, axes = plt.subplots(1, 3, figsize=(17, 4.2), gridspec_kw={"width_ratios": [1, 1.1, 1.3]})
sns.histplot(E.殘差, bins=40, kde=True, ax=axes[0], color="#E2913F"); axes[0].axvline(0, color="k", lw=1)
axes[0].set_title(f"殘差分布（預測−實際）｜平均 {res.mean():+.0f} MW"); axes[0].set_xlabel("MW")
sns.barplot(data=E, x="星期", y="絕對百分比誤差", order=DOW, ax=axes[1], color="#86BBD8", errorbar=None); axes[1].set_title("按星期的 MAPE（%）")
order = ["上班日", "一般週末", "單日國定假日", "連假"]
mm_ = E.groupby(["月", "日型"]).絕對百分比誤差.mean().reset_index()
sns.barplot(data=E, x="月", y="絕對百分比誤差", ax=axes[2], color="#2F9C95", errorbar=None); axes[2].set_title("按月份的 MAPE（%）")
plt.suptitle(f"圖 17　殘差分析（{BEST}）"); savefig("17_residuals")
by_type = E.groupby("日型").agg(天數=("殘差", "size"), MAE_MW=("殘差", lambda x: x.abs().mean()), MAPE=("絕對百分比誤差", "mean"), 平均偏差_MW=("殘差", "mean")).reindex(order)
print("各日型誤差："); display(by_type.round(1))
print("誤差最大的 8 天：")
top = E.reindex(E.殘差.abs().sort_values(ascending=False).index).head(8)
display(top.assign(實際MW=P.實際, 預測MW=P[BEST], 備註=d.dgpa_note).round(1))

# %% [說明]
# ### 7.5 延伸實驗：加入氣溫變數的對照實驗（W1／W2）
#
# 7.4 節發現誤差最大的日子都和天氣（颱風）有關，而台灣夏季尖峰主要由冷氣負載推動。這一節補上真實氣溫資料，檢驗「加入氣溫」能讓隔日尖峰預測進步多少，並**嚴格區分實務上可用的資訊與未來資訊**。
#
# **資料來源**：Open-Meteo Historical Weather API（<https://archive-api.open-meteo.com/v1/archive>），以 ECMWF ERA5 等再分析資料為基礎的網格日氣溫（°C，時區 Asia/Taipei；不是中央氣象署的測站觀測值）。取台北 (25.0330, 121.5654)、台中 (24.1477, 120.6736)、高雄 (22.6273, 120.3014) 三都的 `temperature_2m_max／mean／min`，期間 2025/01/01–2026/11/29，與臺電資料逐日對齊。原始 JSON 保存在 `原始資料/openmeteo_*.json`（由 `scripts/fetch_weather.py` 下載），整理後為 `data/daily_weather.csv`，notebook 離線即可重跑。
#
# **台灣均溫指標**（三都等權平均）：
# - `tmax_tw`：三都平均日最高溫；`tmean_tw`：三都平均日均溫
# - `cdd_tw = max(tmean_tw − 門檻, 0)`：冷氣度日（cooling degree days），門檻只用 2025 訓練期的 5 折時間序列 CV 選擇
#
# **時間對齊（防洩漏）**：特徵表的每一列是目標日（第 t+1 日），預測在前一天（第 t 日）做出。
#
# | 實驗 | 加入的特徵 | 實務上可用嗎？ |
# |---|---|---|
# | 無氣溫基準 | 第 4 節原本的 20 個特徵 | 可用 |
# | **W1：+今日已知氣溫** | `tmax_tw_t`（第 t 日最高溫）、`cdd_tw_t`、`tmax_diff_1d`（第 t 日 − 第 t−1 日最高溫） | 可用：預測當天已觀測，沒有未來資訊 |
# | **W2：+明日實際氣溫** | W1 ＋ `tmax_tw_t1`（第 t+1 日實際最高溫）、`cdd_tw_t1`、`tmax_tw_t1 − tmax_tw_t` | **不可直接上線：完美預報理論上限**。用事後觀測值代替明日預報，實務上須替換為中央氣象署的隔日預報值，預報誤差會讓改善幅度變小 |

# %% [程式]
# 7.5 延伸實驗：氣溫資料（Open-Meteo Historical Weather API；原始資料/openmeteo_*.json → data/daily_weather.csv）
WX = pd.read_csv(f"{DATA}/daily_weather.csv", parse_dates=["date"]).set_index("date")
wlog = json.load(open(f"{RAW}/openmeteo_download_log.json", encoding="utf-8"))
print(f"氣溫資料：{len(WX)} 天（{WX.index.min().date()}～{WX.index.max().date()}），與 daily_power 日期完全對齊：{WX.index.equals(d.index)}｜缺值：{int(WX.isna().sum().sum())}")
for c, zh in [("taipei", "台北"), ("taichung", "台中"), ("kaohsiung", "高雄")]:
    print(f"  {zh}：Open-Meteo 網格點 ({wlog[c]['grid_lat']:.3f}, {wlog[c]['grid_lon']:.3f})、海拔 {wlog[c]['elevation']:.0f} m｜"
          f"日最高溫平均 {WX[f'tmax_{c}'].mean():.1f}°C（{WX[f'tmax_{c}'].min():.1f}～{WX[f'tmax_{c}'].max():.1f}°C）")
print(f"三都平均日最高溫 tmax_tw 與當日尖峰負載的相關係數 r = {WX.tmax_tw.corr(d.peak_mw):.3f}；日均溫 tmean_tw：r = {WX.tmean_tw.corr(d.peak_mw):.3f}")
tb_ = pd.cut(WX.tmax_tw, [-np.inf, 20, 25, 30, 33, np.inf], right=False, labels=["<20°C", "20–25°C", "25–30°C", "30–33°C", "≥33°C"])
TB = (d.peak_mw / 1000).groupby([tb_, np.where(d.offday == 1, "放假日", "上班日")]).agg(["mean", "size"]).unstack()
TB.columns = [f"{x}｜{"平均尖峰GW" if y == "mean" else "天數"}" for y, x in TB.columns]
print("依三都平均最高溫分組的平均尖峰負載（GW）："); display(TB.round(2))
def wfeat(thr):
    """CDD = max(tmean_tw − thr, 0)。F 的每一列是目標日 D（= 第 t+1 日），預測在前一天 D−1（= 第 t 日）做出。"""
    cdd = (WX.tmean_tw - thr).clip(lower=0); X = pd.DataFrame(index=WX.index)
    X["tmax_tw_t"] = WX.tmax_tw.shift(1)                           # W1：第 t 日（預測當天）已觀測的最高溫
    X["cdd_tw_t"] = cdd.shift(1)                                   # W1：第 t 日冷氣度日
    X["tmax_diff_1d"] = WX.tmax_tw.shift(1) - WX.tmax_tw.shift(2)  # W1：第 t 日相對第 t−1 日的升降溫
    X["tmax_tw_t1"] = WX.tmax_tw                                   # W2：第 t+1 日（目標日）實際最高溫 → 完美預報上限
    X["cdd_tw_t1"] = cdd                                           # W2：第 t+1 日冷氣度日
    X["tmax_chg_t1"] = WX.tmax_tw - WX.tmax_tw.shift(1)            # W2：tmax_tw_t1 − tmax_tw_t
    return X.loc[F.index]
WX1 = ["tmax_tw_t", "cdd_tw_t", "tmax_diff_1d"]; WX2 = WX1 + ["tmax_tw_t1", "cdd_tw_t1", "tmax_chg_t1"]
NAME.update({"tmax_tw_t": "今日最高溫", "cdd_tw_t": "今日冷氣度日", "tmax_diff_1d": "今日升降溫", "tmax_tw_t1": "明日最高溫(實際)",
             "cdd_tw_t1": "明日冷氣度日(實際)", "tmax_chg_t1": "明日−今日最高溫"})
# CDD 門檻只用 2025 訓練期、同一個 TimeSeriesSplit（5 折）選擇，測試集完全不參與
thr_rows = []
for thr in [18, 20, 22, 23, 24, 25, 26]:
    FX_ = F.join(wfeat(thr)).loc[:TRAIN_END]; r = {"CDD 門檻°C": thr}
    for en, ex in [("W1", WX1), ("W2", WX2)]:
        r[f"{en} Ridge CV_MAE"] = -GridSearchCV(make_pipeline(StandardScaler(), Ridge()), {"ridge__alpha": alphas}, cv=tscv,
                                               scoring="neg_mean_absolute_error").fit(FX_[FEATS + ex], FX_.y).best_score_
    thr_rows.append(r)
THR = pd.DataFrame(thr_rows).set_index("CDD 門檻°C"); THR["W1、W2 平均"] = THR.mean(axis=1)
CDD_T = int(THR["W1、W2 平均"].idxmin())
print(f"無氣溫 Ridge 的 CV MAE = {-gr.best_score_:.1f} MW；CDD 門檻依 W1、W2 的平均 CV MAE 選出 {CDD_T}°C"
      f"（W1 單獨最佳 {int(THR['W1 Ridge CV_MAE'].idxmin())}°C、W2 單獨最佳 {int(THR['W2 Ridge CV_MAE'].idxmin())}°C）")
FX = F.join(wfeat(CDD_T)); trx, tex = FX.loc[:TRAIN_END], FX.loc[TEST_START:]
assert len(tex) == len(te) == 333 and FX[WX2].isna().sum().sum() == 0
fig, axes = plt.subplots(1, 3, figsize=(18, 4.6), gridspec_kw={"width_ratios": [1.1, 0.9, 1.5]})
ax = axes[0]
for k, c in pal.items():
    m_ = d.day_type == k; ax.scatter(WX.tmax_tw[m_], d.peak_mw[m_] / 1000, s=8, alpha=.6, color=c, label=k)
ax.set_xlabel("三都平均日最高溫 tmax_tw（°C）"); ax.set_ylabel("當日尖峰負載（GW）"); ax.legend(fontsize=8)
ax.set_title(f"(a) 氣溫 vs 尖峰負載（698 天，r = {WX.tmax_tw.corr(d.peak_mw):.3f}）")
ax = axes[1]
ax.plot(THR.index, THR["W1 Ridge CV_MAE"], "o-", color="#2F6690", label="W1：+今日已知氣溫")
ax.plot(THR.index, THR["W2 Ridge CV_MAE"], "s-", color="#E2913F", label="W2：+明日實際氣溫")
ax.axhline(-gr.best_score_, color="#999", ls="--", label="無氣溫基準"); ax.axvline(CDD_T, color="red", ls=":", label=f"選出 {CDD_T}°C")
ax.set_xlabel("CDD 門檻（°C）"); ax.set_ylabel("2025 時間序列 CV 的 MAE（MW）"); ax.legend(fontsize=8); ax.set_title("(b) CDD 門檻選擇（只用訓練期）")
ax = axes[2]
ax.plot(d.index, d.peak_mw / 1000, color="#33658A", lw=.8, label="尖峰負載（左軸）"); ax.set_ylabel("GW")
ax2 = ax.twinx(); ax2.plot(WX.index, WX.tmax_tw, color="#D7263D", lw=.8, alpha=.8, label="tmax_tw（右軸）"); ax2.set_ylabel("°C")
ax.axvline(pd.Timestamp(TEST_START), color="k", ls="--", lw=.8)
h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax.legend(h1 + h2, l1 + l2, fontsize=8, loc="lower center", ncol=2)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m")); ax.set_title("(c) 尖峰負載與三都平均最高溫的時間走勢")
plt.suptitle("圖 22　氣溫與尖峰負載的關係（Open-Meteo 台北／台中／高雄日氣溫，2025/01/01–2026/11/29）"); savefig("22_temp_load_relation")
display(THR.round(1))

# %% [說明]
# **解讀**：
# - Open-Meteo 三都資料 698 天全部到齊、0 缺漏日。三都平均日最高溫 `tmax_tw` 與當日尖峰負載的相關係數 **r = 0.765**，日均溫 `tmean_tw` 為 **r = 0.795**。
# - 圖 22(a)：氣溫低時尖峰負載幾乎不隨氣溫變化；最高溫 <20°C 與 20–25°C 的上班日平均尖峰分別是 29.88、30.11 GW，到 30–33°C 升到 37.72 GW、≥33°C 為 39.71 GW，呈現典型的「冷氣負載」曲線。同一氣溫區間下，上班日比放假日高 3.09 GW（<20°C）到 5.66 GW（≥33°C），所以氣溫必須和日曆特徵一起使用。
# - 圖 22(b)／上表：只用 2025 訓練期的 5 折 TimeSeriesSplit，W1、W2 的平均 CV MAE 在門檻 **24°C** 最低（633.8 MW）。W1 單獨最佳是 25°C（696.1 MW，只比 24°C 的 696.9 MW 低 0.8 MW），W2 單獨最佳是 24°C（570.6 MW）。因此 CDD 門檻取 24°C。對照：無氣溫 Ridge 的 CV MAE 是 795.3 MW。
#
# **實驗設計**：三種模型都和第 4 節用相同的訓練期、相同的 TimeSeriesSplit 選參，以及相同的 2026 測試集 333 天，只差在特徵：
# - **Ridge（逐日擴展重訓）**：alpha 用 CV 重新選擇；測試期每天用「到前一天為止」的全部資料重訓。
# - **線性迴歸**：用 2025 年資料訓練一次。
# - **KNN 迴歸（精簡、標準化）**：第 4 節 CV 選出的精簡 4 特徵，加上同一組氣溫特徵，全部標準化；K 與權重用 CV 重新選擇。

# %% [程式]
# 同一個 2026 測試集（333 天）、同一套選參方式（2025 TimeSeriesSplit 5 折），只差在有沒有加入氣溫特徵
EXPS = {"無氣溫基準": [], "W1：+今日已知氣溫": WX1, "W2：+明日實際氣溫（完美預報上限）": WX2}
WMODELS = ["Ridge（逐日擴展重訓）", "線性迴歸", "KNN 迴歸（精簡、標準化）"]
PX, rx, wx_par = {}, [], {}
for en, ex in EXPS.items():
    cols = FEATS + ex
    PX[("線性迴歸", en)] = pd.Series(LinearRegression().fit(trx[cols], trx.y).predict(tex[cols]), index=tex.index)
    g = GridSearchCV(make_pipeline(StandardScaler(), Ridge()), {"ridge__alpha": alphas}, cv=tscv, scoring="neg_mean_absolute_error").fit(trx[cols], trx.y)
    a_w = g.best_params_["ridge__alpha"]; wf = []
    for tt in tex.index:
        hist = FX.loc[FX.index < tt]
        wf.append(make_pipeline(StandardScaler(), Ridge(alpha=a_w)).fit(hist[cols], hist.y).predict(FX.loc[[tt], cols])[0])
    PX[("Ridge（逐日擴展重訓）", en)] = pd.Series(wf, index=tex.index)
    kc = KNN_FEATS + ex   # KNN：沿用第 4 節 CV 選出的精簡 4 特徵，再加上同一組氣溫特徵（全部標準化）
    gk = GridSearchCV(make_pipeline(StandardScaler(), KNeighborsRegressor()), GRID, cv=tscv, scoring="neg_mean_absolute_error").fit(trx[kc], trx.y)
    PX[("KNN 迴歸（精簡、標準化）", en)] = pd.Series(gk.best_estimator_.predict(tex[kc]), index=tex.index)
    wx_par[en] = {"Ridge alpha": a_w, "KNN K": gk.best_params_["kneighborsregressor__n_neighbors"], "KNN weights": gk.best_params_["kneighborsregressor__weights"], "特徵數（線性）": len(cols)}
for m in WMODELS:
    for en in EXPS:
        r = metrics(tex.y, PX[(m, en)], m); r["實驗"] = en; rx.append(r)
RX = pd.DataFrame(rx).set_index(["模型", "實驗"])[["MAE", "RMSE", "R²", "MAPE(%)"]]
for m in WMODELS:
    for en in EXPS:
        b_ = RX.loc[(m, "無氣溫基準"), "MAE"]; RX.loc[(m, en), "MAE 變化(MW)"] = RX.loc[(m, en), "MAE"] - b_
        RX.loc[(m, en), "MAE 變化(%)"] = (RX.loc[(m, en), "MAE"] / b_ - 1) * 100
for m in WMODELS:   # 無氣溫基準必須和第 4 節的結果完全相同
    assert np.isclose(RX.loc[(m, "無氣溫基準"), "MAE"], R.at[m, "MAE"]), m
print("無氣溫基準與第 4 節總表一致（Ridge 逐日重訓、線性迴歸、KNN 精簡標準化）：True")
print("各實驗以 2025 TimeSeriesSplit 選出的超參數："); display(pd.DataFrame(wx_par).T.rename_axis("實驗"))
print(f"表 7-1　氣溫特徵對照實驗（測試集 {tex.index.min():%Y/%m/%d}–{tex.index.max():%m/%d}，{len(tex)} 天；CDD 門檻 {CDD_T}°C）")
display(RX.round(3))

# %% [說明]
# **解讀（表 7-1；「MAE 變化」負值代表誤差變小）**：
# - **W1（+今日已知氣溫）沒有幫助，MAE 反而變大**：Ridge 逐日重訓 739.1 → 763.8 MW（+3.3%；RMSE 1,017.0 → 994.8 MW、R² 0.940 → 0.942 略好）；線性迴歸 753.0 → 823.2 MW（+9.3%）；KNN 784.7 → 868.0 MW（+10.6%）。原因是「今天的氣溫」對明天尖峰的資訊，大多已經反映在「今天的尖峰負載」（前一日尖峰、最近同日型尖峰）裡；多加 3 個高度共線的特徵只增加變異，遇到天氣突變時還會把預測往錯的方向拉（見 7.5.2 節的 7/11）。
# - **W2（+明日實際氣溫，完美預報上限）明顯進步**：Ridge 逐日重訓 MAE 降到 **600.6 MW（−138.5 MW，−18.7%）**，RMSE 795.9 MW、R² **0.963**、MAPE **1.80%**；線性迴歸 685.9 MW（−8.9%）；KNN 766.9 MW（−2.3%）。KNN 的改善最小，因為維度從 4 增加到 10 之後「找鄰居」更困難，這和第 4 節 KNN 對特徵數很敏感的結果一致。
# - 也就是說，**對明日尖峰真正有用的是「明天的氣溫」**，而這只能來自氣象預報。W2 是預報零誤差的理論上限；接上中央氣象署實際的隔日預報後，改善幅度會介於 W1 與 W2 之間。
#
# ### 7.5.1 統計顯著性：配對區塊 Bootstrap 與 Diebold–Mariano 檢定
#
# 模型之間差幾十 MW 是否只是運氣？對同一天、同一模型，計算絕對誤差差值 d_t = |e_無氣溫| − |e_W|（正值＝加入氣溫後變好），用兩種方法檢定平均差值是否為 0：
# - **移動區塊 Bootstrap**：以 7 天為一個區塊（保留週內自相關），重抽 333 天，共 2,000 次，取 95% 信賴區間與雙尾 p 值。
# - **Diebold–Mariano（DM）檢定**：h = 1，加上 Harvey–Leybourne–Newbold 小樣本修正（t 分配），分別以絕對誤差與平方誤差作為損失函數。

# %% [程式]
# 配對檢定：同一天、同一模型，比較「無氣溫基準」與 W1／W2 的絕對誤差差值 d_t = |e_base| − |e_W|（正值 = 加入氣溫後誤差變小）
# (1) 移動區塊 Bootstrap（circular block，區塊 7 天保留週內自相關，2,000 次）：95% CI 與雙尾 p 值
# (2) Diebold–Mariano 檢定（h = 1，Harvey–Leybourne–Newbold 小樣本修正，t 分配），絕對誤差與平方誤差兩種損失
from scipy import stats
rng_b = np.random.default_rng(RS); B_BOOT, BLK = 2000, 7
def block_boot_mean(dl):
    n = len(dl); nb = int(np.ceil(n / BLK)); out = np.empty(B_BOOT)
    for b in range(B_BOOT):
        st = rng_b.integers(0, n, nb); idx = ((st[:, None] + np.arange(BLK)[None, :]).ravel()[:n]) % n
        out[b] = dl[idx].mean()
    return out
def dm_test(e_base, e_new, power):
    dl = np.abs(e_base) ** power - np.abs(e_new) ** power; n = len(dl)
    s = dl.mean() / np.sqrt(dl.var(ddof=0) / n) * np.sqrt((n - 1) / n)
    return s, 2 * stats.t.sf(abs(s), n - 1)
tx = []
for m in WMODELS:
    eb = (PX[(m, "無氣溫基準")] - tex.y).values
    for en in list(EXPS)[1:]:
        ew = (PX[(m, en)] - tex.y).values; dl = np.abs(eb) - np.abs(ew); bs = block_boot_mean(dl)
        lo, hi = np.percentile(bs, [2.5, 97.5]); p_b = max(np.mean(np.abs(bs - bs.mean()) >= abs(dl.mean())), 1 / B_BOOT)
        s1, p1 = dm_test(eb, ew, 1); s2, p2 = dm_test(eb, ew, 2)
        tx.append({"模型": m, "比較": en.split("：")[0], "MAE 改善(MW)": dl.mean(), "95% CI 下限": lo, "95% CI 上限": hi,
                   "Bootstrap p": p_b, "DM 統計量(絕對誤差)": s1, "DM p(絕對誤差)": p1, "DM p(平方誤差)": p2,
                   "α=0.05 結論": ("顯著改善" if dl.mean() > 0 else "顯著變差") if (p_b < .05 and p1 < .05) else ("不顯著" if (p_b >= .05 and p1 >= .05) else "兩檢定不一致")})
TX = pd.DataFrame(tx).set_index(["模型", "比較"])
print(f"表 7-2　配對檢定：W1／W2 相對無氣溫基準（{len(tex)} 天；Bootstrap {B_BOOT:,} 次、區塊 {BLK} 天；p < 1/{B_BOOT} 時記為 {1/B_BOOT}）")
display(TX.round({"MAE 改善(MW)": 1, "95% CI 下限": 1, "95% CI 上限": 1, "Bootstrap p": 4, "DM 統計量(絕對誤差)": 2, "DM p(絕對誤差)": 4, "DM p(平方誤差)": 4}))

# %% [說明]
# **解讀（表 7-2）**：
# - **Ridge 逐日重訓＋W2**：MAE 平均改善 **138.5 MW**，95% CI **[60.2, 223.0] MW**，不包含 0；Bootstrap p = 0.0020，DM 統計量 4.18、p < 0.0001（絕對誤差），平方誤差的 DM p = 0.0001 → **在 α = 0.05 下顯著改善**。
# - **Ridge 逐日重訓＋W1**：平均 −24.7 MW（變差），95% CI [−67.3, 17.0] 包含 0；Bootstrap p = 0.2595、DM p = 0.2302 → **不顯著**。
# - **線性迴歸＋W1**：平均 −70.2 MW，95% CI [−126.5, −13.1]；Bootstrap p = 0.0205、DM p = 0.0112 → **顯著變差**。**線性迴歸＋W2**：+67.1 MW，95% CI [−13.7, 153.0]；Bootstrap p = 0.1170、DM p = 0.0714 → 以絕對誤差來看不顯著，但平方誤差的 DM p = 0.0172，表示 W2 主要是減少大誤差。
# - **KNN＋W1**：平均 −83.3 MW，95% CI [−176.3, 2.8]；Bootstrap p = 0.0735、DM p = 0.0165，兩種檢定結論不一致（區塊 Bootstrap 考慮了自相關，較保守）。**KNN＋W2**：+17.7 MW，Bootstrap p = 0.7155、DM p = 0.6838 → 不顯著。
# - 結論：**只有「Ridge 逐日重訓＋明日氣溫（W2）」的改善具統計顯著性**；「今日已知氣溫（W1）」在三種模型上都沒有顯著改善。
#
# ### 7.5.2 極端誤差日的變化
#
# 挑出無氣溫 Ridge（逐日擴展重訓）誤差最大的 3 天，比較加入氣溫後的誤差，並畫出圖 23。

# %% [程式]
eb_r = PX[("Ridge（逐日擴展重訓）", "無氣溫基準")] - tex.y
TOP3 = eb_r.abs().nlargest(3).index
XD = pd.DataFrame({"實際尖峰MW": tex.y, **{f"{en.split('：')[0]} 誤差MW": PX[("Ridge（逐日擴展重訓）", en)] - tex.y for en in EXPS},
                   "第 t 日 tmax_tw": tex.tmax_tw_t, "第 t+1 日 tmax_tw": tex.tmax_tw_t1}).loc[TOP3]
XD.insert(0, "事件", [d.at[t_, "dgpa_note"] or {"2026-10-23": "薔琵颱風停班停課", "2026-07-11": "巴威颱風停班停課", "2026-07-12": "巴威颱風隔日"}.get(f"{t_:%Y-%m-%d}", "") for t_ in TOP3])
XD.index = [f"{t_:%Y/%m/%d}({DOW[t_.day_of_week]})" for t_ in TOP3]
print("表 7-3　Ridge（逐日擴展重訓）無氣溫基準誤差最大的 3 天，加入氣溫後的變化（誤差 = 預測 − 實際）")
display(XD.round(1))
ecol = {"無氣溫基準": "#9AA5B1", "W1：+今日已知氣溫": "#2F6690", "W2：+明日實際氣溫（完美預報上限）": "#E2913F"}
fig, axes = plt.subplots(1, 3, figsize=(18, 4.8), gridspec_kw={"width_ratios": [1.1, 1.1, 1]})
ax = axes[0]; yy = np.arange(len(WMODELS)); hgt = .26
for j, en in enumerate(EXPS):
    v = [RX.loc[(m, en), "MAE"] for m in WMODELS]
    ax.barh(yy + (j - 1) * hgt, v, height=hgt, color=ecol[en], label=en)
    for i, x in enumerate(v): ax.text(x, yy[i] + (j - 1) * hgt, f" {x:,.0f}", va="center", fontsize=8)
ax.set_yticks(yy); ax.set_yticklabels(WMODELS); ax.invert_yaxis(); ax.set_xlabel("測試集 MAE（MW）"); ax.set_xlim(0, max(RX.MAE) * 1.15)
ax.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=1); ax.set_title("(a) 三種模型 × 三組特徵的 MAE")
ax = axes[1]; lab_ = [f"{m.split('（')[0]}｜{c.split(' ')[0]}" for m, c in TX.index]; v = TX["MAE 改善(MW)"].values
err = np.vstack([v - TX["95% CI 下限"].values, TX["95% CI 上限"].values - v])
ax.errorbar(v, np.arange(len(v)), xerr=err, fmt="o", color="k", ecolor="#555", capsize=4)
for i, (vv, (m, c)) in enumerate(zip(v, TX.index)):
    ax.scatter(vv, i, s=70, zorder=3, color=ecol[[e for e in EXPS if e.startswith(c.split(' ')[0])][0]])
    ax.text(TX["95% CI 上限"].iloc[i] + 8, i, f"{vv:+.0f} MW｜p={TX.loc[(m, c), 'Bootstrap p']:.3f}", ha="left", va="center", fontsize=8)
ax.set_xlim(TX["95% CI 下限"].min() - 20, TX["95% CI 上限"].max() + 150); ax.axvline(0, color="red", ls="--", lw=1); ax.set_yticks(np.arange(len(v))); ax.set_yticklabels(lab_, fontsize=8.5); ax.invert_yaxis()
ax.set_xlabel("MAE 改善（MW，正值＝加入氣溫後變好）"); ax.set_title("(b) 配對區塊 Bootstrap 95% 信賴區間")
ax = axes[2]; xx = np.arange(len(TOP3))
for j, en in enumerate(EXPS):
    v = PX[("Ridge（逐日擴展重訓）", en)].loc[TOP3] - tex.y.loc[TOP3]
    ax.bar(xx + (j - 1) * .26, v, width=.26, color=ecol[en], label=en.split("：")[0])
    for i, x in enumerate(v): ax.text(xx[i] + (j - 1) * .26, x, f"{x:+,.0f}", ha="center", va="bottom" if x > 0 else "top", fontsize=7.5)
ax.axhline(0, color="k", lw=.8); ax.set_xticks(xx); ax.set_xticklabels([f"{t_:%m/%d}\n{e_}" for t_, e_ in zip(TOP3, XD.事件)], fontsize=8.5)
ax.set_ylabel("預測誤差（MW）"); ax.legend(fontsize=8); ax.set_title("(c) 極端誤差日（Ridge 逐日重訓）")
plt.suptitle(f"圖 23　加入氣溫特徵的對照實驗（2026 測試集 {len(tex)} 天；W2 為完美預報理論上限）"); savefig("23_weather_model_comparison")

# %% [說明]
# **解讀（表 7-3、圖 23）**：
# - 無氣溫 Ridge 誤差最大的 3 天都是颱風事件。**10/23 薔琵颱風**：高估 5,142 MW；W1 為 4,291 MW、W2 為 4,217 MW。前後兩天的氣溫幾乎相同（28.2 → 28.0°C），所以氣溫的幫助有限，主因是停班停課。
# - **7/11 巴威颱風**：W1 反而更差（4,768 → 5,241 MW），因為 W1 只看到前一天 34.1°C 的高溫，無法反映颱風當天的降溫；W2 知道當天降到 27.8°C，誤差降為 2,782 MW（約減少 42%）。
# - **7/12 颱風隔日**：低估 4,381 MW；W1 為 3,957 MW、W2 為 1,932 MW（當天氣溫回升到 33.1°C）。
# - 即使有完美的氣溫資訊（W2），這 3 天的誤差仍有 1,932–4,217 MW，代表「停班停課」本身才是主要原因，氣溫只能解釋一部分。
#
# **7.5 小結**：加入「今日已知氣溫」（W1）不會改善隔日尖峰預測；真正有用的是「明日氣溫」。在完美預報的理論上限（W2）下，Ridge 逐日重訓的 MAE 可以從 739.1 降到 600.6 MW（−18.7%，統計顯著）。實務上應該把 `tmax_tw_t1`、`cdd_tw_t1` 換成中央氣象署前一天發布的隔日預報值，實際效果會介於兩者之間。本專題沒有取得歷史預報資料，因此第 8 節的核電情境試算仍使用無氣溫的 Ridge（逐日擴展重訓）預測。
#
# ## 8. 核電回歸情境試算（結合隔日尖峰預測）
#
# 本節把第 4 節的**隔日尖峰預測**接到**備轉容量**的計算，回答：「如果核電機組回歸供電，2026 年的備轉容量與低備轉風險會如何改變？」8.3–8.5 節先以 100% 滿載的**靜態上界**試算，8.6–8.7 節再加入**容量因數（可用率）折扣**與 **45 天大修排程**，得到較保守的**緩衝下界**。本節只做數據上的情境試算，不評估核能政策本身的利弊。
#
# ### 8.1 資料中的核電出力與備轉容量率（2025–2026）
#
# #19995 有 6 個核電機組欄位（核一#1、#2，核二#1、#2，核三#1、#2），記錄的是**尖峰時刻**各機組的出力。以下直接從原始 CSV 計算。

# %% [程式]
src_n = pd.read_csv(f"{RAW}/taipower_19995_001.csv", encoding="utf-8-sig", dtype=str)
src_n["date"] = pd.to_datetime(src_n["日期"], format="%Y%m%d")
NUC = ["核一#1(萬瓩)", "核一#2(萬瓩)", "核二#1(萬瓩)", "核二#2(萬瓩)", "核三#1(萬瓩)", "核三#2(萬瓩)"]
NU = src_n.set_index("date")[NUC].apply(pd.to_numeric) * 10          # 萬瓩 → MW
print("核電機組欄位：", NUC)
print("各機組在 2025/01/01–2026/11/29 的最大出力（MW）：", NU.max().to_dict())
u2 = NU["核三#2(萬瓩)"]
pos = u2[u2 > 0]
NU_MEAN = pos.mean()
print(f"核三#2 有出力的日子：{pos.index.min().date()}～{pos.index.max().date()}，共 {len(pos)} 天")
print(f"  平均 {NU_MEAN:.1f} MW｜中位數 {pos.median():.0f} MW｜最大 {pos.max():.0f} MW｜最小 {pos.min():.0f} MW（{pos.idxmin().date()}，停機當天降載）")
print("  2025/05/13–05/20 逐日（MW）：", {f"{k:%m/%d}": v for k, v in u2.loc["2025-05-13":"2025-05-20"].items()})
print(f"  2025/05/18 起至 {u2.index.max().date()}，核三#2 出力全部為 0：{(u2.loc['2025-05-18':] == 0).all()}；其餘 5 部核電機組全期皆為 0")
mon = pd.DataFrame({"核電出力平均MW": d.nuclear_mw.groupby(d.index.to_period("M")).mean(),
                    "備轉容量率平均%": d.reserve_pct.groupby(d.index.to_period("M")).mean(),
                    "備轉容量率最低%": d.reserve_pct.groupby(d.index.to_period("M")).min()})
mon.index = mon.index.astype(str)
mt = pd.DataFrame({"核電出力 MW": [mon.loc[f"2025-{m:02d}", "核電出力平均MW"] for m in range(1, 13)],
                   "備轉率平均 %": [mon.loc[f"2025-{m:02d}", "備轉容量率平均%"] for m in range(1, 13)],
                   "備轉率最低 %": [mon.loc[f"2025-{m:02d}", "備轉容量率最低%"] for m in range(1, 13)],
                   "2026 核電出力 MW": [mon.loc[f"2026-{m:02d}", "核電出力平均MW"] if m <= 11 else np.nan for m in range(1, 13)],
                   "2026 備轉率平均 %": [mon.loc[f"2026-{m:02d}", "備轉容量率平均%"] if m <= 11 else np.nan for m in range(1, 13)],
                   "2026 備轉率最低 %": [mon.loc[f"2026-{m:02d}", "備轉容量率最低%"] if m <= 11 else np.nan for m in range(1, 13)]},
                  index=[f"{m} 月" for m in range(1, 13)])
mt.columns = pd.MultiIndex.from_tuples([("2025 年", "核電出力 MW"), ("2025 年", "備轉率平均 %"), ("2025 年", "備轉率最低 %"),
                                        ("2026 年", "核電出力 MW"), ("2026 年", "備轉率平均 %"), ("2026 年", "備轉率最低 %")])
mt.columns = ["2025 核電出力 MW", "2025 備轉率平均 %", "2025 備轉率最低 %", "2026 核電出力 MW", "2026 備轉率平均 %", "2026 備轉率最低 %"]
mt.index.name = "月份"
display(show_dash(mt.round(2)))

# %% [說明]
# **核電資料整理結果**：
# - 2025/01/01–2026/11/29 期間，**只有核三 2 號機有出力**，其餘 5 部核電機組全期都是 0 MW。
# - 核三 2 號機在 **2025/01/01–05/17 共 137 天**有出力，尖峰時刻平均 **941.9 MW**（中位數 944 MW，最大 947 MW）。
# - 停機當天 2025/05/17 降載到 777 MW；**2025/05/18 起直到資料結束（2026/11/29）都是 0 MW**。這和公開紀錄一致：核三 2 號機於 2025/05/17 運轉執照屆期停機，5/18 起進入除役期間（[核安會](https://www.nusc.gov.tw/newsdetail/headline/7370.html)、[中央社](https://www.cna.com.tw/news/afe/202505170226.aspx)）。
# - 參考：Internet Archive 保存的舊版 #19995（2023/01–2024/05）中，核二 2 號機最後有出力的日子是 2023/03/14（有出力日平均 972.4 MW）；核三 1 號機到 2024/05/31 仍有出力（平均 941.3 MW）。核三 1 號機的執照於 2024/07/27 屆期，已超出舊檔範圍。
#
# **分期比較**：核三 2 號機運轉期（2025/01/01–05/17）平均備轉率 21.31%；停機後的 2025/05/18–12/31 為 18.93%；2026 年為 21.11%。備轉率同時受到負載、其他機組的加入與歲修影響，所以**不能把前後差異直接歸因於核電退場**。例如 2025 年有新的燃氣機組加入（中央社報導），淨尖峰供電能力平均從運轉期的 36,404 MW 上升到停機後的 41,236 MW。
#
# ### 8.2 情境定義與假設
#
# 試算期間是 **2026 測試期 333 天（2026/01/01–11/29）**，這段期間實際核能出力為 0。每個情境都計算兩種負載：
# - **實際尖峰**：用當天實際的尖峰負載，代表「事後回顧」的結果。
# - **隔日預測尖峰**：用第 4 節最佳模型「Ridge（逐日擴展重訓）」在前一天做出的明日尖峰預測，代表「事前」可得到的資訊。
#
# | 情境 | 假設增加的供電能力 | 依據 |
# |---|---|---|
# | 基準情境 | +0 MW | 2026 年實際情況，無核電 |
# | 情境 A | **+951 MW** | 核三 1 部機，依臺電〈核電廠簡介〉的裝置容量 95.1 萬瓩（[臺電](https://www.taipower.com.tw/2289/2363/2380/2382/simpleList)）。資料中核三 2 號機 2025 年實際平均出力 941.9 MW，約為裝置容量的 99%，兩者接近。 |
# | 情境 B | **+1,902 MW** | 核三 2 部機：2 × 951 MW |
# | 情境 C | **+3,872 MW** | 核二 2 部（2 × 985 MW）＋核三 2 部（2 × 951 MW），依臺電公布的裝置容量 |
#
# 計算方式：
# - 情境備轉容量 = 當日淨尖峰供電能力 + 情境增加量 − 尖峰負載
# - 情境備轉容量率 = 情境備轉容量 ÷ 尖峰負載 × 100
#
# 供電燈號依臺電定義：
# - 綠燈：備轉率 ≥ 10%
# - 黃燈：6% ≤ 備轉率 < 10%
# - 橘燈：備轉率 < 6%，且備轉容量 > 900 MW
# - 紅燈：備轉容量 ≤ 900 MW

# %% [程式]
fig, ax = plt.subplots(figsize=(14, 4.4))
ax.fill_between(d.index, d.nuclear_mw, step="mid", color="#8E7DBE", alpha=.75, label="核能尖峰出力（MW，左軸）")
ax.set_ylabel("核能出力（MW）", color="#5B4B8A"); ax.set_ylim(0, 3000)
ax2 = ax.twinx()
ax2.plot(d.index, d.reserve_pct, color="#2F6690", lw=.7, alpha=.55, label="每日備轉容量率（右軸）")
ax2.plot(d.index, d.reserve_pct.rolling(30, center=True).mean(), color="#1B3A5C", lw=2, label="備轉容量率 30 日移動平均")
ax2.axhline(10, color="#D9A400", ls="--", lw=1.2); ax2.text(d.index[-1] - pd.Timedelta(days=95), 11.0, "黃燈門檻 10%", color="#A67C00", fontsize=9)
ax2.axhline(6, color="#E07B00", ls="--", lw=1.2); ax2.text(d.index[-1] - pd.Timedelta(days=95), 6.9, "橘燈門檻 6%", color="#B35F00", fontsize=9)
ax2.set_ylabel("備轉容量率（%）"); ax2.set_ylim(0, 60)
for tt, lab in [("2025-05-17", "2025/05/17\n核三 2 號機停機"), ]:
    ax.axvline(pd.Timestamp(tt), color="#8F4556", ls="--", lw=1.2); ax.text(pd.Timestamp(tt) + pd.Timedelta(days=6), 2500, lab, color="#8F4556", fontsize=9)
ax.axvspan(pd.Timestamp("2025-05-18"), d.index.max(), color="#DDDDDD", alpha=.25, lw=0)
ax.text(pd.Timestamp("2025-12-15"), 2200, "無核電期間（核能出力 0 MW）", color="#555", fontsize=10)
h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, loc="upper right", ncol=3, fontsize=8.5)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
ax.set_title("圖 18　2025–2026 核電出力退場與備轉容量率走勢"); savefig("18_nuclear_history")
per = {"核三#2 運轉期 2025/01/01–05/17": d.loc[:"2025-05-17"], "停機後 2025/05/18–12/31": d.loc["2025-05-18":"2025-12-31"], "2026/01/01–11/29": d.loc["2026-01-01":]}
display(pd.DataFrame({k_: {"天數": len(v), "核能出力平均MW": v.nuclear_mw.mean(), "備轉容量率平均%": v.reserve_pct.mean(), "備轉容量率最低%": v.reserve_pct.min(),
                  "備轉率<10% 天數": (v.reserve_pct < 10).sum(), "淨尖峰供電能力平均MW": v.supply_mw.mean()} for k_, v in per.items()}).T.round(2))

# %% [說明]
# ### 8.3 各情境的備轉容量率與供電燈號天數
#
# 下表同時列出「實際尖峰」與「隔日預測尖峰」兩種算法的結果。「改善」是相對於同一種算法下的基準情境，單位是百分點。

# %% [程式]
# 情境定義（裝置容量依臺電〈核電廠簡介〉：核三每部 95.1 萬瓩 = 951 MW；核二每部 98.5 萬瓩 = 985 MW）
CAP3, CAP2 = 951.0, 985.0
SC = {"基準：2026 實際（無核電，+0 MW）": 0.0,
      "情境 A：核三 1 部機回歸（+951 MW）": CAP3,
      "情境 B：核三 2 部機回歸（+1,902 MW）": 2 * CAP3,
      "情境 C：核二＋核三 4 部機（+3,872 MW）": 2 * CAP2 + 2 * CAP3}
T = d.loc[te.index].copy()
T["pred"] = P["Ridge（逐日擴展重訓）"]
T["cluster"] = DF.cluster.reindex(T.index)
print(f"試算期間：{T.index.min().date()}～{T.index.max().date()}，{len(T)} 天｜核三#2 2025 年實際平均出力 {NU_MEAN:.1f} MW（作為裝置容量 951 MW 的對照）")
print(f"k-means 群 0（放假日夜尖峰型）：2026 年 {int((T.cluster == 0).sum())} 天（分群只用到 2026/10/31，11 月沒有日用電量，因此沒有群別）")
def light(res_mw, res_pct):
    # 臺電供電燈號：綠 ≥10%；黃 6%–<10%；橘 <6% 且備轉容量 >900 MW；紅 備轉容量 ≤900 MW
    return pd.Series(np.select([res_mw <= 900, res_pct < 6, res_pct < 10], ["紅燈", "橘燈", "黃燈"], "綠燈"), index=res_mw.index)
rows, RP, LT = [], {}, {}
for nm, add in SC.items():
    for src, load in [("實際尖峰", T.peak_mw), ("隔日預測尖峰", T.pred)]:
        res = T.supply_mw + add - load; rp = res / load * 100; L = light(res, rp)
        RP[(nm, src)] = rp; LT[(nm, src)] = L
        r = {"情境": nm, "負載": src, "平均備轉率%": rp.mean(), "最低備轉率%": rp.min(),
             "最低備轉日": f"{rp.idxmin():%Y/%m/%d}", "最低備轉容量MW": res.min(),
             "夏季6–9月平均備轉率%": rp[rp.index.month.isin([6, 7, 8, 9])].mean(),
             "群0 平均備轉率%": rp[T.cluster == 0].mean()}
        for c in ["綠燈", "黃燈", "橘燈", "紅燈"]: r[c + "天數"] = int((L == c).sum())
        rows.append(r)
NS = pd.DataFrame(rows).set_index(["情境", "負載"])
base_a = NS.loc[("基準：2026 實際（無核電，+0 MW）", "實際尖峰")]
for c in ["夏季6–9月平均備轉率%", "群0 平均備轉率%", "平均備轉率%"]:
    NS[c.replace("%", "改善 百分點")] = [NS.loc[(s, l), c] - NS.loc[("基準：2026 實際（無核電，+0 MW）", l), c] for s, l in NS.index]
NSD = NS.copy()
NSD.index = pd.MultiIndex.from_tuples([(x.split("：")[0], l) for x, l in NS.index], names=["情境", "負載"])
NS1 = NSD[
    ["平均備轉率%", "最低備轉率%", "最低備轉日", "最低備轉容量MW", "夏季6–9月平均備轉率%", "群0 平均備轉率%", "平均備轉率改善 百分點", "夏季6–9月平均備轉率改善 百分點", "群0 平均備轉率改善 百分點"]]
NS1.columns = ["平均備轉率%", "最低備轉率%", "最低備轉日", "最低備轉MW", "夏季平均%", "群0 平均%", "平均改善(百分點)", "夏季改善(百分點)", "群0 改善(百分點)"]
NS2 = NSD[["綠燈天數", "黃燈天數", "橘燈天數", "紅燈天數"]]
print("表 8-1　各情境備轉容量率"); display(NS1.round(2))
print("表 8-2　各情境供電燈號天數（共 333 天）"); display(NS2)

# %% [說明]
# **解讀（實際尖峰）**：
# - **基準情境**：平均備轉率 21.11%，最低 8.01%（2026/06/21，週日，端午連假最後一天）。全年有 **12 天黃燈**，沒有橘燈或紅燈。
# - **情境 A（+951 MW）**：平均備轉率 23.97%（+2.86 個百分點），最低 10.81%（仍是 06/21）。**黃燈從 12 天降為 0 天**。
# - **情境 B（+1,902 MW）**：平均 26.82%（+5.72），最低 13.43%（2026/06/08）。
# - **情境 C（+3,872 MW）**：平均 32.75%（+11.64），最低 18.75%（2026/06/08）。
# - **夏季（6–9 月）**：平均備轉率依序提高 2.58、5.15、10.49 個百分點。
# - **k-means 群 0（放假日夜尖峰型）**：2026 年有 72 天。基準情境下這一群的平均備轉率只有 15.25%，低於全年平均的 21.11%。各情境依序提高 3.23、6.46、13.15 個百分點，改善幅度比夏季大，因為這一群的負載較低，同樣的 MW 增量換算成百分比較大。
# - **隔日預測尖峰**的結果和實際尖峰接近，但最低點不同：預測尖峰下的最低備轉率出現在 **2026/07/11（巴威颱風）**。當天模型高估尖峰 4,768 MW，預測備轉率只有 5.20%，但實際備轉率是 21.91%。這是預測誤差造成的，不是真正的低備轉。

# %% [程式]
names = list(SC); short = ["基準\n+0 MW", "情境 A\n+951 MW", "情境 B\n+1,902 MW", "情境 C\n+3,872 MW"]
scol = ["#9AA5B1", "#6BAED6", "#3182BD", "#08519C"]
lcol = {"綠燈": "#2E9E4F", "黃燈": "#F2C200", "橘燈": "#F28C28", "紅燈": "#D7263D"}
fig, axes = plt.subplots(1, 3, figsize=(18, 4.8), gridspec_kw={"width_ratios": [1.25, 1, 1]})
ax = axes[0]
data_ = [RP[(n, "實際尖峰")].values for n in names]
bp = ax.boxplot(data_, patch_artist=True, widths=.6, medianprops={"color": "k"})
for b_, c in zip(bp["boxes"], scol): b_.set_facecolor(c); b_.set_alpha(.75)
for i, n in enumerate(names):
    rp = RP[(n, "實際尖峰")]; im = rp.idxmin()
    ax.annotate(f"最低 {rp.min():.2f}%\n{im:%m/%d}", (i + 1, rp.min()), xytext=(10, -4), textcoords="offset points", fontsize=8, color="#8F1D2C")
ax.axhline(10, color="#D9A400", ls="--", lw=1.2, label="黃燈門檻 10%"); ax.axhline(6, color="#E07B00", ls="--", lw=1.2, label="橘燈門檻 6%")
ax.set_xticks(range(1, 5)); ax.set_xticklabels(short); ax.set_ylabel("備轉容量率（%）"); ax.legend(fontsize=8, loc="upper left")
ax.set_title("(a) 實際尖峰下各情境備轉容量率分布")
for j, src in enumerate(["實際尖峰", "隔日預測尖峰"]):
    ax = axes[1 + j]; bottom = np.zeros(4)
    for c in ["綠燈", "黃燈", "橘燈", "紅燈"]:
        v = np.array([NS.loc[(n, src), c + "天數"] for n in names], float)
        ax.bar(short, v, bottom=bottom, color=lcol[c], label=c, width=.65)
        for i, (vv, bb) in enumerate(zip(v, bottom)):
            if vv > 0 and c != "綠燈": ax.text(i, bb + vv / 2, f"{int(vv)}", ha="center", va="center", fontsize=9)
        bottom += v
    ax.set_title(f"({'bc'[j]}) 供電燈號天數（{src}）"); ax.set_ylabel("天數"); ax.set_ylim(0, 380)
axes[2].legend(ncol=4, fontsize=8, loc="upper center")
plt.suptitle("圖 19　2026 年各核電回歸情境之備轉容量率分布與供電燈號天數（333 天）"); savefig("19_nuclear_scenarios")

# %% [說明]
# ### 8.4 敏感度曲線：供電能力從 +0 到 +3,900 MW
#
# 情境 A、B、C 只是幾個離散的點。下面把「增加的供電能力」從 0 連續增加到 3,900 MW（每 50 MW 一點），觀察備轉率與低備轉天數如何變化。

# %% [程式]
adds = np.arange(0, 3901, 50)
sens = []
for add in adds:
    for src, load in [("實際尖峰", T.peak_mw), ("隔日預測尖峰", T.pred)]:
        res = T.supply_mw + add - load; rp = res / load * 100; L = light(res, rp)
        sens.append({"加MW": add, "負載": src, "平均備轉率": rp.mean(), "最低備轉率": rp.min(),
                     "黃燈以下天數": int((L != "綠燈").sum()), "夏季平均": rp[rp.index.month.isin([6, 7, 8, 9])].mean(),
                     "群0平均": rp[T.cluster == 0].mean()})
SE = pd.DataFrame(sens)
marks = {0: "基準", NU_MEAN: f"2025 核三#2\n實際平均 {NU_MEAN:.0f}", CAP3: "A\n+951", 2 * CAP3: "B\n+1,902", 2 * CAP2 + 2 * CAP3: "C\n+3,872"}
fig, axes = plt.subplots(1, 2, figsize=(15, 4.4))
for src, ls in [("實際尖峰", "-"), ("隔日預測尖峰", "--")]:
    s_ = SE[SE.負載 == src]
    axes[0].plot(s_.加MW, s_.平均備轉率, ls, color="#2F6690", label=f"平均備轉率（{src}）")
    axes[0].plot(s_.加MW, s_.最低備轉率, ls, color="#D7263D", label=f"最低備轉率（{src}）")
    axes[1].plot(s_.加MW, s_.黃燈以下天數, ls + "o", ms=2.5, label=src)
axes[0].axhline(10, color="#D9A400", ls=":", lw=1.2)
for a_, lab in marks.items():
    for ax in axes: ax.axvline(a_, color="#888", lw=.7, alpha=.6)
    axes[0].text(a_ + 20, 5.2 if a_ == 0 else 29.5, lab, fontsize=8, color="#444")
axes[0].set_xlabel("假設增加的供電能力（MW）"); axes[0].set_ylabel("備轉容量率（%）"); axes[0].legend(fontsize=8); axes[0].set_title("(a) 平均與最低備轉容量率")
axes[1].set_xlabel("假設增加的供電能力（MW）"); axes[1].set_ylabel("備轉率 <10%（黃燈以下）天數"); axes[1].legend(fontsize=8); axes[1].set_title("(b) 低備轉（黃燈以下）天數")
plt.suptitle("圖 20　供電能力增加量的敏感度曲線（2026 年 333 天，+0～+3,900 MW）"); savefig("20_nuclear_sensitivity")
need = {}
for src in ["實際尖峰", "隔日預測尖峰"]:
    s_ = SE[(SE.負載 == src) & (SE.最低備轉率 >= 10)]
    need[src] = int(s_.加MW.min()) if len(s_) else None
    s2 = SE[(SE.負載 == src) & (SE.黃燈以下天數 == 0)]
    print(f"{src}：讓最低備轉率 ≥10% 所需的最小增加量 = {need[src]} MW；讓黃燈以下天數 = 0 的最小增加量 = {int(s2.加MW.min()) if len(s2) else None} MW")
display(SE[SE.加MW.isin([0, 500, 1000, 1500, 2000, 2500, 3000, 3500])].pivot(index="加MW", columns="負載", values=["平均備轉率", "最低備轉率", "黃燈以下天數"]).round(2))

# %% [說明]
# **解讀**：
# - 平均備轉率隨增加量近似線性上升。在基準情境下，每增加 500 MW，平均備轉率約提高 1.5 個百分點。
# - 以**實際尖峰**計算，只要增加 **700 MW**，2026 年的最低備轉率就會達到 10%，黃燈以下天數也降為 0。這小於核三 1 部機的 951 MW。
# - 以**隔日預測尖峰**計算，則需要 **1,700 MW**。原因是 7/11 颱風日的預測誤差，讓預測備轉率出現一個偏低的離群值。這說明試算結果會受到預測誤差影響，尤其是特殊事件日。
#
# ### 8.5 結合隔日尖峰預測的低備轉預警模擬
#
# 模擬方式：在前一天，用 Ridge（逐日擴展重訓）預測明日尖峰，搭配**明日的淨尖峰供電能力**（加上情境增量），算出「預測備轉率」。如果預測備轉率 < 10%，就視為發出**低備轉預警**，再和當天實際的備轉率是否 < 10% 比較。
#
# > 假設明日的淨尖峰供電能力在前一天已知。實務上臺電會在前一天公布隔日的預估供電能力，但本資料只有事後的實際值。

# %% [程式]
# 隔日預警：前一日用模型預測明日尖峰，搭配明日淨尖峰供電能力（加上情境增量），計算「預測備轉率」；<10% 視為發出低備轉預警
AL = []
alerts = {}
for nm, add in SC.items():
    act_rp = RP[(nm, "實際尖峰")]; pr_rp = RP[(nm, "隔日預測尖峰")]
    act = act_rp < 10; pr = pr_rp < 10
    tp, fp, fn, tn = int((act & pr).sum()), int((~act & pr).sum()), int((act & ~pr).sum()), int((~act & ~pr).sum())
    alerts[nm] = (act, pr)
    AL.append({"情境": nm, "實際低備轉天數": int(act.sum()), "預警天數": int(pr.sum()), "正確預警 TP": tp, "誤報 FP": fp, "漏報 FN": fn,
               "準確率": (tp + tn) / len(T), "召回率": tp / act.sum() if act.sum() else np.nan,
               "精確率": tp / pr.sum() if pr.sum() else np.nan, "F1": 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else np.nan})
# 對照：不建模，沿用前一日的實際備轉率
prev = d.reserve_pct.shift(1).loc[T.index]
act0 = T.reserve_pct < 10; pr0 = prev < 10
tp, fp, fn, tn = int((act0 & pr0).sum()), int((~act0 & pr0).sum()), int((act0 & ~pr0).sum()), int((~act0 & ~pr0).sum())
AL.append({"情境": "對照（基準情境）：沿用前一日備轉率", "實際低備轉天數": int(act0.sum()), "預警天數": int(pr0.sum()), "正確預警 TP": tp, "誤報 FP": fp, "漏報 FN": fn,
           "準確率": (tp + tn) / len(T), "召回率": tp / act0.sum(), "精確率": tp / pr0.sum(), "F1": 2 * tp / (2 * tp + fp + fn)})
ALT = pd.DataFrame(AL).set_index("情境")
print("預測備轉率與實際備轉率的平均絕對差（基準情境）：", round((RP[(names[0], '隔日預測尖峰')] - T.reserve_pct).abs().mean(), 2), "個百分點")
display(show_dash(ALT.round(3)))

# %% [說明]
# **解讀**：
# - **基準情境（無核電）**：實際有 12 天低備轉（<10%），模型發出 11 天預警，但只有 **3 天正確**。**準確率 0.949，召回率只有 0.25，精確率 0.27**。
#   - 準確率看起來很高，是因為 333 天中有 321 天本來就不是低備轉；「全部預測為不低」的準確率就有 96.4%。所以這裡應該看召回率與精確率。
#   - 對照組「沿用前一日的備轉率」的召回率只有 0.083，模型預警仍優於這個簡單對照。
# - **為什麼召回率低**：12 個低備轉日中有 9 天是**放假日**，而且都屬於 k-means 群 0（放假日夜尖峰型）。模型在這些日子大多**低估**尖峰（例如 01/04 低估 1,114 MW、02/08 低估 1,408 MW），因此高估了備轉率，沒有發出預警。模型的尖峰預測 MAE 約 739 MW，而這些低備轉日的實際備轉率多在 8–10% 之間，離 10% 只差幾百 MW，所以預測誤差很容易讓燈號判斷錯誤。
# - **情境 A**：實際低備轉天數降為 0，但模型仍發出 2 天預警，都是誤報。其中一天是 7/11 颱風的預測誤差。
# - **情境 B、C**：實際低備轉與預警天數都是 0。

# %% [程式]
b0 = names[0]
fig, axes = plt.subplots(2, 1, figsize=(15, 7.2), sharex=True, gridspec_kw={"height_ratios": [1.3, 1]})
ax = axes[0]
ax.plot(T.index, T.reserve_pct, color="#1B3A5C", lw=1.2, label="實際備轉容量率")
ax.plot(T.index, RP[(b0, "隔日預測尖峰")], color="#E2913F", lw=1, label="隔日預測備轉率（Ridge 預測尖峰）")
ax.axhline(10, color="#D9A400", ls="--", lw=1.2, label="低備轉門檻 10%")
act, pr = alerts[b0]
for tt in T.index[act & pr]: ax.axvline(tt, color="#2E9E4F", alpha=.35, lw=4)
for tt in T.index[act & ~pr]: ax.scatter(tt, T.reserve_pct[tt], marker="v", color="#D7263D", s=45, zorder=4)
for tt in T.index[~act & pr]: ax.scatter(tt, RP[(b0, "隔日預測尖峰")][tt], marker="^", color="#8F4556", s=40, zorder=4)
ax.scatter([], [], marker="v", color="#D7263D", label="漏報（實際 <10%，預測 ≥10%）"); ax.scatter([], [], marker="^", color="#8F4556", label="誤報（預測 <10%，實際 ≥10%）")
ax.plot([], [], color="#2E9E4F", lw=4, alpha=.5, label="正確預警")
ax.set_ylabel("備轉容量率（%）"); ax.set_ylim(0, 52); ax.legend(ncol=3, fontsize=8, loc="upper left")
ax.set_title("(a) 基準情境（無核電）：隔日預測備轉率 vs 實際備轉率")
ax = axes[1]
for i, (nm, add) in enumerate(SC.items()):
    act, pr = alerts[nm]
    ax.scatter(T.index[act], np.full(int(act.sum()), i + .15), marker="s", s=28, color="#1B3A5C", label="實際低備轉" if i == 0 else None)
    ax.scatter(T.index[pr], np.full(int(pr.sum()), i - .15), marker="o", s=28, facecolors="none", edgecolors="#E2913F", label="隔日預警" if i == 0 else None)
ax.set_yticks(range(4)); ax.set_yticklabels(short_ := ["基準 +0", "A +951", "B +1,902", "C +3,872"]); ax.set_ylim(-.6, 3.8)
ax.legend(fontsize=8, loc="upper right"); ax.set_title("(b) 各情境的實際低備轉日與隔日預警日")
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
plt.suptitle("圖 21　隔日尖峰預測用於低備轉預警：預測 vs 實際（2026 年）"); savefig("21_nuclear_alert")
cmp_ = pd.DataFrame({"實際備轉率%": T.reserve_pct, "預測備轉率%": RP[(b0, "隔日預測尖峰")], "實際尖峰MW": T.peak_mw, "預測尖峰MW": T.pred,
                     "預測誤差MW": T.pred - T.peak_mw, "放假": T.offday, "星期": [DOW[i] for i in T.index.day_of_week]})
print("基準情境實際備轉率 <10% 的日子：")
display(cmp_[cmp_["實際備轉率%"] < 10].round(1))

# %% [說明]
# 圖 21：
# - (a) 預測備轉率（橘線）大致跟上實際值，但在 10% 附近的日子常常判斷錯誤。
# - (b) 基準情境的實際低備轉日（深藍方塊）和預警日（橘色空心圓）重疊很少；情境 A 之後只剩 2 個誤報的預警。
#
# **預警門檻的敏感度**：如果把預警門檻從 10% 往上調（也就是提早在預測備轉率較高時就發出預警），可以減少漏報，但誤報會增加：

# %% [程式]
# 預警門檻敏感度：把「預測備轉率 < 門檻」當作發出預警，門檻從 10% 往上調（保守預警）
ths = [10, 10.5, 11, 11.5, 12, 12.5, 13, 14]
rows = []
for th in ths:
    act = T.reserve_pct < 10; pr = RP[(b0, "隔日預測尖峰")] < th
    tp, fp, fn = int((act & pr).sum()), int((~act & pr).sum()), int((act & ~pr).sum())
    rows.append({"預警門檻%": th, "預警天數": int(pr.sum()), "正確預警": tp, "誤報": fp, "漏報": fn,
                 "召回率": tp / act.sum(), "精確率": tp / pr.sum() if pr.sum() else np.nan})
TH = pd.DataFrame(rows).set_index("預警門檻%")
display(TH.round(3))

# %% [說明]
# **解讀**：門檻 10% 時召回率 0.25；提高到 12% 時召回率 0.58，但誤報從 8 天增加到 21 天；提高到 14% 時召回率 0.75，誤報 40 天。門檻的選擇取決於「漏報」和「誤報」哪一種代價較高，本專題不替使用者決定。
#
# ### 8.6 容量因數（可用率）折扣敏感度
#
# 8.3 節的情境 A／B／C 假設機組**全年 100% 滿載**，這是理想上界。實際上核電機組有計畫性大修、換燃料與非計畫停機，年平均容量因數通常低於 100%。這裡把情境增量乘上 **100%（理想上界）、90%（高運轉水準）、85%（含歲修的年均水準）、80%（保守可用率）**，比較 2026 年的平均備轉率、最低備轉率與黃燈以下天數（<10%）。
#
# > 注意：容量因數折扣是把「年平均可用出力」平均攤到每一天（每天都少一點）；真實的大修則是「某段期間整部機為 0、其他時間滿載」，後者在 8.7 節另外模擬。

# %% [程式]
# 8.6 容量因數（可用率）折扣：把情境增量乘上 100%／90%／85%／80%，代表「年平均可用出力」
CFS = [1.00, 0.90, 0.85, 0.80]
NEED_MW = float((1.10 * T.peak_mw - T.supply_mw).max())     # 讓 2026 年每天實際備轉率 ≥10% 所需的最小增量（精確值）
cf_rows = []
for nm in names[1:]:
    for cf in CFS:
        for src, load in [("實際尖峰", T.peak_mw), ("隔日預測尖峰", T.pred)]:
            add = SC[nm] * cf; res = T.supply_mw + add - load; rp = res / load * 100; Lc = light(res, rp)
            cf_rows.append({"情境": nm.split("：")[0], "容量因數": f"{cf:.0%}", "負載": src, "有效增量MW": add, "平均備轉率%": rp.mean(),
                            "最低備轉率%": rp.min(), "最低備轉日": f"{rp.idxmin():%Y/%m/%d}", "黃燈以下天數(<10%)": int((Lc != "綠燈").sum())})
CFD = pd.DataFrame(cf_rows)
print(f"實際尖峰下，讓 2026 年每天備轉率 ≥10% 的最小增量 = {NEED_MW:,.1f} MW（{T.index[(1.10 * T.peak_mw - T.supply_mw).argmax()]:%Y/%m/%d}）"
      f" → 情境 A 的臨界容量因數 = {NEED_MW / CAP3:.1%}；情境 B = {NEED_MW / (2 * CAP3):.1%}")
print("表 8-3　容量因數敏感度（實際尖峰；基準情境：平均 21.11%、最低 8.01%、黃燈 12 天）")
display(CFD[CFD.負載 == "實際尖峰"].drop(columns="負載").set_index(["情境", "容量因數"]).round(2))
print("表 8-4　容量因數敏感度（隔日預測尖峰）")
display(CFD[CFD.負載 == "隔日預測尖峰"].drop(columns="負載").set_index(["情境", "容量因數"]).round(2))

# %% [說明]
# **解讀（表 8-3、8-4）**：
# - **實際尖峰**：容量因數從 100% 降到 80% 時，情境 A 的平均備轉率從 23.97% 降到 23.39%，最低備轉率從 10.81% 降到 **10.25%**（都在 2026/06/21），**黃燈天數仍為 0**。情境 B 的最低備轉率從 13.43% 降到 12.40%，情境 C 從 18.75% 降到 16.66%，黃燈都是 0 天。
# - **臨界值**：讓 2026 年每天實際備轉率 ≥10% 的最小增量精確值是 **674.6 MW**（瓶頸日 2026/06/21；8.4 節以 50 MW 為間隔得到的 700 MW 是同一結果的格點近似）。換算成情境 A 的臨界容量因數是 **70.9%**，情境 B 是 **35.5%**。也就是說，以「平攤」方式計算，只要核三 1 部機在尖峰時段的平均可用出力高於 70.9%，2026 年就不會出現黃燈。
# - **隔日預測尖峰**：情境 A 在 100% 時有 2 天預測黃燈，90%／85%／80% 時都是 3 天；情境 B 在 85% 與 80% 時出現 1 天（最低 9.85%、9.57%）。最低點都在 07/11 巴威颱風，是預測誤差造成的。情境 C 都是 0 天。
#
# ### 8.7 45 天大修排程掃描
#
# 核電機組大約每 18 個月大修（換燃料）一次，每次約 45 天，期間該機組出力為 0。黃燈天數會取決於**大修排在哪一段時間**，因此做確定性的「滑動視窗」掃描：
# - **情境 A（1 部機）**：45 天視窗的開始日從 01/01 滑到 10/16（共 289 個視窗）；視窗內回歸量 = 0 MW，視窗外 = 951 MW。
# - **情境 B（2 部機）**：(1) 同樣掃描「任一部機單獨大修 45 天」（視窗內 +951 MW，視窗外 +1,902 MW）；(2) 兩部機**春秋錯開**各大修 45 天：03/15–04/28 與 10/15–11/28（大修期間剩 1 部機 +951 MW）；(3) 夏季（6–8 月開始）單機大修的最差情況。

# %% [程式]
# 8.7 45 天大修視窗掃描：核電機組約每 18 個月大修（換燃料）一次、每次約 45 天。
# 在 2026 測試期 333 天中，把 45 天視窗從 01/01 滑到 10/16（共 289 個起始日），視窗內少 1 部機（951 MW），其餘日子照情境滿載
OUT_LEN = 45; days = T.index
def outage_run(add, load=None):
    load = T.peak_mw if load is None else load
    res = T.supply_mw + add - load; rp = res / load * 100
    return rp, int((light(res, rp) != "綠燈").sum())
scan = []
for i in range(len(days) - OUT_LEN + 1):
    mask = pd.Series(0.0, index=days); mask.iloc[i:i + OUT_LEN] = 1.0
    rpA, yA = outage_run(CAP3 * (1 - mask)); rpB, yB = outage_run(2 * CAP3 - CAP3 * mask)
    _, yAp = outage_run(CAP3 * (1 - mask), T.pred)
    scan.append({"歲修開始": days[i], "歲修結束": days[i + OUT_LEN - 1], "A 黃燈天數": yA, "A 最低備轉率%": rpA.min(), "A 平均備轉率%": rpA.mean(),
                 "A 黃燈天數(預測尖峰)": yAp, "B 黃燈天數": yB, "B 最低備轉率%": rpB.min(), "B 平均備轉率%": rpB.mean()})
OSC = pd.DataFrame(scan).set_index("歲修開始")
MS = T.groupby(T.index.month).agg(淨尖峰供電能力MW=("supply_mw", "mean"), 尖峰負載MW=("peak_mw", "mean"), 平均備轉率=("reserve_pct", "mean"), 最低備轉率=("reserve_pct", "min"))
MS.index = [f"{m_} 月" for m_ in MS.index]
print("2026 年各月平均（基準情境、實際值）："); display(MS.round(1).T)
base_rp = RP[(names[0], "實際尖峰")]; base_yd = base_rp[base_rp < 10].index
print(f"掃描視窗數：{len(OSC)}（每個視窗 {OUT_LEN} 天）｜基準情境 12 個黃燈日：", "、".join(f"{t_:%m/%d}" for t_ in base_yd))
print(f"情境 A：黃燈天數 {OSC['A 黃燈天數'].min()}～{OSC['A 黃燈天數'].max()} 天；{int((OSC['A 黃燈天數'] == 0).sum())} 個視窗（{(OSC['A 黃燈天數'] == 0).mean():.1%}）仍為 0 黃燈；"
      f"最差視窗 {OSC['A 黃燈天數'].idxmax():%m/%d}–{OSC.loc[OSC['A 黃燈天數'].idxmax(), '歲修結束']:%m/%d}（{OSC['A 黃燈天數'].max()} 天黃燈）")
zz = OSC["A 黃燈天數"].eq(0); grp_ = (zz != zz.shift()).cumsum()
print("情境 A 歲修開始日區段：", "；".join(f"{g_.index.min():%m/%d}–{g_.index.max():%m/%d} 開始 → 黃燈 {g_['A 黃燈天數'].min()}–{g_['A 黃燈天數'].max()} 天" for _, g_ in OSC.groupby(grp_)))
print(f"情境 B（任一部機單獨歲修 45 天）：黃燈天數最多 {OSC['B 黃燈天數'].max()} 天，最低備轉率最低 {OSC['B 最低備轉率%'].min():.2f}%")
OSM = OSC.groupby(OSC.index.month).agg(視窗數=("A 黃燈天數", "size"), A_0黃燈視窗=("A 黃燈天數", lambda s: int((s == 0).sum())),
                                      A_黃燈最少=("A 黃燈天數", "min"), A_黃燈最多=("A 黃燈天數", "max"), A_最低備轉率=("A 最低備轉率%", "min"),
                                      B_黃燈最多=("B 黃燈天數", "max"), B_最低備轉率=("B 最低備轉率%", "min"))
OSM.index = [f"{m_} 月開始" for m_ in OSM.index]
print("表 8-5　依歲修開始月份彙整（實際尖峰）"); display(OSM.round(2))
# 情境 B：春秋錯開排程 vs 夏季最差視窗
stag = pd.Series(0.0, index=days); stag["2026-03-15":"2026-04-28"] = 1.0; stag["2026-10-15":"2026-11-28"] = 1.0
summer = OSC[OSC.index.month.isin([6, 7, 8])]; s_worst = summer["B 最低備轉率%"].idxmin(); a_worst = OSC["A 黃燈天數"].idxmax()
def win(s_): m_ = pd.Series(0.0, index=days); m_.loc[s_: s_ + pd.Timedelta(days=OUT_LEN - 1)] = 1.0; return m_
cases = {"A：全年滿載（+951）": CAP3 + 0 * stag,
         f"A：最差 45 天歲修（{a_worst:%m/%d}–{a_worst + pd.Timedelta(days=OUT_LEN - 1):%m/%d}）": CAP3 * (1 - win(a_worst)),
         "A：夏季歲修（07/01–08/14）": CAP3 * (1 - win(pd.Timestamp("2026-07-01"))),
         "B：全年滿載（+1,902）": 2 * CAP3 + 0 * stag,
         "B：春秋錯開各歲修 45 天（03/15–04/28、10/15–11/28）": 2 * CAP3 - CAP3 * stag,
         f"B：夏季單機歲修最差（{s_worst:%m/%d}–{s_worst + pd.Timedelta(days=OUT_LEN - 1):%m/%d}）": 2 * CAP3 - CAP3 * win(s_worst)}
ob = []
for k_, add in cases.items():
    rpa, ya = outage_run(add); rpp, yp = outage_run(add, T.pred)
    ob.append({"排程": k_, "歲修天數": int(((add < (2 * CAP3 if k_.startswith("B") else CAP3) - 1)).sum()), "平均備轉率%": rpa.mean(), "最低備轉率%": rpa.min(),
               "最低備轉日": f"{rpa.idxmin():%m/%d}", "夏季6–9月平均%": rpa[rpa.index.month.isin([6, 7, 8, 9])].mean(),
               "黃燈天數(實際尖峰)": ya, "黃燈天數(隔日預測尖峰)": yp})
OB = pd.DataFrame(ob).set_index("排程"); STAG = stag
print("表 8-6　代表性歲修排程比較（2026 年 333 天）")
display(OB.round(2))

# %% [說明]
# **解讀（表 8-5、8-6）**：
# - **2026 年的低備轉日不在盛夏**：基準情境的 12 個黃燈日是 01/04、01/10、01/22、02/08、02/10、03/01、03/15、05/03、05/10、06/07、06/08、06/21，全部在 1–6 月。2026 年 7–11 月各月最低備轉率是 10.2%、10.3%、14.2%、10.2%、10.3%，都在 10% 以上。原因是夏季淨尖峰供電能力也最高：7 月平均 46,760 MW，1、2 月只有 34,578、34,197 MW。
# - **情境 A**：289 個視窗的黃燈天數介於 **0–5 天**，其中 **121 個視窗（41.9%）仍維持 0 黃燈**：
#   - 開始日在 **06/22–10/16**（大修落在 6 月下旬到 11 月）：全部 0 黃燈。7、8、9 月開始的視窗，最低備轉率仍有 10.23%、10.19%、10.19%。
#   - 開始日在 **03/16–03/19**：0 黃燈（剛好避開 03/15 與 05/03）。
#   - 其他開始日（01/01–03/15、03/20–06/21）會讓 **1–5 天**黃燈重新出現；**最差是 01/01–02/14**，黃燈 5 天，最低 8.02%（01/04）。6 月開始的 30 個視窗中有 9 個為 0 黃燈，其餘因為涵蓋 06/07、06/08 或 06/21 而出現 1–3 天黃燈。
#   - 所以，**依 2026 年的供需型態，單機大修排在 7–8 月盛夏並不會產生黃燈**（例如 07/01–08/14 大修：最低 10.23%，實際 0 黃燈；但隔日預測尖峰下有 3 天預測黃燈）；風險反而在冬春的週末、連假與 6 月上中旬。這和「夏季最危險」的直覺不同。
# - **情境 B**：任一部機在任何 45 天單獨大修，**黃燈都是 0 天**，最低備轉率最低為 10.81%（等於情境 A 全年滿載的最低值）。
#   - **春秋錯開**（03/15–04/28、10/15–11/28，共 90 天只剩 1 部機）：平均備轉率 26.03%（全年滿載為 26.82%），最低 13.04%（03/15），實際尖峰與隔日預測尖峰下都是 0 黃燈，夏季 6–9 月平均維持 27.12%。
#   - **夏季單機大修最差**（06/01–07/15）：最低 10.81%（06/21），實際尖峰下 0 黃燈，但隔日預測尖峰下有 2 天預測黃燈。

# %% [程式]
fig, axes = plt.subplots(1, 3, figsize=(19, 5), gridspec_kw={"width_ratios": [0.9, 1.4, 1.4]})
ax = axes[0]; cfx = [1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7]
for nm, c in zip(names[1:], scol[1:]):
    for src, ls in [("實際尖峰", "-"), ("隔日預測尖峰", "--")]:
        load = T.peak_mw if src == "實際尖峰" else T.pred
        mins = [((T.supply_mw + SC[nm] * f - load) / load * 100).min() for f in cfx]
        ax.plot([f * 100 for f in cfx], mins, ls, marker="o", ms=3, color=c, label=f"{nm.split('：')[0]}（{src}）")
ax.axhline(10, color="#D9A400", ls=":", lw=1.3); ax.axvspan(80, 100, color="#2F9C95", alpha=.07)
ax.invert_xaxis(); ax.set_xlabel("容量因數／可用率（%）"); ax.set_ylabel("2026 年最低備轉容量率（%）"); ax.legend(fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2); ax.set_title("(a) 容量因數折扣下的最低備轉率")
ax = axes[1]
ax.step(OSC.index, OSC["A 黃燈天數"], where="post", color="#6BAED6", lw=2, label="情境 A：黃燈天數（左軸）")
ax.step(OSC.index, OSC["B 黃燈天數"], where="post", color="#08519C", lw=1.5, ls="--", label="情境 B（單機歲修）：黃燈天數（左軸）")
for t_ in base_yd: ax.axvline(t_, color="#F2C200", lw=.8, alpha=.7)
ax.set_ylabel("2026 年黃燈天數（<10%）"); ax.set_ylim(-0.3, max(OSC["A 黃燈天數"].max(), 1) + 1.5)
ax2 = ax.twinx(); ax2.plot(OSC.index, OSC["A 最低備轉率%"], color="#D7263D", lw=1, alpha=.8, label="情境 A：最低備轉率（右軸）")
ax2.plot(OSC.index, OSC["B 最低備轉率%"], color="#8F4556", lw=1, ls=":", label="情境 B：最低備轉率（右軸）"); ax2.axhline(10, color="#D9A400", ls=":", lw=1); ax2.set_ylabel("最低備轉率（%）")
h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax.legend(h1 + h2, l1 + l2, fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d")); ax.set_xlabel("45 天歲修視窗的開始日（黃色細線＝基準情境的 12 個黃燈日）")
ax.set_title("(b) 單機 45 天歲修視窗掃描（289 個起始日）")
ax = axes[2]
for k_, c, lw in [("基準：2026 實際（無核電，+0 MW）", "#9AA5B1", .8)]:
    ax.plot(T.index, RP[(k_, "實際尖峰")], color=c, lw=lw, label="基準（+0 MW）")
rp_full, _ = outage_run(2 * CAP3); rp_st, _ = outage_run(2 * CAP3 - CAP3 * STAG)
ax.plot(T.index, rp_full, color="#3182BD", lw=.8, alpha=.7, label="情境 B 全年滿載")
ax.plot(T.index, rp_st, color="#08519C", lw=1.1, label="情境 B 春秋錯開歲修")
for a_, b_ in [("2026-03-15", "2026-04-28"), ("2026-10-15", "2026-11-28")]: ax.axvspan(pd.Timestamp(a_), pd.Timestamp(b_), color="#F28C28", alpha=.12)
ax.axhline(10, color="#D9A400", ls="--", lw=1.2, label="黃燈門檻 10%"); ax.set_ylabel("備轉容量率（%）（實際尖峰）"); ax.legend(fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=2)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d")); ax.set_title("(c) 情境 B：春秋錯開歲修（橘底＝單機歲修期間）")
plt.suptitle("圖 24　核電可用率與 45 天歲修排程的敏感度（2026 年 333 天，實際尖峰為主）"); savefig("24_nuclear_outage_sensitivity")

# %% [說明]
# **解讀（圖 24）**：
# - (a) 實線（實際尖峰）中，情境 A 的最低備轉率在容量因數約 71% 處跨過 10% 門檻（臨界值 70.9%），B、C 在 70% 時仍遠高於 10%；虛線（隔日預測尖峰）受 07/11 颱風預測誤差影響，情境 A 全部低於 10%。
# - (b) 情境 A 的黃燈天數只在大修視窗涵蓋基準黃燈日（黃色細線）時上升；開始日在 06/22 之後全部為 0。情境 B 在所有視窗都是 0。
# - (c) 情境 B 春秋錯開大修時，大修期間（橘底）的備轉率少了 1 部機的貢獻，但仍全部高於 10%。
#
# **靜態滿載上界 vs 考量可用率／大修後的緩衝下界（實際尖峰，2026 年 333 天）**：
#
# | 情境 | 靜態滿載上界（100%） | 容量因數 80% | 45 天大修（最差排程） | 建議排程 |
# |---|---|---|---|---|
# | A（核三 1 部） | 最低 10.81%，黃燈 0 天 | 最低 10.25%，0 天 | 01/01–02/14：最低 8.02%，**5 天** | 06/22–10/16 開始：0 天 |
# | B（核三 2 部） | 最低 13.43%，0 天 | 最低 12.40%，0 天 | 任一單機：最低 10.81%，0 天 | 春秋錯開：最低 13.04%，0 天 |
# | C（核二＋核三） | 最低 18.75%，0 天 | 最低 16.66%，0 天 | （未模擬） | — |
#
# 情境 A 的「黃燈 0 天」只在滿載或大修排在下半年時成立；若大修落在冬春，黃燈會回到 1–5 天（基準 12 天）。情境 B 在本試算的所有可用率與單機大修排程下都維持 0 黃燈。
#
# ### 8.8 情境試算的假設與限制
#
# 1. **一階靜態供給增量**：假設核電機組回歸時，以固定的出力加入每日的淨尖峰供電能力，**其他機組的調度、歲修與新機組加入都維持 2026 年實際情況不變**。實務上臺電可能因此減少其他機組的併聯或調整歲修排程，所以實際的備轉率變化可能小於本試算。
# 2. **可用率與大修**：8.6 節以容量因數折扣、8.7 節以 45 天大修視窗做了敏感度分析，但只是**確定性**的情境：沒有模擬燃料週期末期的降載、非計畫跳機的隨機性，也沒有模擬核電大修期間其他機組的調度調整。容量依據為臺電公布的裝置容量（核三 951 MW、核二 985 MW）；核三 2 號機 2025 年尖峰時刻實際平均出力為 941.9 MW。
# 3. **大修結論只適用 2026 年的供需型態**：「單機大修排在 7–8 月不會產生黃燈」是因為 2026 年夏季淨尖峰供電能力最高，低備轉日集中在冬春的週末與連假。其他年份的機組歲修與新機組加入不同，結論不能直接外推。
# 4. **未納入的因素**：輸電限制（例如南北電力潮流）、重啟成本、核廢料處理，以及法規與安全審查的時程。依核安會資料，核三廠再運轉計畫已於 2026/09/24 核定，後續仍有執行結果報告與安全技術報告等審查程序（[核安會](https://www.nusc.gov.tw/newsdetail/headline/7675.html)）。因此本試算**不代表任何機組會在特定時間回歸**。
# 5. **負載不變假設**：假設核電回歸不改變用電需求。
# 6. **預測面**：隔日預警使用的是模型預測值，「明日淨尖峰供電能力」則用事後實際值代替前一天的預估值（屬於半事後驗證，實際上線的表現可能較差）。低備轉日只有 12 天，召回率與精確率的估計不穩定。
# 7. **群 0 的範圍**：k-means 分群只用到 2026/10/31，2026 年 11 月的日子沒有群別。
#
# 最後把預測結果、迴歸總表、分群結果、特徵表、氣溫對照實驗與核電情境試算（含可用率與大修掃描）結果輸出到 `data/`。

# %% [程式]
P.round(1).to_csv(f"{DATA}/test_predictions_2026.csv", encoding="utf-8-sig")
R.round(4).to_csv(f"{DATA}/regression_results.csv", encoding="utf-8-sig")
DF[KM_COLS + ["day_type", "cluster"]].to_csv(f"{DATA}/kmeans_clusters.csv", encoding="utf-8-sig")
F.to_csv(f"{DATA}/features.csv", encoding="utf-8-sig")
NS.round(3).to_csv(f"{DATA}/nuclear_scenarios.csv", encoding="utf-8-sig")
ALT.round(4).to_csv(f"{DATA}/nuclear_alert_results.csv", encoding="utf-8-sig")
wx_out = pd.DataFrame({f"{m}｜{en}": v for (m, en), v in PX.items()}); wx_out.insert(0, "實際", tex.y)
wx_out.round(1).to_csv(f"{DATA}/weather_test_predictions_2026.csv", encoding="utf-8-sig")
RX.round(4).to_csv(f"{DATA}/weather_experiment_results.csv", encoding="utf-8-sig")
TX.round(5).to_csv(f"{DATA}/weather_significance_tests.csv", encoding="utf-8-sig")
CFD.round(3).to_csv(f"{DATA}/nuclear_capacity_factor.csv", encoding="utf-8-sig", index=False)
OSC.round(3).to_csv(f"{DATA}/nuclear_outage_scan.csv", encoding="utf-8-sig")
OB.round(3).to_csv(f"{DATA}/nuclear_outage_cases.csv", encoding="utf-8-sig")
print("已輸出：", ["test_predictions_2026.csv", "regression_results.csv", "kmeans_clusters.csv", "features.csv", "nuclear_scenarios.csv", "nuclear_alert_results.csv",
               "weather_test_predictions_2026.csv", "weather_experiment_results.csv", "weather_significance_tests.csv",
               "nuclear_capacity_factor.csv", "nuclear_outage_scan.csv", "nuclear_outage_cases.csv"])

# %% [說明]
# ## 9. 結論、限制與實際應用
#
# ### 9.1 結論
#
# 1. **資料**：臺電 #19995 開放資料和原 repo 的月報抄錄逐日比對，差異都在 ±0.5 MW 以內，證明兩者同口徑。因此可以把原專案的 4 個月延伸到 2025/01–2026/11 共 698 天，涵蓋兩個夏季和兩次春節。
# 2. **迴歸**：在 2026/01–11 的 333 天測試集上，**Ridge（逐日擴展重訓）的 MAE 是 739 MW、MAPE 2.20%、R² 0.940**，比前一日基準（1,698 MW）少 56% 的誤差，比原 repo 的 28 日滾動線性（1,129 MW）少 35%。KNN 迴歸（標準化、K=7）的 MAE 為 785 MW，表現接近。在原 repo 的同一段 61 天上，本專題的 KNN 和 Ridge 是 797／818 MW，repo 方法是 1,335 MW。改善主要來自更長的訓練期，以及「最近同日型尖峰」和國定假日等日曆特徵。
# 3. **KNN 分類**：預測明日負載等級（高／中／低）的準確率為 **85.0%**（macro-F1 0.848），比沿用前一日或上週同日的等級高 12–16 個百分點，錯誤只發生在相鄰等級。只看當日數字判斷上班日／放假日的準確率為 **96.1%**。
# 4. **k-means**：用 Elbow 和輪廓係數選出 k=4，分成**夏季上班日高峰型、冷季上班日型、高備轉日間尖峰型、放假日夜尖峰型**。其中「放假日的備轉率反而最低」這個發現，和太陽能讓尖峰移到夜間有關。
# 5. **特徵縮放**：KNN 迴歸在縮放後 MAE 改善 12%（892 → 785 MW）；上班/放假分類的準確率從 78.0% 提高到 96.1%；k-means 不縮放時，100% 的變異都來自尖峰負載。但如果把 14 個 0/1 旗標全部標準化後丟進 KNN，結果反而變差，所以**縮放要和特徵選擇一起設計**。
# 6. **核電回歸情境試算**（第 8 節，一階靜態假設）：資料顯示核三 2 號機在 2025/01/01–05/17 尖峰時刻平均出力 941.9 MW，2025/05/18 之後全部為 0。在 2026 年 333 天中：
#    - 基準情境（無核電）平均備轉率 21.11%，最低 8.01%，有 12 天黃燈。
#    - 情境 A（核三 1 部機，+951 MW）：平均 23.97%，最低 10.81%，黃燈 0 天。
#    - 情境 B（核三 2 部機，+1,902 MW）：平均 26.82%，最低 13.43%。
#    - 情境 C（核二＋核三，+3,872 MW）：平均 32.75%，最低 18.75%。
#    - 備轉率原本較低的「放假日夜尖峰型」（群 0）改善幅度最大：分別 +3.23、+6.46、+13.15 個百分點。
# 7. **隔日低備轉預警**：用隔日預測尖峰搭配明日供電能力，以 10% 為門檻時，準確率 0.949，但召回率只有 0.25（12 天中抓到 3 天），精確率 0.27。仍優於「沿用前一日備轉率」（召回率 0.083）。漏報多發生在模型低估尖峰的放假日。情境 A 之後實際已無低備轉日，只剩 2 天誤報。
# 8. **氣溫對照實驗**（7.5 節，Open-Meteo 三都日氣溫，CDD 門檻 24°C 由 2025 年 CV 選出）：
#    - **W1（+今日已知氣溫，實務可用）沒有改善**：Ridge 逐日重訓 MAE 739.1 → 763.8 MW（Bootstrap p = 0.2595，不顯著）；線性迴歸 753.0 → 823.2 MW（顯著變差）；KNN 784.7 → 868.0 MW。
#    - **W2（+明日實際氣溫，完美預報上限）**：Ridge 逐日重訓 MAE **600.6 MW（−18.7%）**、RMSE 795.9 MW、R² 0.963、MAPE 1.80%，平均改善 138.5 MW（95% CI [60.2, 223.0]，Bootstrap p = 0.0020、DM p < 0.0001），**統計顯著**。線性迴歸（685.9 MW）與 KNN（766.9 MW）的改善不顯著。
#    - 颱風日（10/23、7/11、7/12）加入明日氣溫後誤差仍有 1,932–4,217 MW，停班停課才是主因。
# 9. **核電可用率與大修敏感度**（8.6–8.7 節）：
#    - 容量因數 100% → 80%：情境 A 最低備轉率 10.81% → 10.25%、B 13.43% → 12.40%、C 18.75% → 16.66%，實際尖峰下黃燈都維持 0 天。讓 2026 年每天備轉率 ≥10% 的最小增量為 674.6 MW，相當於情境 A 的臨界容量因數 70.9%。
#    - 情境 A 單機 45 天大修：289 個排程中 121 個（41.9%）維持 0 黃燈，開始日在 06/22–10/16 時全部 0 黃燈；排在 01/01–02/14 最差，黃燈 5 天、最低 8.02%。2026 年的低備轉日集中在冬春週末與連假，不在盛夏。
#    - 情境 B：任一單機 45 天大修都維持 0 黃燈（最低 10.81%）；春秋錯開大修（03/15–04/28、10/15–11/28）平均 26.03%、最低 13.04%。
#
# ### 9.2 限制
#
# - **氣溫只做到「完美預報上限」**：7.5 節加入 Open-Meteo 再分析網格氣溫（不是氣象署測站觀測）。可實務使用的「今日氣溫」（W1）沒有改善；有顯著改善的 W2 用的是明日的事後觀測值，屬於預報零誤差的理論上限。實際上線需要中央氣象署的歷史隔日預報資料重新驗證，本專題沒有取得，因此主要模型仍是無氣溫版本。三都等權平均也沒有依各區用電量加權。誤差最大的日子都是颱風停班停課（2025/07/07 丹娜絲、2026/07/11 巴威、2026/10/23 薔琵）。停班停課通常在前一晚 20:00 宣布，實務上可以當成特徵，但本期間只有 3–4 次，樣本太少，沒有放進模型；7.5.2 節也顯示，即使有完美的氣溫資訊，颱風日的誤差仍有 1,932–4,217 MW。
# - **國定假日樣本少**：測試期只有一天的單日國定假日，誤差是 5.1%；連假雖然有 32 天，但只有 8 次連假，每次的型態也不太一樣。
# - **資料口徑**：每日工業／民生用電是用月比例拆分的估計值，不是逐日實測，因此不能用來分析「民生 vs 工業」的逐日變化。#19995 只保留「上一年度＋今年度」的資料，舊年度需要另外取得；Internet Archive 的舊檔有 7 個月缺口。
# - **與原 repo 的比較**：原 repo README 的 1,012 MW 是用 24TW 整點代理資料得到的成績，和瞬時尖峰的口徑不同，不能拿來和本專題的數字比較。本專題重現並比較的，只有 repo 的官方 61 日回測。
# - **回測不等於上線**：這是用歷史資料做的回放。實際上線時，前一天的確認實績可能延遲公布，臺電 #19995 也是每月才更新一次。
# - KNN 無法外推到訓練期沒見過的負載高度。k-means 的輪廓係數約 0.35，群的界線並不清楚，k 的選擇有一定的主觀性。
# - **核電情境試算的限制**（詳見 8.8 節）：這是一階靜態的供給增量試算，假設其他機組調度不變。8.6–8.7 節已用容量因數折扣與 45 天大修視窗做確定性的敏感度分析，區分「靜態滿載上界」與「考量可用率／大修後的緩衝下界」，但沒有模擬非計畫跳機的隨機性、燃料週期末期降載，也沒有納入輸電限制、重啟成本、核廢料，以及法規與安全審查時程；大修掃描的結論只適用 2026 年的供需型態。結果只能解讀為「在其他條件不變下，供電能力增加對備轉率的算術影響」，不能當作核電回歸的實際效果或時程預測。
#
# ### 9.3 實際應用
#
# | 應用 | 使用的模型 | 做法 |
# |---|---|---|
# | **備轉容量調度** | 迴歸（Ridge／KNN） | 前一天預測明天的尖峰，加上約 2 倍 MAE（約 1,500 MW）作為安全邊際，決定要預先併聯多少機組。如果「淨尖峰供電能力 − 預測尖峰」的備轉率低於 10%，就提前安排加開機組或延後歲修。 |
# | **需量反應預警** | KNN 分類（高負載日） | 預測為「高」等級（尖峰 > 35,137 MW）時，提前一天通知參與需量反應的用戶，請他們在尖峰時段降載。這類用戶通常需要前一天收到通知。 |
# | **企業節電排程** | 迴歸＋分類 | 工廠可以把高耗電製程（如空壓、冰水主機蓄冷）排到預測的低負載日或離峰時段，配合時間電價降低電費。 |
# | **夜尖峰／低備轉監測** | k-means 群別 | 屬於「放假日夜尖峰型」的日子（週日、連假）備轉率最低，日落後又沒有太陽能。可以據此規劃儲能放電與燃氣機組待命。 |
# | **隔日低備轉預警** | 迴歸（Ridge 逐日重訓）＋備轉率計算 | 前一天用預測尖峰和隔日供電能力估算明日備轉率。以 10% 為門檻時召回率偏低（0.25），可改用較高的預警門檻（例如 12%，召回率 0.58），代價是誤報增加。也可以把預測誤差的分布納入，改用「備轉率低於 10% 的機率」來預警。 |
# | **供電餘裕情境評估** | 情境試算（第 8 節） | 用同一套方法，把「增加的供電能力」換成其他電源（例如新燃氣機組、儲能），評估不同供給方案下的備轉率與燈號天數，作為規劃參考。本試算顯示，在其他條件不變的假設下，2026 年增加約 700 MW 即可讓實際最低備轉率達到 10%。 |
# | **核電大修排程評估** | 情境試算＋大修視窗掃描（8.7 節） | 用同樣的滑動視窗方法，找出「大修期間不會造成黃燈」的時段。依 2026 年資料，單機大修開始日在 06/22–10/16 時全部 0 黃燈，冬春則會讓黃燈回到 1–5 天。 |
# | **加入氣象預報** | Ridge 逐日重訓＋明日氣溫（7.5 節） | 把中央氣象署前一天發布的隔日最高溫接到 `tmax_tw_t1`、`cdd_tw_t1`，理論上限可把 MAE 從 739 MW 降到 601 MW；實際改善需用歷史預報資料驗證。 |
# | **資料品質檢查** | 上班/放假 KNN 分類 | 如果某個上班日被模型判成「放假型」（例如 2026/10/23），就可以自動標記為颱風或停電等特殊事件，再交給人工確認。 |
#
# ### 9.4 資料來源
#
# - 台灣電力公司〈台灣電力公司過去電力供需資訊〉，政府資料開放平臺 <https://data.gov.tw/dataset/19995>；CSV：<https://service.taipower.com.tw/data/opendata/apply/file/d006005/001.csv>（2025/01/01–2026/11/29，698 筆，2026/12/12 下載）
# - Internet Archive 保存的舊版同一檔（2024/07/03 擷取，2023/01–2024/05，僅作參考）：<https://web.archive.org/web/20240703105510/https://service.taipower.com.tw/data/opendata/apply/file/d006005/001.csv>
# - 行政院人事行政總處〈中華民國政府行政機關辦公日曆表〉114 年（1141020 更新）、115 年：<https://data.gov.tw/dataset/14718>
# - 原專案：<https://github.com/ymhs0208/Taiwan-Next-Day-Peak-Forecast>（`data/official_2025_aug_nov.csv`、`data/official_check.csv`、`validate.py`、`forecast.py`、`results/validation.json`）；月報來源見其 `data/sources.md`（臺電 114 年 8–11 月簡明月報表 3-2）
# - 颱風停班停課：中央社 <https://www.cna.com.tw/news/ahel/202507065002.aspx>（丹娜絲 2025/07/07）、<https://www.cna.com.tw/news/ahel/202607115001.aspx>（巴威 2026/07/11）、<https://www.cna.com.tw/news/ahel/202610235002.aspx>（薔琵 2026/10/23）
# - Open-Meteo Historical Weather API <https://archive-api.open-meteo.com/v1/archive>（台北 25.0330, 121.5654；台中 24.1477, 120.6736；高雄 22.6273, 120.3014；`temperature_2m_max／mean／min`，2025/01/01–2026/11/29，時區 Asia/Taipei，2026/12/17 下載；原始 JSON 與下載網址見 `原始資料/openmeteo_*.json`、`原始資料/openmeteo_download_log.json`；資料授權 CC BY 4.0，<https://open-meteo.com/>）
# - 臺電〈核能營運現況與績效－核電廠簡介〉（各核電機組裝置容量）：<https://www.taipower.com.tw/2289/2363/2380/2382/simpleList>
# - 核三 2 號機停機：核安會 <https://www.nusc.gov.tw/newsdetail/headline/7370.html>、中央社 <https://www.cna.com.tw/news/afe/202505170226.aspx>；核三廠再運轉計畫審查：核安會 <https://www.nusc.gov.tw/newsdetail/headline/7675.html>
# - 授權：政府資料開放授權條款第 1 版
