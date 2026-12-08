"""
步驟 13：產生「116 年春節避塞小工具」網頁 app/春節避塞小工具.html

做什麼：
  使用者選「南下」或「北上」、再選出發日，網頁顯示那天預測的車流量和擁擠程度，並推薦同方向比較順的日子。

資料與做法（全部沿用前面的結果，不另外訓練模型）：
  1. 116 年春節日均：spring_forecast.py 選出的做法（倍數法）的預測值
  2. 每天、每個方向的「形狀」：找連假結構和 116 年一樣的年份（7 天、從小年夜開始：109、110、113 年），
     把連假前 3 天到收假後 1 天，每天的南向、北向車公里 ÷ 當年春節日均，三年平均
  3. 116 年每天每方向預測 ＝ 形狀 × 116 年春節日均
  4. 擁擠程度 ＝ 預測值 ÷ 該方向「平常日均」（115/11～116/10 的每日平均，和春節預測同一個定義）
       < 0.95 順暢、0.95～1.10 普通、1.10～1.25 車多、≥ 1.25 壅塞
  5. 形狀準不準：輪流拿其中一年當答案、用另外兩年的形狀去猜（已知當年日均），算每日誤差率

限制：這是全國、全天的車公里總量，不分路段和時段；「車多」不等於一定塞車。

執行方式：.venv/bin/python src/make_app.py（要先跑 spring_forecast.py）
"""
import json

import numpy as np
import pandas as pd

from common import PROCESSED, PROJECT, TABLE_DIR
from make_report import spring_summary

OUT_DIR = PROJECT / "app"
OUT = OUT_DIR / "春節避塞小工具.html"
OFFSETS = list(range(-3, 7))   # 相對除夕：-3、-2 是連假前的上班日，6 是收假後第一個上班日
LABELS = {-3: "上班日", -2: "上班日", -1: "小年夜", 0: "除夕", 1: "初一", 2: "初二", 3: "初三",
          4: "初四", 5: "初五", 6: "收假上班"}
WEEK = "一二三四五六日"
LEVELS = [(0.95, "順暢"), (1.10, "普通"), (1.25, "車多"), (np.inf, "壅塞")]


def level(r):
    return next(name for cut, name in LEVELS if r < cut)


def main():
    daily = pd.read_csv(PROCESSED / "daily_mvk.csv", parse_dates=["date"]).set_index("date")
    sp = pd.read_csv(TABLE_DIR / "spring_forecast.csv", parse_dates=["start", "end", "eve"]).set_index("roc")
    S = spring_summary(sp)
    f = sp.loc[116]
    pf = S["pf"]

    # ---------- 1. 找連假結構相同的參考年份 ----------
    same = [roc for roc in sp.index[:-1]
            if sp.loc[roc, "days"] == f.days and (sp.loc[roc, "start"] - sp.loc[roc, "eve"]).days == (f.start - f.eve).days]
    # 參考年份的連假前後也要是上班日，形狀才能套用（116 年 2/2、2/3、2/11 都是上班日）
    hd = pd.read_csv(PROCESSED / "holidays_daily.csv", parse_dates=["date"]).set_index("date")["is_holiday"]
    for roc in same:
        eve = sp.loc[roc, "eve"]
        for o in (-3, -2, 6):
            assert hd.loc[eve + pd.Timedelta(days=o)] == 0, f"{roc} 年除夕{o:+d} 天不是上班日"

    # ---------- 2. 每年的形狀：每天每方向 ÷ 當年春節日均 ----------
    def shape(roc):
        eve, avg = sp.loc[roc, "eve"], sp.loc[roc, "avg"]
        g = daily.loc[[eve + pd.Timedelta(days=o) for o in OFFSETS]]
        return g["south"].to_numpy() / avg, g["north"].to_numpy() / avg

    shapes = {roc: shape(roc) for roc in same}
    s_shape = np.mean([shapes[r][0] for r in same], axis=0)
    n_shape = np.mean([shapes[r][1] for r in same], axis=0)

    # ---------- 3. 形狀準不準：留一年當答案 ----------
    errs = []
    for roc in same:
        others = [r for r in same if r != roc]
        avg = sp.loc[roc, "avg"]
        for k in (0, 1):
            guess = np.mean([shapes[r][k] for r in others], axis=0) * avg
            actual = shapes[roc][k] * avg
            errs += list(np.abs(guess - actual) / actual * 100)
    shape_mape = float(np.mean(errs))

    # ---------- 4. 116 年預測與擁擠程度 ----------
    normal_s = daily.loc[pd.Timestamp(f.start.year - 2, 11, 1):pd.Timestamp(f.start.year - 1, 10, 31), "south"].mean()
    normal_n = daily.loc[pd.Timestamp(f.start.year - 2, 11, 1):pd.Timestamp(f.start.year - 1, 10, 31), "north"].mean()
    rows = []
    for i, o in enumerate(OFFSETS):
        d = f.eve + pd.Timedelta(days=o)
        s_pred, n_pred = s_shape[i] * pf, n_shape[i] * pf
        rows.append(dict(date=d.strftime("%Y-%m-%d"), md=f"{d.month}/{d.day}", week=WEEK[d.weekday()], offset=o,
                         label=LABELS[o], holiday=bool(f.start <= d <= f.end),
                         south=round(s_pred, 1), north=round(n_pred, 1),
                         south_ratio=round(s_pred / normal_s, 3), north_ratio=round(n_pred / normal_n, 3),
                         south_level=level(s_pred / normal_s), north_level=level(n_pred / normal_n)))
    table = pd.DataFrame(rows)
    table.to_csv(TABLE_DIR / "spring_116_direction.csv", index=False, encoding="utf-8-sig")
    print(table[["md", "week", "label", "south", "south_level", "north", "north_level"]].to_string(index=False))
    print(f"\n參考年份 {same}；平常日均 南向 {normal_s:.1f}、北向 {normal_n:.1f}；形狀留一年回測每日誤差率 {shape_mape:.1f}%")

    meta = dict(
        start=f.start.strftime("%Y/%m/%d"), end=f.end.strftime("%m/%d"), days=int(f.days),
        pf=round(pf, 1), total=round(S["total"], 2), lo=round(S["lo"], 2), hi=round(S["hi"], 2),
        acc114=round(100 - abs(S["e114"]), 1), acc115=round(100 - abs(S["e115"]), 1),
        ref_years=same, shape_mape=round(shape_mape, 1),
        normal_s=round(normal_s, 1), normal_n=round(normal_n, 1),
        data_end=daily.index.max().strftime("%Y/%m/%d"),
    )
    html = TEMPLATE.replace("/*__DATA__*/", json.dumps({"days": rows, "meta": meta}, ensure_ascii=False))
    OUT_DIR.mkdir(exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    print(f"已輸出 {OUT.relative_to(PROJECT)}")


# ===================================================================
# 網頁樣板：單一 HTML 檔，不需要網路也能開（字型抓不到時會用系統中文字型）
# ===================================================================
TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>116 年春節避塞小工具</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700;900&family=Barlow+Condensed:wght@600;700&display=swap" rel="stylesheet">
<style>
/* ===== 配色：和簡報同一套「國道標誌」風格 ===== */
:root {
  --bg: #F5F3EE; --sign: #0B6B45; --lane: #F2B705; --ink: #1D2321; --muted: #5D6661;
  --line: #D9D5CB; --road: #E6E3DC; --white: #FFFFFF;
  /* 擁擠程度（一定搭配文字標示，不只靠顏色） */
  --lv1: #2E8B57; --lv2: #8FA89A; --lv3: #E0A100; --lv4: #D1453B;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--ink); font: 400 16px/1.6 'Noto Sans TC', 'PingFang TC', 'Microsoft JhengHei', sans-serif; }
.wrap { max-width: 1080px; margin: 0 auto; padding: 28px 20px 0; }
.num { font-family: 'Barlow Condensed', 'Noto Sans TC', sans-serif; font-weight: 700; }

/* ===== 標題綠牌 ===== */
.sign { display: inline-block; background: var(--sign); border-radius: 14px; padding: 7px; }
.sign h1 { border: 3px solid #fff; border-radius: 9px; padding: 6px 22px; color: #fff; font-size: 28px; font-weight: 900; letter-spacing: .02em; }
.sub { margin-top: 12px; color: var(--muted); font-size: 16px; }
.sub b { color: var(--ink); }

/* ===== 卡片 ===== */
.card { background: var(--white); border: 2px solid var(--line); border-radius: 14px; padding: 20px 22px; }
.step { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 17px; margin-bottom: 12px; }
.step i { font-style: normal; display: inline-grid; place-items: center; width: 28px; height: 28px; border-radius: 50%;
          background: var(--sign); color: #fff; font-family: 'Barlow Condensed', sans-serif; font-size: 18px; }
section { margin-top: 18px; }

/* ===== 方向切換 ===== */
.dir { display: flex; gap: 10px; flex-wrap: wrap; }
.dir button { flex: 1 1 220px; border: 2px solid var(--line); background: #fff; border-radius: 12px; padding: 12px 16px;
              font: 700 18px 'Noto Sans TC', sans-serif; color: var(--ink); cursor: pointer; text-align: left; }
.dir button small { display: block; font-weight: 400; font-size: 13px; color: var(--muted); }
.dir button[aria-pressed="true"] { border-color: var(--sign); background: #E7F1EC; box-shadow: inset 0 0 0 1px var(--sign); }

/* ===== 日期按鈕 ===== */
.days { display: grid; grid-template-columns: repeat(10, 1fr); gap: 8px; }
.day { border: 2px solid var(--line); background: #fff; border-radius: 12px; padding: 8px 4px 10px; cursor: pointer;
       text-align: center; font-family: inherit; color: var(--ink); position: relative; }
.day .md { font: 700 22px/1.1 'Barlow Condensed', sans-serif; }
.day .wk { font-size: 12px; color: var(--muted); }
.day .lb { font-size: 13px; font-weight: 700; margin-top: 2px; }
.day .lv { display: block; margin: 6px auto 0; width: fit-content; font-size: 12px; font-weight: 700; color: #fff; border-radius: 6px; padding: 1px 8px; }
.day.hol { background: #FFFBEA; }
.day[aria-pressed="true"] { border-color: var(--ink); box-shadow: 0 0 0 2px var(--ink); }
.holiday-bar { display: grid; grid-template-columns: repeat(10, 1fr); gap: 8px; margin-top: 6px; font-size: 12px; color: var(--muted); }
.holiday-bar span { grid-column: 3 / span 7; border-top: 3px dashed var(--lane); text-align: center; padding-top: 2px; }

/* ===== 結果 ===== */
.result { display: grid; grid-template-columns: 1.1fr 1fr; gap: 18px; }
.big { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }
.badge { font-size: 26px; font-weight: 900; color: #fff; border-radius: 10px; padding: 4px 16px; }
.big .num { font-size: 52px; color: var(--sign); line-height: 1; }
.big .unit { color: var(--muted); font-size: 14px; }
.vs { margin-top: 8px; font-size: 17px; }
.tip { margin-top: 12px; padding: 12px 14px; background: #F7F5F0; border-left: 6px solid var(--lane); border-radius: 6px; font-size: 15.5px; }
.rec h3 { font-size: 17px; margin-bottom: 10px; }
.rec ol { list-style: none; display: grid; gap: 8px; }
.rec li { display: flex; align-items: center; gap: 10px; border: 2px solid var(--line); border-radius: 10px; padding: 8px 12px; cursor: pointer; }
.rec li:hover { border-color: var(--sign); }
.rec li .md { font: 700 22px 'Barlow Condensed', sans-serif; min-width: 44px; }
.rec li .lv { font-size: 12px; font-weight: 700; color: #fff; border-radius: 6px; padding: 1px 8px; }
.rec li .pct { margin-left: auto; font-weight: 700; color: var(--lv1); }

/* ===== 長條圖 ===== */
.chart-wrap { position: relative; }
svg text { font-family: 'Noto Sans TC', 'PingFang TC', sans-serif; }
.tooltip { position: absolute; pointer-events: none; background: var(--ink); color: #fff; font-size: 13px; padding: 6px 10px;
           border-radius: 8px; white-space: nowrap; transform: translate(-50%, -110%); opacity: 0; transition: opacity .12s; }
.legend { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 8px; font-size: 13px; color: var(--muted); }
.legend span.dash::before { background: none; border-top: 2px dashed var(--ink); height: 0; width: 18px; vertical-align: 4px; }
.legend span::before { content: ""; display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; background: var(--c); }

/* ===== 說明 ===== */
.how { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.how h3 { font-size: 16px; margin-bottom: 6px; color: var(--sign); }
.how p, .how li { font-size: 14.5px; color: var(--muted); }
.how ul { padding-left: 18px; }
.acc { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 4px; }
.acc div { background: #F7F5F0; border-radius: 8px; padding: 4px 10px; font-size: 14px; }
.acc b { color: var(--sign); font-family: 'Barlow Condensed', sans-serif; font-size: 20px; }

/* ===== 路面 ===== */
.road { margin-top: 28px; height: 56px; background: var(--road); position: relative; overflow: hidden; }
.road::after { content: ""; position: absolute; left: 0; right: 0; top: 24px; height: 6px;
               background: repeating-linear-gradient(90deg, var(--lane) 0 70px, transparent 70px 130px); }
.foot { font-size: 12.5px; color: var(--muted); padding: 10px 0 0; }

@media (max-width: 760px) {
  .sign h1 { font-size: 22px; padding: 4px 14px; }
  .day { padding: 6px 2px 8px; }
  .day .md { font-size: 19px; }
  .day .lb { font-size: 12px; white-space: nowrap; }
  .day .lv { white-space: nowrap; font-size: 11px; padding: 1px 5px; }
  .big .num { font-size: 44px; }
  .days, .holiday-bar { grid-template-columns: repeat(5, 1fr); }
  .holiday-bar { display: none; }
  .result, .how { grid-template-columns: 1fr; }
}
</style>
</head>
<body>
<div class="wrap">
  <div class="sign"><h1>116 年春節避塞小工具</h1></div>
  <p class="sub" id="sub"></p>

  <section class="card">
    <div class="step"><i>1</i>你要往哪個方向？</div>
    <div class="dir" role="group" aria-label="方向">
      <button data-dir="south" aria-pressed="true">南下<small>往南、往東（例如台北 → 台中、高雄）</small></button>
      <button data-dir="north" aria-pressed="false">北上<small>往北、往西（例如高雄、台中 → 台北）</small></button>
    </div>
  </section>

  <section class="card">
    <div class="step"><i>2</i>想哪一天上路？</div>
    <div class="days" id="days"></div>
    <div class="holiday-bar"><span>春節連假 7 天</span></div>
  </section>

  <section class="card result">
    <div>
      <div class="step"><i>3</i><span id="r-title"></span></div>
      <div class="big"><span class="badge" id="r-badge"></span><span class="num" id="r-val"></span><span class="unit">百萬車公里<br>（全國、單方向、全天）</span></div>
      <p class="vs" id="r-vs"></p>
      <p class="tip" id="r-tip"></p>
    </div>
    <div class="rec">
      <h3 id="rec-title"></h3>
      <ol id="rec"></ol>
    </div>
  </section>

  <section class="card">
    <div class="step"><i>4</i><span id="c-title"></span></div>
    <div class="chart-wrap"><svg id="chart" viewBox="0 0 1000 300" width="100%" role="img"></svg><div class="tooltip" id="tt"></div></div>
    <div class="legend" id="legend"></div>
  </section>

  <section class="card">
    <div class="how">
      <div><h3>怎麼算的</h3>
        <ul>
          <li>116 年春節「每天平均車流」用倍數法預測：去年春節是平常日的幾倍 × 今年平常日</li>
          <li>每天、每個方向的起伏，參考連假結構一樣的 <span id="ref"></span> 年</li>
          <li>擁擠程度＝預測值 ÷ 同方向平常日的車流</li>
        </ul></div>
      <div><h3>準不準</h3>
        <div class="acc" id="acc"></div>
        <p style="margin-top:6px">用同樣的方法回頭預測已經發生的春節來對答案。</p></div>
      <div><h3>要注意</h3>
        <ul>
          <li>這是全國、全天的總車流，不分路段、不分時段</li>
          <li>「車多」不等於一定塞車；颱風、寒流、事故都會改變狀況</li>
          <li>出發前請再看高公局即時路況（1968）</li>
        </ul></div>
    </div>
  </section>
  <p class="foot" id="foot"></p>
</div>
<div class="road"></div>

<script>
/* ===== 資料（由 src/make_app.py 寫入） ===== */
const DATA = /*__DATA__*/;
const M = DATA.meta, DAYS = DATA.days;
const LV_COLOR = { "順暢": "var(--lv1)", "普通": "var(--lv2)", "車多": "var(--lv3)", "壅塞": "var(--lv4)" };
const LV_RULE = { "順暢": "比平常少 5% 以上", "普通": "和平常差不多（−5%～+10%）", "車多": "比平常多 10～25%", "壅塞": "比平常多 25% 以上" };
const DIR_NAME = { south: "南下", north: "北上" };
let dir = "south", sel = DAYS.findIndex(d => d.label === "小年夜");   // 預設：南下、小年夜

const $ = (id) => document.getElementById(id);
const pct = (r) => (r >= 1 ? "+" : "−") + Math.abs(Math.round((r - 1) * 100)) + "%";

$("sub").innerHTML = `連假 <b>${M.start}（小年夜）～${M.end}（初五）</b>，共 ${M.days} 天。依高公局歷年每日車流（資料到 ${M.data_end}）預測：`
  + `連假全國總共約 <b>${M.total} 億車公里</b>（${M.lo}～${M.hi} 億）。`;
$("ref").textContent = M.ref_years.join("、");
$("acc").innerHTML = `<div>114 年春節總量 準確率 <b>${M.acc114}%</b></div><div>115 年 <b>${M.acc115}%</b></div>`
  + `<div>每天起伏（已知總量時）誤差 <b>${M.shape_mape}%</b></div>`;
$("foot").textContent = "資料來源：交通部高速公路局「百萬車公里統計」、行政院人事行政總處「政府行政機關辦公日曆表」。資料科學期末報告作品，僅供參考。";

/* ===== 日期按鈕 ===== */
function drawDays() {
  $("days").innerHTML = DAYS.map((d, i) => {
    const lv = d[dir + "_level"];
    return `<button class="day ${d.holiday ? "hol" : ""}" data-i="${i}" aria-pressed="${i === sel}">
      <div class="md">${d.md}</div><div class="wk">週${d.week}</div><div class="lb">${d.label}</div>
      <span class="lv" style="background:${LV_COLOR[lv]}">${lv}</span></button>`;
  }).join("");
  document.querySelectorAll(".day").forEach(b => b.onclick = () => { sel = +b.dataset.i; render(); });
}

/* ===== 結果與推薦 ===== */
function drawResult() {
  const d = DAYS[sel], v = d[dir], r = d[dir + "_ratio"], lv = d[dir + "_level"];
  $("r-title").textContent = `${d.md}（週${d.week}・${d.label}）${DIR_NAME[dir]}`;
  $("r-badge").textContent = lv; $("r-badge").style.background = LV_COLOR[lv];
  $("r-val").textContent = v.toFixed(1);
  $("r-vs").innerHTML = `比平常日的${DIR_NAME[dir]}車流 <b>${pct(r)}</b>`;
  // 推薦：前後 2 天內、同方向車比較少的日子（行程通常只能前後挪一兩天）
  const others = DAYS.map((x, i) => ({ ...x, i }))
    .filter(x => x.i !== sel && Math.abs(x.i - sel) <= 2 && x[dir] < v * 0.995)
    .sort((a, b) => a[dir] - b[dir]).slice(0, 3);
  $("rec-title").textContent = `往前或往後挪 1～2 天，${DIR_NAME[dir]}車比較少的日子`;
  if (!others.length) {
    $("rec").innerHTML = `<li style="cursor:default">前後兩天的${DIR_NAME[dir]}車流都差不多或更多，你選的這天已經是附近最少的。</li>`;
    return finishTip(d);
  }
  $("rec").innerHTML = others.map(x => {
    const diff = (x[dir] - v) / v;
    const txt = diff < -0.005 ? `少 ${Math.round(-diff * 100)}%` : diff > 0.005 ? `多 ${Math.round(diff * 100)}%` : "差不多";
    return `<li data-i="${x.i}"><span class="md">${x.md}</span><span>週${x.week}・${x.label}</span>
      <span class="lv" style="background:${LV_COLOR[x[dir + "_level"]]}">${x[dir + "_level"]}</span><span class="pct" style="color:${diff < 0 ? "var(--lv1)" : "var(--muted)"}">${txt}</span></li>`;
  }).join("");
  document.querySelectorAll("#rec li").forEach(li => li.onclick = () => { sel = +li.dataset.i; render(); });
  finishTip(d);
}

function finishTip(d) {
  // 白話提醒
  const peak = DAYS.reduce((a, b) => (b[dir] > a[dir] ? b : a));
  const best = DAYS.filter(x => x.holiday).reduce((a, b) => (b[dir] < a[dir] ? b : a));
  $("r-tip").innerHTML = dir === "south"
    ? `南下最多車的是 <b>${peak.md} ${peak.label}</b>（返鄉＋出遊）；連假中最少的是 <b>${best.md} ${best.label}</b>。`
    : `北上最多車的是 <b>${peak.md} ${peak.label}</b>（收假返程）；連假中最少的是 <b>${best.md} ${best.label}</b>。`;
}

/* ===== 長條圖（SVG） ===== */
function drawChart() {
  const W = 1000, H = 300, L = 56, R = 16, T = 24, B = 54;
  const vals = DAYS.map(d => d[dir]);
  const normal = dir === "south" ? M.normal_s : M.normal_n;
  const ymax = Math.ceil(Math.max(...vals, normal) / 10) * 10 + 5, ymin = 0;
  const y = v => T + (H - T - B) * (1 - (v - ymin) / (ymax - ymin));
  const bw = (W - L - R) / DAYS.length;
  let g = "";
  for (let t = 0; t <= ymax; t += 20) {
    g += `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" stroke="#e5e5e5"/>`
       + `<text x="${L - 8}" y="${y(t) + 4}" text-anchor="end" font-size="12" fill="#666">${t}</text>`;
  }
  DAYS.forEach((d, i) => {
    const x = L + i * bw + bw * 0.18, w = bw * 0.64, v = d[dir], lv = d[dir + "_level"];
    g += `<rect class="bar" data-i="${i}" x="${x}" y="${y(v)}" width="${w}" height="${y(0) - y(v)}" rx="4"
            fill="${LV_COLOR[lv]}" stroke="${i === sel ? "#1D2321" : "none"}" stroke-width="3"/>`
       + `<rect class="hit" data-i="${i}" x="${L + i * bw}" y="${T}" width="${bw}" height="${H - T - B}" fill="transparent" style="cursor:pointer"/>`
       + `<text x="${x + w / 2}" y="${y(v) - 6}" text-anchor="middle" font-size="13" font-weight="700" fill="#1D2321">${v.toFixed(0)}</text>`
       + `<text x="${x + w / 2}" y="${H - B + 20}" text-anchor="middle" font-size="13" fill="#1D2321">${d.md}</text>`
       + `<text x="${x + w / 2}" y="${H - B + 38}" text-anchor="middle" font-size="12" fill="#666">${d.label}</text>`;
  });
  g += `<line x1="${L}" x2="${W - R}" y1="${y(normal)}" y2="${y(normal)}" stroke="#1D2321" stroke-dasharray="6 5" stroke-width="1.5"/>`
     + `<text x="${L - 44}" y="${T - 8}" font-size="12" fill="#666">百萬車公里</text>`;
  $("chart").innerHTML = g;
  $("legend").innerHTML = Object.keys(LV_COLOR).map(k => `<span style="--c:${LV_COLOR[k]}">${k}：${LV_RULE[k]}</span>`).join("")
    + `<span class="dash">虛線＝平常日的${DIR_NAME[dir]}車流（${normal}）</span>`;
  $("chart").setAttribute("aria-label", `${DIR_NAME[dir]}每日預測車流長條圖`);
  $("c-title").textContent = `${DIR_NAME[dir]}：2/2～2/11 每天預測車流（點長條可以換日期）`;
  // 滑過顯示數值
  const tt = $("tt");
  document.querySelectorAll("#chart .hit").forEach(h => {
    h.onmousemove = (e) => {
      const d = DAYS[+h.dataset.i], box = $("chart").getBoundingClientRect();
      tt.innerHTML = `${d.md}（週${d.week}）${d.label}<br>${DIR_NAME[dir]} ${d[dir].toFixed(1)}・${d[dir + "_level"]}（${pct(d[dir + "_ratio"])}）`;
      tt.style.left = (e.clientX - box.left) + "px"; tt.style.top = (e.clientY - box.top) + "px"; tt.style.opacity = 1;
    };
    h.onmouseleave = () => tt.style.opacity = 0;
    h.onclick = () => { sel = +h.dataset.i; render(); };
  });
}

function render() { drawDays(); drawResult(); drawChart(); }
document.querySelectorAll(".dir button").forEach(b => b.onclick = () => {
  dir = b.dataset.dir;
  document.querySelectorAll(".dir button").forEach(x => x.setAttribute("aria-pressed", x === b));
  render();
});
render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
