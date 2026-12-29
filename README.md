# 臺鐵車站人數預測與分群（資料科學期末報告・主題二）

用國營臺灣鐵路公司「每日各站點進出站人數」（2005/1/1～2026/12/1），
以**迴歸、KNN、k-means** 預測車站人潮、分出車站類型，並延伸到連假預測（113→114、114→115、115→116 春節）與「116 年春節疏運小工具」。
做法仿照主題一（國道每月交通量預測）：原始檔只讀不改、每一步都有檢查報告、依時間切分、縮放只用訓練資料。

## 資料夾內容

| 位置 | 內容 |
|---|---|
| `data/raw/臺鐵每日各站進出站人數/` | 原始檔（2 個 zip＋2026 年 JSON）與 `來源說明.md` |
| `data/raw/臺鐵車站基本資料/` | 車站代碼、站名、地址、經緯度（JSON）與 `來源說明.md` |
| `data/raw/holidays/` | 人事總處辦公日曆表（從主題一複製，來源見 `來源說明.md`） |
| `data/processed/` | `tra_daily.csv.gz`（一天一站一列）、`stations.csv`、檢查報告 |
| `outputs/figures/` | 圖表 |
| `slides/` | 簡報：`臺鐵車站人數預測.html`（瀏覽器開，← → 換頁）、`FinalProject_第六組_簡報.pptx`（匯入 Canva 可編輯） |
| `report/` | Word 書面報告：`FinalProject_第六組_報告書.docx` 是繳交用的最終版（臺鐵＋臺電）；另一份是臺鐵單獨版的舊稿 |
| `app/` | 應用小工具：`春節疏運小工具.html`（雙擊用瀏覽器開；春節要不要加開班次、臺中各站哪天哪個時段最需要接駁） |
| `繳交_FinalProject_第六組/` | 繳交用：`臺鐵/`、`臺電/`（各有一個可執行的 `.py`＋原始資料，以及同內容的 zip）、簡報、報告書（由第 14 步產生） |
| `src/` | 程式（每支開頭都有中文說明） |

## 怎麼執行

```bash
pip install -r requirements.txt
```

| 順序 | 指令 | 做什麼 |
|---|---|---|
| 0 | `python src/download_tra.py` | 從 data.gov.tw 查目前的下載網址並下載原始檔（已附，可略過） |
| 1 | `python src/build_tra_daily.py` | 四種格式合併成 `tra_daily.csv.gz`，做資料檢查 |
| 2 | `python src/eda_overview.py` | 總覽圖：長期趨勢、臺中各站週末÷平日 |
| 3 | `python src/build_holidays.py` | 人事總處辦公日曆表（103～116 年）→ 每日／每月假日資料（從主題一複製） |
| 4 | `python src/build_monthly.py` | 每日資料加總成「一站一個月一列」`tra_monthly.csv` |
| 5 | `python src/build_features.py` | 建模特徵表：臺中站×月 `features_taichung.csv`、全國車站 `station_profile.csv` |
| 6 | `python src/model_regression.py` | 迴歸：預測臺中各站下個月進站人數，和「去年同月」「上個月」比較 |
| 6b | `python src/model_compare.py` | 5 種迴歸模型比較（線性、脊迴歸、KNN、隨機森林、梯度提升），選脊迴歸的依據 |
| 6c | `python src/extra_figures.py` | 相關分析表（皮爾森 r、R²、正負與強弱、原因）、前處理前後表與分布圖（標準化 Z-score、正規化 Min-Max）、相關係數熱力圖、特徵縮放比較、殘差圖；線性迴歸 vs 脊迴歸係數穩定度表 |
| 7 | `python src/model_knn.py` | KNN：預測臺中各站下個月是旺月／平月／淡月，附混淆矩陣 |
| 8 | `python src/model_kmeans.py` | k-means：全國 172 站分成 4 種車站類型，附手肘法、輪廓係數、地圖 |
| 9 | `python src/holiday_forecast.py` | 連假預測：113→114、114→115 所有連續假期回測，115→116 春節預測（圖與表在 `outputs/`） |
| 10 | `python src/make_report.py` | 產生臺鐵單獨版報告 `report/臺鐵車站人數預測與分群_期末報告.docx`（最終版是在合併檔上修排版，不由這支程式產生） |
| 11 | `python src/talk_script.py` | 產生兩個主題的計時講稿 `slides/講稿_8分鐘.md`（講稿文字只在這支程式裡改） |
| 11b | `python src/power_slides.py` | 把主題二寫進網頁簡報：第 14 頁開場＋組員 `power-peak-ml-v2` 簡報原稿 9 頁（不放原稿封面，內容不動，排版由 `src/fix_power_layout.py` 微調） |
| 11b′ | `python src/make_runner.py` | 畫簡報底部的臺鐵新自強；進度位置在 `src/runner.py`。電寶與臺電標誌為台灣電力公司所有，臺鐵標誌為國營臺灣鐵路公司所有，僅用於標示主題 |
| 11c | `python src/make_pptx.py` | 產生可匯入 Canva 的 PPTX 簡報（23 頁：共用封面、臺鐵、臺電，分工表放在各主題開場，照 KDD 五步驟，備忘稿＝8 分鐘講稿）；圖要先複製到 `slides/assets/` |
| 12 | `python src/download_timetable.py` | 下載臺鐵時刻表（116 春節前後＋一般日）到 `data/raw/臺鐵時刻表_116春節/`；網站只放約 60 天內的檔案 |
| 13 | `python src/make_app.py` | 產生應用小工具 `app/春節疏運小工具.html`（資料由 `src/app_data.py` 準備） |
| 14 | `python src/make_package.py` | 整理繳交資料夾 `繳交_FinalProject_第六組/`：把臺鐵程式合併成一個 `.py`（`make_single_tra.py`）、把組員的 Jupyter 筆記本轉成一個 `.py`（`make_single_tpc.py`，需先把組員的 GitHub 專案下載到旁邊的資料夾），再各壓成 zip |

## 目前結果（測試期 2024/1～2026/11，詳見 `outputs/tables/`）

| 方法 | 結果 | 對照基準 |
|---|---|---|
| 脊迴歸 | MAPE 8.1%、MAE 每站每月差約 5,650 人；23 站中 18 站比基準準 | 跟去年同月一樣：MAPE 9.0%、MAE 7,540 人 |
| KNN（k=5，旺／平／淡月） | 正確率 59%、macro-F1 0.58 | 和去年同月同一類：62%、0.63（**測試期基準比較好**；驗證期 KNN 0.58 勝基準 0.52） |
| k-means（k=4） | 通勤站 86、假日／返鄉站 46、大型轉運站 34、活動尖峰站 6 | 輪廓係數 0.32（k=2～4 差不多，依手肘選 4） |
| 5 種迴歸模型比較（選脊迴歸的依據） | 驗證期 MAPE：脊迴歸 14.7% 最低；隨機森林訓練 5.9% → 驗證 15.9%（背答案） | 跟去年同月一樣：驗證期 23.9% |
| 116 春節加開班次（粗估） | 約 190 班（範圍 50～330），照 115 年加開比例換算 | 回測 115 年多估 24～34%，只當量級參考 |


## 資料注意事項（詳見 `data/processed/tra_daily_檢查報告.txt`）

- 原始檔有四種格式：2005～2019/4/22（舊站碼＋站名）、2019/4/23～2024、2025、2026（JSON）。
- 2019/4/22 以前的站碼是另一套編號，用**站名**對應到現在的 4 碼站碼；對不到的 12 個站名在現在的車站名單裡沒有，所以不用（共 10,013 列，約 0.6%）。
- 56 列人數是負數（不可能），改成缺值。
- 2026/12 只有 1 天資料，做月資料時要排除。
- 建模設定（`src/common.py`）：2015～2023 訓練（2014 缺前一年的辦公日曆，不進模型）、2024～2026/11 測試，依時間切分；特徵只用「這個月開始前就知道」的資訊，**不用同月出站人數**（和進站幾乎一樣，等於偷看答案）。
- 2018/10 新開的五權、精武、松竹、栗林、頭家厝，開站後第一年沒有「去年同月」，那 13 個月不進模型。

## 資料來源

- 國營臺灣鐵路公司，臺鐵每日各站點進出站人數，政府資料開放平臺 https://data.gov.tw/dataset/8792
- 國營臺灣鐵路公司，臺鐵車站基本資料集，政府資料開放平臺 https://data.gov.tw/dataset/33425
