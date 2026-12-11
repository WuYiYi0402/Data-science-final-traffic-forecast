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
| `slides/` | 簡報：`臺鐵車站人數預測.html`（瀏覽器開，← → 換頁）、`臺鐵車站人數預測.pptx`（匯入 Canva 可編輯） |
| `report/` | Word 書面報告 |
| `app/` | 應用小工具：`春節疏運小工具.html`（雙擊用瀏覽器開；春節要不要加開班次、臺中各站哪天哪個時段最需要接駁） |
| `繳交_臺鐵車站人數預測與分群/` | 繳交用的一包資料夾：01 書面報告、02 簡報、03 原始程式碼、04 應用小工具（由第 14 步產生） |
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
| 6b | `python src/model_compare.py` | 5 種迴歸模型比較（線性、Ridge、KNN、隨機森林、梯度提升），選 Ridge 的依據 |
| 7 | `python src/model_knn.py` | KNN：預測臺中各站下個月是旺月／平月／淡月，附混淆矩陣 |
| 8 | `python src/model_kmeans.py` | k-means：全國 172 站分成 4 種車站類型，附手肘法、輪廓係數、地圖 |
| 9 | `python src/holiday_forecast.py` | 連假預測：113→114、114→115 所有連續假期回測，115→116 春節預測（圖與表在 `outputs/`） |
| 10 | `python src/make_report.py` | 產生 Word 書面報告 `report/臺鐵車站人數預測與分群_期末報告.docx` |
| 11 | `python src/make_pptx.py` | 產生可匯入 Canva 的 PPTX 簡報（14 頁、照 KDD 五步驟、附講稿）；圖要先複製到 `slides/assets/` |
| 12 | `python src/download_timetable.py` | 下載臺鐵時刻表（116 春節前後＋一般日）到 `data/raw/臺鐵時刻表_116春節/`；網站只放約 60 天內的檔案 |
| 13 | `python src/make_app.py` | 產生應用小工具 `app/春節疏運小工具.html`（資料由 `src/app_data.py` 準備） |
| 14 | `python src/make_package.py` | 整理成可獨立繳交的資料夾 `繳交_臺鐵車站人數預測與分群/`（報告、簡報、程式、小工具） |

## 目前結果（測試期 2024/1～2026/11，詳見 `outputs/tables/`）

| 方法 | 結果 | 對照基準 |
|---|---|---|
| Ridge 迴歸（脊迴歸） | MAPE 8.1%、MAE 每站每月差約 5,650 人；23 站中 18 站比基準準 | 跟去年同月一樣：MAPE 9.0%、MAE 7,540 人 |
| KNN（k=5，旺／平／淡月） | 正確率 59%、macro-F1 0.58 | 和去年同月同一類：62%、0.63（**測試期基準比較好**；驗證期 KNN 0.58 勝基準 0.52） |
| k-means（k=4） | 通勤站 86、假日／返鄉站 46、大型轉運站 34、活動尖峰站 6 | 輪廓係數 0.32（k=2～4 差不多，依手肘選 4） |


## 資料注意事項（詳見 `data/processed/tra_daily_檢查報告.txt`）

- 原始檔有四種格式：2005～2019/4/22（舊站碼＋站名）、2019/4/23～2024、2025、2026（JSON）。
- 2019/4/22 以前的站碼是另一套編號，用**站名**對應到現在的 4 碼站碼；對不到的 12 個站名都是已裁撤的站（共 10,013 列，約 0.6%）。
- 56 列人數是負數（不可能），改成缺值。
- 2026/12 只有 1 天資料，做月資料時要排除。
- 建模設定（`src/common.py`）：2014～2023 訓練、2024～2026/11 測試，依時間切分；特徵只用「這個月開始前就知道」的資訊，**不用同月出站人數**（和進站幾乎一樣，等於偷看答案）。
- 2018/10 新開的五權、精武、松竹、栗林、頭家厝，開站後第一年沒有「去年同月」，那 13 個月不進模型。

## 資料來源

- 國營臺灣鐵路公司，臺鐵每日各站點進出站人數，政府資料開放平臺 https://data.gov.tw/dataset/8792
- 國營臺灣鐵路公司，臺鐵車站基本資料集，政府資料開放平臺 https://data.gov.tw/dataset/33425
