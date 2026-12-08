"""
步驟 0（選用）：下載高公局「百萬車公里統計」每日資料（101～115 年；101、102 年只用來算「春節前 12 個月」的特徵，每月一個 CSV）

來源：交通部高速公路局 > 交通量 > 百萬車公里統計
  https://www.freeway.gov.tw/Publish.aspx?cnid=1656
每年一個網頁，網頁裡有 1～12 月的 CSV 連結；檔名每年都不太一樣，所以從網頁抓連結，不自己猜檔名。
下載到 data/raw/百萬車公里統計_每日/<民國年>/<民國年>年<月>月.csv（已存在就跳過）。

執行方式：.venv/bin/python src/download_mvk_daily.py
"""
import re
import subprocess
import time
import urllib.parse

from common import PROJECT

BASE = "https://www.freeway.gov.tw"
# 每個年度的網頁編號（從 cnid=1656 主頁的「年度」連結取得）
YEAR_PAGES = {101: 12575, 102: 12570, 103: 12569, 104: 12568, 105: 12564, 106: 12563, 107: 12562, 108: 12249, 109: 16510,
              110: 22027, 111: 26767, 112: 31499, 113: 35224, 114: 39404, 115: 42909}
OUT = PROJECT / "data" / "raw" / "百萬車公里統計_每日"


def get(url):
    """用系統內建的 curl 下載（macOS 的 Python 有時缺憑證，curl 用系統憑證比較穩）。"""
    return subprocess.run(["curl", "-sSfL", "--max-time", "60", url], check=True, capture_output=True).stdout


def main():
    for year, page in YEAR_PAGES.items():
        html = get(f"{BASE}/Publish.aspx?cnid=1656&p={page}").decode("utf-8", "ignore")
        # 連結文字是「1月」「2月」…，href 指向 /UserFiles/...csv
        links = re.findall(r'href="(/UserFiles/[^"]+?\.csv)"[^>]*>\s*(\d{1,2})月', html)
        (OUT / str(year)).mkdir(parents=True, exist_ok=True)
        for href, month in links:
            dest = OUT / str(year) / f"{year}年{int(month)}月.csv"
            if dest.exists():
                continue
            url = BASE + urllib.parse.quote(href)
            dest.write_bytes(get(url))
            time.sleep(0.3)  # 對官方網站客氣一點
        print(year, "年：", len(links), "個月")


if __name__ == "__main__":
    main()
