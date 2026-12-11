"""
步驟 10：產生可以匯入 Canva 編輯的 PPTX 簡報 slides/臺鐵車站人數預測.pptx

和 HTML 版（slides/臺鐵車站人數預測.html）內容相同、共 21 頁，照課本 KDD 五步驟排列。
用 python-pptx 以 PowerPoint 原生文字框和形狀畫出來，匯入 Canva 後每個字都能改；每頁附講稿（備忘稿）。
小工具函式從主題一 make_pptx.py 複製，只把顏色改成藍色、底部路面改成鐵軌。

版面以 1920×1080 設計：1 px = 6350 EMU；字級 1 px = 0.5 pt。
執行方式：python src/make_pptx.py
"""

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.parts.image import Image as PptxImage
from pptx.util import Emu, Pt

from common import PROJECT

SLIDES_DIR = PROJECT / "slides"
ASSETS = SLIDES_DIR / "assets"
OUT = SLIDES_DIR / "臺鐵車站人數預測.pptx"

# ---------- 配色（和 HTML 版相同） ----------
BG = "F5F3EE"; SIGN = "1F4E8C"; LANE = "F2B705"; INK = "1D2321"; MUTED = "5D6661"
LINE = "D9D5CB"; ROAD = "E6E3DC"; RAIL = "6F6A62"; SLEEPER = "B7AD99"; GREEN = "00B894"; AMBER = "F2A600"; WHITE = "FFFFFF"; BLUE = "257DE0"; ORANGE = "F47230"
TOTAL = 21                     # 總頁數（頁碼牌用）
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
            set_font(r, st.get("size", size), st.get("bold", bold), st.get("color", color), st.get("font", font))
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


def plate(slide, title, page, sec=None):
    """內頁標題藍色站牌＋右上角頁碼牌＋（可選）章節標籤。"""
    # 估算標題寬度：中文字約 1 個字寬，英數字約 0.55 個字寬
    w = 100 + 54 * sum(1 if ord(c) > 255 else 0.55 for c in title)
    box(slide, 96, 60, w + 20, 116, fill=SIGN, radius=18)
    box(slide, 106, 70, w, 96, line=WHITE, line_w=4, radius=11)
    text(slide, 106, 70, w, 96, title, size=54, color=WHITE, bold=True, align="c", anchor="m")
    box(slide, 1690, 72, 134, 68, fill=WHITE, line=INK, line_w=4, radius=12)
    text(slide, 1690, 72, 134, 68, [[(f"{page:02d}", {"font": NUM_FONT, "bold": True, "color": SIGN, "size": 44}),
                                     (f" / {TOTAL}", {"font": NUM_FONT, "color": MUTED, "size": 26})]], align="c", anchor="m")
    if sec:
        section_tag(slide, sec)


# 章節標籤：KDD 五步驟和「知識」用藍底白字，其他（問題定義、總結）用白底灰字
FOCUS = {"① 篩選", "② 前置處理", "③ 轉換", "④ 資料採礦", "⑤ 解譯與評估", "知識"}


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


def warn_sign(slide, x, y, s=64):
    """黃色菱形警告標誌。"""
    d = box(slide, x, y, s, s, fill=LANE, line=INK, line_w=4, shape=MSO_SHAPE.DIAMOND)
    text(slide, x, y, s, s, "!", size=38, bold=True, align="c", anchor="m")
    return d


PLAIN = "8A5D00"  # 白話說明用的深黃褐色


def plain_line(slide, s):
    """標題下方一行「白話」說明：黃色小標籤＋用日常語言解釋專有名詞。"""
    box(slide, 100, 192, 80, 42, fill=LANE, radius=8)
    text(slide, 100, 192, 80, 42, "白話", size=24, bold=True, align="c", anchor="m")
    text(slide, 198, 188, 1620, 50, s, size=28, color=PLAIN, bold=True, anchor="m")


def notes(slide, s):
    slide.notes_slide.notes_text_frame.text = s




def group_card(slide, x, y, w, h, color, title, body, title_size=30, body_size=24):
    """左邊一條彩色粗線的白卡（分群結果用）。"""
    box(slide, x, y, w, h, fill=WHITE, line=LINE, line_w=3, radius=14)
    box(slide, x, y, 14, h, fill=color)
    text(slide, x + 40, y + 12, w - 60, title_size + 14, title, size=title_size, bold=True, spacing=1.0)
    text(slide, x + 40, y + 20 + title_size * 1.25, w - 60, h - title_size * 1.25 - 26, body, size=body_size, color=MUTED, spacing=1.35)


# ===================================================================
# 各頁內容
# ===================================================================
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

    # ---------- 1. 封面 ----------
    s = new()
    box(s, 120, 150, 1260, 560, fill=SIGN, radius=28)
    box(s, 136, 166, 1228, 528, line=WHITE, line_w=6, radius=18)
    text(s, 212, 200, 1000, 340, ["臺鐵車站", "人數預測"], size=140, color=WHITE, bold=True, spacing=1.0)
    text(s, 212, 600, 1100, 60, "迴歸・KNN・k-means｜預測各站人數、分出車站類型", size=36, color=WHITE)
    # 右上角的火車小圖示：白色車身、藍色窗、黃色車燈
    box(s, 1192, 226, 104, 124, fill=WHITE, radius=26)
    box(s, 1207, 246, 74, 42, fill=SIGN, radius=8)
    for cx in (1217, 1259):
        c = s.shapes.add_shape(MSO_SHAPE.OVAL, px(cx), px(312), px(20), px(20))
        c.fill.solid(); c.fill.fore_color.rgb = rgb(LANE); c.line.fill.background(); c.shadow.inherit = False
    for i, (b, l) in enumerate([("脊迴歸", "模型：預測下個月人數"), ("旺淡月", "KNN：提早安排人力"), ("車站類型", "k-means：分成 4 種")]):
        y = 140 + i * 186
        box(s, 1460, y, 340, 166, fill=WHITE, line=INK, line_w=4, radius=14)
        text(s, 1488, y + 24, 284, 80, b, size=60, bold=True, color=SIGN, spacing=1.0)
        text(s, 1488, y + 104, 284, 40, l, size=24, color=MUTED, spacing=1.0)
    text(s, 120, 770, 1200, 50, [[("資料科學 期末報告", {"bold": True}), ("　　第 __ 組　　姓名", {"color": MUTED})]], size=30)
    road(s, height=150, top=1080 - 110, gauge=38)
    notes(s, "大家好，我們這組的題目是「臺鐵車站人數預測與分群」。我們用臺鐵在政府資料開放平臺公開的每日各站進出站人數，"
             "從 2005 年到 2026 年、一共 178 萬筆資料，試著用機器學習預測臺中各站下個月的人數，並找出不同類型的車站。"
             "右邊三個關鍵詞是這次的重點：用脊迴歸預測下個月人數；用 KNN 判斷下個月是旺月還是淡月，方便提早排班；"
             "用 k-means 把全國車站分成 4 種類型。")

    # ---------- 2. 目錄 ----------
    s = new(); plate(s, "目錄：照 KDD 五步驟", 2)
    plain_line(s, "KDD＝從原始資料一步一步挖出「知識」的流程（課本 1-3-1 節），簡報照這個順序講")
    steps = [("步驟 1", "篩選", ["選資料、定目標"], "p.04"), ("步驟 2", "前置處理", ["合併格式、檢查"], "p.05–06"),
             ("步驟 3", "轉換", ["取 log、做特徵、", "縮放"], "p.07"), ("步驟 4", "資料採礦", ["迴歸、KNN、", "k-means"], "p.08–10"),
             ("步驟 5", "解譯與評估", ["準不準？為什麼？"], "p.11–13"), ("成果", "知識", ["臺中車站分類、", "做成應用"], "p.18–20")]
    for i, (k, name, desc, pages) in enumerate(steps):
        x, y = 96 + i * 292, 620 - i * 68
        goal = name == "知識"
        fg = WHITE if goal else SIGN
        box(s, x, y, 270, 850 - y, fill=SIGN if goal else WHITE, line=SIGN, line_w=4, radius=16)
        text(s, x + 24, y + 22, 222, 34, k, size=24, color=WHITE if goal else MUTED)
        text(s, x + 24, y + 58, 222, 50, name, size=36, bold=True, color=fg, spacing=1.0)
        text(s, x + 24, y + 114, 222, 70, desc, size=24, color=WHITE if goal else MUTED, spacing=1.3)
        text(s, x + 24, 850 - 72, 222, 50, pages, size=44, bold=True, color=fg, font=NUM_FONT, spacing=1.0)
    text(s, 100, 892, 1720, 44, [[("老師的三個重點 ➜ ", {}), ("視覺化分析", G), (" 06–07（之後每頁都附圖）　", {}),
                                 ("模型", G), (" 08–10　", {}), ("預測", G), (" 11–13　", {}), ("連假預測", G), (" 14–17　", {}), ("應用小工具", G), (" 20", {})]], size=28, color=MUTED)
    road(s)
    notes(s, "簡報照課本的 KDD 五個步驟安排。第一步篩選，選出要用的資料和預測目標；第二步前置處理，把四種格式的原始檔合併、檢查；"
             "第三步轉換，把人數取 log、做特徵並縮放；第四步資料採礦，用迴歸、KNN、k-means；第五步解譯與評估，看準不準、為什麼。"
             "最後得到的知識，是臺中車站的分類和可以怎麼應用。老師提到的三個重點：視覺化分析在第 6、7 頁，之後每頁都有圖；"
             "模型在第 8 到 10 頁；預測結果在第 11 到 13 頁；第 14 到 17 頁是延伸的連假預測；第 20 頁是把預測做成的春節疏運小工具。")

    # ---------- 3. 主題介紹 ----------
    s = new(); plate(s, "主題介紹", 3, "問題定義")
    text(s, 96, 270, 1728, 100, "下個月，臺中各站會有多少人進站？", size=76, bold=True)
    text(s, 100, 390, 1700, 50, "只用「這個月開始前就知道的資訊」預測，並找出不同類型的車站", size=34, color=MUTED)
    cards = [("資料", "臺鐵每日各站進出站人數", "2005/1/1～2026/12/1，244 站、178 萬筆（政府資料開放平臺）"),
             ("目標", "各站每月進站人數", "聚焦臺中市 23 站；用途是站務排班、加開接駁"),
             ("方法", "迴歸・KNN・k-means", "迴歸＝猜人數；KNN＝猜旺月還是淡月；k-means＝自動把相似的車站分堆")]
    for i, (tag, hd, p) in enumerate(cards):
        x = 96 + i * (549 + 40)
        box(s, x, 520, 549, 340, fill=WHITE, line=LINE, line_w=3, radius=16)
        box(s, x + 44, 560, 100, 48, fill=SIGN, radius=8)
        text(s, x + 44, 560, 100, 48, tag, size=28, color=WHITE, bold=True, align="c", anchor="m")
        text(s, x + 44, 636, 470, 60, hd, size=36 if len(hd) > 9 else 40, bold=True)
        text(s, x + 44, 706, 470, 130, p, size=28, color=MUTED, spacing=1.5)
    road(s)
    notes(s, "我們想回答的問題是：下個月，臺中各站會有多少人進站？重點是只能用這個月開始前就知道的資訊，例如上個月、去年同月的人數和日曆上的放假天數。"
             "資料是臺鐵每日各站進出站人數，2005 年到 2026 年，共 244 站、178 萬筆。目標是臺中市 23 站每個月的進站人數，"
             "知道人數之後可以拿來排站務人力、安排接駁。方法有三種：迴歸預測人數、KNN 判斷旺淡月、k-means 把車站分類。")

    # ---------- 4. 篩選 ----------
    s = new(); plate(s, "篩選：選哪些資料", 4, "① 篩選")
    plain_line(s, "篩選＝從一大堆資料裡，只挑出回答問題真正需要的部分")
    cols = [("✓ 選用", SIGN, [("每日各站進出站人數", "2005/1～2026/11，預測目標是「進站人數」"), ("車站基本資料", "站碼、縣市、經緯度（畫地圖、找臺中的站）"),
                             ("人事總處辦公日曆表", "每月放假天數、春節連假（沿用主題一）"), ("臺中 23 站／全國 172 站", "臺中做迴歸、KNN；全國做 k-means 分群")]),
            ("✗ 排除", MUTED, [("同一個月的出站人數", "和進站幾乎一樣多，當特徵等於偷看答案"), ("2026 年 12 月", "只有 1 天資料，不是完整的月"),
                              ("已裁撤的 12 個舊站名", "舊臺東、月美等，約佔 0.6%"), ("每天不到 50 人的小站", "只在分群時排除：人太少，比例會亂跳")])]
    for i, (head, color, items) in enumerate(cols):
        x = 96 + i * (844 + 40)
        box(s, x, 250, 844, 580, fill=WHITE, line=LINE, line_w=3, radius=16)
        text(s, x + 40, 280, 760, 56, head, size=40, bold=True, color=color)
        for j, (t, d) in enumerate(items):
            y = 360 + j * 112
            box(s, x + 40, y, 8, 92, fill=LANE)
            text(s, x + 70, y, 740, 46, t, size=32, bold=True, spacing=1.1)
            text(s, x + 70, y + 50, 740, 40, d, size=26, color=MUTED, spacing=1.1)
    warn_sign(s, 106, 856)
    text(s, 206, 856, 1500, 64, "原則：特徵只能用「這個月開始前就知道」的資訊", size=32, anchor="m")
    road(s)
    notes(s, "KDD 第一步是篩選。選用的資料有：每日各站進出站人數，預測目標是進站人數；車站基本資料，用來知道每一站在哪個縣市、經緯度；"
             "人事總處的辦公日曆表，用來算放假天數和春節，這部分沿用主題一整理好的資料。範圍上，臺中 23 站做迴歸和 KNN，全國 172 站做分群。"
             "排除的有：同一個月的出站人數，因為它和進站幾乎一樣多，拿來當特徵等於偷看答案；2026 年 12 月只有一天；已經裁撤的 12 個舊站名；"
             "還有每天不到 50 人的小站，只在分群時排除，因為人太少，比例會亂跳。原則只有一個：特徵只能用這個月開始前就知道的資訊。")

    # ---------- 5. 前置處理 ----------
    s = new(); plate(s, "前置處理：合併、對應、檢查", 5, "② 前置處理")
    steps = [("合併四種格式", [("同一份資料有", {}), ("四種欄位名稱", K), ("（2005、2019、2025、2026 各改一次），用欄位名判斷，直接從壓縮檔讀，原始檔不改", {})]),
             ("舊站碼對應", [("2019 年以前是另一套站碼，改用", {}), ("站名", K), ("對應；處理「台／臺」、改名站（長榮→長榮大學）", {})]),
             ("檢查資料", [("0 天缺漏、0 筆重複", K), ("；56 筆負數改成缺值；格式交界前後的全國總數沒有斷層", {})]),
             ("補日曆、標異常", [("加上", {}), ("放假天數、春節天數", K), ("；標出全國三級警戒（2021/5/19～7/26）的天數", {})])]
    for x in range(136, 1784, 100):
        box(s, x, 328, 60, 8, fill=LANE)
    for i, (hd, p) in enumerate(steps):
        x = 96 + i * (405 + 36)
        c = s.shapes.add_shape(MSO_SHAPE.OVAL, px(x), px(290), px(84), px(84))
        c.fill.solid(); c.fill.fore_color.rgb = rgb(SIGN); c.line.color.rgb = rgb(WHITE); c.line.width = Pt(3); c.shadow.inherit = False
        text(s, x, 290, 84, 84, str(i + 1), size=46, color=WHITE, bold=True, align="c", anchor="m", font=NUM_FONT)
        box(s, x, 404, 405, 400, fill=WHITE, line=LINE, line_w=3, radius=16)
        text(s, x + 32, 434, 345, 50, hd, size=36, bold=True)
        text(s, x + 32, 500, 345, 280, [p], size=26, color=MUTED, spacing=1.6)
    text(s, 100, 872, 1720, 50, [[("產出：", {}), ("tra_daily.csv.gz", K), ("（一天一站一列、178 萬列）→ 加總成一站一個月，後面每一步都從這裡開始", {})]],
         size=30, color=MUTED)
    road(s)
    notes(s, "KDD 第二步是前置處理，分四件事。第一，合併四種格式：同一個資料集在 2005、2019、2025、2026 年各改過一次欄位名稱，"
             "程式用欄位名稱判斷格式，直接從壓縮檔讀，原始檔不修改。第二，2019 年以前的站碼是另一套編號，對不起來，所以改用站名對應，"
             "還要處理台和臺、改名的車站。第三，檢查：沒有缺任何一天、沒有重複；有 56 筆負數，人數不可能是負的，改成缺值；"
             "新舊格式交界前後的全國總數也沒有斷層。第四，補上放假天數、春節天數，並標出三級警戒期間。整理完是一天一站一列、共 178 萬列的資料。")

    # ---------- 6. 人數時空分佈 ----------
    s = new(); plate(s, "人數時空分佈", 6, "② 前置處理")
    picture(s, "tra_trend.png", 96, 250, 1080, 600)
    picture(s, "tra_taichung_weekend.png", 1216, 250, 608, 430, pad=12)
    bullets(s, 1216, 706, 608, [
        ("全國", [("每天 ", {}), ("40 萬", G), ("（2005）→ ", {}), ("68 萬", G), ("（2025）", {})]),
        ("臺中各站型態不同", "大慶平日多、臺中週末多"),
    ], size=26, item_h=74, gap=14)
    text(s, 100, 870, 1720, 50, "灰色＝全國三級警戒（2021/5/19～7/26），每天掉到 15 萬人以下；2024 年起超過疫情前", size=27, color=MUTED)
    road(s)
    notes(s, "左邊上半是全國臺鐵每天平均進站人數，從 2005 年的約 40 萬人，成長到 2025 年的約 68 萬人。"
             "最明顯的異常是 2021 年 5 到 7 月全國三級警戒，每天掉到 15 萬人以下，之後慢慢恢復，2024 年起超過疫情前。"
             "下半是臺中進站最多的 5 站，臺中站一路領先，新烏日站逐年上升。右邊是臺中各站「週末除以平日」：大慶、后里平日人比較多，偏通勤；"
             "臺中、大甲、烏日週末人比較多。同一個城市的車站就有不同型態，這是後面分群的出發點。")

    # ---------- 7. 轉換 ----------
    s = new(); plate(s, "轉換：取 log、看關聯、縮放", 7, "③ 轉換")
    plain_line(s, "log＝把「人數」換成「比例」來看：臺中站多 5% 和小站多 5%，對模型來說一樣重要")
    picture(s, "eda_log.png", 96, 250, 960, 640, pad=14)
    text(s, 1096, 250, 728, 50, "和目標最相關的特徵（訓練資料）", size=34, bold=True)
    for i, (name, r) in enumerate([("上個月人數", 0.98), ("去年同月人數", 0.96), ("當月三級警戒", -0.17), ("上月三級警戒", -0.15)]):
        y = 322 + i * 56
        text(s, 1096, y, 230, 44, name, size=28, anchor="m")
        box(s, 1330, y + 9, 360 * abs(r), 26, fill=BLUE if r < 0 else ORANGE)
        text(s, 1714, y, 110, 44, f"{r:+.2f}".replace("-", "−"), size=36, bold=True, align="r", anchor="m", font=NUM_FONT)
    text(s, 1096, 560, 728, 130, [[("相關係數接近 1，有一半是因為", {}), ("大站本來就大", K), (" → 之後要看「每一站」的誤差，不能只看 R²", {})]],
         size=26, color=MUTED, spacing=1.55)
    text(s, 1096, 710, 728, 130, [[("再用 ", {}), ("StandardScaler", K), (" 把每個特徵換成同一把尺，", {}), ("只用訓練資料算平均和標準差", K), ("（不偷看）", {})]],
         size=26, color=MUTED, spacing=1.55)
    road(s)
    notes(s, "KDD 第三步是轉換。左邊是臺中各站每個月的進站人數：左圖用原始人數，臺中站每月七、八十萬人一枝獨秀，其他站都擠在左邊；"
             "右圖取 log 以後，大站小站都看得清楚。取 log 的意思是讓模型看比例：臺中站多 5% 和小站多 5%，對模型一樣重要。"
             "右邊是特徵和目標的相關係數：上個月人數 0.98、去年同月 0.96，非常高，但其中一半是因為大站本來就大，所以後面我們會看每一站的誤差。"
             "最後用 StandardScaler 把特徵換成同一把尺，而且只用訓練資料算平均和標準差，避免偷看測試資料。")

    # ---------- 8. 迴歸建置 ----------
    s = new(); plate(s, "迴歸：預測下個月人數", 8, "④ 資料採礦")
    plain_line(s, "Ridge 迴歸（脊迴歸）＝加了煞車的線性迴歸，係數不會亂跳，預測比較穩")
    box(s, 96, 250, 1728, 120, fill=WHITE, line=INK, line_w=4, radius=14)
    box(s, 98, 252, 144, 116, fill=ROAD)
    box(s, 242, 252, 1296, 116, fill=SIGN)
    box(s, 1538, 252, 284, 116, fill=LANE)
    text(s, 118, 252, 120, 116, ["2014", [("缺前一年日曆", {"size": 20})]], size=30, bold=True, color=MUTED, anchor="m")
    text(s, 266, 252, 1250, 116, ["訓練 2015～2023 年　23 站 × 每月", [("挑模型、調參數都只用這段", {"size": 24, "bold": False})]],
         size=30, bold=True, color=WHITE, anchor="m")
    text(s, 1562, 252, 250, 116, ["測試 35 個月", [("2024/1～2026/11", {"size": 24, "bold": False})]], size=30, bold=True, anchor="m")
    bullets(s, 96, 430, 760, [
        ("依時間切分，不隨機打散", [("永遠用過去預測未來", {"color": MUTED})]),
        ("往前預測一個月", [("已知上個月、去年同月的實際人數", {"color": MUTED})]),
        ("時間序列交叉驗證挑參數", [("輪流驗證 2019～2023，選出 alpha = 10", {"color": MUTED})]),
        ("基準：跟去年同月一樣", [("最簡單的猜法，模型要贏過它才有意義", {"color": MUTED})]),
    ], item_h=100, gap=24)
    picture(s, "regression_coefficients.png", 900, 410, 924, 560, pad=14)
    road(s)
    notes(s, "第四步資料採礦，先做迴歸。資料依時間切分：2015 到 2023 年訓練，2024 年 1 月到 2026 年 11 月共 35 個月測試；"
             "2014 年因為缺前一年的辦公日曆，不進模型。預測方式是往前一個月，已知上個月和去年同月的實際人數。"
             "我們用脊迴歸，懲罰強度 alpha 用時間序列交叉驗證挑，選出 10。比較的基準是「跟去年同月一樣」。"
             "右圖是模型學到的係數：最重要的是上個月和去年同月的人數；三級警戒天數是負的，符合疫情期間人變少；"
             "今年這個月比去年多放假，人就會多一點。")

    # ---------- 9. KNN ----------
    s = new(); plate(s, "KNN：旺月、平月、淡月", 9, "④ 資料採礦")
    plain_line(s, "KNN＝找最像的 k 個「站×月」來投票；旺淡是跟「這一站自己的過去 12 個月」比，不是比大站小站")
    picture(s, "knn_confusion.png", 96, 250, 1140, 600)
    bullets(s, 1280, 250, 544, [
        ("分界只用訓練資料", "低於 0.962 淡月、高於 1.074 旺月（三等分）"),
        ("驗證期 KNN 贏", [("macro-F1 ", {}), ("0.58", G), ("，基準 0.52", {})]),
        ("測試期 KNN 輸", [("正確率 ", {}), ("59%", G), ("，「和去年同月同一類」", {}), ("62%", G), ("；照實呈現，不回頭調", {})]),
    ], size=28, item_h=150, gap=24)
    text(s, 100, 880, 1720, 50, "混淆矩陣＝猜對猜錯對照表，斜對角是猜對；k = 5（交叉驗證選出）；全部猜「平月」只有 49%", size=27, color=MUTED)
    road(s)
    notes(s, "KNN 我們做分類：預測下個月對這一站來說是旺月、平月還是淡月。如果直接分人多人少，臺中站永遠是人多，等於只是在分大站小站；"
             "所以我們用「當月每天平均人數除以這一站過去 12 個月的平均」，再用訓練資料三等分決定分界。"
             "在驗證期，KNN 的 macro-F1 是 0.58，贏過基準的 0.52；但到了測試期，KNN 正確率 59%，反而輸給「和去年同月同一類」的 62%。"
             "我們沒有拿測試期成績回頭調整，因為那樣等於偷看答案，所以照實呈現。原因在第 12 頁說明。")

    # ---------- 10. k-means ----------
    s = new(); plate(s, "k-means：全國車站分群", 10, "④ 資料採礦")
    plain_line(s, "用 4 個特徵（人數、假日比、春節比、每天穩不穩）讓電腦自己把 172 個車站分堆")
    picture(s, "kmeans_scatter.png", 96, 250, 1000, 660)
    groups = [(BLUE, "大型轉運站・34 站", "每天約 8,500 人｜臺北、桃園、臺中、臺南"),
              (ORANGE, "通勤站・86 站", "假日比 0.92（平日多）｜南港、汐科、五權"),
              (GREEN, "假日／返鄉站・46 站", "假日比 1.42、春節比 1.53｜礁溪、大甲、沙鹿"),
              (AMBER, "活動尖峰站・6 站", "平常人少、偶爾暴增｜白沙屯、光復、臺中港")]
    for i, (c, hd, body) in enumerate(groups):
        group_card(s, 1140, 250 + i * 142, 684, 126, c, hd, body)
    text(s, 1140, 828, 684, 90, [[("輪廓係數＝分得清不清楚。", {"color": PLAIN}), ("k = 2～4 都約 0.32～0.34，依手肘選 ", {}), ("k = 4", K), ("；界線不算明顯", {})]],
         size=24, color=MUTED, spacing=1.45)
    road(s)
    notes(s, "k-means 用 2024 到 2025 年的資料，替每個車站算 4 個特徵：每天平均人數（取 log）、假日比、春節比、每天人數穩不穩，"
             "先標準化再分群。結果分成 4 種：大型轉運站 34 站，例如臺北、臺中；通勤站 86 站，平日人比假日多；"
             "假日返鄉站 46 站，假日和春節人比較多；活動尖峰站 6 站，平常人少、偶爾暴增。"
             "要老實說的是，k 等於 2 到 4 的輪廓係數都差不多，大約 0.32 到 0.34，我們依手肘法選 4，但各群的界線並不算明顯。")

    # ---------- 11. 模型結果 ----------
    s = new(); plate(s, "模型結果：Ridge 迴歸（脊迴歸）", 11, "⑤ 解譯與評估")
    plain_line(s, "MAPE＝平均猜錯幾 %；MAE＝平均差幾個人")
    for i, (b, u, l) in enumerate([("8.1", "%", "誤差率（基準：跟去年同月 9.0%）"), ("5,650", " 人", "每站每月平均差幾人（基準 7,540）"),
                                   ("18", " / 23 站", "比「跟去年同月一樣」準")]):
        post(s, 96, 250 + i * 206, 420, 182, b, u, l, big_size=72)
    picture(s, "regression_taichung_station.png", 560, 250, 1264, 640)
    text(s, 100, 910, 1720, 50, "臺中站誤差 7.0% → 4.1%：2024 年疫後還在回升，照抄去年會低估約 6%；R² 都在 0.98 以上（大站小站差太多），所以看 MAE、MAPE",
         size=27, color=MUTED)
    road(s)
    notes(s, "第五步解譯與評估。脊迴歸在測試期的平均誤差率是 8.1%，比「跟去年同月一樣」的 9.0% 好；平均每站每月差約 5,650 人，"
             "比基準的 7,540 人少了約 25%；23 站裡有 18 站比基準準。右圖是臺中站：藍線是模型，橘色虛線是照抄去年，"
             "臺中站的誤差從 7.0% 降到 4.1%。原因是 2024 年還在疫後回升，照抄去年會低估約 6%，模型有參考上個月，能跟上。"
             "另外，四種方法的 R² 都在 0.98 以上，因為大站小站差太多，R² 一定很高，所以我們主要看 MAE 和 MAPE。")

    # ---------- 12. 各站誤差 ----------
    s = new(); plate(s, "誤差在哪裡？逐站比較", 12, "⑤ 解譯與評估")
    plain_line(s, "藍色是模型、橘色是「跟去年同月一樣」，越短越準")
    picture(s, "regression_station_mape.png", 96, 250, 900, 690, pad=14)
    bullets(s, 1040, 262, 784, [
        ("人多的站很準", [("潭子 ", {}), ("3.4%", G), ("、豐原 ", {}), ("4.0%", G), ("、臺中 ", {}), ("4.1%", G)]),
        ("不準的站有兩種", "人很少：臺中港、追分每天只有幾百人；有活動：大甲、臺中港遇到媽祖遶境就暴增"),
        ("KNN 為什麼輸給去年同月？", "2024 年後各站季節規律很固定，「去年同月」本身就是很強的預測"),
    ], item_h=150, gap=30)
    road(s)
    notes(s, "這張是每一站的誤差率。人多的站很準，例如潭子 3.4%、豐原 4.0%、臺中 4.1%。不準的站有兩種：一種是人很少，"
             "像臺中港、追分每天只有幾百人，多幾百人百分比就跳很大；另一種是有地方活動，像大甲、臺中港遇到媽祖遶境就暴增，"
             "模型只知道日曆，不知道有沒有活動。這也解釋了 KNN 為什麼輸給去年同月：2024 年以後各站的季節規律很固定，"
             "去年同月本身就是很強的預測。")

    # ---------- 13. 活動尖峰站 ----------
    s = new(); plate(s, "活動尖峰站：對照新聞", 13, "⑤ 解譯與評估")
    plain_line(s, "k-means 自己分出來的「活動尖峰站」，尖峰日期和新聞報導的活動日期對得上")
    picture(s, "event_peaks.png", 96, 250, 1140, 670, pad=14)
    bullets(s, 1276, 262, 548, [
        ("大甲", [("2024/4/5 遶境起駕，出站 ", {}), ("5 萬", G), ("（平常一天約 2,600 人進站）", {})]),
        ("白沙屯", [("2025/5/1 進香出發，出站 ", {}), ("5 萬", G), ("；回宮日換成進站多", {})]),
        ("光復", [("災後 12 天資料 ", {}), ("30.4 萬", G), ("人次，新聞 35.7 萬 → 簡化進站，有人沒過閘門", {})]),
    ], size=27, item_h=140, gap=22)
    warn_sign(s, 1290, 800, s=50)
    text(s, 1366, 790, 458, 80, "資料是「閘門計數」，不一定等於旅客人數", size=26, bold=True, anchor="m", spacing=1.3)
    road(s)
    notes(s, "k-means 自己分出來的「活動尖峰站」，我們拿尖峰日期去對照新聞。大甲站 2024 年 4 月 5 日出站人數約 5 萬，"
             "那天正是大甲媽祖遶境起駕，回鑾那天則是進站暴增。白沙屯站 2025 年 5 月 1 日出站約 5 萬，正是白沙屯媽祖進香出發的日子。"
             "光復站是 2025 年 9 月底花蓮堰塞湖災後，大量志工搭火車去幫忙。不過資料中災後 12 天是 30.4 萬人次，比新聞報導的 35.7 萬少，"
             "當時臺鐵簡化進站流程，可能有人沒經過閘門。這提醒我們：這份資料是閘門計數，不一定等於真正的旅客人數。")

    # ---------- 14. 連假預測：做法 ----------
    s = new(); plate(s, "連假預測：用去年猜今年", 14, "延伸：連假預測")
    plain_line(s, "倍數＝連假那天的人數 ÷ 平常一天的人數；學去年「哪種日子是幾倍」，再乘上今年的平常水準")
    for i, (c, hd, body) in enumerate([(BLUE, "113 年 → 預測 114 年", "2025 年 8 個連續假期，全部和實際比對（回測）"),
                                       (GREEN, "114 年 → 預測 115 年", "2026 年 9 個連續假期：8 個回測＋12/25 行憲紀念日（還沒發生）"),
                                       (AMBER, "115 年 → 預測 116 年春節", "2027/2/4～2/10 放 7 天，還沒發生，純預測")]):
        group_card(s, 96, 250 + i * 210, 820, 186, c, hd, body, title_size=34, body_size=27)
    bullets(s, 980, 262, 844, [
        ("看哪幾天", "放假日＋前一天＋後一天（返鄉、收假人潮）"),
        ("特徵", "前一天／第一天／中間／最後一天／後一天、離除夕幾天、放假幾天、是不是週末"),
        ("平常水準", "連假開始前至少 60 天、最近一個完整月份的每天平均（116 春節只能用 2026/11）"),
        ("兩種猜法比一比", "Ridge 迴歸 vs 照抄去年同一個連假（春節對齊除夕）"),
    ], size=27, item_h=132, gap=22)
    road(s)
    notes(s, "接下來是延伸的連假預測。民國 113、114、115、116 年就是 2024 到 2027 年。我們做三組：用 113 年的連假預測 114 年所有連續假期、"
             "用 114 年預測 115 年、用 115 年預測 116 年春節。前兩組已經發生，可以和實際比對，叫做回測；116 年春節還沒發生，是純預測。"
             "做法是把每一天的人數除以平常一天的人數，得到倍數，例如平常 65 萬、連假某天 85 萬，倍數就是 1.31。"
             "用 Ridge 迴歸學去年「前一天、第一天、中間、最後一天、後一天」，以及春節「除夕、初一、初二初三」各是幾倍，再乘上今年的平常水準。"
             "平常水準規定用連假開始前至少 60 天、最近一個完整月份，因為 116 年春節現在只能用到 2026 年 11 月的資料，回測也用同一條規則才公平。"
             "比較的對象是「照抄去年同一個連假」。")

    # ---------- 15. 114 年回測 ----------
    s = new(); plate(s, "114 年連假：預測 vs 實際", 15, "延伸：連假預測")
    plain_line(s, "柱子是實際、橘線是 Ridge、灰虛線是照抄去年；每格標題寫放假幾天")
    picture(s, "holiday_backtest_2025.png", 96, 250, 1000, 690, pad=12)
    bullets(s, 1140, 262, 684, [
        ("全國", [("總量誤差平均 ", {}), ("5.0%", G), ("，8 個連假都在 ±10% 內", {})]),
        ("臺中市", [("平均 ", {}), ("7.3%", G), ("；端午 +23%、教師節 +17% 高估最多", {})]),
        ("新放的假", "二二八、教師節、中秋、光復節去年沒有，只有迴歸猜得出來"),
        ("有去年可比的 3 個", "照抄去年 4.0% 比迴歸 6.6% 準"),
    ], size=27, item_h=128, gap=22)
    road(s)
    notes(s, "這是用 113 年預測 114 年的結果，每一格是一個連續假期，標題寫放假幾天和總量誤差。深藍柱是放假日、淺藍是前一天和後一天，橘線是迴歸，灰虛線是照抄去年。"
             "全國 8 個連假的總量誤差平均 5%，全部在正負 10% 以內；臺中市平均 7.3%，端午和教師節高估最多。"
             "114 年有 4 個連假是 113 年沒有的，例如二二八、教師節、中秋、光復節，照抄去年沒得抄，只有迴歸能預測，這是迴歸的好處。"
             "但是有去年可以對照的 3 個連假，照抄去年 4.0% 反而比迴歸的 6.6% 準，我們照實呈現。")

    # ---------- 16. 115 年回測 ----------
    s = new(); plate(s, "115 年連假：預測 vs 實際", 16, "延伸：連假預測")
    plain_line(s, "用 114 年的連假訓練；12/25 行憲紀念日還沒到，只有預測")
    picture(s, "holiday_backtest_2026.png", 96, 250, 1000, 690, pad=12)
    bullets(s, 1140, 262, 684, [
        ("全國", [("平均 ", {}), ("7.2%", G), ("（扣掉颱風的 7 個）；尖峰日猜中 6 / 7", {})]),
        ("光復節遇到薔琵颱風", "10/23～24 停班停課、對號列車停駛 → 高估 26%，不算平均、不拿來訓練"),
        ("普遍高估", "二二八、端午 +12%：平常日人變多，連假人潮沒跟著長"),
        ("行憲紀念日（放 3 天）", [("12/24～12/28 預測約 ", {}), ("397 萬", G), ("人次", {})]),
    ], size=26, item_h=132, gap=18)
    road(s)
    notes(s, "這是用 114 年預測 115 年。全國扣掉颱風的 7 個連假，平均誤差 7.2%，人最多的那一天猜中 6 個，大多是連假前一天。"
             "光復節連假剛好遇到薔琵颱風，10 月 23、24 日多個縣市停班停課、臺鐵對號列車停駛，實際人數掉很多，模型高估 26%。"
             "這不是正常的連假型態，所以不算進平均，也不拿來訓練 116 年的模型。另外 115 年迴歸普遍高估，例如二二八和端午多估 12%，"
             "可能是平常日的人變多了，但連假的人潮沒有跟著一起成長。最後一格 12 月 25 日行憲紀念日還沒到，預測前一天到後一天 5 天共約 397 萬人次。")

    # ---------- 17. 116 年春節預測 ----------
    s = new(); plate(s, "116 年春節：預測（尚未發生）", 17, "延伸：連假預測")
    plain_line(s, "最後預測＝迴歸和「照抄 115 年春節」的平均：114、115 年回測時，春節每天誤差最小（7.2%）")
    picture(s, "holiday_spring_2027.png", 96, 250, 1340, 560, pad=12)
    text(s, 100, 840, 1330, 90, "陰影＝回測時的平均誤差（全國 ±8%、臺中 ±6%），不是保證；2026/12 以後的變化（颱風、新班次、票價）模型都不知道",
         size=26, color=MUTED, spacing=1.5)
    for i, (b, u, l) in enumerate([("637", " 萬", "全國 2/3～2/11 共 9 天合計人次"), ("85", " 萬", "尖峰 2/8（初三）；除夕 2/5 最少，約 46 萬"),
                                   ("78", " 萬", "臺中市 9 天合計；尖峰 2/8 約 10.8 萬")]):
        post(s, 1476, 250 + i * 226, 348, 206, b, u, l, big_size=72)
    road(s)
    notes(s, "最後是 116 年春節的預測，放假從 2 月 4 日小年夜到 2 月 10 日，共 7 天，還沒有發生。"
             "我們事先定好規則：在 114、115 年的回測裡，哪一種方法春節每天的誤差最小就用哪一種。結果是迴歸和照抄去年的平均最好，每天誤差 7.2%，所以最後預測用兩者平均。"
             "預測全國從前一天 2 月 3 日到後一天 2 月 11 日，9 天共約 637 萬人次；人最多是 2 月 8 日初三，約 85 萬；最少是除夕 2 月 5 日，約 46 萬。"
             "臺中市 9 天合計約 78 萬人次，尖峰也是初三，約 10.8 萬。陰影是回測時的平均誤差範圍，不是保證；2026 年 12 月以後如果有颱風、新班次或票價改變，模型都不知道。")

    # ---------- 18. 臺中車站類型 ----------
    s = new(); plate(s, "臺中 23 站：類型與用法", 18, "知識")
    picture(s, "kmeans_map.png", 96, 220, 520, 720, pad=12)
    types = [(BLUE, "大型轉運站", "臺中、豐原、新烏日、潭子、太原", "→ 轉乘動線、尖峰時段加派站務"),
             (ORANGE, "通勤站", "大慶、五權、松竹、精武、栗林、頭家厝、后里、成功", "→ 平日上下班加強公車、YouBike 接駁"),
             (GREEN, "假日／返鄉站", "大甲、沙鹿、清水、烏日、大肚、龍井、追分、泰安、日南", "→ 週末、春節加派人力、觀光接駁"),
             (AMBER, "活動尖峰站", "臺中港", "→ 對照遶境、進香日期，事先加開班次")]
    for i, (c, hd, st, use) in enumerate(types):
        y = 220 + i * 182
        box(s, 656, y, 1168, 164, fill=WHITE, line=LINE, line_w=3, radius=16)
        box(s, 656, y, 14, 164, fill=c)
        text(s, 700, y + 14, 1100, 44, hd, size=32, bold=True, spacing=1.0)
        text(s, 700, y + 62, 1100, 44, st, size=28, spacing=1.1)
        text(s, 700, y + 110, 1100, 40, use, size=25, color=MUTED, spacing=1.1)
    road(s)
    notes(s, "KDD 最後得到的是知識。左邊是全國車站類型的地圖，點越大代表人越多。右邊是臺中 23 站各屬於哪一型，以及可以怎麼用："
             "大型轉運站像臺中、豐原、新烏日，要注意轉乘動線、尖峰時段加派站務；通勤站像大慶、五權、松竹，平日上下班要加強公車和 YouBike 接駁；"
             "假日返鄉站像大甲、沙鹿、清水，週末和春節要加派人力；活動尖峰站是臺中港，要對照遶境、進香日期事先加開班次。")

    # ---------- 15. 應用與延伸 ----------
    s = new(); plate(s, "應用與延伸", 19, "知識")
    apps = [("用到：迴歸＋KNN", False, "站務排班", "提前一個月知道各站人數和旺淡月，安排站務、清潔、保全"),
            ("用到：k-means", False, "活動站預警", "活動尖峰站＋遶境、進香日期，事先加開班次、加派人力"),
            ("用到：迴歸", False, "異常警示", "實際人數比預測低很多（像疫情）或高很多（像災後志工）就自動提醒"),
            ("發現", False, "新站成長", "2018 年新開的松竹站，進站人數 2019→2025 成長 4 倍以上，接駁要跟著調整"),
            ("發現", False, "資料品質", "閘門計數 ≠ 旅客人數（光復站），特殊期間要另外估算"),
            ("延伸（還沒做）", True, "接駁缺口", "車站人數 × TDX 的公車站、YouBike 位置 → 找「人多但接駁少」的站")]
    for i, (use, ext, hd, p) in enumerate(apps):
        x, y = 96 + (i % 3) * (556 + 30), 250 + (i // 3) * (305 + 30)
        box(s, x, y, 556, 305, fill=WHITE, line=LINE, line_w=3, radius=16)
        w = 30 + 22 * sum(1 if ord(ch) > 255 else 0.6 for ch in use)
        box(s, x + 36, y + 26, w, 40, fill=LANE if ext else SIGN, radius=6)
        text(s, x + 36, y + 26, w, 40, use, size=22, bold=True, color=INK if ext else WHITE, align="c", anchor="m")
        text(s, x + 36, y + 84, 490, 50, hd, size=34, bold=True)
        text(s, x + 36, y + 142, 490, 150, p, size=26, color=MUTED, spacing=1.55)
    road(s)
    notes(s, "這些結果可以怎麼用？第一，站務排班：提前一個月知道各站人數和旺淡月，安排站務、清潔、保全。第二，活動站預警：活動尖峰站加上遶境、進香的日期，"
             "可以事先加開班次。第三，異常警示：實際人數比預測低很多或高很多時自動提醒。我們也有兩個發現：2018 年新開的松竹站，人數幾年內成長 4 倍以上；"
             "還有閘門計數不等於旅客人數。最後一個是還沒做的延伸：把車站人數和交通部 TDX 的公車站、YouBike 位置疊在一起，找出人很多但接駁很少的車站。")

    # ---------- 20. 應用：春節疏運小工具 ----------
    s = new(); plate(s, "應用：116 年春節疏運小工具", 20, "知識")
    plain_line(s, "把預測變成決策：春節哪幾天要加開班次？臺中各站哪天、哪個時段最需要接駁？（app/春節疏運小工具.html）")
    picture(s, "app_national.png", 96, 240, 860, 620, pad=10)
    picture(s, "app_station.png", 976, 240, 860, 620, pad=10)
    text(s, 100, 876, 1730, 44, [[("全國初二～初五比平常多 10～19%，時刻表（到 2/8）", {}), ("加開 0 班", K),
                                 (" → 建議加開；臺中站初三約 3.8 萬人下車（+53%），接駁對準 14–15、18–20 點", {})]], size=26, color=MUTED)
    text(s, 100, 922, 1730, 36, "＊臺鐵沒有公開每小時人數，時段是用時刻表的「對號列車到站班次」代替", size=22, color=MUTED)
    road(s)
    notes(s, "最後把預測做成一個網頁小工具，回答兩個實際問題。左邊是第一個問題：春節哪幾天要加開班次？"
             "每一天都和平常一天比，平常一天是 2026 年 11 月的平均，大約 71 萬人次。初二到初五都比平常多 10 到 19%，最多是 2 月 8 日初三，約 85 萬。"
             "可是我們 12 月 11 日下載臺鐵已公布的時刻表，到 2 月 8 日為止，一班加開都還沒有，班次和平常一樣，所以建議這幾天加開對號列車或加掛車廂。"
             "臺鐵通常 1 月才公布加開，115 年是 1 月 9 日公布加開 271 班。"
             "右邊是第二個問題：臺中車站春節哪天、哪個時段最需要加強接駁？可以選臺中市 23 個車站。臺中站初三預估約 3 萬 8 千人下車，比平常多 53%。"
             "要說明的是，臺鐵沒有公開每小時的進出站人數，所以時段改看時刻表每小時有幾班對號列車到站；對號列車多半載長途返鄉的旅客，"
             "臺中站是 14 到 15 點、18 到 20 點最多，公車、計程車和 YouBike 可以對準這幾個時段。")

    # ---------- 16. 總結 ----------
    s = new(); plate(s, "總結", 21, "總結")
    rows = [("① 篩選", [("只用「這個月開始前就知道」的資訊；不用同月出站人數", {})]),
            ("② 前置處理", [("四種格式合併、舊站碼用站名對應；178 萬筆，0 天缺漏、0 筆重複", {})]),
            ("③ 轉換", [("人數取 log；上個月、去年同月＋日曆特徵；StandardScaler 只用訓練資料 fit", {})]),
            ("④ 資料採礦", [("Ridge 迴歸、KNN 旺／平／淡月、k-means 全國 172 站分 4 型", {})]),
            ("⑤ 解譯與評估", [("脊迴歸誤差 ", {}), ("8.1%", G), ("（基準 9.0%）・KNN 輸給去年同月・連假總量誤差約 ", {}), ("5～7%", G)]),
            ("知識", [("臺中 23 站分成 ", {}), ("4", G), (" 型 → 排班、活動預警；116 春節預估全國 ", {}), ("637 萬", G), ("人次", {})])]
    for i, (k, segs) in enumerate(rows):
        y = 250 + i * 86
        box(s, 96, y, 1728, 76, fill=WHITE, line=LINE, line_w=3, radius=14)
        box(s, 124, y + 14, 230, 48, fill=SIGN, radius=24)
        text(s, 124, y + 14, 230, 48, k, size=28, bold=True, color=WHITE, align="c", anchor="m")
        text(s, 384, y, 1420, 76, [segs], size=28, anchor="m")
    text(s, 96, 800, 1300, 100, [[("限制：", K), ("只有每天每站的總數，沒有起訖站與時段；閘門計數不等於旅客數；測試期只有 35 個月", {})]],
         size=27, color=MUTED, spacing=1.6)
    box(s, 1500, 800, 324, 110, fill=SIGN, radius=16)
    box(s, 1509, 809, 306, 92, line=WHITE, line_w=4, radius=10)
    text(s, 1509, 809, 306, 92, "謝謝聆聽", size=50, color=WHITE, bold=True, align="c", anchor="m")
    road(s)
    notes(s, "最後照 KDD 五步驟總結。篩選：只用這個月開始前就知道的資訊，不用同月出站人數。前置處理：合併四種格式、用站名對應舊站碼，"
             "178 萬筆資料沒有缺漏和重複。轉換：人數取 log，用上個月、去年同月和日曆做特徵，縮放只用訓練資料。"
             "資料採礦：脊迴歸、KNN、k-means。解譯與評估：脊迴歸誤差 8.1%，比照抄去年同月的 9.0% 好；KNN 在測試期輸給去年同月；"
             "活動尖峰站的日期和新聞對得上；連假預測的總量誤差約 5 到 7%，116 年春節預估全國約 637 萬人次。得到的知識是臺中 23 站可以分成 4 種類型，各有不同的排班和接駁做法。"
             "限制是資料只有每天每站的總數，沒有起訖站和時段，閘門計數也不一定等於旅客數，測試期只有 35 個月。謝謝大家。")

    prs.save(OUT)
    print(f"已輸出 {OUT.relative_to(PROJECT)}（{len(prs.slides)} 頁，每頁附講稿）")


if __name__ == "__main__":
    build()
