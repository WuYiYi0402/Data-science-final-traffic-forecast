"""
步驟 13：產生「116 年春節臺鐵疏運小工具」網頁 app/春節疏運小工具.html

回答兩個應用問題：
  1. 臺鐵春節要不要加開班次？→ 全國每天預測進站人數 ÷ 平常一天（2026/11 平均），對照已公布時刻表的班次數
  2. 臺中各站（預設臺中站）春節每天出站多少人？哪個時段最需要加強接駁？
     → 每天出站預測；時段用「時刻表每小時到站班次」代替（臺鐵沒有公開每小時人數，這點在網頁上寫清楚）

資料全部來自前面的結果（holiday_forecast.py、app_data.py），不另外訓練模型。
網頁是單一 HTML 檔，資料直接寫在檔案裡，雙擊就能用（字型從 Google Fonts 載入，離線時會改用系統字型）。
執行方式：python src/make_app.py（要先跑 holiday_forecast.py）
"""
import json

from app_data import build_data
from common import PROJECT

OUT_DIR = PROJECT / "app"
OUT = OUT_DIR / "春節疏運小工具.html"

HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>116 年春節 臺鐵疏運小工具</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Noto+Sans+TC:wght@400;500;700;900&display=swap" rel="stylesheet">
<style>
/* ===== 顏色與字型（和簡報同一套：藍色站牌、米白底、黃色警示） ===== */
:root {
  --bg: #F5F3EE; --card: #fff; --ink: #1D2321; --muted: #5D6661; --line: #D9D5CB;
  --sign: #1F4E8C; --sign-soft: #E3ECF5; --lane: #F2B705; --rail: #6F6A62; --sleeper: #B7AD99;
  --lv0: #7C858C; --lv1: #2E8B57; --lv2: #D99A00; --lv3: #D64545;
  --res: #1F4E8C; --loc: #A9C1DE;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--ink); font: 400 17px/1.6 'Noto Sans TC', 'PingFang TC', 'Microsoft JhengHei', sans-serif; }
.wrap { max-width: 1180px; margin: 0 auto; padding: 36px 28px 40px; }
.num { font-family: 'Barlow Condensed', 'Noto Sans TC', sans-serif; font-weight: 700; letter-spacing: .01em; }

/* ===== 標題站牌 ===== */
.plate { display: inline-block; background: var(--sign); border-radius: 18px; padding: 8px; box-shadow: 0 3px 0 rgba(0,0,0,.08); }
.plate h1 { border: 4px solid #fff; border-radius: 11px; padding: 10px 30px; color: #fff; font: 900 40px/1.2 'Noto Sans TC'; letter-spacing: .04em; display: flex; align-items: center; gap: 16px; }
.plate svg { flex: none; }
.lead { margin: 18px 0 6px; font-size: 18px; color: var(--muted); }
.lead b { color: var(--ink); }
.rails { height: 34px; margin: 18px 0 26px; position: relative;
  background: repeating-linear-gradient(90deg, var(--sleeper) 0 14px, transparent 14px 52px) 0 4px / 100% 26px no-repeat; }
.rails::before, .rails::after { content: ""; position: absolute; left: 0; right: 0; height: 5px; background: var(--rail); border-radius: 3px; }
.rails::before { top: 8px; } .rails::after { top: 21px; }

/* ===== 卡片 ===== */
.card { background: var(--card); border: 3px solid var(--line); border-radius: 18px; padding: 26px 30px; margin-bottom: 22px; }
.step { display: flex; align-items: center; gap: 14px; margin-bottom: 16px; }
.step i { flex: none; width: 40px; height: 40px; border-radius: 50%; background: var(--sign); color: #fff; font: 700 24px/40px 'Barlow Condensed'; text-align: center; font-style: normal; }
.step h2 { font: 700 23px/1.35 'Noto Sans TC'; }
.step small { display: block; font: 400 15px 'Noto Sans TC'; color: var(--muted); }

/* ===== 日期條 ===== */
.days { display: grid; grid-template-columns: repeat(9, 1fr); gap: 10px; }
.day { border: 3px solid var(--line); border-radius: 14px; background: #fff; padding: 10px 4px 12px; text-align: center; cursor: pointer; transition: transform .12s, border-color .12s; font: inherit; color: inherit; }
.day:hover { transform: translateY(-2px); border-color: #b9c6d8; }
.day.hol { background: #FFFBEA; }
.day.on { border-color: var(--ink); box-shadow: 0 0 0 2px var(--ink) inset; }
.day .md { font: 700 26px/1.1 'Barlow Condensed'; display: block; }
.day .dw { font-size: 13px; color: var(--muted); display: block; }
.day .tg { font: 700 15px 'Noto Sans TC'; display: block; margin: 2px 0 6px; }
.chip { display: inline-block; padding: 2px 10px; border-radius: 7px; color: #fff; font: 700 14px/1.6 'Noto Sans TC'; white-space: nowrap; }
.chip.l0 { background: var(--lv0); } .chip.l1 { background: var(--lv1); } .chip.l2 { background: var(--lv2); } .chip.l3 { background: var(--lv3); }
.holbar { margin: 8px 0 0; height: 18px; position: relative; }
.holbar span { position: absolute; top: 0; border-top: 4px dashed var(--lane); text-align: center; font-size: 13px; color: var(--muted); padding-top: 2px; }

/* ===== 結果區 ===== */
.result { display: grid; grid-template-columns: 1.05fr 1fr; gap: 28px; margin-top: 22px; }
.big { display: flex; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin: 8px 0 6px; }
.big .badge { font: 900 30px/1 'Noto Sans TC'; color: #fff; padding: 12px 18px; border-radius: 12px; }
.big .v { font: 700 72px/0.9 'Barlow Condensed'; color: var(--sign); }
.big .u { font-size: 16px; color: var(--muted); padding-bottom: 4px; }
.delta { font: 700 20px 'Noto Sans TC'; margin: 6px 0 12px; }
.delta .up { color: var(--lv3); } .delta .dn { color: var(--lv1); }
.facts { list-style: none; display: grid; gap: 8px; margin: 10px 0 14px; }
.facts li { display: flex; justify-content: space-between; gap: 12px; border-bottom: 1px dashed var(--line); padding: 4px 0; font-size: 16px; }
.facts li b { font-family: 'Barlow Condensed', 'Noto Sans TC'; font-size: 21px; }
.advice { border-left: 8px solid var(--lane); background: #F7F5EF; border-radius: 10px; padding: 14px 18px; font-size: 17px; }
.advice b { color: var(--sign); }
.note { font-size: 14px; color: var(--muted); margin-top: 10px; }

/* ===== 長條圖（每天） ===== */
.bars { display: grid; grid-template-columns: repeat(9, 1fr); gap: 8px; align-items: end; height: 220px; position: relative; padding-top: 18px; border-bottom: 2px solid var(--ink); }
.bars .b { position: relative; border-radius: 6px 6px 0 0; background: var(--loc); cursor: pointer; }
.bars .b.on { background: var(--sign); }
.bars .b em { position: absolute; top: -21px; left: 50%; transform: translateX(-50%); background: #fff; padding: 0 4px; border-radius: 4px; line-height: 1.25; text-align: center; font: 700 15px 'Barlow Condensed'; font-style: normal; color: var(--ink); z-index: 2; text-shadow: 0 0 3px #fff, 0 0 3px #fff, 0 0 3px #fff; }
.bars .ref { position: absolute; left: 0; right: 0; border-top: 2px dashed var(--muted); pointer-events: none; }
.bars .ref span { position: absolute; right: 0; top: 3px; font-size: 12px; color: var(--muted); background: #fff; padding: 0 4px; }
.blabels { display: grid; grid-template-columns: repeat(9, 1fr); gap: 8px; text-align: center; font-size: 13px; color: var(--muted); margin-top: 4px; }

/* ===== 車站選擇 ===== */
.stations { display: flex; flex-wrap: wrap; gap: 8px; }
.st { border: 2px solid var(--line); background: #fff; border-radius: 999px; padding: 5px 14px; font: 500 15px 'Noto Sans TC'; cursor: pointer; color: var(--ink); }
.st:hover { border-color: #b9c6d8; }
.st.on { background: var(--sign); border-color: var(--sign); color: #fff; }
.st small { opacity: .7; margin-left: 4px; font-size: 12px; }

/* ===== 每小時到站 ===== */
.hours { display: grid; grid-template-columns: repeat(19, 1fr); gap: 4px; align-items: end; height: 190px; border-bottom: 2px solid var(--ink); padding-top: 22px; }
.hc { display: flex; flex-direction: column-reverse; height: 100%; justify-content: flex-start; position: relative; cursor: default; }
.hc i { display: block; width: 100%; }
.hc i.r { background: var(--res); border-radius: 0 0 0 0; }
.hc i.l { background: var(--loc); border-radius: 4px 4px 0 0; border-bottom: 2px solid #fff; }
.hc b.mk { display: block; text-align: center; color: var(--lane); font-size: 16px; line-height: 18px; -webkit-text-stroke: 1px var(--ink); }
.hlabels { display: grid; grid-template-columns: repeat(19, 1fr); gap: 4px; text-align: center; font: 600 13px 'Barlow Condensed'; color: var(--muted); margin-top: 4px; }
.legend { display: flex; gap: 18px; flex-wrap: wrap; font-size: 14px; color: var(--muted); margin: 4px 0 10px; }
.legend span::before { content: ""; display: inline-block; width: 14px; height: 14px; border-radius: 3px; margin-right: 6px; vertical-align: -2px; background: var(--c); }
.warnbox { display: flex; gap: 14px; align-items: flex-start; background: var(--sign-soft); border-radius: 12px; padding: 12px 16px; font-size: 15px; margin-bottom: 14px; }
.warnbox i { flex: none; width: 26px; height: 26px; border-radius: 6px; background: var(--lane); border: 2px solid var(--ink); transform: rotate(45deg); margin-top: 4px; position: relative; }
.warnbox i::after { content: "!"; position: absolute; inset: 0; transform: rotate(-45deg); font: 900 15px/22px 'Noto Sans TC'; text-align: center; font-style: normal; }

/* ===== 提示框（滑過長條） ===== */
#tip { position: fixed; pointer-events: none; background: var(--ink); color: #fff; font-size: 14px; padding: 6px 10px; border-radius: 8px; opacity: 0; transition: opacity .1s; z-index: 9; white-space: nowrap; }

details { margin-top: 6px; }
details summary { cursor: pointer; font-weight: 700; color: var(--sign); }
details ul { margin: 10px 0 0 20px; font-size: 15px; color: var(--muted); display: grid; gap: 6px; }
footer { font-size: 13px; color: var(--muted); text-align: center; margin-top: 18px; }

@media (max-width: 820px) {
  .result { grid-template-columns: 1fr; }
  .bars, .blabels { gap: 4px; }
  /* 手機：日期條改成左右滑動，連假虛線對不齊就先藏起來 */
  .days { grid-template-columns: repeat(9, 74px); overflow-x: auto; padding-bottom: 6px; scroll-snap-type: x mandatory; }
  .day { scroll-snap-align: start; }
  .holbar { display: none; }
  .bars em { font-size: 12px !important; }
  .day .md { font-size: 20px; } .day .tg { font-size: 13px; } .chip { font-size: 12px; padding: 1px 6px; }
  .plate h1 { font-size: 28px; padding: 8px 16px; }
  .hlabels { font-size: 11px; }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
</style>
</head>
<body>
<div class="wrap">

  <!-- ===== 標題 ===== -->
  <div class="plate"><h1>
    <svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true"><rect x="7" y="3" width="30" height="33" rx="9" fill="#fff"/><rect x="11" y="8" width="22" height="12" rx="3" fill="#1F4E8C"/><circle cx="15" cy="28" r="3" fill="#F2B705"/><circle cx="29" cy="28" r="3" fill="#F2B705"/><path d="M12 36 7 42M32 36l5 6" stroke="#fff" stroke-width="3" stroke-linecap="round"/></svg>
    116 年春節 臺鐵疏運小工具</h1></div>
  <p class="lead">春節連假 <b>2027/02/04（小年夜）～02/10（初五），共 7 天</b>。依臺鐵每日各站進出站人數（資料到 <span id="dataEnd"></span>）預測，
    全國前一天到後一天 9 天合計約 <b id="natTotal"></b> 人次。</p>
  <div class="rails" aria-hidden="true"></div>

  <!-- ===== ① 全國：要不要加開 ===== -->
  <section class="card">
    <div class="step"><i>1</i><h2>臺鐵春節哪幾天要加開班次？<small>全國每天進站人數 vs 平常一天；點日期看細節</small></h2></div>
    <div class="days" id="natDays"></div>
    <div class="holbar" id="holbar1"></div>
    <div class="result">
      <div>
        <div class="step" style="margin:0"><h2 id="natTitle"></h2></div>
        <div class="big"><span class="badge" id="natBadge"></span><span class="v num" id="natVal"></span><span class="u">萬人次進站<br>（全國、全天）</span></div>
        <div class="delta" id="natDelta"></div>
        <ul class="facts" id="natFacts"></ul>
        <div class="advice" id="natAdvice"></div>
      </div>
      <div>
        <div class="step" style="margin:0 0 6px"><h2 style="font-size:19px">9 天全國進站預測（萬人次）</h2></div>
        <div class="bars" id="natBars"></div>
        <div class="blabels" id="natLabels"></div>
        <p class="note">虛線＝平常一天（<span id="natNormal"></span> 萬，2026 年 11 月每天平均）。誤差約 ±<span id="band"></span>%（114、115 年回測）。</p>
        <div class="advice" id="natExtra"></div>
      </div>
    </div>
  </section>

  <!-- ===== ② 選車站 ===== -->
  <section class="card">
    <div class="step"><i>2</i><h2>選一個臺中市的車站<small>依平常進站人數排序；括號是 115 年回測時出站的每天誤差</small></h2></div>
    <div class="stations" id="stations"></div>
  </section>

  <!-- ===== ③ 車站 × 日期 ===== -->
  <section class="card">
    <div class="step"><i>3</i><h2 id="stTitle"></h2></div>
    <div class="days" id="stDays"></div>
    <div class="holbar" id="holbar2"></div>
    <div class="result">
      <div>
        <div class="big"><span class="badge" id="stBadge"></span><span class="v num" id="stVal"></span><span class="u">人次出站<br>（預測，全天）</span></div>
        <div class="delta" id="stDelta"></div>
        <ul class="facts" id="stFacts"></ul>
        <div class="advice" id="stAdvice"></div>
      </div>
      <div>
        <div class="step" style="margin:0 0 6px"><h2 style="font-size:19px" id="hrTitle"></h2></div>
        <div class="warnbox"><i></i><div>臺鐵<b>沒有公開每小時的進出站人數</b>，所以這裡改看<b>時刻表每小時有幾班車到站</b>。
          對號列車（自強、莒光）載的多半是長途、帶行李的返鄉旅客，最需要公車、計程車接駁；▼ 是對號列車到站最多的時段。</div></div>
        <div class="legend"><span style="--c:var(--res)">對號列車（自強、莒光）</span><span style="--c:var(--loc)">區間車</span><span>▼ 對號列車最多</span></div>
        <div class="hours" id="hours"></div>
        <div class="hlabels" id="hlabels"></div>
        <p class="note" id="hrNote"></p>
      </div>
    </div>
  </section>

  <!-- ===== ④ 方法與限制 ===== -->
  <section class="card">
    <div class="step"><i>4</i><h2>怎麼算的？可以信多少？</h2></div>
    <details open>
      <summary>做法</summary>
      <ul>
        <li><b>全國、臺中市每天人數</b>：用 115 年的連續假期訓練 Ridge 迴歸，再和「照抄 115 年春節（對齊除夕）」取平均（114、115 年回測時，春節每天誤差最小的做法）。</li>
        <li><b>各車站</b>：臺中市每天合計 × 去年春節同位置那天該站所佔的比例；出站＝預測進站 × 該站那天的「出站 ÷ 進站」。</li>
        <li><b>平常一天</b>：2026 年 11 月每天平均（連假開始前至少 60 天的最近完整月份）。</li>
        <li><b>人潮等級</b>（預測 ÷ 平常）：<span class="chip l0">比平常少</span> 0.95 以下、<span class="chip l1">差不多</span> 0.95～1.10、<span class="chip l2">人多</span> 1.10～1.25、<span class="chip l3">爆量</span> 1.25 以上。</li>
        <li><b>加開班次（粗估）</b>：每天「預測 − 平常一天」多出來的人次，除以 115 年的比例（115 年春節多出約 60 萬人次、臺鐵加開 271 班，約每 2,200 人次 1 班）。範圍＝每天預測全部偏低或偏高 8% 時的結果。</li>
        <li><b>班次</b>：臺鐵開放資料「鐵路時刻表」2026/12/11 下載的版本；當時只公布到 2/8，而且還沒有任何加開班次（115 年是 2026/1/9 才公布加開 271 班）。</li>
      </ul>
    </details>
    <details>
      <summary>限制</summary>
      <ul>
        <li>人數是閘門計數，不一定等於實際旅客數；也沒有起訖站，不知道旅客要去哪裡。</li>
        <li>沒有每小時人數，時段只能看到站班次；真正的尖峰時段要靠臺鐵內部票證資料。</li>
        <li>加開班次是臺鐵的決策，不完全照需求比例：114 年約每 2,900～3,200 人次加 1 班、115 年約每 2,200 人次 1 班，每年不同；回測 115 年會多估 24～34%。所以「約 190 班」只是量級參考。</li>
        <li>「每班平均要多載多少」是全國平均，不代表每班車都滿；有些長途車本來就滿、區間車可能還有空位。</li>
        <li>小站人數少，比例容易跳動（例如成功、臺中港、泰安、日南的回測誤差超過 20%）。</li>
        <li>2026/12 以後的颱風、寒流、新班次、票價調整，模型都不知道。</li>
      </ul>
    </details>
  </section>
  <footer>資料科學期末報告・臺鐵車站人數預測與分群｜資料來源：政府資料開放平臺「臺鐵每日各站點進出站人數」「鐵路時刻表」、行政院人事行政總處辦公日曆表</footer>
</div>
<div id="tip"></div>

<script>
/* ===== 資料（由 src/make_app.py 寫入） ===== */
const DATA = __DATA__;

/* ===== 小工具 ===== */
const $ = id => document.getElementById(id);
const fmt = n => n.toLocaleString('zh-TW');
const wan = n => (n / 1e4).toFixed(1);
const LV = [[0.95, '比平常少'], [1.10, '差不多'], [1.25, '人多'], [Infinity, '爆量']];
const level = r => LV.findIndex(([cut]) => r < cut);
const chip = r => { const k = level(r); return `<span class="chip l${k}">${LV[k][1]}</span>`; };
const pct = r => { const v = Math.round((r - 1) * 100); return v >= 0 ? `<span class="up">+${v}%</span>` : `<span class="dn">${v}%</span>`; };
const tip = $('tip');
function hover(el, html) {
  el.addEventListener('mousemove', e => { tip.innerHTML = html; tip.style.opacity = 1; tip.style.left = (e.clientX + 14) + 'px'; tip.style.top = (e.clientY - 34) + 'px'; });
  el.addEventListener('mouseleave', () => tip.style.opacity = 0);
}

const S = { day: DATA.days.findIndex(d => d.tag === '初三'), st: 0 };   // 預設：初三、臺中站（人最多）
const days = DATA.days;
const DAYLABEL = d => `${d.md}（週${d.dow}・${d.tag}）`;

/* ===== 連假範圍的黃色虛線 ===== */
function holbar(id) {
  const first = days.findIndex(d => d.holiday), last = days.length - 1 - [...days].reverse().findIndex(d => d.holiday);
  const w = 100 / days.length;
  $(id).innerHTML = `<span style="left:${first * w + 1}%; width:${(last - first + 1) * w - 2}%">春節連假 7 天</span>`;
}

/* ===== ① 全國 ===== */
function renderNat() {
  $('natDays').innerHTML = days.map((d, i) => {
    const r = d.nat_pred / d.nat_normal;
    return `<button class="day ${d.holiday ? 'hol' : ''} ${i === S.day ? 'on' : ''}" data-i="${i}"><span class="md">${d.md}</span><span class="dw">週${d.dow}</span><span class="tg">${d.tag}</span>${chip(r)}</button>`;
  }).join('');
  $('natDays').querySelectorAll('.day').forEach(b => b.onclick = () => { S.day = +b.dataset.i; render(); });

  const d = days[S.day], r = d.nat_pred / d.nat_normal, k = level(r);
  $('natTitle').textContent = DAYLABEL(d) + '　全國';
  $('natBadge').textContent = LV[k][1]; $('natBadge').className = 'badge chip l' + k;
  $('natVal').textContent = wan(d.nat_pred);
  $('natDelta').innerHTML = `比平常一天（${wan(d.nat_normal)} 萬）${pct(r)}`;
  const tt = d.tt_stand_in ? `尚未公布（一般平日 ${fmt(DATA.meta.normal_trains_weekday)} 班）` : `${fmt(d.trains)} 班（加開 ${d.extra} 班）`;
  $('natFacts').innerHTML = `
    <li><span>粗估要加開（照 115 年比例）</span><b>${d.extra_est ? '約 ' + d.extra_est + ' 班' : '不用加開'}</b></li>
    <li><span>已公布時刻表的班次</span><b>${tt}</b></li>
    <li><span>一般平日／週六班次</span><b>${fmt(DATA.meta.normal_trains_weekday)}／${fmt(DATA.meta.normal_trains_sat)} 班</b></li>
    <li><span>班次不變時，每班平均要多載</span><b>${r > 1 ? '+' + Math.round((r - 1) * 100) + '%' : '不用多載'}</b></li>`;
  const peak = days.reduce((a, b, i) => b.nat_pred > days[a].nat_pred ? i : a, 0);
  const busy = days.filter(x => x.nat_pred / x.nat_normal >= 1.10).map(x => `${x.md} ${x.tag}`);
  let adv;
  if (k >= 2) adv = `<b>建議加開約 ${d.extra_est} 班</b>（粗估）：這天全國人數比平常多 ${Math.round((r - 1) * 100)}%，但目前時刻表班次和平常一樣。優先加開<b>對號列車</b>或<b>加掛車廂</b>（長途返鄉、收假人潮）。`;
  else if (k === 1) adv = `<b>維持班次、留意長途車</b>：全國人數和平常差不多，但返鄉方向的對號列車仍可能客滿${d.extra_est ? `（粗估可加開約 ${d.extra_est} 班）` : ''}。`;
  else adv = `<b>可以維持平常班次</b>：這天全國人數比平常少（${d.tag === '除夕' ? '除夕大家都在家吃年夜飯' : '多數人已經到家'}）。`;
  $('natAdvice').innerHTML = adv + `<br><span class="note">全期「人多」以上的日子：${busy.join('、') || '無'}；最多是 ${days[peak].md} ${days[peak].tag}。115 年臺鐵在 2/12～2/23 加開 271 班（2026/1/9 公布），之後又再加開。</span>`;

  // 長條圖
  const max = Math.max(...days.map(x => x.nat_pred)) * 1.12;
  $('natBars').innerHTML = days.map((x, i) => `<div class="b ${i === S.day ? 'on' : ''}" data-i="${i}" style="height:${x.nat_pred / max * 100}%"><em>${wan(x.nat_pred)}</em></div>`).join('')
    + `<div class="ref" style="bottom:${days[0].nat_normal / max * 100}%"></div>`;
  $('natBars').querySelectorAll('.b').forEach(b => {
    const x = days[+b.dataset.i];
    hover(b, `${DAYLABEL(x)}<br>預測 ${wan(x.nat_pred)} 萬人次（${Math.round((x.nat_pred / x.nat_normal - 1) * 100)}%）<br>粗估加開 ${x.extra_est} 班`);
    b.onclick = () => { S.day = +b.dataset.i; render(); };
  });
  $('natLabels').innerHTML = days.map(x => `<span>${x.md}<br>${x.tag}</span>`).join('');

  // 加開班次粗估（全期）
  const E = DATA.meta.extra, eb = days.filter(x => x.extra_est > 0).map(x => `${x.tag} ${x.extra_est}`);
  $('natExtra').innerHTML = `<b>9 天粗估共加開約 ${Math.round(E.total / 10) * 10} 班</b>（範圍 ${E.lo}～${E.hi} 班）：${eb.join('、')}。`
    + `<br><span class="note">照 115 年比例換算：多出約 ${Math.round(E.excess_115 / 1e4)} 萬人次、臺鐵加開 ${E.extra_115} 班 → 每多約 ${fmt(Math.round(E.per_train / 100) * 100)} 人次加開 1 班。`
    + `用同樣方法回測 115 年會多估 ${Math.min(...E.backtest_err)}～${Math.max(...E.backtest_err)}%，只能當量級參考。</span>`;
}

/* ===== ② 車站按鈕 ===== */
function renderStations() {
  $('stations').innerHTML = DATA.stations.map((s, i) => `<button class="st ${i === S.st ? 'on' : ''}" data-i="${i}">${s.name}<small>${s.err_out}%</small></button>`).join('');
  $('stations').querySelectorAll('.st').forEach(b => b.onclick = () => { S.st = +b.dataset.i; render(); });
}

/* ===== ③ 車站 × 日期 ===== */
function renderStation() {
  const s = DATA.stations[S.st], d = days[S.day];
  $('stTitle').innerHTML = `${s.name}站：春節每天出站人數<small>出站＝到這一站下車的人，最需要公車、YouBike、計程車接駁；點日期切換</small>`;
  $('stDays').innerHTML = days.map((x, i) => {
    const r = s.pred_out[i] / s.normal_out;
    return `<button class="day ${x.holiday ? 'hol' : ''} ${i === S.day ? 'on' : ''}" data-i="${i}"><span class="md">${x.md}</span><span class="dw">${fmt(s.pred_out[i])} 人</span><span class="tg">${x.tag}</span>${chip(r)}</button>`;
  }).join('');
  $('stDays').querySelectorAll('.day').forEach(b => b.onclick = () => { S.day = +b.dataset.i; render(); });

  const out = s.pred_out[S.day], inn = s.pred_in[S.day], r = out / s.normal_out, k = level(r);
  $('stBadge').textContent = LV[k][1]; $('stBadge').className = 'badge chip l' + k;
  $('stVal').textContent = fmt(out);
  $('stDelta').innerHTML = `${DAYLABEL(d)}　比平常一天（${fmt(s.normal_out)} 人）${pct(r)}`;

  // 到站班次
  const key = d.tt_stand_in ? DATA.meta.tt_days[0] : d.key;
  const a = s.arr[key], H = [...Array(19).keys()].map(h => h + 5);      // 5～23 點
  const res = H.map(h => a.res[h]), loc = H.map(h => a.loc[h]);
  const totalArr = a.res.reduce((p, c) => p + c, 0) + a.loc.reduce((p, c) => p + c, 0);
  const resTotal = a.res.reduce((p, c) => p + c, 0);
  const basis = resTotal > 0 ? res : res.map((v, i) => v + loc[i]);
  const mx = Math.max(...basis);
  const tops = H.filter((h, i) => basis[i] === mx && mx > 0);
  const peakOut = s.pred_out.reduce((p, v, i) => v > s.pred_out[p] ? i : p, 0);

  $('stFacts').innerHTML = `
    <li><span>預測進站（離開這站的人）</span><b>${fmt(inn)} 人</b></li>
    <li><span>去年春節同位置那天（${d.src}）實際出站</span><b>${fmt(s.last_out[S.day] ?? 0)} 人</b></li>
    <li><span>這天到站列車（時刻表）</span><b>${totalArr} 班（對號 ${resTotal}）</b></li>
    <li><span>平均每班到站約有幾人下車</span><b>${totalArr ? fmt(Math.round(out / totalArr)) : '—'} 人</b></li>`;
  const spans = [];                                   // 連續的小時合併：18、19 點 → 18:00～20:00
  tops.forEach(h => { const l = spans[spans.length - 1]; if (l && l[1] === h) l[1] = h + 1; else spans.push([h, h + 1]); });
  const hrs = spans.map(([a, b]) => `${a}:00～${b}:00`).join('、');
  let adv;
  if (k >= 2) adv = `<b>需要加強接駁</b>：${s.name}站這天下車人數比平常多 ${Math.round((r - 1) * 100)}%。公車、計程車排班與 YouBike 調度可對準 <b>${hrs}</b>（${resTotal ? '對號列車' : '列車'}到站最多）。`;
  else if (k === 1) adv = `<b>大致維持平常運量</b>：下車人數和平常差不多；${hrs} ${resTotal ? '對號列車' : '列車'}到站較多，可稍微加密班距。`;
  else adv = `<b>運量可以比照平常或略減</b>：這天${s.name}站下車的人比平常少。`;
  $('stAdvice').innerHTML = adv + `<br><span class="note">${s.name}站春節期間下車最多的是 ${days[peakOut].md} ${days[peakOut].tag}（約 ${fmt(s.pred_out[peakOut])} 人）。115 年回測時這站出站每天誤差約 ${s.err_out}%。</span>`;

  // 每小時到站圖
  $('hrTitle').textContent = `${s.name}站 ${d.md} 每小時到站班次`;
  const hmax = Math.max(...res.map((v, i) => v + loc[i]), 1) * 1.1;
  $('hours').innerHTML = H.map((h, i) => `<div class="hc ${tops.includes(h) ? 'top' : ''}" data-i="${i}">
      <i class="r" style="height:${res[i] / hmax * 100}%"></i><i class="l" style="height:${loc[i] / hmax * 100}%"></i>${tops.includes(h) ? '<b class="mk">▼</b>' : ''}</div>`).join('');
  $('hours').querySelectorAll('.hc').forEach(c => { const i = +c.dataset.i; hover(c, `${H[i]}:00～${H[i] + 1}:00<br>對號列車 ${res[i]} 班、區間車 ${loc[i]} 班`); });
  $('hlabels').innerHTML = H.map(h => `<span>${h}</span>`).join('');
  $('hrNote').innerHTML = (d.tt_stand_in ? `⚠ ${d.md} 的時刻表還沒公布，暫用 1/13（一般週三）的時刻表。` : `時刻表：${d.md} 當天公布的版本（尚無加開班次）。`) + ' 橫軸是幾點。';
}

function render() { renderNat(); renderStations(); renderStation(); }

/* ===== 開始 ===== */
$('dataEnd').textContent = DATA.meta.data_end;
$('band').textContent = DATA.meta.nat_band;
$('natNormal').textContent = wan(days[0].nat_normal);
$('natTotal').textContent = wan(days.reduce((p, d) => p + d.nat_pred, 0)).replace(/\.\d$/, '') + ' 萬';
holbar('holbar1'); holbar('holbar2');
render();
</script>
</body>
</html>
"""


def main():
    data = build_data()
    OUT_DIR.mkdir(exist_ok=True)
    OUT.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False)), encoding="utf-8")
    print(f"已輸出 {OUT.relative_to(PROJECT)}（{len(data['stations'])} 站、{len(data['days'])} 天）")


if __name__ == "__main__":
    main()
