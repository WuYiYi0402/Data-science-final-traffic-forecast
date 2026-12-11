"""
步驟 1：把臺鐵四種格式的原始檔，整理成「一天一站一列」的 tra_daily.csv.gz，並做資料檢查

原始檔有四種格式（欄位名稱、站碼寫法都不一樣），用欄位名稱判斷，不寫死檔名：
  A. 2005～2019/4/22（zip 內 CSV）：BOARD_DATE, TKT_BEG（舊站碼）, STOP_NAME（站名）, 進站, 出站
     → 舊站碼是另一套編號（例如 4＝台東），和現在的 4 碼站碼對不起來，所以用「站名」對應到車站基本資料
  B. 2019/4/23～2024（zip 內 CSV）：trnOpDate, staCode（數字，前面的 0 被去掉）, gateInComingCnt, gateOutGoingCnt
  C. 2025（zip 內 CSV）：TRN_OP_DATE, STA_CODE（4 碼字串）, GATE_IN_COMING_CNT, GATE_OUT_GOING_CNT
  D. 2026（JSON）：trnOpDate, staCode, gateInComingCnt, gateOutGoingCnt（全部是字串）
原始檔只讀不改：直接從 zip 裡讀，不解壓縮。

輸出：
  data/processed/stations.csv          車站代碼、站名、縣市、經緯度
  data/processed/tra_daily.csv.gz      date, sta_code, sta_name, county, entries（進站）, exits（出站）
  data/processed/tra_daily_檢查報告.txt

執行方式：python src/build_tra_daily.py
"""
import io
import json
import re
import zipfile

import pandas as pd

from common import PROCESSED, RAW_DAILY, RAW_STATION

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


def main():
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


if __name__ == "__main__":
    main()
