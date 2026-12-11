"""
步驟 12：下載臺鐵時刻表（116 年春節前後幾天＋兩個一般日）到 data/raw/臺鐵時刻表_116春節/

臺鐵只公開「每日」各站人數，沒有每小時人數；所以「哪個時段最需要接駁」改用時刻表的「每小時到站班次」來看。
時刻表網站只放今天起約 60 天的檔案，所以要在春節前 60 天內下載（本專題在 2026/12/11 下載，只到 2027/2/8）。
執行方式：python src/download_timetable.py
"""
import re
import urllib.request

from common import RAW

BASE = "https://ods.railway.gov.tw"
LIST = BASE + "/tra-ods-web/ods/download/dataResource/railway_schedule/JSON/list"
WANT = ["20270113", "20270116"] + [f"202702{d:02d}" for d in range(3, 12)]   # 一般日＋春節前一天～收假後一天
OUT = RAW / "臺鐵時刻表_116春節"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (student project)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    html = get(LIST).decode("utf-8")
    links = dict((name, href) for href, name in re.findall(r'href="([^"]+)">(\d{8})\.json', html))
    for d in WANT:
        if d not in links:
            print(f"{d}：時刻表還沒公布，跳過")
            continue
        (OUT / f"{d}.json").write_bytes(get(BASE + links[d]))
        print(f"{d}：已下載")


if __name__ == "__main__":
    main()
