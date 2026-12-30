"""
步驟 10：產生可以匯入 Canva 編輯的 PPTX 簡報 slides/FinalProject_第六組_簡報.pptx

和 HTML 版（slides/臺鐵車站人數預測.html）內容相同、共 23 頁：兩個主題共用的封面、主題一開場（分工表，臺電反灰）、
臺鐵 11 頁（4 分鐘報告版，照課本 KDD 五步驟排列），再來是主題二開場和臺電組原稿 9 頁（不放原稿封面，內容不改，見 power_slides.py）。
備忘稿來自 talk_script.py（8 分鐘講稿）。
用 python-pptx 以 PowerPoint 原生文字框和形狀畫出來，匯入 Canva 後每個字都能改；每頁附講稿（備忘稿）。
小工具函式從主題一 make_pptx.py 複製，只把顏色改成藍色、底部路面改成鐵軌。

版面以 1920×1080 設計：1 px = 6350 EMU；字級 1 px = 0.5 pt。
執行方式：python src/make_pptx.py
"""

import sys

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.parts.image import Image as PptxImage
from pptx.util import Emu, Pt

from pptx.oxml import parse_xml
import power_slides
import runner
import talk_script
from common import PROJECT

SLIDES_DIR = PROJECT / "slides"
ASSETS = SLIDES_DIR / "assets"
OUT = SLIDES_DIR / "FinalProject_第六組_簡報.pptx"

# ---------- 配色（和 HTML 版相同） ----------
BG = "F5F3EE"; SIGN = "1F4E8C"; LANE = "F2B705"; INK = "1D2321"; MUTED = "5D6661"
SOFT = "E3ECF5"; LINE = "D9D5CB"; ROAD = "E6E3DC"; RAIL = "6F6A62"; SLEEPER = "B7AD99"; GREEN = "00B894"; AMBER = "F2A600"; WHITE = "FFFFFF"; BLUE = "257DE0"; ORANGE = "F47230"
TOTAL = 23                     # 總頁數（頁碼牌用）：封面＋臺鐵 12 頁＋臺電開場＋臺電原稿 9 頁
FONT = "Noto Sans TC"          # 中文字型（Canva 有這套）
NUM_FONT = "Barlow Condensed"  # 數字字型


def px(v):
    """設計稿 px → PowerPoint 長度單位 EMU。"""
    return Emu(int(v * 6350))


def rgb(h):
    return RGBColor.from_string(h)


def set_font(run, size, bold=False, color=INK, font=FONT):
    """設定字型；中文要另外設定 ea（東亞字型），不然 PowerPoint 會用預設字型。"""
    run.font.size = Pt(size * 0.5)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)
    run.font.name = font
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", FONT if tag == "a:ea" else font)


def box(slide, x, y, w, h, fill=None, line=None, line_w=0, radius=0, shape=None):
    """畫一個（圓角）矩形。radius 用 px。"""
    kind = shape or (MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE)
    s = slide.shapes.add_shape(kind, px(x), px(y), px(w), px(h))
    if radius and kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = min(0.5, radius / min(w, h))
    if fill:
        s.fill.solid(); s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line); s.line.width = Pt(line_w * 0.5)
    else:
        s.line.fill.background()
    s.shadow.inherit = False  # 不要預設陰影
    s.text_frame.text = ""
    return s


def text(slide, x, y, w, h, paras, size=30, color=INK, bold=False, align="l", anchor="t",
         font=FONT, spacing=1.3, gap=0):
    """
    加文字框。paras 是段落清單，每段可以是：
      - 字串
      - [(文字, {"bold":True, "color":"...", "size":..}), ...] 一段裡有不同樣式
    """
    tb = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    for i, para in enumerate(paras if isinstance(paras, list) else [paras]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
        p.line_spacing = spacing
        if i and gap:
            p.space_before = Pt(gap * 0.5)
        segs = [(para, {})] if isinstance(para, str) else para
        for t, st in segs:
            r = p.add_run(); r.text = t
            sz = st.get("size", size) * (0.7 if st.get("sup") else 1)          # 上標：字小一點
            set_font(r, sz, st.get("bold", bold), st.get("color", color), st.get("font", font))
            if st.get("sup"):
                r.font._element.set("baseline", "30000")                      # 往上提，像右上角的小記號
    return tb


def picture(slide, name, x, y, w, h, pad=20):
    """白色圓角框＋圖，圖依比例縮放置中。"""
    box(slide, x, y, w, h, fill=WHITE, line=LINE, line_w=3, radius=16)
    path = ASSETS / name
    iw, ih = PptxImage.from_file(str(path)).size
    bw, bh = w - 2 * pad, h - 2 * pad
    s = min(bw / iw, bh / ih)
    pw, ph = iw * s, ih * s
    slide.shapes.add_picture(str(path), px(x + pad + (bw - pw) / 2), px(y + pad + (bh - ph) / 2), px(pw), px(ph))


def road(slide, height=72, top=None, gauge=22):
    """底部鐵軌：道碴底色＋枕木＋兩條鋼軌（HTML 版枕木會流動，PPTX 是靜態的）。"""
    box(slide, 0, 1080 - height, 1920, height, fill=ROAD)
    top = top if top is not None else 1080 - 58          # 第一條鋼軌的位置
    for x in range(0, 1920, 64):                          # 枕木
        box(slide, x, top - 4, 18, gauge + 14, fill=SLEEPER)
    for y in (top, top + gauge):                          # 兩條鋼軌
        box(slide, 0, y, 1920, 6, fill=RAIL)


def progress(slide, page):
    """底部進度條＋角色（臺鐵新自強／電寶），換頁時從上一頁的位置跑過來。"""
    r = runner.place(page)
    box(slide, 0, runner.BAR_Y, 1920, runner.BAR_H, fill=r["bg"])
    box(slide, 0, runner.BAR_Y, r["fill"], runner.BAR_H, fill=r["bar"])
    pic = slide.shapes.add_picture(str(ASSETS / r["img"]), px(r["x"]), px(r["y"]), px(r["w"]), px(r["h"]))
    pic.name = r["name"]
    pic._element.nvPicPr.cNvPr.set("descr", r["name"])
    ns = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    slide._element.append(parse_xml(f"""<p:timing {ns}><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>
<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>
<p:par><p:cTn id="3" fill="hold"><p:stCondLst><p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond></p:stCondLst><p:childTnLst>
<p:par><p:cTn id="4" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>
<p:par><p:cTn id="5" presetID="0" presetClass="path" presetSubtype="0" fill="hold" nodeType="withEffect"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>
<p:animMotion origin="layout" path="{runner.motion_path(r)}" pathEditMode="relative" ptsTypes="{'A' * (max(r['hops'], 1) + 1)}"><p:cBhvr><p:cTn id="6" dur="{runner.RUN_MS}" fill="hold"/><p:tgtEl><p:spTgt spid="{pic.shape_id}"/></p:tgtEl><p:attrNameLst><p:attrName>ppt_x</p:attrName><p:attrName>ppt_y</p:attrName></p:attrNameLst></p:cBhvr></p:animMotion>
</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn>
<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst><p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>
</p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>"""))


def plate(slide, title, page, sec=None, xtra_at=None):
    """內頁標題藍色站牌＋右上角頁碼牌＋（可選）章節標籤。
    xtra_at：在標題第幾個字後面插入黃色小星星「★」（課本範圍以外）。"""
    # 估算標題寬度：中文字約 1 個字寬，英數字約 0.55 個字寬
    w = 100 + 54 * sum(1 if ord(c) > 255 else 0.55 for c in title) + (54 * 0.7 if xtra_at is not None else 0)
    box(slide, 96, 60, w + 20, 116, fill=SIGN, radius=18)
    box(slide, 106, 70, w, 96, line=WHITE, line_w=4, radius=11)
    if xtra_at is None:
        segs = title
    else:
        segs = [[(title[:xtra_at], {}), ("★", {"color": LANE, "sup": True}), (title[xtra_at:], {})]]
    text(slide, 106, 70, w, 96, segs, size=54, color=WHITE, bold=True, align="c", anchor="m")
    box(slide, 1690, 72, 134, 68, fill=WHITE, line=INK, line_w=4, radius=12)
    text(slide, 1690, 72, 134, 68, [[(f"{page:02d}", {"font": NUM_FONT, "bold": True, "color": SIGN, "size": 44}),
                                     (f" / {TOTAL}", {"font": NUM_FONT, "color": MUTED, "size": 26})]], align="c", anchor="m")
    if sec:
        section_tag(slide, sec)


# 章節標籤：KDD 五步驟和「知識」用藍底白字，其他（問題定義、總結）用白底灰字
FOCUS = {"主題一", "主題二", "① 篩選・② 前置處理", "② 前置處理・③ 轉換", "① 篩選", "② 前置處理", "③ 轉換", "④ 資料採礦", "⑤ 解譯與評估", "知識"}


def section_tag(slide, sec):
    w = 56 + 30 * sum(1 if ord(c) > 255 else 0.6 for c in sec)  # 依字數估寬度
    x = 1690 - 28 - w  # 放在頁碼牌左邊
    focus = sec in FOCUS
    box(slide, x, 72, w, 68, fill=SIGN if focus else WHITE, line=SIGN if focus else LINE, line_w=4, radius=34)
    text(slide, x, 72, w, 68, sec, size=30, bold=True, color=WHITE if focus else MUTED, align="c", anchor="m")


def post(slide, x, y, w, h, big, unit, label, big_size=84):
    """白色數字牌：大數字＋說明。"""
    box(slide, x, y, w, h, fill=WHITE, line=INK, line_w=4, radius=14)
    text(slide, x + 28, y + 16, w - 56, big_size + 10,
         [[(big, {"font": NUM_FONT, "bold": True, "color": SIGN, "size": big_size}),
           (unit, {"font": NUM_FONT, "bold": True, "color": SIGN, "size": big_size * 0.48})]])
    ly = y + 16 + big_size * 1.15 + 6  # 說明文字放在大數字下面，留一點空隙
    text(slide, x + 28, ly, w - 56, y + h - ly - 8, label, size=26 if big_size > 80 else 24, color=MUTED)


def bullets(slide, x, y, w, items, size=30, gap=26, item_h=None):
    """左邊黃線的重點清單。items：每項是 (標題, 說明) 或段落 list。"""
    cy = y
    for head, body in items:
        n_lines = 1 + max(1, -(-len(body) * size // (w - 32)))  # 粗估行數
        h = item_h or int(n_lines * size * 1.5 + 8)
        box(slide, x, cy, 8, h, fill=LANE)
        text(slide, x + 32, cy + 2, w - 32, h, [[(head, {"bold": True})], body], size=size, spacing=1.35)
        cy += h + gap
    return cy


def table(slide, x, y, w, header, rows, col_w, row_h=80, head_h=52, size=23, num_cols=(), muted_cols=(), hi_rows=(), bold_cols=(0,)):
    """原生表格（匯入 Canva 也能改字）。每格可以是字串，或 [(文字, 樣式), ...]。
    num_cols：數字欄（藍色粗體、靠右）；muted_cols：灰色小字欄；hi_rows：淡藍底的重點列（從 0 算）。"""
    shp = slide.shapes.add_table(len(rows) + 1, len(header), px(x), px(y), px(w), px(head_h + row_h * len(rows)))
    tbl = shp.table
    tbl.first_row, tbl.horz_banding = True, False
    for i, cw in enumerate(col_w):
        tbl.columns[i].width = px(cw)
    tbl.rows[0].height = px(head_h)
    for r in range(1, len(rows) + 1):
        tbl.rows[r].height = px(row_h)

    def fill_cell(cell, segs, fill, sz, color, bold, align, font=FONT):
        cell.fill.solid(); cell.fill.fore_color.rgb = rgb(fill)
        cell.margin_left = cell.margin_right = px(14); cell.margin_top = cell.margin_bottom = px(4)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame; tf.word_wrap = True
        p = tf.paragraphs[0]; p.alignment = align
        for t, st in ([(segs, {})] if isinstance(segs, str) else segs):
            run = p.add_run(); run.text = t
            set_font(run, st.get("size", sz) * (0.7 if st.get("sup") else 1), st.get("bold", bold),
                     st.get("color", color), st.get("font", font))
            if st.get("sup"):
                run.font._element.set("baseline", "30000")       # 上標（★）

    for j, h in enumerate(header):
        fill_cell(tbl.cell(0, j), h, SIGN, size - 1, WHITE, True, PP_ALIGN.RIGHT if j in num_cols else PP_ALIGN.LEFT)
    for i, row in enumerate(rows, start=1):
        bg = SOFT if (i - 1) in hi_rows else WHITE
        for j, v in enumerate(row):
            if j in num_cols:
                fill_cell(tbl.cell(i, j), v, bg, 30, SIGN, True, PP_ALIGN.RIGHT, font=NUM_FONT)
            elif j in muted_cols:
                fill_cell(tbl.cell(i, j), v, bg, size - 2, MUTED, False, PP_ALIGN.LEFT)
            else:
                fill_cell(tbl.cell(i, j), v, bg, size, INK, j in bold_cols, PP_ALIGN.LEFT)
    return tbl


def warn_sign(slide, x, y, s=64):
    """黃色菱形警告標誌。"""
    d = box(slide, x, y, s, s, fill=LANE, line=INK, line_w=4, shape=MSO_SHAPE.DIAMOND)
    text(slide, x, y, s, s, "!", size=38, bold=True, align="c", anchor="m")
    return d


PLAIN = "8A5D00"  # 白話說明用的深黃褐色
XTRA = "C2410C"   # ★＝課本 F2745 範圍以外、我們多做的：右上角橘色小星星
X = {"color": XTRA, "bold": True, "sup": True}
XK = {"color": XTRA, "bold": True}                  # 說明列用的正常大小星星


def plain_line(slide, s, tag="白話"):
    """標題下方一行說明：黃色小標籤（預設「白話」）＋用日常語言解釋專有名詞。"""
    box(slide, 100, 192, 80, 42, fill=LANE, radius=8)
    text(slide, 100, 192, 80, 42, tag, size=24, bold=True, align="c", anchor="m")
    text(slide, 198, 188, 1620, 50, s, size=28, color=PLAIN, bold=True, anchor="m")


def notes(slide, s):
    slide.notes_slide.notes_text_frame.text = s




def group_card(slide, x, y, w, h, color, title, body, title_size=30, body_size=24):
    """左邊一條彩色粗線的白卡（分群結果用）。"""
    box(slide, x, y, w, h, fill=WHITE, line=LINE, line_w=3, radius=14)
    box(slide, x, y, 14, h, fill=color)
    text(slide, x + 40, y + 12, w - 60, title_size + 14, title, size=title_size, bold=True, spacing=1.0)
    text(slide, x + 40, y + 20 + title_size * 1.25, w - 60, h - title_size * 1.25 - 26, body, size=body_size, color=MUTED, spacing=1.35)


# ---------- 分工表（每個主題開場各放一次，不是這個主題的列反灰） ----------
TEAM = [("tra", "臺鐵", "116 春節運輸量", "組長", "吳承誼", "1411435015", "30%", ['專案製作', '資料整理、模型、分析']),
        ("tra", None, None, "組員", "曾仁宥", "1411435014", "20%", ['文件、簡報、數據驗證', '主要上台報告']),
        ("tpc", "臺電", "明天最大用電負載", "組員", "章惟善", "1411435022", "30%", ['專案製作', '資料整理、模型、分析']),
        ("tpc", None, None, "組員", "林冠廷", "1411435033", "20%", ['文件、簡報、數據驗證', '主要上台報告'])]
DIM_TXT, DIM_BG = "C2C4C6", "F1F0EC"


def team_table(slide, active):
    """active："tra"＝主題一（臺電反灰）；"tpc"＝主題二（臺鐵反灰）。"""
    x, y, w = 96, 252, 1728
    head_h, row_h = 72, 100
    pct = [14, 8, 8, 12, 17, 11, 30]
    col_w = [w * c / 100 for c in pct]
    shp = slide.shapes.add_table(5, 7, px(x), px(y), px(w), px(head_h + row_h * 4))
    tbl = shp.table
    tbl.first_row, tbl.horz_banding = True, False
    for i, cw in enumerate(col_w):
        tbl.columns[i].width = px(cw)
    tbl.rows[0].height = px(head_h)
    for r in range(1, 5):
        tbl.rows[r].height = px(row_h)

    def put(cell, paras, fill):
        cell.fill.solid(); cell.fill.fore_color.rgb = rgb(fill)
        cell.margin_left = cell.margin_right = px(10); cell.margin_top = cell.margin_bottom = px(4)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame; tf.word_wrap = True
        for i, (t, size, bold, color, font) in enumerate(paras):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = PP_ALIGN.CENTER
            run = para.add_run(); run.text = t
            set_font(run, size, bold, color, font)

    for j, h in enumerate(["主題", "比例", "職稱", "姓名", "學號", "個人比例", "負責內容"]):
        put(tbl.cell(0, j), [(h, 30, True, WHITE, FONT)], SIGN)
    for i, (key, topic, sub, role, name, sid, share, duty) in enumerate(TEAM, start=1):
        dim = key != active
        on = key == active
        bg = DIM_BG if dim else (SOFT if on else WHITE)
        c = lambda col: DIM_TXT if dim else col               # 反灰：字改淺灰
        if topic:                                             # 主題、比例：上下兩列合併
            tbl.cell(i, 0).merge(tbl.cell(i + 1, 0))
            tbl.cell(i, 1).merge(tbl.cell(i + 1, 1))
            put(tbl.cell(i, 0), [(topic, 44, True, c(SIGN), FONT), (sub, 24, True, c(MUTED), FONT)], bg)
            put(tbl.cell(i, 1), [("50%", 56, True, c(SIGN), NUM_FONT)], bg)
        put(tbl.cell(i, 2), [(role, 36, False, c(INK), FONT)], bg)
        put(tbl.cell(i, 3), [(name, 40, True, c(INK), FONT)], bg)
        put(tbl.cell(i, 4), [(sid, 40, True, c(INK), NUM_FONT)], bg)
        put(tbl.cell(i, 5), [(share, 40, True, c(INK), NUM_FONT)], bg)
        put(tbl.cell(i, 6), [(duty[0], 28, True, c(INK), FONT), (duty[1], 28, False, c(INK), FONT)], bg)
    # 格線（和 HTML 版一樣）：同一主題兩列之間只畫右邊，兩個主題之間整條畫；直線分開「主題、比例」和成員欄
    for k in (1, 2, 3):
        lx = x if k == 2 else x + col_w[0] + col_w[1]
        box(slide, lx, y + head_h + row_h * k - 1, x + w - lx, 3, fill=LINE)
    for cx in (x + col_w[0], x + col_w[0] + col_w[1]):
        box(slide, cx - 1, y + head_h, 3, row_h * 4, fill=LINE)
    box(slide, x, y, w, head_h + row_h * 4, line=INK, line_w=4)          # 外框
    if active:                                                # 正在報告的主題：左邊一條黃線
        k = 0 if active == "tra" else 2
        box(slide, x, y + head_h + row_h * k, 12, row_h * 2, fill=LANE)
    bottom = y + head_h + row_h * 4
    text(slide, 100, bottom + 16, 1720, 40, "每個主題各占 50%（30%＋20%），四人合計 100%",
         size=26, color=MUTED)
    return bottom


# ===================================================================
# 各頁內容
# ===================================================================

def why_cards(slide, cards, y=250, h=450):
    """選模型頁：三張「問題 → 方法 → 為什麼」卡片。cards＝[(標籤, 問題, 方法, [理由...]), ...]"""
    w = (1728 - 72) / 3
    for i, (tag, q, m, reasons) in enumerate(cards):
        x = 96 + i * (w + 36)
        box(slide, x, y, w, h, fill=WHITE, line=LINE, line_w=3, radius=16)
        box(slide, x + 34, y + 28, 30 * len(tag) + 40, 44, fill=LANE, line=INK, line_w=3, radius=10)   # 黃色小標籤
        text(slide, x + 34, y + 28, 30 * len(tag) + 40, 44, tag, size=24, bold=True, align="c", anchor="m")
        text(slide, x + 34, y + 88, w - 68, 50, q, size=30, bold=True)                    # 要回答的問題
        text(slide, x + 34, y + 146, w - 68, 60, m if isinstance(m, str) else [m], size=42, bold=True, color=SIGN)  # 選用的方法
        box(slide, x + 34, y + 214, w - 68, 3, fill=LINE)
        text(slide, x + 34, y + 232, w - 68, h - 250,
             [[("✓  ", {"bold": True, "color": SIGN})] + ([(r, {})] if isinstance(r, str) else r) for r in reasons],
             size=26, spacing=1.5)


def build():
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(1920), px(1080)
    blank = prs.slide_layouts[6]

    def new():
        s = prs.slides.add_slide(blank)
        s.background.fill.solid(); s.background.fill.fore_color.rgb = rgb(BG)
        return s

    G = {"bold": True, "color": SIGN}      # 藍色粗體（重點數字）
    K = {"bold": True, "color": INK}       # 黑色粗體

    # ---------- 1. 封面（兩個主題共用） ----------
    s = new()
    box(s, 120, 120, 1260, 560, fill=SIGN, radius=28)
    box(s, 136, 136, 1228, 528, line=WHITE, line_w=6, radius=18)
    text(s, 212, 184, 1100, 50, "資料科學 期末報告｜第六組", size=30, color=WHITE, bold=True)
    text(s, 212, 242, 1100, 170, "Final Project", size=150, color=WHITE, bold=True, font=NUM_FONT, spacing=1.0)
    for i, (tag, t) in enumerate([("主題一", "臺鐵運輸量預測（116 春節）"), ("主題二", "臺電預測明天的最大用電負載")]):
        yy = 456 + i * 74
        box(s, 212, yy + 8, 110, 46, fill=LANE, radius=10)
        text(s, 212, yy + 8, 110, 46, tag, size=26, bold=True, align="c", anchor="m")
        text(s, 344, yy, 980, 62, t, size=44, bold=True, color=WHITE, anchor="m")
    for i, (b, l) in enumerate([("臺鐵", "主題一：吳承誼・曾仁宥"), ("臺電", "主題二：章惟善・林冠廷"), ("KDD", "從資料找出知識的五步驟")]):
        y = 120 + i * 197                                       # 三張卡片和藍牌上下對齊
        box(s, 1460, y, 340, 166, fill=WHITE, line=INK, line_w=4, radius=14)
        text(s, 1488, y + 24, 284, 80, b, size=60, bold=True, color=SIGN, spacing=1.0)
        text(s, 1488, y + 104, 284, 40, l, size=24, color=MUTED, spacing=1.0)
    # 下方：組別牌＋四張名牌（姓名、學號）
    box(s, 120, 740, 184, 108, fill=SIGN, radius=14)
    box(s, 128, 748, 168, 92, line=WHITE, line_w=3, radius=10)
    text(s, 120, 740, 184, 108, "No.6", size=52, bold=True, color=WHITE, font=NUM_FONT, align="c", anchor="m", spacing=1.0)
    for i, (n, no) in enumerate([("吳承誼", "1411435015"), ("曾仁宥", "1411435014"), ("章惟善", "1411435022"), ("林冠廷", "1411435033")]):
        x = 328 + i * 373
        box(s, x, 740, 353, 108, fill=WHITE, line=INK, line_w=4, radius=14)
        box(s, x + 24, 764, 8, 60, fill=LANE)
        text(s, x + 50, 752, 290, 48, n, size=34, bold=True, anchor="m", spacing=1.0)
        text(s, x + 50, 798, 290, 40, no, size=34, color=MUTED, font=NUM_FONT, anchor="m", spacing=1.0)
    road(s, height=150, top=1080 - 110, gauge=38)

    # ---------- 2. 主題一開場（臺電反灰） ----------
    s = new(); plate(s, "主題一：臺鐵運輸量預測（116 春節）", 2, "主題一")
    team_table(s, active="tra")
    s.shapes.add_picture(str(ASSETS / "tra_logo.png"), px(96), px(828), px(140), px(140))   # 臺鐵標誌（國營臺灣鐵路公司）
    pw = (1728 - 140 - 32 * 3) / 3
    for i, (b, l) in enumerate([("脊迴歸", [("猜下個月人數", {}), ("★", X)]), ("旺淡月", "KNN：提早安排人力"), ("車站類型", "k-means：分成 4 種")]):
        xx = 96 + 140 + 32 + i * (pw + 32)
        box(s, xx, 834, pw, 128, fill=WHITE, line=INK, line_w=4, radius=14)
        text(s, xx + 24, 846, pw - 48, 60, b, size=44, bold=True, color=SIGN, spacing=1.0)
        text(s, xx + 24, 912, pw - 48, 40, [l] if isinstance(l, list) else l, size=24, color=MUTED, spacing=1.0)
    road(s)

    # ---------- 3. 主題與資料（① 篩選＋② 前置處理） ----------
    s = new(); plate(s, "主題：猜下個月臺中各站有多少人", 3, "① 篩選・② 前置處理")
    plain_line(s, "只用「這個月開始前就知道」的資訊，提早一個月猜各站人數 → 給臺鐵排班、站務人力、地方接駁當參考", tag="問題")
    cols = [("① 選資料", [("臺鐵每日各站進出站人數", "2005～2026 年、178 萬筆；預測目標是「進站人數」"),
                          ("車站基本資料＋辦公日曆表", "縣市、經緯度；每月放假天數、春節"),
                          ("✗ 不用同月的出站人數", "和進站幾乎一樣，當特徵等於偷看答案")]),
            ("② 整理資料", [("合併四種格式", "欄位名稱、檔案格式不同 → 程式自動統一；原始檔不改"),
                            ("舊站碼用站名對應", "2019 年前站碼不同（台／臺、改名站）"),
                            ("0 天缺漏、0 筆重複", "56 筆負數改成缺值；標出疫情三級警戒")])]
    for i, (head, items) in enumerate(cols):
        x = 96 + i * (844 + 40)
        box(s, x, 262, 844, 520, fill=WHITE, line=LINE, line_w=3, radius=16)
        text(s, x + 40, 292, 760, 56, head, size=40, bold=True, color=SIGN)
        for j, (t, d) in enumerate(items):
            y = 372 + j * 124
            box(s, x + 40, y, 8, 96, fill=LANE)
            text(s, x + 70, y, 740, 46, t, size=32, bold=True, spacing=1.1)
            text(s, x + 70, y + 52, 740, 40, d, size=26, color=MUTED, spacing=1.1)
    box(s, 96, 812, 330, 70, fill=WHITE, line=XTRA, line_w=3, radius=12)   # ★ 的說明
    text(s, 122, 812, 290, 70, [[("★", XK), ("＝課本（F2745）沒教", {})]],
         size=26, anchor="m")
    road(s)

    # ---------- 4. 人數時空分佈 ----------
    s = new(); plate(s, "20 年人數多 7 成，各站型態不同", 4, "② 前置處理")
    picture(s, "tra_trend.png", 96, 250, 1080, 600)
    picture(s, "tra_taichung_weekend.png", 1216, 250, 608, 430, pad=12)
    bullets(s, 1216, 706, 608, [
        ("全國", [("每天 ", {}), ("40 萬人", G), ("（2005 年）→ ", {}), ("68 萬人", G), ("（2025 年）", {})]),
        ("臺中各站型態不同", "大慶平日多、臺中週末多"),
    ], size=26, item_h=74, gap=14)
    text(s, 100, 870, 1720, 50, "灰色＝疫情三級警戒，每天掉到 15 萬人以下；2024 年起已超過疫情前", size=27, color=MUTED)
    road(s)

    # ---------- 5. 前處理：做了什麼、變成怎樣 ----------
    s = new(); plate(s, "前處理：做了什麼、變成怎樣", 5, "② 前置處理・③ 轉換")
    plain_line(s, "把原始資料一步一步整理成模型能用的表；每個線索換成同一把尺，只用訓練資料算")
    table(s, 96, 250, 910, ["做了什麼", "變成怎樣"], [
        ["① 合併 4 種格式", [("1 張表、", {}), ("178 萬", {"bold": True}), ("列（一站一天）", {})]],
        ["② 統一站碼、站名", "對不到的只剩 0.6%（現在的車站名單裡沒有）"],
        ["③ 負數改缺值、查重複", "56 列負數改成缺值；重複 0 列、缺漏 0 天"],
        ["④ 每天加總成每月", "臺中 18 站 × 155 個月＋5 個新站 × 98 個月＝3,280 列；找出上個月、去年同月"],
        [[("⑤ 人數取 log", {}), ("★", X)], "每月 467 人～91 萬人，差約 2,000 倍 → 取 log 後變成 6.1～13.7，差距拉近"],
        ["⑥ 標準化（Z-score）", [("每個線索都變成", {}), ("平均 0、標準差 1", {"bold": True})]],
    ], col_w=[330, 580], row_h=84, hi_rows=(5,))
    picture(s, "preprocess_slide.png", 1036, 250, 788, 562, pad=12)
    text(s, 100, 830, 1724, 120, [
        [("標準化", K), ("（Z-score）＝（x − 平均）÷ 標準差 → 平均 0、標準差 1，沒有固定上下限", {})],
        [("正規化", K), ("（Min-Max）＝（x − 最小）÷（最大 − 最小）→ 壓到 0～1，比較怕極端值（例如疫情、媽祖遶境的月份）", {})],
        [("兩種都測過", K), ("：KNN 模擬考（滿分 1 分）", {}), ("標準化 0.58 分", G), (" ＞ 正規化 0.54 分 ＞ 都不做 0.52 分 → ", {}), ("選標準化", K), ("；只用訓練資料算", {})]],
         size=24, color=MUTED, spacing=1.35)
    road(s)

    # ---------- 6. 相關分析：皮爾森 r 與 R² ----------
    s = new(); plate(s, "相關分析：上個月和這個月強正相關", 6, "③ 轉換")
    plain_line(s, "r＝兩個數一起變的程度（−1～+1）；R²＝r²＝只靠這個線索能解釋幾成；皮爾森相關係數，只用訓練資料")
    table(s, 96, 250, 1210, ["線索", "r", "R²", "判讀", [("同站比 r", {}), ("★", X)], "為什麼"], [
        ["上個月人數", "+0.98", "0.96", "強正相關", "+0.70", "人潮有慣性：這個月多，下個月也多"],
        ["去年同月人數", "+0.96", "0.93", "強正相關", "+0.41", "季節規律每年重複；但疫情前後變化大"],
        ["放假天數", "+0.03", "0.00", "幾乎無相關", "+0.13", "通勤站放假人少、返鄉站人多，互相抵銷"],
        ["春節天數", "+0.02", "0.00", "幾乎無相關", "+0.09", "同上：返鄉站多、通勤站少"],
        ["當月天數", "0.00", "0.00", "幾乎無相關", "−0.02", "每月只差 1～3 天，影響太小"],
        ["三級警戒天數", "−0.17", "0.03", "弱負相關", "−0.66", "警戒時大家不出門；只有 2021 年 3 個月"],
    ], col_w=[220, 96, 96, 170, 140, 488], row_h=80, num_cols=(1, 2, 4), muted_cols=(5,), hi_rows=(0, 1))
    picture(s, "corr_heatmap_slide.png", 1338, 250, 486, 450, pad=10)
    box(s, 1338, 722, 8, 74, fill=LANE)
    text(s, 1370, 722, 454, 74, [[("上個月 vs 去年同月 ", {}), ("r＝0.96", G), ("：說同一件事 → 用脊迴歸穩住", {})]],
         size=24, spacing=1.35)
    text(s, 100, 838, 1724, 80, ["判讀：|r| ≥ 0.7 強、0.4～0.7 中度、0.1～0.4 弱、＜0.1 幾乎無相關｜人數都先取 log（課本 13-1）",
                                 "同站比＝每站減掉自己的平均，扣掉「大站一直大」：上個月仍有 0.70（強），所以 0.98 不全是假象；三級警戒變成 −0.66"],
         size=22, color=MUTED, spacing=1.5)
    road(s)

    # ---------- 7. 選模型 ----------
    s = new(); plate(s, "選模型：先看問題，再挑方法", 7, "④ 資料採礦")
    plain_line(s, "答案是數字 → 迴歸；答案是選項 → 分類；沒有答案 → 分群")
    rows = [("猜數字", [("脊迴歸", {}), ("★", X)],
             [("下個月各站幾人？比了 5 種", {}), ("★", X), ("，脊迴歸最穩、最準", {})]),
            ("猜類別", [("KNN", {})], [("下個月是旺、平、淡月？找最像的 5 個例子來投票", {})]),
            ("沒有答案", [("k-means", {})], [("全國車站分幾種？電腦自己分堆，群數看手肘法", {}), ("★", X)])]
    for i, (tag, m, d) in enumerate(rows):
        y = 250 + i * 163
        box(s, 96, y, 904, 147, fill=WHITE, line=LINE, line_w=3, radius=16)
        tw = 30 * len(tag) + 40
        box(s, 124, y + 22, tw, 44, fill=LANE, line=INK, line_w=3, radius=10)           # 黃色小標籤
        text(s, 124, y + 22, tw, 44, tag, size=24, bold=True, align="c", anchor="m")
        text(s, 124 + tw + 18, y + 14, 700, 60, [m], size=38, bold=True, color=SIGN, anchor="m")   # 選用的方法
        text(s, 124, y + 86, 860, 50, [d], size=26)
    picture(s, "model_comparison_slide.png", 1030, 250, 794, 400, pad=12)
    text(s, 1034, 662, 790, 70, [[("不選隨機森林、梯度提升", K), ("：背過的很準、沒看過的就變差（背答案）", {})], [("不選 KNN 迴歸", K), ("：誤差最大", {})]],
         size=23, color=MUTED, spacing=1.35)
    # 下方：資料怎麼切（依時間，不打散）
    box(s, 96, 746, 1728, 112, fill=WHITE, line=INK, line_w=4, radius=14)
    box(s, 98, 748, 144, 108, fill=ROAD)
    box(s, 242, 748, 1296, 108, fill=SIGN)
    box(s, 1538, 748, 284, 108, fill=LANE)
    text(s, 118, 748, 120, 108, ["2014", [("缺前一年日曆", {"size": 20})]], size=30, bold=True, color=MUTED, anchor="m")
    text(s, 266, 748, 1250, 108, ["訓練 2015～2023 年", [("挑模型、調參數都只用這段，逐年模擬考", {"size": 24, "bold": False}), ("★", {"size": 24, "color": LANE, "sup": True})]],
         size=30, bold=True, color=WHITE, anchor="m")
    text(s, 1562, 748, 250, 108, ["測試 35 個月", [("2024/1～2026/11", {"size": 24, "bold": False})]], size=30, bold=True, anchor="m")
    text(s, 100, 884, 1720, 50, [[('共同原則：每個方法都拿來和最簡單的猜法比 → ', {}), ('照抄去年同月', {'bold': True, 'color': '1D2321'}), ('★', X)]], size=28, color=MUTED)
    road(s)

    # ---------- 8. KNN ----------
    s = new(); plate(s, "KNN：旺淡月猜對 6 成，錯多半只差一級", 8, "④ 資料採礦")
    plain_line(s, "KNN＝找最像的 k 個例子投票（右上：k＝5 最好）；旺淡＝跟這一站自己過去 12 個月比")
    picture(s, "knn_confusion_slide.png", 96, 250, 720, 610, pad=14)
    picture(s, "knn_k_selection_slide.png", 856, 250, 968, 360, pad=10)
    bullets(s, 856, 640, 968, [
        ("選 k", [("試 k＝1～41，", {}), ("k＝5", G), (" 模擬考最好（上圖）", {})]),
        ("猜對 59%", "全部猜「平月」只有 49%"),
        ("猜錯的 92% 只差一級", "旺↔平、平↔淡，很少旺淡顛倒"),
    ], size=26, item_h=72, gap=10)
    text(s, 100, 880, 1720, 50, "混淆矩陣：藍＝猜對，白＝差一級，黃＝差兩級（旺淡顛倒）", size=27, color=MUTED)
    road(s)

    # ---------- 9. k-means ----------
    s = new(); plate(s, "k-means：全國車站分成 4 種", 9, "④ 資料採礦")
    plain_line(s, "不給答案，讓電腦依人數、假日比、春節比，自己把 172 個車站分堆")
    picture(s, "kmeans_scatter.png", 96, 250, 1000, 660)
    groups = [(BLUE, "大型轉運站・34 站", "每天約 8,500 人｜臺北、桃園、臺中、臺南"),
              (ORANGE, "通勤站・86 站", "假日比平日少 8%｜南港、汐科、五權"),
              (GREEN, "假日／返鄉站・46 站", "假日多 4 成、春節多 5 成｜礁溪、大甲、沙鹿"),
              (AMBER, "活動尖峰站・6 站", "平常人少、偶爾暴增｜白沙屯、光復、臺中港")]
    for i, (c, hd, body) in enumerate(groups):
        group_card(s, 1140, 250 + i * 136, 684, 120, c, hd, body)
    text(s, 1140, 796, 684, 124, [[("分 ", {}), ("4 群", K), ("最合適：看手肘法", {}), ("★", X), ("；活動尖峰站的尖峰日，和白沙屯媽祖進香、光復災後志工的日期對得上（新聞查證）", {})]],
         size=24, color=MUTED, spacing=1.45)
    road(s)

    # ---------- 10. 迴歸結果 ----------
    s = new(); plate(s, "迴歸誤差 8.1%，照抄去年 9.0%", 10, "⑤ 解譯與評估")
    plain_line(s, [[("誤差率", {}), ("★", X), ("＝平均猜錯幾 %，越小越準；用模型沒看過的 2024～2026 年來考", {})]])
    for i, (b, u, l) in enumerate([("8.1", "%", "23 站平均誤差率（照抄去年 9.0%）"), ("4.1", "%", "臺中站誤差率（照抄去年 7.0%）"),
                                   ("18", " 站（共 23 站）", "比「照抄去年」準的車站數")]):
        post(s, 96 + i * (557 + 28), 250, 557, 160, b, u, l, big_size=64)
    picture(s, "regression_taichung_station.png", 96, 436, 900, 440, pad=14)
    picture(s, "regression_residuals.png", 1024, 436, 800, 440, pad=12)
    text(s, 100, 892, 900, 40, "實際 vs 預測：疫後人數回升，照抄去年會猜太少", size=24, color=MUTED)
    text(s, 1028, 892, 800, 40, "殘差圖（課本 15-3-4）：最大的誤差在媽祖遶境的 4、5 月", size=24, color=MUTED)
    road(s)

    # ---------- 11. 連假預測與 116 年春節 ----------
    s = new(); plate(s, "連假預測：116 春節初三最擠", 11, "⑤ 解譯與評估")
    plain_line(s, "用去年的連假猜今年：連假那天是平常的幾倍 × 今年的平常人數")
    bullets(s, 96, 250, 600, [
        ("全國回測兩年", [("連假總量誤差 ", {}), ("5.0%", G), ("、", {}), ("7.2%", G), ("（颱風那次不算）", {})]),
        ("全國最擠那天", [("15 個連假猜中 ", {}), ("11 個", G)]),
        ("116 春節", [("迴歸和照抄去年", {}), ("取平均", K), ("（回測時每天誤差最小）", {})]),
    ], size=27, item_h=130, gap=20)
    picture(s, "holiday_spring_2027.png", 730, 250, 1094, 436, pad=12)
    box(s, 730, 716, 150, 160, fill=LANE, line=INK, line_w=3, radius=12)     # 黃色標籤：提醒這些數字是「預測」
    text(s, 730, 716, 150, 160, ["116 春節", "預測"], size=26, bold=True, align="c", anchor="m")
    w3 = (1094 - 150 - 48) / 3
    for i, (b, u, l) in enumerate([("637", " 萬人次", "全國 9 天合計"), ("85", " 萬人次", "全國最擠：2/8 初三"), ("78", " 萬人次", "臺中市 9 天合計")]):
        post(s, 730 + 166 + i * (w3 + 16), 716, w3, 160, b, u, l, big_size=60)
    text(s, 734, 886, 1090, 72, ["9 天＝放假 7 天＋前後各一天；陰影＝回測時「每天」的平均誤差（全國 ±8%）", "陰影不是保證：颱風、新班次，模型都不知道"], size=22, color=MUTED)
    road(s)

    # ---------- 12. 應用：春節疏運小工具 ----------
    s = new(); plate(s, "應用：116 春節哪天加開、哪裡接駁", 12, "知識")
    plain_line(s, "把預測做成網頁小工具：點日期、選車站，馬上看到要不要加開、幾點要接駁")
    picture(s, "app_national.png", 96, 240, 860, 620, pad=10)
    picture(s, "app_station.png", 976, 240, 860, 620, pad=10)
    text(s, 100, 876, 1730, 44, [[("116 春節預測", K), ("：初二～初五多 10～19%，時刻表加開 0 班 → ", {}), ("粗估要加開約 190 班", K),
                                 ("；臺中站初三約 3.8 萬人下車 → 接駁對準 14–15、18–20 點", {})]], size=26, color=MUTED)
    text(s, 100, 922, 1730, 36, "＊加開班次照 115 年「每多幾人加開 1 班」的比例換算；臺鐵沒有公開每小時人數，時段用「對號列車到站班次」代替", size=22, color=MUTED)
    road(s)

    # ---------- 13. 總結 ----------
    s = new(); plate(s, "主題一總結", 13, "總結")
    rows = [("① 篩選", [("只用「這個月開始前就知道」的資訊；不用同月出站人數", {})]),
            ("② 前置處理", [("四種格式合併、舊站碼用站名對應；178 萬筆，0 天缺漏、0 筆重複", {})]),
            ("③ 轉換", [("人數取 log", {}), ("★", X), ("、標準化（Z-score，只用訓練資料）；上個月人數 r＝0.98、R²＝0.96 強正相關", {})]),
            ("④ 資料採礦", [("依問題選方法：迴歸猜人數、KNN 分旺淡月、k-means 把 172 站分 4 型", {})]),
            ("⑤ 解譯與評估", [("迴歸誤差 ", {}), ("8.1%", G), ("（照抄去年 9.0%）・KNN 旺淡月猜對 59%・全國連假誤差約 ", {}), ("5～7%", G)]),
            ("知識", [("車站分成 ", {}), ("4", G), (" 型 → 排班預警；", {}), ("116 春節（預測）", K), ("約 ", {}), ("637 萬", G), ("人次、粗估加開約 ", {}), ("190 班", G), ("★", X)])]
    for i, (k, segs) in enumerate(rows):
        y = 250 + i * 86
        box(s, 96, y, 1728, 76, fill=WHITE, line=LINE, line_w=3, radius=14)
        box(s, 124, y + 14, 230, 48, fill=SIGN, radius=24)
        text(s, 124, y + 14, 230, 48, k, size=28, bold=True, color=WHITE, align="c", anchor="m")
        text(s, 384, y, 1420, 76, [segs], size=28, anchor="m")
    text(s, 96, 800, 1300, 100, [[("限制：", K), ("只有每天每站的總數，沒有起訖站與時段；閘門計數不等於旅客數；測試期只有 35 個月", {})],
                                 [("★", XK), ("＝課本（F2745）沒教", {})]],
         size=27, color=MUTED, spacing=1.6)
    box(s, 1500, 800, 324, 110, fill=SIGN, radius=16)
    box(s, 1509, 809, 306, 92, line=WHITE, line_w=4, radius=10)
    text(s, 1509, 809, 306, 92, "接主題二 →", size=44, color=WHITE, bold=True, align="c", anchor="m")
    road(s)

    # ---------- 14. 主題二開場；15～23. 臺電組原稿（內容不改） ----------
    g = globals(); old = {k: g[k] for k in ("SIGN", "LANE", "LINE", "INK", "MUTED", "PLAIN", "SOFT")}
    g.update({k: getattr(power_slides, k) for k in old})
    power_slides.build(power_slides.PptxUI(sys.modules[__name__], new))
    g.update(old)
    power_slides.append_original(prs, prs.slides[0].slide_layout)

    # 每頁備忘稿：統一用 talk_script.py 的 8 分鐘講稿
    assert len(prs.slides) == len(talk_script.SCRIPT) == TOTAL
    for i, sl in enumerate(prs.slides, start=1):
        progress(sl, i)
        notes(sl, talk_script.note(i))

    prs.save(OUT)
    print(f"已輸出 {OUT.relative_to(PROJECT)}（{len(prs.slides)} 頁，每頁附講稿）")


if __name__ == "__main__":
    build()
