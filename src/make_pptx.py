"""
步驟 8：產生可以匯入 Canva 編輯的 PPTX 簡報 slides/國道交通量預測.pptx

為什麼另外做 PPTX：
  HTML 簡報匯入 Canva 會變成一張張圖片，不能改字。
  這支程式用 python-pptx 把同樣的 16 頁「用 PowerPoint 原生的文字框和形狀」重畫一次，
  匯入 Canva 後每個字、每個色塊都可以點開來改。每頁也附上講稿（備忘稿）。

版面和 HTML 版一樣以 1920×1080 設計：1 px = 6350 EMU（剛好 13.333 吋寬），
字級 1 px = 0.5 pt（例如 HTML 的 54px 標題＝ 27pt）。

執行方式（在專案資料夾）：
  .venv/bin/python src/make_pptx.py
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
OUT = SLIDES_DIR / "國道交通量預測.pptx"

# ---------- 配色（和 HTML 版相同） ----------
BG = "F5F3EE"; SIGN = "0B6B45"; LANE = "F2B705"; INK = "1D2321"; MUTED = "5D6661"
LINE = "D9D5CB"; ROAD = "E6E3DC"; WHITE = "FFFFFF"; BLUE = "257DE0"; ORANGE = "F47230"
TOTAL = 16                     # 總頁數（頁碼牌用）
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


def road(slide, height=72, lane_y=40, lane_h=8):
    """底部路面＋黃色車道虛線。"""
    box(slide, 0, 1080 - height, 1920, height, fill=ROAD)
    for x in range(0, 1920, 200):
        box(slide, x, 1080 - lane_y, 110, lane_h, fill=LANE)


def plate(slide, title, page, sec=None):
    """內頁標題綠牌＋右上角頁碼里程牌＋（可選）章節標籤。"""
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


# 章節標籤：KDD 五步驟和「知識」用綠底白字，其他（問題定義、總結）用白底灰字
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

    # ---------- 1. 封面 ----------
    s = new()
    box(s, 120, 150, 1260, 560, fill=SIGN, radius=28)
    box(s, 136, 166, 1228, 528, line=WHITE, line_w=6, radius=18)
    text(s, 212, 200, 1000, 340, ["國道每月", "交通量預測"], size=140, color=WHITE, bold=True, spacing=1.0)
    text(s, 212, 600, 1000, 60, "迴歸・KNN・k-means｜預測每月延車公里", size=36, color=WHITE)
    arrow = s.shapes.add_shape(MSO_SHAPE.UP_ARROW, px(1196), px(230), px(100), px(110))
    arrow.fill.solid(); arrow.fill.fore_color.rgb = rgb(WHITE); arrow.line.fill.background(); arrow.shadow.inherit = False
    # 封面放我們用到的三個工具／重點：綠色大字是關鍵詞，下面小字說明
    for i, (b, l) in enumerate([("脊迴歸", "模型：預測每月車流"), ("延車公里", "目標：車輛數 × 行駛距離"),
                                ("春節車流", "應用：事先預測連假")]):
        y = 140 + i * 186
        box(s, 1460, y, 340, 166, fill=WHITE, line=INK, line_w=4, radius=14)
        # 中文大字行高比數字高，所以自己排位置：大字在上、說明在下，上下留白平均
        text(s, 1488, y + 24, 284, 80, b, size=60, bold=True, color=SIGN, spacing=1.0)
        text(s, 1488, y + 104, 284, 40, l, size=24, color=MUTED, spacing=1.0)  # 卡片加高，說明字不貼底
    text(s, 120, 770, 1200, 50, [[("資料科學 期末報告", {"bold": True}), ("　　第 __ 組　　姓名", {"color": MUTED})]], size=30)
    road(s, height=150, lane_y=80, lane_h=10)
    notes(s, "大家好，我們這組的題目是「國道每月交通量預測」。我們用高公局 ETC 電子收費的統計資料，"
             "從民國 103 年到 114 年、一共 144 個月，試著用機器學習預測每個月國道上的延車公里。"
             "右邊三個關鍵詞是這次的重點：模型用脊迴歸（Ridge 迴歸）；預測目標是延車公里，也就是車輛數乘上行駛距離；"
             "最後把方法用在春節，事先預測連假車流。")

    # ---------- 2. 目錄 ----------
    s = new(); plate(s, "目錄：照 KDD 五步驟", 2)
    plain_line(s, "KDD＝從原始資料一步一步挖出「知識」的流程（課本 1-3-1 節），簡報照這個順序講")
    # 六張卡排成階梯（越後面越高），像課本的 KDD 流程圖；最後一張「知識」用綠底
    steps = [("步驟 1", "篩選", ["選資料、定目標"], "p.04"), ("步驟 2", "前置處理", ["讀檔、檢查、補假日"], "p.05–06"),
             ("步驟 3", "轉換", ["做特徵、縮放"], "p.07"), ("步驟 4", "資料採礦", ["迴歸、KNN、", "k-means"], "p.08–10"),
             ("步驟 5", "解譯與評估", ["準不準？為什麼？"], "p.11–13"), ("成果", "知識", ["預測 116 年春節、", "做成應用"], "p.14–15")]
    for i, (k, name, desc, pages) in enumerate(steps):
        x, y = 96 + i * 292, 620 - i * 68
        goal = name == "知識"
        fg = WHITE if goal else SIGN
        box(s, x, y, 270, 850 - y, fill=SIGN if goal else WHITE, line=SIGN, line_w=4, radius=16)
        text(s, x + 24, y + 22, 222, 34, k, size=24, color=WHITE if goal else MUTED)
        text(s, x + 24, y + 58, 222, 50, name, size=36, bold=True, color=fg, spacing=1.0)
        text(s, x + 24, y + 114, 222, 70, desc, size=24, color=WHITE if goal else MUTED, spacing=1.3)
        text(s, x + 24, 850 - 72, 222, 50, pages, size=44, bold=True, color=fg, font=NUM_FONT, spacing=1.0)
    text(s, 100, 892, 1720, 44, [[("老師的三個重點 ➜ ", {}), ("視覺化分析", {"bold": True, "color": SIGN}), (" 06–07（之後每頁都附圖）　", {}),
                                 ("模型", {"bold": True, "color": SIGN}), (" 08–11　", {}), ("預測", {"bold": True, "color": SIGN}), (" 12–14", {})]],
         size=28, color=MUTED)
    road(s)
    notes(s, "我們的簡報照課本的 KDD，也就是資料庫知識探索的五個步驟來安排。第一步篩選，選出要用的資料和預測目標；"
             "第二步前置處理，讀檔、檢查、補上假日資料；第三步轉換，做出特徵並縮放；第四步資料採礦，用迴歸、KNN、k-means 找規律；"
             "第五步解譯與評估，看模型準不準、為什麼。最後得到的知識，是 116 年春節的預測和避塞小工具。"
             "老師提到的三個重點也都在裡面：視覺化分析在第 6、7 頁，之後每一頁也都有圖；模型在第 8 到 11 頁；預測在第 12 到 14 頁。")

    # ---------- 3. 主題介紹 ----------
    s = new(); plate(s, "主題介紹", 3, "問題定義")
    text(s, 96, 270, 1728, 100, "下個月，國道上會跑多少「車公里」？", size=76, bold=True)
    text(s, 100, 390, 1700, 50, "只用「這個月開始前就知道的資訊」，預測當月的延車公里", size=34, color=MUTED)
    cards = [("資料", "高公局 ETC 統計報表", "民國 103～114 年，每月一份，共 144 個月"),
             ("目標", "當月延車公里", "每輛車在國道上跑的公里數加總，單位「億車公里」"),
             ("方法", "迴歸・KNN・k-means", "迴歸＝猜一個數字；KNN＝找最像的月份投票；k-means＝自動把相似月份分堆")]
    for i, (tag, h, p) in enumerate(cards):
        x = 96 + i * (549 + 40)
        box(s, x, 520, 549, 340, fill=WHITE, line=LINE, line_w=3, radius=16)
        box(s, x + 44, 560, 100, 48, fill=SIGN, radius=8)
        text(s, x + 44, 560, 100, 48, tag, size=28, color=WHITE, bold=True, align="c", anchor="m")
        text(s, x + 44, 636, 470, 60, h, size=40, bold=True)
        text(s, x + 44, 706, 470, 130, p, size=28, color=MUTED, spacing=1.5)
    road(s)
    notes(s, "我們想回答的問題是：下個月國道上會跑多少車公里？重點是只能用這個月開始前就知道的資訊，"
             "例如上個月、去年同月的車流和日曆上的放假天數。預測目標是延車公里，也就是每輛車在國道上跑的公里數加總。"
             "方法有三種：迴歸預測數字、KNN 分高中低、k-means 把相似的月份分群。")

    # ---------- 4. 篩選 ----------
    s = new(); plate(s, "篩選：選哪些資料", 4, "① 篩選")
    plain_line(s, "篩選＝從一大堆檔案裡，只挑出回答問題真正需要的部分")
    cols = [("✓ 選用", SIGN, [("表 050「延車公里」", "預測目標：當月總計（含春節暫停收費期間）"), ("月報表 103/01～114/12", "共 144 份，整理成一個月一列"),
                             ("人事總處辦公日曆表", "算每月放假天數、是否含春節"), ("高公局每日百萬車公里", "101～115 年，用來預測春節連假")]),
            ("✗ 排除", MUTED, [("月份「00」的全年統計", "不是月資料，只拿來核對加總"), ("同月的通行費收入、輛次", "月底才知道，當特徵等於偷看答案"),
                              ("資料夾裡的雜檔", ".DS_Store、csv、htm、jpg 等")])]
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
    notes(s, "KDD 第一步是篩選。資料夾裡有很多報表和雜檔，我們只挑回答問題需要的部分。"
             "選用的是：表 050 延車公里，當作預測目標；103 年 1 月到 114 年 12 月共 144 份月報表；人事總處的辦公日曆表，用來算放假天數和春節；"
             "另外還有高公局每日的百萬車公里統計，用來預測春節連假。"
             "排除的是：月份 00 的全年統計，它不是月資料，只拿來核對加總；同一個月的通行費收入和輛次，因為月底才知道，拿來當特徵等於偷看答案；"
             "還有資料夾裡的雜檔。篩選的原則只有一個：特徵只能用這個月開始前就知道的資訊。")

    # ---------- 5. 前置處理 ----------
    s = new(); plate(s, "前置處理：讀檔、檢查、補資料", 5, "② 前置處理")
    steps = [("讀 144 份月報表", [("114 年 5 月起表號與格式都改了，用", {}), ("表格標題文字", {"bold": True, "color": INK}), ("找欄位，不寫死位置", {})]),
             ("檢查資料", [("沒有缺月、沒有重複", {"bold": True, "color": INK}), ("；每年 12 個月加總都和全年報表一致", {})]),
             ("補上假日", [("人事總處", {}), ("辦公日曆表", {"bold": True, "color": INK}), ("算出放假天數、春節；105 年原檔從網路檔案館找回；放假只用底色標示，就讀儲存格顏色判斷", {})]),
             ("標記異常期間", [("加上", {}), ("三級警戒天數", {"bold": True, "color": INK}), ("（110 年疫情），驗證時排除這 3 個月；春節暫停收費期間照實保留", {})])]
    for x in range(136, 1784, 100):  # 黃色虛線把四個步驟連起來
        box(s, x, 328, 60, 8, fill=LANE)
    for i, (h, p) in enumerate(steps):
        x = 96 + i * (405 + 36)
        c = s.shapes.add_shape(MSO_SHAPE.OVAL, px(x), px(290), px(84), px(84))
        c.fill.solid(); c.fill.fore_color.rgb = rgb(SIGN); c.line.color.rgb = rgb(WHITE); c.line.width = Pt(3); c.shadow.inherit = False
        text(s, x, 290, 84, 84, str(i + 1), size=46, color=WHITE, bold=True, align="c", anchor="m", font=NUM_FONT)
        box(s, x, 404, 405, 400, fill=WHITE, line=LINE, line_w=3, radius=16)
        text(s, x + 32, 434, 345, 50, h, size=36, bold=True)
        text(s, x + 32, 500, 345, 280, [p], size=26, color=MUTED, spacing=1.6)
    text(s, 100, 872, 1720, 50, [[("產出：", {}), ("monthly.csv", {"bold": True, "color": INK}), ("（一個月一列、共 144 列），後面每一步都從這個檔開始", {})]],
         size=30, color=MUTED)
    road(s)
    notes(s, "KDD 第二步是前置處理，分四件事。第一，讀 144 份月報表；114 年 5 月起表號和格式都改了，所以程式用表格標題文字找欄位，不寫死位置。"
             "第二，檢查沒有缺月、沒有重複，而且每年 12 個月加總都和全年報表一致。"
             "第三，補上假日：用人事總處的辦公日曆表算放假天數和春節；105 年的原檔官網找不到，是從網路檔案館找回來的；放假日只用底色標示，所以程式是讀儲存格顏色。"
             "第四，標記異常期間：加上三級警戒天數，驗證時排除那 3 個月。整理完的結果是一個月一列的 monthly.csv。")

    # ---------- 6. 交通量時空分佈 ----------
    s = new(); plate(s, "交通量時空分佈", 6, "② 前置處理")
    picture(s, "eda_trend.png", 96, 250, 1220, 560)
    bullets(s, 1364, 262, 460, [
        ("長期上升", [("月平均從 103 年 ", {}), ("23.4 億", {"bold": True, "color": SIGN}), (" 到 114 年 ", {}), ("27.5 億", {"bold": True, "color": SIGN})]),
        ("110 年 6 月三級警戒", [("只剩 ", {}), ("17.6 億", {"bold": True, "color": SIGN}), ("，比前一年同月少約 34%", {})]),
        ("近三年持平", "每月在 27～28 億上下小幅起伏"),
    ], item_h=150)
    text(s, 100, 850, 1700, 50, "灰色＝全國三級警戒（110/5/19～7/26）；淺橘＝測試期", size=30, color=MUTED)
    road(s)
    notes(s, "這張是 144 個月的延車公里。長期來看是上升的，從 103 年平均每月 23.4 億車公里，到 114 年 27.5 億。"
             "最明顯的異常是 110 年 6 月全國三級警戒，只剩 17.6 億，比前一年同月少了大約三成多。"
             "最近三年大致持平，每月在 27 到 28 億之間起伏。")

    # ---------- 7. 轉換 ----------
    s = new(); plate(s, "轉換：做特徵、看關聯、縮放", 7, "③ 轉換")
    plain_line(s, "特徵＝預測用的線索（月份、放假天數、上個月、去年同月、三級警戒…）；縮放＝把「億」和「天數」換成同一把尺")
    picture(s, "eda_correlation.png", 96, 250, 690, 690, pad=14)
    text(s, 834, 250, 990, 50, "和延車公里最相關的特徵（相關係數 −1～+1）", size=34, bold=True)
    corr = [("三級警戒天數", -0.62), ("上個月延車公里", 0.52), ("年", 0.41), ("去年同月延車公里", 0.32)]
    for i, (name, r) in enumerate(corr):
        y = 322 + i * 56
        text(s, 834, y, 300, 44, name, size=28, anchor="m")
        box(s, 1150, y + 9, 560 * abs(r), 26, fill=BLUE if r < 0 else ORANGE)
        text(s, 1714, y, 110, 44, f"{r:+.2f}".replace("-", "−"), size=36, bold=True, align="r", anchor="m", font=NUM_FONT)
    picture(s, "eda_scaling.png", 834, 570, 990, 300, pad=14)
    text(s, 838, 890, 990, 50, [[("不縮放的話，幾十億的數字會蓋過天數 → StandardScaler，", {}), ("只用訓練資料算平均和標準差", {"bold": True, "color": INK}), ("（不偷看）", {})]],
         size=26, color=MUTED)
    road(s)
    notes(s, "KDD 第三步是轉換。我們把資料轉成模型可以用的特徵：年、月、天數、放假天數、是否含春節、上個月延車公里、去年同月延車公里、三級警戒天數。"
             "左邊是相關係數熱力圖，只用訓練期算。和目標最相關的是三級警戒天數，負 0.62；其次是上個月延車公里 0.52、年份 0.41、去年同月 0.32。"
             "因為延車公里是幾十億、天數是個位數，單位差很多，KNN 這種用距離的方法會被大數字主導，"
             "所以我們用 StandardScaler 把每個特徵轉成平均 0、標準差 1，而且只用訓練資料來 fit，避免測試資料的資訊漏進去。")

    # ---------- 8. 模型建置與評估 ----------
    s = new(); plate(s, "模型建置與評估", 8, "④ 資料採礦")
    plain_line(s, "交叉驗證＝拿過去考未來的模擬考：用 104～107 年猜 108 年，再用 104～108 年猜 109 年……")
    box(s, 96, 250, 1728, 120, fill=WHITE, line=INK, line_w=4, radius=14)
    box(s, 98, 252, 144, 116, fill=ROAD)
    box(s, 242, 252, 1296, 116, fill=SIGN)
    box(s, 1538, 252, 284, 116, fill=LANE)
    text(s, 118, 252, 120, 116, ["103", [("年", {"size": 24})]], size=30, bold=True, color=MUTED, anchor="m")
    text(s, 266, 252, 1250, 116, ["訓練 108 個月　104～112 年", [("挑模型、調參數都只用這段", {"size": 24, "bold": False})]],
         size=30, bold=True, color=WHITE, anchor="m")
    text(s, 1562, 252, 250, 116, ["測試 24 個月", [("113～114 年", {"size": 24, "bold": False})]], size=30, bold=True, anchor="m")
    bullets(s, 96, 430, 760, [
        ("依時間切分，不隨機打散", [("103 年沒有「去年同月」，只當落後值用", {"color": MUTED})]),
        ("時間序列交叉驗證", [("輪流驗證 108～112 年，永遠用過去預測未來", {"color": MUTED})]),
        ("比較 5 種模型 × 2 種做法", [("以驗證期誤差挑出最佳，再看測試期", {"color": MUTED})]),
        ("基準：直接用去年同月", [("最簡單的猜法，模型要贏過它才有意義", {"color": MUTED})]),
    ], item_h=100, gap=24)
    picture(s, "model_comparison_mape.png", 900, 410, 924, 560, pad=14)
    road(s)
    notes(s, "切資料是依時間：104 到 112 年共 108 個月當訓練，113、114 年共 24 個月當測試，不能隨機打散，否則等於用未來預測過去。"
             "挑模型用時間序列交叉驗證，輪流把 108 到 112 年當驗證年。我們比較了線性迴歸、Ridge（脊迴歸）、KNN、隨機森林、梯度提升，"
             "每種都有直接預測和相對預測兩種做法，用驗證期誤差挑模型；基準是直接拿去年同月的數字。右圖是每個模型的平均誤差率，藍色是驗證期、橘色是測試期；排最上面的 Ridge 驗證期誤差率最低。")

    # ---------- 9. KNN ----------
    s = new(); plate(s, "KNN：分高、中、低車流", 9, "④ 資料採礦")
    plain_line(s, "KNN＝找最像的 k 個月份來投票：多數說「高」就猜高")
    picture(s, "knn_confusion.png", 96, 250, 1140, 600)
    bullets(s, 1280, 250, 544, [
        ("相對版＝跟自己最近一年比", [("macro-F1 ", {}), ("0.48", {"bold": True, "color": SIGN}), ("，基準只有 0.36；", {}),
                                   ("macro-F1＝高中低分開算準度再平均", {"color": PLAIN})]),
        ("絕對版：正確率 83% 看起來很高", [("但 24 個月有 21 個是「高」，全猜高也有 88%", {})]),
        ("結論", [("車流逐年成長，要先扣掉趨勢再分類，正確率才不會騙人", {})]),
    ], item_h=176, gap=20)
    text(s, 100, 880, 1700, 50, "混淆矩陣＝猜對猜錯對照表，斜對角是猜對；分界值只用訓練資料三等分；k = 15", size=28, color=MUTED)
    road(s)
    notes(s, "KNN 我們做分類：把每個月分成高、中、低車流，分界值只用訓練資料的三等分決定。"
             "左邊是相對版，看這個月比過去 12 個月平均高還是低，macro-F1 是 0.48，比直接猜去年同月的 0.36 好。"
             "右邊是絕對版，正確率 83% 看起來很高，但因為車流逐年成長，測試期 24 個月有 21 個都是高，全部猜高就有 88%，"
             "所以這個正確率是假象。結論是要先扣掉長期趨勢再分類。")

    # ---------- 10. k-means ----------
    s = new(); plate(s, "k-means：月份分群", 10, "④ 資料採礦")
    plain_line(s, "k-means＝不告訴電腦答案，讓它自己把相似的月份分成幾堆")
    picture(s, "kmeans_scatter.png", 96, 250, 1000, 660)
    for i, (color, h, body) in enumerate([
        (BLUE, "第 1 群・47 個月", ["以 103～108 年為主，加上疫情月份", "大型車＋聯結車占 13.4%，平均 24.4 億"]),
        (ORANGE, "第 2 群・97 個月", ["以 109 年以後為主", "大型車＋聯結車占 11.5%，平均 26.8 億"]),
    ]):
        y = 250 + i * 236
        box(s, 1140, y, 684, 210, fill=WHITE, line=LINE, line_w=3, radius=16)
        box(s, 1140, y, 14, 210, fill=color)
        text(s, 1188, y + 26, 610, 50, h, size=34, bold=True)
        text(s, 1188, y + 86, 610, 110, body, size=27, color=MUTED, spacing=1.5)
    text(s, 1140, 730, 684, 140, [[("輪廓係數＝分得清不清楚，越接近 1 越清楚。", {"color": PLAIN}), ("k = 2", {"bold": True}), (" 時最高（0.44）。分群主要反映：", {}),
                                   ("大車比例逐年下降", {"bold": True}), ("。", {})]], size=28, spacing=1.6)
    road(s)
    notes(s, "k-means 用大型車比例、聯結車比例和延車公里三個特徵，先標準化再分群。用手肘法和輪廓係數比較 k 等於 2 到 8，"
             "k 等於 2 的輪廓係數最高。第 1 群主要是 103 到 108 年和疫情月份，大車比例比較高；第 2 群主要是 109 年以後。"
             "所以分群其實反映的是大型車比例逐年下降這個結構變化。")

    # ---------- 11. 為什麼不用隨機森林 ----------
    s = new(); plate(s, "為什麼不用隨機森林？", 11, "⑤ 解譯與評估")
    plain_line(s, "過度配適＝學過頭：把考古題背得滾瓜爛熟，換一份新考卷就不會了")
    picture(s, "model_overfit.png", 96, 250, 1010, 580)
    bullets(s, 1150, 250, 674, [
        ("過度配適（學過頭）", [("隨機森林訓練期誤差率 ", {}), ("0.86%", {"bold": True, "color": SIGN}), ("，換成沒看過的年份變 ", {}),
                     ("3.28%", {"bold": True, "color": SIGN}), ("；梯度提升 0.33% → 2.99%", {})]),
        ("不會延續成長趨勢（只會照舊）", [("樹模型只會取過去相似月份的平均，驗證期平均低估 ", {}), ("0.41 億", {"bold": True, "color": SIGN}),
                           ("，Ridge（脊迴歸）只低估 0.08 億", {})]),
        ("資料太少（題目少就容易死背）", "訓練只有 108 個月，幾百棵樹足以把雜訊也背下來"),
    ], size=28, item_h=170, gap=26)
    text(s, 100, 868, 1720, 50, "Ridge 訓練期 1.95%、驗證期 2.59%，差距小最穩定；KNN 迴歸驗證期 2.63% 接近，但一樣會低估、也無法用係數解釋",
         size=27, color=MUTED)
    road(s)
    notes(s, "為什麼不用隨機森林或梯度提升？第一是過度配適：左圖綠色是模型預測自己看過的訓練資料，藍色是預測沒看過的年份。"
             "隨機森林在訓練資料上誤差率只有 0.86%，換到沒看過的年份就變 3.28%；梯度提升從 0.33% 變 2.99%。"
             "Ridge 則是 1.95% 到 2.59%，差距小，代表它學到的是規律而不是背答案。"
             "第二，樹模型的預測是過去相似月份的平均，不會延續成長趨勢，所以在驗證期平均低估 0.41 億，Ridge 只低估 0.08 億。"
             "第三，訓練資料只有 108 個月，對樹模型來說太少。KNN 迴歸成績接近 Ridge，但一樣會低估，也沒辦法用係數解釋，所以最後選 Ridge。")

    # ---------- 12. 模型結果 ----------
    s = new(); plate(s, "模型結果：Ridge 迴歸（脊迴歸）", 12, "⑤ 解譯與評估")
    plain_line(s, "Ridge 迴歸（脊迴歸）＝加了煞車的線性迴歸，係數不會亂跳，預測比較穩")
    for i, (b, u, l) in enumerate([("1.89", "%", "誤差率＝每月平均猜錯幾 %（基準 2.75%）"), ("0.51", " 億", "MAE＝每月平均差幾億車公里"),
                                   ("32", "%", "比「直接抄去年同月」少錯的比例")]):
        post(s, 96, 250 + i * 206, 420, 182, b, u, l, big_size=72)
    picture(s, "model_best_test.png", 560, 250, 1264, 640)
    text(s, 100, 916, 1720, 50, "R²（模型解釋了多少起伏）只有 0.19：測試期每月只在 25.4～28.6 億之間，起伏太小，R² 本來就偏低；最大誤差在 113 年 10 月（高估 2.3 億）",
         size=27, color=MUTED)
    road(s)
    notes(s, "依驗證期成績選出的是 Ridge 迴歸（脊迴歸）。在測試期，平均誤差率是 1.89%（直接用去年同月是 2.75%），平均每月差 0.51 億車公里，比直接用去年同月少了 32% 的誤差。"
             "R² 只有 0.19，原因是測試期每個月的數字都很接近，起伏小，R² 本來就容易偏低，所以我們主要看誤差率和比基準進步多少。"
             "誤差最大的是 113 年 10 月，模型高估了 2.3 億，原因我們還沒有查證。")

    # ---------- 13. 春節預測：回測 ----------
    s = new(); plate(s, "春節預測：114 年準不準？", 13, "⑤ 解譯與評估")
    plain_line(s, "回測＝假裝回到過去：只用 113 年以前的資料猜 114 年春節，再跟真的結果對答案")
    picture(s, "spring_backtest.png", 96, 250, 1190, 630)
    post(s, 1326, 250, 498, 200, "94.6", "%", ["114 年春節準確率", "預測每天 118.6、實際 112.5"])
    post(s, 1326, 472, 498, 200, "98.1", "%", ["115 年春節準確率", "（今年 2 月，也已經發生）"])
    text(s, 1326, 696, 498, 170, [[("倍數法", {"bold": True}), ("：", {}), ("去年春節是平常日的幾倍 × 今年的平常日", {"color": PLAIN}),
                                   ("；回測挑出來的，誤差比線性迴歸小", {})]], size=27, spacing=1.5)
    text(s, 100, 900, 1720, 50, "準確率＝100% − 誤差；單位：百萬車公里／天（高公局每日百萬車公里統計）。114 年高估 5.4%：連假從 7 天變 9 天，車流被分散",
         size=26, color=MUTED)
    road(s)
    notes(s, "接下來我們用高公局每天的百萬車公里統計，試著預測春節連假的車流。做法叫倍數法：先算去年春節每天的車流是平常日的幾倍，"
             "再乘上今年的平常日車流，平常日用春節前一年 11 月到當年 10 月的平均，所以在前一年 11 月就能做預測。"
             "我們用 108 到 113 年回測，倍數法誤差 3.4%，比線性迴歸的 5.4% 小，所以選它。"
             "拿 114 年春節來考：預測每天 118.6 百萬車公里，實際 112.5，高估 5.4%，準確率 94.6%。"
             "高估的原因是 114 年連假 9 天，比 113 年的 7 天長，車流被分散到更多天。今年 115 年的春節也已經發生，準確率是 98.1%。")

    # ---------- 14. 116 年春節預測 ----------
    s = new(); plate(s, "116 年春節預測", 14, "知識")
    plain_line(s, "還沒發生的真預測：只用到 115 年 10 月底的資料，猜 116/2/4～2/10 這 7 天")
    picture(s, "spring_116_daily.png", 96, 250, 1190, 610)
    post(s, 1326, 250, 498, 190, "8.04", " 億", ["7 天連假總車公里", "可能範圍 7.75～8.32 億"], big_size=76)
    post(s, 1326, 462, 498, 190, "129", " 百萬車公里", ["最塞：初二～初四", "每天約 128～129"], big_size=76)
    post(s, 1326, 674, 498, 176, "88", " 百萬車公里", "最空：除夕當天（大家已經到家）", big_size=76)
    text(s, 100, 890, 1720, 50, "範圍＝過去回測的平均誤差 ±3.6%。116 年連假比 115 年短（9→7 天），每天可能更擠；颱風、寒流、收費政策也會讓實際偏離",
         size=26, color=MUTED)
    road(s)
    notes(s, "最後是還沒發生的 116 年春節，人事總處公布的連假是 116 年 2 月 4 日小年夜到 2 月 10 日初五，共 7 天。"
             "我們只用到 115 年 10 月底的資料，預測每天平均 114.8 百萬車公里，7 天加起來約 8.04 億車公里，"
             "依過去回測的平均誤差，可能範圍是 7.75 到 8.32 億。每天的起伏是參考 109、110、113 年這三個同樣 7 天、從小年夜開始的連假："
             "除夕最空，初二到初四最塞。要提醒的是，116 年連假比 115 年短，車流可能更集中，實際值可能偏高；颱風、寒流或收費政策也會影響。")

    # ---------- 15. 應用 ----------
    s = new(); plate(s, "應用：避塞小工具與延伸", 15, "知識")
    plain_line(s, "選方向、選日期 → 告訴你那天車多不多，再推薦前後 1～2 天比較順的日子")
    picture(s, "app_screenshot.png", 96, 250, 900, 660, pad=14)
    bullets(s, 1040, 250, 784, [
        ("小工具怎麼算", [("116 年春節日均（倍數法）× 109、110、113 年每天", {}), ("南下／北上", {"bold": True, "color": SIGN}), ("的起伏；回測誤差約 1.7%", {})]),
        ("看到什麼", [("南下初一、初二最塞；北上初三～初五最塞；兩個方向的", {}), ("除夕", {"bold": True, "color": SIGN}), ("都很空", {})]),
    ], size=26, item_h=112, gap=16)
    text(s, 1040, 516, 784, 44, "還可以發展成", size=30, bold=True)
    more = [("連假疏運", "提前 3 個月安排交控人力、匝道儀控"), ("施工排程", "排在預測為「低車流」的月份"), ("通行費預估", "當編下個月預算的參考"),
            ("異常警示", "實際比預測低很多就自動提醒"), ("貨運規劃", "追蹤大車比例、評估路面維修")]
    for i, (a, b) in enumerate(more):
        text(s, 1040, 570 + i * 54, 784, 44, [[(a, {"bold": True, "color": SIGN}), ("：" + b, {})]], size=26, color=MUTED)
    text(s, 100, 930, 1720, 40, "檔案：app/春節避塞小工具.html（瀏覽器直接開）・目前只有全國總量；真的要上線，還需要分路段、分時段資料（例如 ETC 門架資料）",
         size=24, color=MUTED)
    road(s)
    notes(s, "KDD 最後得到的是知識，我們把它做成應用。左邊是春節避塞小工具，一個網頁，瀏覽器直接打開就能用："
             "先選方向和想出發的日期，工具會顯示那天的車流和擁擠程度，並推薦前後一兩天比較順的日子。"
             "做法是用倍數法預測的 116 年春節日均，乘上 109、110、113 年每天南下、北上的起伏，回測誤差約 1.7%。"
             "結果是南下初一、初二最塞，北上初三到初五最塞，兩個方向的除夕都很空。"
             "這些預測還可以發展成：連假疏運規劃、把施工排在低車流的月份、預估通行費收入、實際比預測低很多時自動警示，以及追蹤大車比例做貨運和路面規劃。"
             "限制是目前只有全國總量，真的要上線，還需要分路段、分時段的資料，例如 ETC 門架資料。")

    # ---------- 16. 總結 ----------
    s = new(); plate(s, "總結", 16, "總結")
    G = {"bold": True, "color": SIGN}
    rows = [("① 篩選", [("只用「當月開始前就知道」的資訊，預測當月延車公里", {})]),
            ("② 前置處理", [("144 個月沒有缺月、重複，加總和全年報表一致；標出疫情期間", {})]),
            ("③ 轉換", [("上個月、去年同月＋假日特徵；StandardScaler 只用訓練資料 fit", {})]),
            ("④ 資料採礦", [("迴歸（5 種比較）、KNN 分高中低、k-means 分群、春節倍數法", {})]),
            ("⑤ 解譯與評估", [("脊迴歸誤差 ", {}), ("1.89%", G), ("（基準 2.75%）・KNN macro-F1 ", {}), ("0.48", G), ("・k-means 分 ", {}), ("2", G),
                           (" 群・114 年春節準確率 ", {}), ("94.6%", G)]),
            ("知識", [("116 年春節 7 天約 ", {}), ("8.04 億", G), ("車公里，初二～初四最塞 → 做成避塞小工具", {})])]
    for i, (k, segs) in enumerate(rows):  # 6 行：每行高 76、間隔 10
        y = 250 + i * 86
        box(s, 96, y, 1728, 76, fill=WHITE, line=LINE, line_w=3, radius=14)
        box(s, 124, y + 14, 230, 48, fill=SIGN, radius=24)
        text(s, 124, y + 14, 230, 48, k, size=28, bold=True, color=WHITE, align="c", anchor="m")
        text(s, 384, y, 1420, 76, [segs], size=28, anchor="m")
    text(s, 96, 800, 1300, 100, [[("限制：", {"bold": True, "color": INK}), ("只有 144 個月、春節只有 13 年；三級警戒是事後才知道的標記；颱風、油價等沒有放進模型", {})]],
         size=27, color=MUTED, spacing=1.6)
    box(s, 1500, 800, 324, 110, fill=SIGN, radius=16)
    box(s, 1509, 809, 306, 92, line=WHITE, line_w=4, radius=10)
    text(s, 1509, 809, 306, 92, "謝謝聆聽", size=50, color=WHITE, bold=True, align="c", anchor="m")
    road(s)
    notes(s, "最後照 KDD 五個步驟總結。篩選：只用當月開始前就知道的資訊。前置處理：144 個月沒有缺月和重複，加總也和全年報表一致，並標出疫情期間。"
             "轉換：用上個月、去年同月和假日做特徵，縮放只用訓練資料。資料採礦：用了迴歸、KNN、k-means 和春節倍數法。"
             "解譯與評估：脊迴歸每月誤差率 1.89%，比直接用去年同月的 2.75% 好；KNN 先扣掉成長趨勢後 macro-F1 0.48；k-means 分成兩群；114 年春節準確率 94.6%。"
             "最後得到的知識是 116 年春節 7 天約 8.04 億車公里、初二到初四最塞，並做成避塞小工具。"
             "限制是資料只有 144 個月、春節只有 13 年，疫情標記是事後才知道的，颱風、油價也還沒放進模型。謝謝大家。")

    prs.save(OUT)
    print(f"已輸出 {OUT.relative_to(PROJECT)}（{len(prs.slides)} 頁，每頁附講稿）")


if __name__ == "__main__":
    build()
