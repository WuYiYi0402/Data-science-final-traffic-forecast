"""
步驟 0：下載臺鐵「每日各站點進出站人數」與「車站基本資料集」原始檔

來源：政府資料開放平臺（資料提供：國營臺灣鐵路公司）
  - 臺鐵每日各站點進出站人數  https://data.gov.tw/dataset/8792
  - 臺鐵車站基本資料集        https://data.gov.tw/dataset/33425
下載連結會改（每年新增檔案），所以每次都先問 data.gov.tw 的 API 拿「目前的」下載網址，不寫死。
下載到 data/raw/<資料集名稱>/，檔名用伺服器給的原始檔名；已存在就跳過。
另外把每次查到的資料集說明存成 來源說明.md，之後寫報告可以引用。

執行方式：python src/download_tra.py
"""
import json
import subprocess
import urllib.parse
from datetime import date

from common import RAW_DAILY, RAW_STATION

DATASETS = {"8792": RAW_DAILY, "33425": RAW_STATION}   # data.gov.tw 資料集編號 → 存放位置
API = "https://data.gov.tw/api/v2/rest/dataset/{}"


def curl(args):
    """用系統內建的 curl（macOS 的 Python 有時缺憑證，curl 用系統憑證比較穩）。"""
    return subprocess.run(["curl", "-sSfL", "--max-time", "300", *args], check=True, capture_output=True).stdout


def filename_of(url):
    """從伺服器回應標頭的 Content-Disposition 取得原始檔名（例如「每日各站進出站人數-2026.json」）。"""
    head = curl(["-I", url]).decode("utf-8", "ignore")
    for line in head.splitlines():
        if line.lower().startswith("content-disposition") and "filename=" in line:
            return urllib.parse.unquote(line.split("filename=")[-1].strip().strip('"'))
    raise RuntimeError(f"拿不到檔名：{url}")


def main():
    for ds_id, out in DATASETS.items():
        meta = json.loads(curl([API.format(ds_id)]))["result"]
        out.mkdir(parents=True, exist_ok=True)
        lines = [f"# {meta['title']}", "",
                 f"- 來源：政府資料開放平臺 https://data.gov.tw/dataset/{ds_id}（資料集識別碼 {meta['identifier']}）",
                 f"- 授權：政府資料開放授權條款第 1 版；免費",
                 f"- 平臺標示的更新時間：{meta['modifiedDate']}；本專案下載日期：{date.today().isoformat()}",
                 f"- 說明：{meta.get('description', '')}"]
        if meta.get("notes"):
            lines.append(f"- 備註：{meta['notes']}")
        lines += ["", "## 檔案", ""]
        for res in meta["distribution"]:
            url = res["resourceDownloadUrl"]
            name = filename_of(url)
            dest = out / name
            if not dest.exists():
                dest.write_bytes(curl([url]))
                print(f"下載 {dest.relative_to(out.parents[2])}（{dest.stat().st_size / 1e6:.1f} MB）")
            else:
                print(f"已存在，略過 {name}")
            lines.append(f"- `{name}`：{res.get('resourceDescription', '')}（{url}）")
        (out / "來源說明.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
