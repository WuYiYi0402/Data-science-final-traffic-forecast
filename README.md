# 國道每月交通量預測（資料科學期末報告）

用交通部高速公路局 ETC 電子收費統計（民國 103～114 年，共 144 個月），
以**迴歸、KNN、k-means** 預測與分析每月國道「延車公里」。

## 春節分時車流資料（2022～2026）

新增的[春節分時車流資料](春節分時車流資料_2022-2026/資料說明.md)整理了 2022～2026 年春節期間高公局每 5 分鐘的門架資料，另提供每小時彙整和夜間暫停收費政策。

- [Excel 易讀版](春節分時車流資料_2022-2026/春節每小時車流_易讀版.xlsx)：每個日期、每個小時一列，並列南向及北向小客車車次；涵蓋國道 1 號基隆端附近兩座門架。下載後用 Excel 開啟。
- [每年完整小時 CSV](春節分時車流資料_2022-2026/每年小時資料_CSV/)：包含各門架、方向和車種；每年分檔以便用 Excel 開啟。
- [夜間暫停收費政策](春節分時車流資料_2022-2026/春節夜間暫停收費政策.csv)：逐日列出各年春節 0～5 時是否有暫停收費，並附高公局公告。
- [五分鐘原始資料](春節分時車流資料_2022-2026/原始資料_M03A/)及[完整性清單](春節分時車流資料_2022-2026/下載與完整性清單.csv)：保留 44 天原始日包、來源與檔案檢查結果。

這些是歷史資料，尚未建立每小時塞車或旅行時間預測。門架通行車次不能直接相加為不重複車輛數；夜間優惠應以當年正式公告為準。

## 資料夾內容

| 位置 | 內容 |
|---|---|
| `report/` | Word 書面報告 |
| `slides/` | 簡報：`.pptx`（可匯入 Canva 編輯，每頁附講稿）、`.html`（瀏覽器播放）、`assets/`（簡報用圖） |
| `src/` | 全部原始程式碼（每支程式開頭都有中文說明） |
| `data/processed/` | 整理好的資料：`monthly.csv`（一個月一列）、`features.csv`（建模用特徵）與檢查報告 |
| `data/raw/holidays/` | 人事總處辦公日曆表原檔（103～116 年）與 `來源說明.md` |
| `data/raw/百萬車公里統計_每日/` | 高公局每日百萬車公里統計原檔（101～115 年）與 `來源說明.md` |
| `app/` | 應用 demo：`春節避塞小工具.html`（瀏覽器直接開；簡報用的截圖是 `outputs/figures/app_screenshot.png`） |
| `outputs/figures/` | 所有圖表 |
| `outputs/tables/` | 所有模型成績、預測值、分群結果（CSV） |

| `data/raw/103-114年電子收費公務統計報表（含通行費收入）/` | 高公局原始月報表（約 186 MB，只讀不改） |
| `繳交_國道每月交通量預測/` | 要交給老師的整理版（報告、簡報、程式、小工具）。**改程式請改上面的 `src/`**，這裡只是複製過去的成品 |

## 組員第一次使用

```bash
git clone https://github.com/WuYiYi0402/Data-science-final-traffic-forecast.git
cd Data-science-final-traffic-forecast
python3 -m venv .venv
source .venv/bin/activate        # Windows：.venv\Scripts\activate
pip install -r requirements.txt
```

不想裝 Python 的話，直接打開 `report/`（Word 報告）、`slides/`（簡報）、`app/春節避塞小工具.html` 就能看成果。

## 怎麼執行

```bash
pip install -r requirements.txt
```

在這個資料夾裡依序執行：

| 順序 | 指令 | 做什麼 |
|---|---|---|
| 1 | `python src/build_monthly.py` | 讀 144 份月報表 → `monthly.csv`（需要高公局原始報表） |
| 2 | `python src/build_holidays.py` | 讀辦公日曆表 → 每月放假天數、春節 |
| 3 | `python src/build_features.py` | 合併資料、做落後值與疫情特徵、切分訓練／測試 |
| 4 | `python src/eda_plots.py` | 趨勢圖、年×月熱力圖、相關係數、縮放前後圖 |
| 5 | `python src/model_regression.py` | 線性迴歸 vs. 基準（去年同月） |
| 6 | `python src/model_compare.py` | 5 種模型 × 2 種做法，用時間序列交叉驗證挑模型 |
| 7 | `python src/model_knn.py` | KNN 分類高、中、低車流 |
| 8 | `python src/model_kmeans.py` | k-means 月份分群 |
| 9 | `python src/download_mvk_daily.py` | 下載高公局每日百萬車公里統計（101～115 年，需要網路；已附下載好的檔案） |
| 10 | `python src/build_daily_mvk.py` | 整理成一天一列 `daily_mvk.csv`，並和月報表核對 |
| 11 | `python src/spring_forecast.py` | 春節連假預測：回測 114、115 年，預測 116 年 |
| 12 | `python src/make_app.py` | 產生「116 年春節避塞小工具」網頁 `app/春節避塞小工具.html` |
| 13 | `python src/make_pptx.py`、`python src/make_report.py` | 產生簡報 PPTX 與 Word 報告 |

共用設定（目標欄位、特徵、切分年份、疫情期間、畫圖設定）都在 `src/common.py`。

## 重點做法

- **預測目標**：當月延車公里總計（報表 252201050／20623-01-05）。
- **不偷看答案**：只用當月開始前就知道的資訊（年、月、天數、放假天數、春節、上個月、去年同月、三級警戒天數），同月的輛次、通行費不當特徵。
- **依時間切分**：104～112 年訓練、113～114 年測試，不隨機打散。
- **特徵縮放**：StandardScaler 包在 Pipeline 裡，只用訓練資料 fit。
- **挑模型**：時間序列交叉驗證（輪流驗證 108～112 年），不看測試成績挑模型。

## 主要結果（測試期 113～114 年）

- Ridge 迴歸：MAPE 1.89%、MAE 0.51 億車公里，比「直接用去年同月」少 32% 誤差。
- KNN（和過去 12 個月平均比）：macro-F1 0.48，基準 0.36。
- k-means：k = 2，兩群主要反映大型車比例逐年下降。
- 春節連假（倍數法，用高公局每日資料）：114 年春節準確率 94.6%、115 年 98.1%；
  預測 116 年春節（2027/2/4～2/10，7 天）約 8.04 億車公里（7.75～8.32 億）。

## 資料來源

- 交通部高速公路局，電子收費公務統計報表（含通行費收入），民國 103～114 年。
- 行政院人事行政總處，政府行政機關辦公日曆表（詳見 `data/raw/holidays/來源說明.md`）。
- 交通部高速公路局，百萬車公里統計（每日），民國 101～115 年。
- 衛生福利部新聞稿：https://mohw.gov.tw/cp-5016-60820-1.html 、https://mohw.gov.tw/cp-5018-62355-1.html
