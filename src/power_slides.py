"""
主題二（臺電）：第 14 頁是開場（分工表，臺鐵反灰），第 15～23 頁是組員做的簡報（原稿第 2～10 頁），內容不改，只有右上角小標題換成 KDD 步驟（TAGS）。
原稿第 1 頁是封面，和開場重複、臺鐵也沒有，所以不放；頁碼改成接續全份（15 / 23…）。

原稿：src/power-peak-ml-v2.3.pptx（章惟善、林冠廷）；用的是 fix_power_layout.py 另存的「_排版修正」版（只調排版，內容不改）。
- make_pptx.py 呼叫 build() 畫開場頁，再呼叫 append_original() 把原稿第 2～10 頁逐頁複製（文字仍可編輯）
- 直接執行本檔：把開場頁和原稿頁面的圖（slides/assets/tpc_original/）寫進網頁簡報
執行方式：python src/power_slides.py
"""

import copy
import html
import re

import runner
from common import PROJECT

HTML = PROJECT / "slides" / "臺鐵車站人數預測.html"
SOURCE = PROJECT / "src" / "power-peak-ml-v2.3_排版修正.pptx"
TOTAL, N_ORIG = 23, 10
START = runner.TPC_START      # 主題二開場是第幾頁
SKIP = 1                       # 原稿前面幾頁不放（封面）
# 主題二配色（沿用臺電組原本的墨綠＋橘，一看就知道換主題了）
SIGN = "0F3D3E"; LANE = "F59E0B"; INK = "162626"; MUTED = "4A6360"; LINE = "C5D8D1"; WHITE = "FFFFFF"; SOFT = "E4EFEB"
BG = "F6F8F7"; GREY = "9AA5A3"; ORANGE = "D97706"; PLAIN = "9A5006"
C0, C1, C2, C3 = "2C6690", "2F9E94", "F6AE2D", "D9263E"      # k-means 四群的顏色（和圖一致）
B = {"bold": True, "color": INK}                              # 粗體重點
G = {"bold": True, "color": SIGN}                             # 墨綠重點
STAR = ("★", {"star": True})                                  # 課本沒教
# 右上角小標題：原稿寫「01 定義主題」等，改成和臺鐵頁一樣的 KDD 步驟（原稿頁碼 → 步驟）；其他內容不動
TAGS = {2: ("01 定義主題", "定義問題"), 3: ("02 介紹資料集", "① 篩選・③ 轉換"), 4: ("03 資料集整理", "② 前置處理・③ 轉換"),
        5: ("04 機器學習預測（一）", "④ 資料採礦"), 6: ("04 機器學習預測（二）", "④ 資料採礦"), 7: ("04 機器學習預測（三）", "④ 資料採礦"),
        8: ("04 機器學習預測（四）", "④ 資料採礦"), 9: ("05 視覺化分析", "⑤ 解譯與評估"), 10: ("06 應用、結論與限制", "知識")}


def retag(els, k):
    """把原稿第 k 頁右上角的小標題換成 KDD 步驟：只換字和膠囊寬度（右邊對齊頁碼牌，算法和臺鐵頁相同），顏色不變。"""
    from pptx.oxml.ns import qn
    old, new = TAGS[k]
    pos = lambda e: tuple(int(e.find(".//" + qn("a:off")).get(v)) for v in "xy") if e.find(".//" + qn("a:off")) is not None else None
    # 同樣的字在第 2 頁內文也有，所以限定在頁面最上面、右半邊
    hit = [e for e in els if "".join(t.text or "" for t in e.iter(qn("a:t"))).strip() == old and pos(e) and pos(e)[1] < 600000 and pos(e)[0] > 6096000]
    assert len(hit) == 1, (k, old, len(hit))
    pill = [e for e in els if pos(e) == pos(hit[0])]                 # 膠囊底框＋文字框，位置一樣
    assert len(pill) == 2, (k, len(pill))
    w = 56 + 30 * sum(1 if ord(c) > 255 else 0.6 for c in new)       # 和 make_pptx.section_tag() 相同
    for e in pill:
        e.find(".//" + qn("a:off")).set("x", str(round((1690 - 28 - w) * 6350)))
        e.find(".//" + qn("a:ext")).set("cx", str(round(w * 6350)))
        ln = e.find(".//" + qn("a:ln"))
        if ln is not None and ln.find(".//" + qn("a:srgbClr")) is not None:
            ln.find(".//" + qn("a:srgbClr")).set("val", SIGN)        # 外框和底色同色（原稿最後一頁是淡色框）
    ts = list(hit[0].iter(qn("a:t")))
    ts[0].text = new
    for t in ts[1:]:
        t.text = ""
    for r in hit[0].iter(qn("a:rPr")):
        r.set("sz", "1500")                                          # 字級和臺鐵頁一樣


# ------------------------------------------------------------------ 各頁
def build(ui):
    # ---------- 14. 主題二開場（臺鐵反灰，版面和主題一開場相同） ----------
    ui.slide("主題二：臺電預測明天的最大用電負載", START, "主題二")
    ui.team()
    ui.img("tpc_logo.png", 96, 828, 140, 140)                   # 臺電標誌（台灣電力公司）
    pw = (1728 - 140 - 32 * 3) / 3
    for i, (b, l) in enumerate([("脊迴歸", [("猜明天最高用電", {}), STAR]), ("上班／放假", "KNN：看用電猜日子"), ("用電日類型", "k-means：分成 4 種")]):
        xx = 96 + 140 + 32 + i * (pw + 32)
        ui.box(xx, 834, pw, 128, fill=WHITE, line=INK, line_w=4, radius=14)
        ui.text(xx + 24, 842, pw - 48, 62, b, size=44, bold=True, color=SIGN, spacing=1.0, anchor="m")
        ui.text(xx + 24, 908, pw - 48, 40, [l], size=24, color=MUTED, spacing=1.0, anchor="m")


def append_original(prs, blank_layout):
    """把原稿每一頁的背景、所有物件和圖片原樣複製到簡報最後面。"""
    from pptx import Presentation
    from pptx.oxml.ns import qn
    src = Presentation(str(SOURCE))
    assert (src.slide_width, src.slide_height) == (prs.slide_width, prs.slide_height) and len(src.slides) == N_ORIG
    for k, old in enumerate(src.slides, 1):
        if k <= SKIP:
            continue
        new = prs.slides.add_slide(blank_layout)
        for sh in list(new.shapes):
            sh._element.getparent().remove(sh._element)
        rid = {}
        for r in old.part.rels.values():                        # 圖片等關聯：複製過來並記下新編號
            if r.is_external:
                rid[r.rId] = new.part.relate_to(r.target_ref, r.reltype, is_external=True)
            elif "image" in r.reltype:
                import io
                _, rid[r.rId] = new.part.get_or_add_image_part(io.BytesIO(r.target_part.blob))
        els = [copy.deepcopy(e) for e in old.shapes._spTree if e.tag not in (qn("p:nvGrpSpPr"), qn("p:grpSpPr"))]
        bg = old._element.cSld.find(qn("p:bg"))
        if bg is not None:
            bg = copy.deepcopy(bg); new._element.cSld.insert(0, bg)
        hit = 0                                                 # 頁碼「02 / 10」改成全份的頁碼「15 / 23」
        for e in els:
            for p in e.iter(qn("a:p")):
                ts = list(p.iter(qn("a:t")))
                if "".join(t.text or "" for t in ts).strip() == f"{k:02d} / {N_ORIG}":
                    ts[0].text = str(START + k - SKIP); hit += 1
                    for t in ts[1:]:
                        t.text = ""
                    r = ts[0].getparent(); small = copy.deepcopy(r)     # 總頁數用小字、灰色，和臺鐵頁一樣
                    small.find(qn("a:t")).text = f" / {TOTAL}"
                    small.find(qn("a:rPr")).set("sz", str(round(int(r.find(qn("a:rPr")).get("sz")) * 0.6)))
                    small.find(qn("a:rPr")).set("b", "0")
                    r.addnext(small)
        assert hit == 1, (k, hit)
        retag(els, k)
        if k == N_ORIG:                                         # 最後一頁只留「謝謝聆聽」
            end = [p for e in els for p in e.iter(qn("a:p")) if "".join(t.text or "" for t in p.iter(qn("a:t"))).startswith("謝謝聆聽")]
            assert len(end) == 1, len(end)
            for j, t in enumerate(end[0].iter(qn("a:t"))):
                t.text = "謝謝聆聽" if j == 0 else ""
        for e in els:                                           # 全份簡報統一用「臺」
            for t in e.iter(qn("a:t")):
                t.text = (t.text or "").replace("台電", "臺電").replace("台鐵", "臺鐵")
        for e in els:
            new.shapes._spTree.append(e)
        for root in els + ([bg] if bg is not None else []):
            for node in root.iter():
                for k, v in list(node.attrib.items()):
                    if k.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"):
                        assert v in rid, (k, v)
                        node.set(k, rid[v])


# ------------------------------------------------------------------ PPTX 畫法：直接用 make_pptx.py 的工具
class PptxUI:
    def __init__(self, m, new):
        self.m, self.new, self.s = m, new, None

    def _segs(self, paras):
        X = {"color": "C2410C", "bold": True, "sup": True}
        def one(p):
            if isinstance(p, str):
                return p
            out = []
            for t, st in p:
                if st.get("star"):
                    st = {**X, "sup": not st.get("big")}
                st = {("font" if k == "num" else k): ("Barlow Condensed" if k == "num" else v) for k, v in st.items()}
                out.append((t, st))
            return out
        return [one(p) for p in paras] if isinstance(paras, list) else paras

    def slide(self, title, page, sec):
        m = self.m
        self.s = self.new()
        m.box(self.s, 0, 0, 1920, 1080, fill=BG)
        self.s.shapes.add_picture(str(m.ASSETS / "tpc_tower.png"), 0, m.px(1000), m.px(1920), m.px(80))     # 底部：高壓電塔
        m.plate(self.s, title, page, sec)

    def team(self):
        self.m.team_table(self.s, active="tpc")

    def plain(self, s, tag="白話"):
        self.m.plain_line(self.s, self._segs([s]) if isinstance(s, list) else s, tag=tag)

    def box(self, *a, **k):
        return self.m.box(self.s, *a, **k)

    def text(self, x, y, w, h, paras, **k):
        k.setdefault("color", INK)
        return self.m.text(self.s, x, y, w, h, self._segs(paras), **k)

    def img(self, name, x, y, w, h):
        self.s.shapes.add_picture(str(self.m.ASSETS / name), *[self.m.px(v) for v in (x, y, w, h)])

    def picture(self, name, x, y, w, h, pad=20):
        self.m.picture(self.s, name, x, y, w, h, pad=pad)

    def table(self, x, y, w, header, rows, col_w, row_h=80, num=(), muted=(), hi=()):
        rows = [[self._segs([c])[0] if isinstance(c, list) else c for c in r] for r in rows]
        self.m.table(self.s, x, y, w, header, rows, col_w=col_w, row_h=row_h, num_cols=num, muted_cols=muted, hi_rows=hi)


# ------------------------------------------------------------------ HTML 畫法：同樣座標的絕對定位
class HtmlUI:
    def __init__(self, team_html):
        self.out, self.team_html, self.open = [], team_html, False

    def _run(self, segs):
        if isinstance(segs, str):
            return html.escape(segs)
        o = ""
        for t, st in segs:
            if st.get("star"):
                o += '<span class="xtra-key">★</span>' if st.get("big") else '<span class="xtra" title="課本沒教、我們多做的">★</span>'
                continue
            css = (f"font-weight:{700 if st['bold'] else 400};" if "bold" in st else "") + (f"color:#{st['color']};" if "color" in st else "") \
                + (f"font-size:{st['size']:g}px;" if "size" in st else "") + ("font-family:'Barlow Condensed','Noto Sans TC';" if st.get("num") else "")
            o += f'<span style="{css}">{html.escape(t)}</span>' if css else html.escape(t)
        return o

    def end(self):
        if self.open:
            self.out.append("</section>\n")
        self.open = False

    def slide(self, title, page, sec):
        self.end(); self.open = True
        focus = "" if sec == "總結" else " focus"
        self.out.append(f'<!-- ======================= {page}. {title} ======================= -->\n<section class="slide tpc" aria-label="{title}">\n'
                        f'    <div class="plate"><h2>{title}</h2></div>\n    <div class="kpost">{page:02d}<small> / {TOTAL}</small></div>\n    <div class="sec{focus}">{sec}</div>\n'
                        '    <img class="tower" src="assets/tpc_tower.png" alt="">')

    def team(self):
        self.out.append(self.team_html)

    def plain(self, s, tag="白話"):
        self.out.append(f'    <p class="plain-line reveal"><span class="ptag">{tag}</span>{self._run(s)}</p>')

    def box(self, x, y, w, h, fill=None, line=None, line_w=0, radius=0):
        self.out.append(f'    <div class="abs" style="left:{x:g}px;top:{y:g}px;width:{w:g}px;height:{h:g}px;border-radius:{radius}px;'
                        + (f"background:#{fill};" if fill else "") + (f"border:{line_w}px solid #{line};" if line else "") + '"></div>')

    def text(self, x, y, w, h, paras, size=30, color=INK, bold=False, align="l", anchor="t", spacing=1.3):
        a = {"l": "left", "c": "center", "r": "right"}[align]; j = {"t": "flex-start", "m": "center", "b": "flex-end"}[anchor]
        ps = "".join(f"<p>{self._run(p)}</p>" for p in (paras if isinstance(paras, list) else [paras]))
        self.out.append(f'    <div class="abs txt" style="left:{x:g}px;top:{y:g}px;width:{w:g}px;height:{h:g}px;justify-content:{j};text-align:{a};'
                        f'font-size:{size:g}px;font-weight:{700 if bold else 400};line-height:{spacing * 1.2:.2f};color:#{color};">{ps}</div>')

    def img(self, name, x, y, w, h):
        self.out.append(f'    <img class="abs" src="assets/{name}" alt="" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px;">')

    def picture(self, name, x, y, w, h, pad=20):
        self.out.append(f'    <div class="fig reveal d1" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px;padding:{pad}px;"><img src="assets/{name}" alt=""></div>')

    def table(self, x, y, w, header, rows, col_w, row_h=80, num=(), muted=(), hi=()):
        th = "".join(f'<th style="width:{c}px;{"text-align:right" if j in num else ""}">{h}</th>' for j, (h, c) in enumerate(zip(header, col_w)))
        tr = ""
        for i, r in enumerate(rows):
            td = "".join(f'<td class="{"n" if j in num else "m" if j in muted else "tag" if j == 0 else ""}">{self._run(c)}</td>' for j, c in enumerate(r))
            tr += f'\n        <tr{" class=hi" if i in hi else ""} style="height:{row_h}px">{td}</tr>'
        self.out.append(f'    <table class="dtable reveal" style="left:{x}px;top:{y}px;width:{w}px;table-layout:fixed;"><tr style="height:52px">{th}</tr>{tr}\n    </table>')


CSS = """/* 臺電樣式開始：主題二換成墨綠＋橘、底部換成高壓電塔（由 src/power_slides.py 產生） */
.slide.tpc { --sign: #0F3D3E; --sign-soft: #E4EFEB; --lane: #F59E0B; --line: #C5D8D1; --muted: #4A6360; --ink: #162626; background: #F6F8F7; }
.tpc .tower { position: absolute; left: 0; bottom: 0; width: 1920px; height: 80px; }
.tpc .abs { position: absolute; box-sizing: border-box; }
.tpc .txt { display: flex; flex-direction: column; }
.tpc .txt p { margin: 0; }
/* 底部進度條與角色（位置由 src/runner.py 算） */
.prog { position: absolute; left: 0; top: 1070px; width: 1920px; height: 10px; }
.prog i { display: block; height: 100%; }
.runner { position: absolute; }
.visible .runner.go { animation: runin 1.2s ease-in-out both; }
.visible .runner.hop { animation: runin 1.2s linear both, hop .15s ease-out 8 alternate; }  /* 電寶：邊跑邊跳 4 步 */
@keyframes runin { from { transform: translateX(var(--dx)); } to { transform: none; } }
@keyframes hop { to { translate: 0 -12px; } }
@media (prefers-reduced-motion: reduce) { .visible .runner.go, .visible .runner.hop { animation: none; } }
/* 臺電樣式結束 */"""


def main():
    s = HTML.read_text(encoding="utf-8")
    # 1) 分工表沿用網頁裡現成的（臺鐵反灰那張）
    team = re.search(r'(    <table class="team reveal">(?:(?!</table>).)*?<tr class="dim"><td class="topic" rowspan="2">臺鐵.*?</p>)', s, re.S).group(1)
    ui = HtmlUI(team); build(ui); ui.end()
    for i in range(1 + SKIP, N_ORIG + 1):                              # 原稿頁面：整頁圖，和 PPTX 一模一樣
        ui.out.append(f'<!-- ======================= {START + i - SKIP}. 臺電原稿第 {i} 頁 ======================= -->\n<section class="slide tpc" aria-label="臺電原稿第 {i} 頁">\n'
                      f'    <img class="abs" src="assets/tpc_original/p{i:02d}.png" alt="臺電簡報第 {i} 頁" style="left:0;top:0;width:1920px;height:1080px;">\n</section>\n')
    body = "<!-- 臺電開始（由 src/power_slides.py 產生，不要手改） -->\n" + "\n".join(ui.out) + "<!-- 臺電結束 -->\n"
    # 2) 換掉舊的主題二頁面
    if "<!-- 臺電開始" in s:
        s = re.sub(r"<!-- 臺電開始.*?<!-- 臺電結束 -->\n", lambda m: body, s, flags=re.S)
    else:
        a = s.index("<!-- ======================= 14. 主題二開場"); b = s.index("</main>")
        s = s[:a] + body + "\n" + s[b:]
    # 3) 樣式
    if "/* 臺電樣式開始" in s:
        s = re.sub(r"/\* 臺電樣式開始.*?/\* 臺電樣式結束 \*/", lambda m: CSS, s, flags=re.S)
    else:
        i = s.index("</style>"); s = s[:i] + CSS + "\n" + s[i:]
    # 4) 前面臺鐵頁的總頁數
    s = re.sub(r'(<div class="kpost">\d\d<small> / )\d+(</small>)', rf"\g<1>{TOTAL}\2", s)
    # 5) 每一頁底部的進度條與角色：先清掉舊的再放
    s = re.sub(r'    <div class="prog".*?</div><img class="runner[^>]*>\n', "", s)
    parts = s.split("</section>"); assert len(parts) == TOTAL + 1, len(parts)
    for k in range(TOTAL):
        r = runner.place(k + 1)
        parts[k] = parts[k].rstrip(" ") + (f'    <div class="prog" style="background:#{r["bg"]}"><i style="width:{r["fill"]:.0f}px;background:#{r["bar"]}"></i></div>'
                    f'<img class="runner {"hop" if r["hops"] else "go"}" src="assets/{r["img"]}" alt="{r["name"]}" style="left:{r["x"]:.0f}px;top:{r["y"]}px;width:{r["w"]}px;height:{r["h"]}px;--dx:{r["dx"]:.0f}px">\n')
    s = "</section>".join(parts)
    HTML.write_text(s, encoding="utf-8")
    print(f"已更新 {HTML.relative_to(PROJECT)}（{s.count('<section')} 頁）")


if __name__ == "__main__":
    main()
