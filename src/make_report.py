"""
步驟 9：產生 Word 書面報告 report/國道每月交通量預測_期末報告.docx

章節依作業要求排列：
  1. 主題定義
  2. 資料集介紹（含關聯性、特徵縮放）
  3. 資料集整理
  4. 視覺化分析與預測結果（EDA、迴歸、KNN、k-means）
  5. 遇到的困難與解決方法
  6. 結論與限制
  附錄：程式檔案與執行順序、資料來源

表格裡的數字直接讀 outputs/tables 的 CSV，模型重跑後再執行一次這支程式，報告數字就會跟著更新。
內文中的少數數字（例如 23.4 億、17.6 億）是從資料算出來後寫進去的，若資料有變要一起檢查。

執行方式（在專案資料夾）：
  .venv/bin/python src/make_report.py
"""

import re

import pandas as pd
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from common import PROJECT, FIG_DIR, TABLE_DIR, PROCESSED, COVID_LV3_START, COVID_LV3_END

OUT_DIR = PROJECT / "report"
OUT = OUT_DIR / "國道每月交通量預測_期末報告.docx"

BODY_EA = "新細明體"          # 內文中文字型
HEAD_EA = "微軟正黑體"        # 標題中文字型
LATIN = "Times New Roman"     # 內文英數字型
HEAD_LATIN = "Arial"
GREEN = RGBColor(0x0B, 0x6B, 0x45)  # 和簡報一樣的國道綠，只用在標題


# ===================================================================
# 小工具
# ===================================================================
def set_run_font(run, ea=BODY_EA, latin=LATIN, size=None, bold=None, color=None):
    """設定一段文字的中英文字型（中文要另外設 eastAsia，不然 Word 會用預設字型）。"""
    run.font.name = latin
    rpr = run._r.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for k in ("w:ascii", "w:hAnsi", "w:cs"):
        rfonts.set(qn(k), latin)
    rfonts.set(qn("w:eastAsia"), ea)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def style_font(style, ea, latin, size, bold=False, color=None):
    style.font.name = latin
    style.font.size = Pt(size)
    style.font.bold = bold
    if color is not None:
        style.font.color.rgb = color
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for k in ("w:ascii", "w:hAnsi", "w:cs"):
        rfonts.set(qn(k), latin)
    rfonts.set(qn("w:eastAsia"), ea)
    # 主題字型會蓋過指定字型，要拿掉
    for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(k)) is not None:
            del rfonts.attrib[qn(k)]


def add_rich(paragraph, text, **font):
    """支援 **粗體** 的簡單標記。"""
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if part:
            r = paragraph.add_run(part)
            set_run_font(r, bold=(i % 2 == 1) or None, **font)
    return paragraph


def shade(cell, hex_color):
    """表格儲存格底色。"""
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcpr.append(shd)


def page_number_field(paragraph):
    """頁尾放頁碼（Word 的 PAGE 欄位）。"""
    run = paragraph.add_run()
    for tag, attr in (("w:fldChar", {"w:fldCharType": "begin"}), ("w:instrText", None),
                      ("w:fldChar", {"w:fldCharType": "end"})):
        el = OxmlElement(tag)
        if attr:
            for k, v in attr.items():
                el.set(qn(k), v)
        else:
            el.set(qn("xml:space"), "preserve")
            el.text = "PAGE"
        run._r.append(el)
    set_run_font(run, size=10)


class Report:
    """把「加標題、段落、圖、表」包成方法，圖表自動編號。"""

    def __init__(self):
        self.doc = Document()
        self.fig_no = 0
        self.tab_no = 0
        self._setup()

    def _setup(self):
        d = self.doc
        sec = d.sections[0]
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)       # A4
        sec.top_margin = sec.bottom_margin = Cm(2.54)
        sec.left_margin = sec.right_margin = Cm(2.54)
        st = d.styles
        style_font(st["Normal"], BODY_EA, LATIN, 12)
        pf = st["Normal"].paragraph_format
        pf.line_spacing = 1.5
        pf.space_after = Pt(6)
        for name, size, before, after in (("Heading 1", 18, 18, 10), ("Heading 2", 14, 12, 6), ("Heading 3", 12, 10, 4)):
            s = st[name]
            style_font(s, HEAD_EA, HEAD_LATIN, size, bold=True, color=GREEN if name != "Heading 3" else RGBColor(0x1D, 0x23, 0x21))
            s.paragraph_format.space_before = Pt(before)
            s.paragraph_format.space_after = Pt(after)
            s.paragraph_format.keep_with_next = True
            s.paragraph_format.line_spacing = 1.2
        style_font(st["Caption"], HEAD_EA, HEAD_LATIN, 10, color=RGBColor(0x5D, 0x66, 0x61))
        style_font(st["List Bullet"], BODY_EA, LATIN, 12)
        style_font(st["List Number"], BODY_EA, LATIN, 12)

    # ---------- 文字 ----------
    def h1(self, t):
        self.doc.add_heading(t, level=1)

    def h2(self, t):
        self.doc.add_heading(t, level=2)

    def h3(self, t):
        self.doc.add_heading(t, level=3)

    def p(self, t, indent=True):
        para = self.doc.add_paragraph()
        if indent:
            para.paragraph_format.first_line_indent = Pt(24)  # 首行縮排兩個字
        return add_rich(para, t)

    def bullets(self, items, numbered=False):
        for t in items:
            add_rich(self.doc.add_paragraph(style="List Number" if numbered else "List Bullet"), t)

    def note(self, t):
        """灰色小字補充說明。"""
        para = self.doc.add_paragraph()
        add_rich(para, t, size=10.5, color=RGBColor(0x5D, 0x66, 0x61))

    # ---------- 圖 ----------
    def fig(self, name, caption, width_cm=15.5):
        self.fig_no += 1
        para = self.doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.keep_with_next = True
        para.paragraph_format.line_spacing = 1.0
        para.add_run().add_picture(str(FIG_DIR / name), width=Cm(width_cm))
        cap = self.doc.add_paragraph(f"圖 {self.fig_no}　{caption}", style="Caption")
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        return self.fig_no

    # ---------- 表 ----------
    def table(self, header, rows, widths_cm, caption, align=None):
        """header：欄名清單；rows：二維清單；align：每欄 'l'/'c'/'r'。"""
        self.tab_no += 1
        cap = self.doc.add_paragraph(f"表 {self.tab_no}　{caption}", style="Caption")
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.paragraph_format.keep_with_next = True
        t = self.doc.add_table(rows=1 + len(rows), cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        align = align or ["l"] * len(header)
        amap = {"l": WD_ALIGN_PARAGRAPH.LEFT, "c": WD_ALIGN_PARAGRAPH.CENTER, "r": WD_ALIGN_PARAGRAPH.RIGHT}
        for r_i, row in enumerate([header] + rows):
            for c_i, val in enumerate(row):
                cell = t.cell(r_i, c_i)
                cell.width = Cm(widths_cm[c_i])
                para = cell.paragraphs[0]
                para.paragraph_format.line_spacing = 1.15
                para.paragraph_format.space_after = Pt(0)
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER if r_i == 0 else amap[align[c_i]]
                if r_i == 0:
                    shade(cell, "E3EFE8")
                    run = para.add_run(str(val))
                    set_run_font(run, ea=HEAD_EA, latin=HEAD_LATIN, size=10.5, bold=True)
                else:
                    add_rich(para, str(val), size=10.5)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(0)
        return self.tab_no

    def page_break(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# ===================================================================
# 讀結果表
# ===================================================================
def load():
    r = {}
    r["feat"] = pd.read_csv(PROCESSED / "features.csv")
    r["cmp"] = pd.read_csv(TABLE_DIR / "model_comparison.csv")
    r["reg"] = pd.read_csv(TABLE_DIR / "regression_metrics.csv")
    r["coef"] = pd.read_csv(TABLE_DIR / "regression_coefficients.csv")
    r["knn"] = pd.read_csv(TABLE_DIR / "knn_metrics.csv")
    r["knn_thr"] = pd.read_csv(TABLE_DIR / "knn_thresholds.csv")
    r["km"] = pd.read_csv(TABLE_DIR / "kmeans_summary.csv")
    r["km_k"] = pd.read_csv(TABLE_DIR / "kmeans_k_selection.csv")
    # 春節連假預測（spring_forecast.py 的輸出）
    r["sp"] = pd.read_csv(TABLE_DIR / "spring_forecast.csv", parse_dates=["start", "end"]).set_index("roc")
    r["sp116"] = pd.read_csv(TABLE_DIR / "spring_116_daily.csv", parse_dates=["date"])
    r["daily"] = pd.read_csv(PROCESSED / "daily_mvk.csv", parse_dates=["date"])
    return r


# 春節預測的三種做法（和 spring_forecast.py 相同）
# 模型名稱後面加中文俗名（只用於顯示，資料表裡的名稱不變）
ZH_NAMES = {"Ridge 迴歸": "Ridge 迴歸（脊迴歸）"}


def zh_name(name):
    """把模型名稱換成「英文名（中文名）」的顯示版本"""
    return ZH_NAMES.get(name, name)


SP_NAMES = {"A": "照抄去年", "B": "倍數法", "C": "線性迴歸"}
SP_VAL_YEARS = list(range(108, 114))


def spring_summary(sp):
    """整理春節預測的重點數字：選出的做法、114/115 誤差、116 預測與範圍。"""
    val = {k: sp.loc[SP_VAL_YEARS, f"err_{k}"].abs().mean() for k in SP_NAMES}
    best = min(val, key=val.get)
    past = sp.loc[:115, f"err_{best}"].dropna()
    band = past.abs().mean()
    f = sp.loc[116]
    pf = f[f"pred_{best}"]
    return dict(val=val, best=best, band=band, pf=pf, f=f,
                e114=sp.loc[114, f"err_{best}"], e115=sp.loc[115, f"err_{best}"],
                total=pf * f["days"] / 100, lo=pf * f["days"] * (1 - band / 100) / 100,
                hi=pf * f["days"] * (1 + band / 100) / 100, n_back=len(past))


FEATURE_NAMES = {
    "year": "年", "month": "月", "days_in_month": "當月天數", "holiday_days": "放假天數",
    "has_spring": "是否含春節", "lag1_vkm": "上個月延車公里", "lag12_vkm": "去年同月延車公里",
    "covid_lv3_days": "三級警戒天數", "covid_lv3_days_lag1": "三級警戒天數（上個月）",
    "covid_lv3_days_lag12": "三級警戒天數（去年同月）",
}


# ===================================================================
# 報告內容
# ===================================================================
def build():
    R = load()
    f = R["feat"]
    v = f["vkm_total"] / 1e8
    rep = Report()
    doc = rep.doc

    # ---------------- 封面 ----------------
    sec = doc.sections[0]
    sec.different_first_page_header_footer = True
    for _ in range(5):
        doc.add_paragraph()
    for text, size, bold, color in (("資料科學期末報告", 30, True, None),
                                    ("國道每月交通量預測", 24, True, GREEN),
                                    ("以高公局 ETC 資料比較迴歸、KNN 與 k-means", 14, False, None)):
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.space_after = Pt(14)
        set_run_font(para.add_run(text), ea=HEAD_EA, latin=HEAD_LATIN, size=size, bold=bold, color=color)
    for _ in range(6):
        doc.add_paragraph()
    for text in ("組別：第 ___ 組", "姓名：__________", "學號：__________", "繳交日期：____ 年 ____ 月 ____ 日"):
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(para.add_run(text), ea=HEAD_EA, latin=HEAD_LATIN, size=14)

    # 頁尾頁碼（封面不顯示）
    foot = sec.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    page_number_field(foot)
    rep.page_break()

    # ---------------- 摘要 ----------------
    best = R["cmp"].iloc[0]  # 依驗證 MAE 排序，第一列是選出的模型
    base = R["cmp"][R["cmp"]["模型"] == "基準：去年同月"].iloc[0]
    knn_rel = R["knn"].iloc[0]; knn_rel_base = R["knn"].iloc[1]
    knn_abs = R["knn"].iloc[2]
    km_best = R["km_k"].loc[R["km_k"]["輪廓係數"].idxmax()]
    S = spring_summary(R["sp"])
    rep.h1("摘要")
    rep.p(f"本報告使用交通部高速公路局電子收費（ETC）公務統計報表，整理民國 103 年 1 月至 114 年 12 月共 144 個月的國道「延車公里」，"
          f"目標是只用「當月開始前就知道的資訊」（日曆、上個月與去年同月車流、疫情警戒天數）預測當月延車公里。"
          f"資料依時間切分，104～112 年訓練、113～114 年測試。以時間序列交叉驗證比較 5 種迴歸模型後，選出 **{zh_name(best['模型'])}**，"
          f"測試期平均誤差率（MAPE）**{best['測試MAPE(%)']:.2f}%**，平均絕對誤差 {best['測試MAE(億)']:.2f} 億車公里，"
          f"比「直接用去年同月」的基準少 **{best['比基準進步(%)']:.0f}%** 的誤差。"
          f"KNN 用來把月份分成高、中、低車流；若先扣掉長期成長趨勢，測試期 macro-F1 為 {knn_rel['測試 macro-F1']:.2f}，"
          f"高於基準的 {knn_rel_base['測試 macro-F1']:.2f}。k-means 依車種比例與車流量分群，k = {int(km_best['k'])} 時輪廓係數最高，"
          f"兩群主要反映大型車比例逐年下降。"
          f"另外使用高公局每日「百萬車公里統計」預測春節連假車流：以「倍數法」回測，114 年春節準確率 **{100 - abs(S['e114']):.1f}%**、"
          f"115 年 {100 - abs(S['e115']):.1f}%，並預測尚未發生的 116 年春節 7 天連假約 **{S['total']:.2f} 億車公里**"
          f"（{S['lo']:.2f}～{S['hi']:.2f} 億）。資料只有 144 個月、春節只有 13 年，結論僅供參考。")

    # ---------------- 1. 主題定義 ----------------
    rep.h1("1. 主題定義")
    rep.h2("1.1 研究動機")
    rep.p("國道是台灣城際運輸的主幹，車流量的多寡影響道路養護、收費收入與交通管理。高速公路局每月公布電子收費統計，"
          "其中「延車公里」把車輛數和行駛距離合在一起，比單純的車輛數更能代表國道整體被使用的程度。"
          "如果能事先估計下個月的延車公里，就能提早安排人力與養護工作，也能發現實際值和「平常」差很多的異常月份。")
    rep.h2("1.2 研究問題")
    rep.bullets([
        "**迴歸**：只用當月開始前就知道的資訊，能多準確地預測當月延車公里？能不能贏過「直接用去年同月」這種最簡單的猜法？",
        "**KNN 分類**：能不能判斷一個月份是高、中、還是低車流？",
        "**k-means 分群**：依車種比例與車流量，月份會自然分成哪幾種型態？",
        "**春節連假**：用每日資料，能不能事先預測春節連假的車流？114 年春節的預測有多準？還沒發生的 116 年春節大約多少？",
    ])
    rep.h2("1.3 預測目標的定義")
    rep.p("預測目標是**當月通過收費區位延車公里的「總計」**（報表 252201050／20623-01-05），單位為車公里，報告中多換算成「億車公里」。"
          "延車公里是每一輛車在國道收費區段上行駛的公里數加總，例如 1 輛車開 100 公里和 100 輛車各開 1 公里，都算 100 車公里。"
          "總計等於小型車、大型車、聯結車三種車的延車公里相加，而且已包含春節等「暫停收費」期間的車流，因此每個月的數字可以互相比較。")

    # ---------------- 2. 資料集介紹 ----------------
    rep.h1("2. 資料集介紹")
    rep.h2("2.1 資料來源")
    rep.bullets([
        "**主要資料**：交通部高速公路局「電子收費公務統計報表（含通行費收入）」，民國 103～114 年，每個月一個資料夾，內含多張 Excel（.xls）報表。"
        "每年另有「全年統計」資料夾（例如 11400），本報告只拿來核對加總，不當成月資料。",
        "**假日資料**：行政院人事行政總處「政府行政機關辦公日曆表」，103～105 年為官網附件（105 年官網已無附件，改用 Internet Archive 保存的官方原檔），"
        "106～114 年取自政府資料開放平臺（資料集 14718）。",
        "**每日資料（春節預測用）**：交通部高速公路局「百萬車公里統計」，每天全國道的百萬車公里，民國 101 年 1 月～115 年 10 月；"
        "115、116 年辦公日曆表同樣取自政府資料開放平臺（資料集 14718），用來確定這兩年的春節連假日期。",
        f"**疫情期間**：衛生福利部新聞稿，全國第三級疫情警戒期間為 {COVID_LV3_START} 至 {COVID_LV3_END}（民國 110 年 5 月 19 日至 7 月 26 日）。",
    ])
    rep.h2("2.2 使用的報表與欄位")
    rep.table(["報表（舊表號／新表號）", "內容", "本報告用途"], [
        ["252201050／20623-01-05", "通過收費區位延車公里（小型車、大型車、聯結車、總計）", "**預測目標**（總計）；車種比例供 k-means 分群"],
        ["252201051／20623-01-06", "暫停收費期間延車公里", "只用來說明異常月份，**不當特徵**"],
        ["252201030、040", "通行費收入、通過收費區位輛次", "**不使用**：和目標同一個月，等於偷看答案"],
    ], [4.2, 6.3, 5.5], "使用的報表")
    rep.p("民國 114 年 5 月起，報表檔名由 2522010xx 改為 20623-01-xx，表格格式也有變動；另外各年檔名有多餘符號、資料夾內有雜檔等問題，"
          "整理方式見第 3 章。")
    rep.h2("2.3 資料集概況")
    rep.table(["項目", "內容"], [
        ["期間", "民國 103 年 1 月～114 年 12 月（2014-01～2025-12）"],
        ["筆數", "144 個月，一個月一列"],
        ["目標", "當月延車公里總計（車公里）"],
        ["平均", f"{v.mean():.2f} 億車公里／月"],
        ["最小", f"{v.min():.2f} 億（{f.loc[v.idxmin(), 'ym']}，三級警戒期間）"],
        ["最大", f"{v.max():.2f} 億（{f.loc[v.idxmax(), 'ym']}）"],
        ["訓練／測試", "104～112 年 108 個月訓練；113～114 年 24 個月測試；103 年 12 個月因沒有「去年同月」只當落後值使用"],
    ], [3.5, 12.5], "資料集概況", align=["c", "l"])
    rep.h2("2.4 特徵")
    rep.p("所有特徵都必須是「這個月開始前就能知道」的資訊。同一個月的輛次、通行費收入、車種比例都和答案同時產生，放進模型等於偷看答案，所以不使用。")
    rows = [
        ["year、month", "年（西元）、月", "日曆"],
        ["days_in_month", "當月天數", "日曆"],
        ["holiday_days", "當月放假天數（含週末、國定假日、補假）", "人事總處辦公日曆表"],
        ["has_spring", "當月是否含春節連假（1／0）", "人事總處辦公日曆表"],
        ["lag1_vkm", "上個月延車公里", "前一個月的報表"],
        ["lag12_vkm", "去年同月延車公里", "去年同月的報表"],
        ["covid_lv3_days", "當月有幾天在全國三級警戒（另有上個月、去年同月兩個版本）", "衛福部新聞稿"],
    ]
    rep.table(["欄位", "說明", "來源"], rows, [3.8, 7.7, 4.5], "迴歸與 KNN 使用的特徵")
    rep.note("註：三級警戒天數在真正預測時無法事先知道會不會發生，屬於「事後解釋用」的標記；加入它是為了讓模型不要把 110 年的異常當成一般規律。")

    rep.h2("2.5 特徵之間的關聯性")
    corr = f[f["split"] == "train"][list(FEATURE_NAMES) + ["vkm_total"]].corr()["vkm_total"].drop("vkm_total")
    top = corr.reindex(corr.abs().sort_values(ascending=False).index)
    n_corr = rep.fig("eda_correlation.png", "特徵與目標的相關係數（只用訓練期 104～112 年計算）", width_cm=13)
    rep.p(f"圖 {n_corr} 是訓練期各特徵和當月延車公里的相關係數，橘色代表正相關、藍色代表負相關。和目標最相關的前四名是："
          + "、".join(f"{FEATURE_NAMES[k]}（{val:+.2f}）" for k, val in top.head(4).items()) + "。")
    rep.bullets([
        "**三級警戒天數**是最強的負相關，因為 110 年 5～7 月車流驟降，這幾個月對相關係數的影響很大。",
        "**上個月、去年同月延車公里**都是正相關：車流有延續性，上個月多，這個月通常也多。",
        "**年**是正相關，反映車流長期成長。",
        "**是否含春節**和**放假天數**彼此相關（+0.64），月份和當月天數也有關（2 月天數最少），解讀單一係數時要注意特徵之間會互相影響。",
    ])
    rep.h2("2.6 特徵縮放")
    n_sc = rep.fig("eda_scaling.png", "特徵縮放前後的分布（左：原始數值，對數座標；右：StandardScaler 之後）")
    rep.p(f"各特徵的單位差很多：延車公里是 20 多億，放假天數是 7～15，月份是 1～12（圖 {n_sc} 左）。"
          "KNN 和 k-means 用「距離」判斷相似，不縮放的話數值大的延車公里會完全主導距離；線性迴歸的係數也會因單位不同而無法比較大小。"
          "因此本報告使用 **StandardScaler**，把每個特徵轉成平均 0、標準差 1（圖 {0} 右）。".format(n_sc))
    rep.p("縮放器**只用訓練資料 fit**，再拿去轉換測試資料；程式中把 StandardScaler 和模型包在同一個 Pipeline 裡，交叉驗證時每一輪也只用當輪的訓練資料 fit，避免測試期的平均數、標準差偷偷漏進訓練。")

    # ---------------- 3. 資料集整理 ----------------
    rep.h1("3. 資料集整理")
    rep.h2("3.1 讀取原始報表")
    rep.bullets([
        "原始檔放在 `年/年月/*.xls`，只讀不改。程式依檔名前綴找出需要的報表，略過 .DS_Store、csv、htm、jpg 等雜檔，並處理檔名多了「_」「.」的情況。",
        "各年格式不同，所以**用表格標題文字找到正確的表，再用欄位標題文字定位「總計」等欄位**，不寫死儲存格位置。",
        "107 年 3～10 月的檔名少了開頭的「1」，114 年 5 月起改用新表號，程式都個別處理；114 年全年表的標題列有缺漏，改用檔名判斷是哪一張表。",
    ])
    rep.h2("3.2 資料檢查")
    rep.table(["檢查項目", "結果"], [
        ["缺少的月份", "沒有，144 個月齊全"],
        ["重複的月份", "沒有"],
        ["總計 ＝ 小型車＋大型車＋聯結車", "每個月都成立"],
        ["每年 12 個月加總 vs. 全年統計表", "12 年全部一致"],
        ["天數欄位", "105 年 9 月「計程收費天數」寫成 31 天（當月只有 30 天），是原始報表的筆誤；保留原值，此欄不當特徵"],
    ], [6.5, 9.5], "資料檢查結果", align=["l", "l"])
    rep.h2("3.3 假日資料")
    rep.p("103～105 年的辦公日曆表是月曆排版的 Excel，放假日只用儲存格底色標示，程式用圖例「放假日」旁的顏色判斷每一天是否放假，並逐日核對星期是否正確；"
          "106～114 年是一天一列的 CSV（114 年的更新版使用 Big5 編碼）。春節定義為「包含農曆正月初一的連續放假期間」，12 年的春節日期都和官方公告一致。")
    rep.h2("3.4 建立特徵與切分資料")
    rep.bullets([
        "**落後值**：lag1（上個月）、lag12（去年同月）用 shift 產生，並先確認月份連續、再抽查幾個月份確認對準。",
        "**依時間切分**：104～112 年為訓練集（108 個月），113～114 年為測試集（24 個月），不隨機打散，避免用未來預測過去。",
        "**103 年**沒有去年同月，不能進模型，只提供 104 年的落後值。",
        "**挑模型**：在訓練期內做時間序列交叉驗證，依序用「到 107 年」預測 108 年、「到 108 年」預測 109 年……一直到預測 112 年；三級警戒的 3 個月在之前從沒發生過，不列入驗證評分。",
    ])

    # ---------------- 4. 視覺化分析與預測結果 ----------------
    rep.h1("4. 視覺化分析與預測結果")
    rep.h2("4.1 交通量的時間變化")
    n_tr = rep.fig("eda_trend.png", "國道每月延車公里（灰色：全國三級警戒；淺橘：測試期）")
    yearly = f.groupby("roc_year")["vkm_total"].mean() / 1e8
    rep.p(f"圖 {n_tr} 顯示 144 個月的延車公里。整體是上升趨勢，月平均從 103 年的 {yearly.loc[103]:.1f} 億增加到 114 年的 {yearly.loc[114]:.1f} 億。"
          f"最大的異常是民國 110 年 5～7 月的全國三級警戒，6 月只有 {v.min():.1f} 億，比前一年同月少約 34%；"
          f"111 年 5 月（{f.loc[f['ym'] == '2022-05', 'vkm_total'].iloc[0] / 1e8:.1f} 億）也偏低，當時國內疫情升溫，但沒有三級警戒，所以沒有被標記。"
          f"112 年以後每月大致在 27～28 億之間起伏。")
    n_hm = rep.fig("eda_year_month.png", "年 × 月 延車公里熱力圖（數字單位：億車公里）", width_cm=14.5)
    rep.p(f"圖 {n_hm} 把同一年放在同一列。顏色由上往下逐漸變深，表示「年份」造成的差異比「月份」大；多數年份同一年內最高和最低只差 1～4 億（110 年因疫情差到 10.5 億）。"
          "2 月天數最少，延車公里常偏低，但春節連假期間返鄉車流多，因此 2 月不一定是全年最低。")

    rep.h2("4.2 迴歸：預測每月延車公里")
    rep.h3("模型與評估方式")
    rep.p("比較線性迴歸、Ridge 迴歸（脊迴歸）、KNN 迴歸、隨機森林、梯度提升 5 種模型，每種模型有兩種做法：**直接預測**延車公里，"
          "或**相對預測**「當月 ÷ 過去 12 個月平均」的比值再乘回去（扣掉長期趨勢，讓樹模型不必外推）。"
          "每種模型只試少數幾組參數，以**驗證期 MAE** 挑出最佳組合；測試期成績只在最後報告，不拿來挑模型。"
          "評估指標為 MAE（平均絕對誤差）、RMSE、R² 與 MAPE（平均誤差率），基準為「直接用去年同月的數字」。")
    rows = []
    for _, r in R["cmp"].iterrows():
        name = r["模型"] if r["預測方式"] == "-" else f"{r['模型']}（{r['預測方式']}）"
        if r["模型"] == best["模型"] and r["預測方式"] == best["預測方式"]:
            name = f"**{name}**"
        rows.append([name, f"{r['訓練MAPE(%)']:.2f}", f"{r['驗證MAPE(%)']:.2f}", f"{r['驗證MAE(億)']:.3f}",
                     f"{r['測試MAPE(%)']:.2f}", f"{r['測試MAE(億)']:.3f}", f"{r['測試R²']:.2f}", f"{r['比基準進步(%)']:.0f}"])
    n_t = rep.table(["模型", "訓練誤差率(%)", "驗證誤差率(%)", "驗證 MAE", "測試誤差率(%)", "測試 MAE", "測試 R²", "比基準進步(%)"], rows,
                    [4.0, 1.7, 1.7, 1.6, 1.7, 1.6, 1.5, 1.7], "各模型成績（依驗證 MAE 排序；誤差率＝MAPE；MAE 單位：億車公里）",
                    align=["l", "r", "r", "r", "r", "r", "r", "r"])
    rep.note("註：訓練誤差率＝用全部訓練資料訓練後，預測訓練資料本身的誤差率；驗證誤差率＝時間序列交叉驗證（108～112 年）的誤差率；"
             "兩者都排除三級警戒 3 個月。KNN 迴歸使用距離加權，預測訓練資料本身時會直接找到自己，所以訓練誤差率為 0。")
    n_cmp = rep.fig("model_comparison_mape.png", "各模型的驗證期與測試期誤差率（MAPE）")
    rep.p(f"表 {n_t} 與圖 {n_cmp} 顯示，驗證期 MAE 最低的是 **{zh_name(best['模型'])}**，採{best['預測方式']}預測、參數 {best['參數']}，"
          f"驗證期誤差率 {best['驗證MAPE(%)']:.2f}%。測試期誤差率 {best['測試MAPE(%)']:.2f}%、MAE {best['測試MAE(億)']:.2f} 億車公里；"
          f"基準（去年同月）的測試誤差率為 {base['測試MAPE(%)']:.2f}%、MAE {base['測試MAE(億)']:.2f} 億，模型誤差少了 {best['比基準進步(%)']:.0f}%。")
    rep.p("值得注意的是，測試期誤差率普遍比驗證期低，因為驗證期包含 108～112 年疫情前後波動較大的年份，而 113～114 年相對平穩。"
          "若改用測試期成績挑模型，KNN 迴歸或梯度提升的 R²、RMSE 看起來更好，但那等於用答案挑模型，所以本報告仍以驗證期為準。")

    rep.h3("為什麼不選隨機森林、梯度提升等模型")
    cm = R["cmp"].set_index(["模型", "預測方式"])
    rf, gb, rg, kn, lr = (cm.loc[("隨機森林", "直接")], cm.loc[("梯度提升", "直接")], cm.loc[("Ridge 迴歸", "直接")],
                          cm.loc[("KNN 迴歸", "直接")], cm.loc[("線性迴歸", "直接")])
    rf_rel = cm.loc[("隨機森林", "相對")]
    n_of = rep.fig("model_overfit.png", "直接預測的 5 種模型：訓練期與驗證期誤差率", width_cm=14)
    rep.p("隨機森林（RF）與梯度提升（GB）通常被認為比線性迴歸「強」，但在這份資料上反而比較差，原因有三：")
    rep.bullets([
        f"**過度配適（背答案）**：如圖 {n_of}，RF 預測自己看過的訓練資料時誤差率只有 {rf['訓練MAPE(%)']:.2f}%，"
        f"換成沒看過的年份（驗證期）就變成 {rf['驗證MAPE(%)']:.2f}%；GB 從 {gb['訓練MAPE(%)']:.2f}% 變成 {gb['驗證MAPE(%)']:.2f}%。"
        f"Ridge 則是 {rg['訓練MAPE(%)']:.2f}% 到 {rg['驗證MAPE(%)']:.2f}%，兩者差距小，表示它學到的是一般規律，而不是把每個月的雜訊都記下來。",
        f"**不會延續成長趨勢**：樹模型的預測是「訓練資料裡相似月份的平均」，無法往上延伸。車流逐年成長時，它們會一直猜太低："
        f"驗證期 RF 平均低估 {-rf['驗證平均偏差(億)']:.2f} 億、GB 低估 {-gb['驗證平均偏差(億)']:.2f} 億，Ridge 只低估 {-rg['驗證平均偏差(億)']:.2f} 億。"
        f"改用「相對預測」（先扣掉趨勢）後，RF 的驗證誤差率降到 {rf_rel['驗證MAPE(%)']:.2f}%，證實趨勢是問題之一，但仍不如 Ridge。",
        "**資料量太少**：訓練期只有 108 個月，交叉驗證最早的一輪只用 48 個月訓練；RF 有 500 棵樹、GB 有 300 棵樹，"
        "可調整的空間遠大於資料能支撐的程度。",
    ])
    rep.p(f"另外兩個模型：**KNN 迴歸**的驗證誤差率 {kn['驗證MAPE(%)']:.2f}% 和 Ridge 接近，但它同樣只是取「最像的幾個月份」的平均，"
          f"驗證期平均低估 {-kn['驗證平均偏差(億)']:.2f} 億，而且沒有係數可以解釋哪個特徵重要；"
          f"**一般線性迴歸**和 Ridge 幾乎一樣（驗證誤差率 {lr['驗證MAPE(%)']:.2f}% vs. {rg['驗證MAPE(%)']:.2f}%），"
          "Ridge 多了一點懲罰項，在「上個月、去年同月、年」這些彼此相關的特徵之間分配係數較穩定，所以最後選 Ridge。")
    rep.p(f"要注意 RF 在測試期的誤差率（{rf['測試MAPE(%)']:.2f}%）看起來並不差，這是因為 113～114 年車流剛好平穩、沒有明顯成長；"
          "若用測試期成績挑模型就會被誤導，這也是本報告堅持用驗證期挑模型的原因。")

    n_best = rep.fig("model_best_test.png", f"測試期實際值、{best['模型']}預測與基準")
    worst = None
    pred = pd.read_csv(TABLE_DIR / "model_comparison_predictions.csv")
    col = f"{best['模型']}（{best['預測方式']}）"
    err = (pred[col] - pred["vkm_total"]) / 1e8
    worst = pred.loc[err.abs().idxmax(), "ym"]
    rep.p(f"圖 {n_best} 是測試期 24 個月的實際值與預測值。模型大致跟得上每月的高低起伏，誤差最大的是 {worst}"
          f"（高估 {err.abs().max():.1f} 億），原因本報告尚未查證。測試期 R² 只有 {best['測試R²']:.2f}，"
          "是因為這 24 個月的數字都很接近（25.4～28.6 億），R² 的分母（實際值本身的變異）很小，誤差稍大 R² 就會偏低；"
          "因此本報告以 MAPE 與「比基準進步多少」為主要指標。")
    rep.h3("線性迴歸係數")
    n_coef = rep.fig("regression_coefficients.png", "線性迴歸的標準化係數（特徵縮放後，每增加 1 個標準差，預測值變化幾億車公里）", width_cm=13)
    c = R["coef"].set_index("特徵")["標準化係數(億)"]
    rep.p(f"因為特徵已經標準化，係數大小可以互相比較（圖 {n_coef}）。三級警戒天數的係數最大且為負（{c['covid_lv3_days']:+.2f}），"
          f"其次是年（{c['year']:+.2f}）與當月天數（{c['days_in_month']:+.2f}）。上個月與去年同月延車公里的係數較小，"
          "原因是它們和「年」都在描述長期成長，資訊重疊，模型只需要其中一部分；這也提醒我們，係數大小不等於「因果影響」。"
          "另外，不加疫情標記的線性迴歸測試 MAE 為 {0:.2f} 億，加上後為 {1:.2f} 億，表示把 110 年的異常標記出來有助於模型學到正常規律。".format(
              R["reg"].query("方法 == '線性迴歸（不含疫情標記）' and 資料 == '測試'")["MAE(億)"].iloc[0],
              R["reg"].query("方法 == '線性迴歸（全部特徵）' and 資料 == '測試'")["MAE(億)"].iloc[0]))

    rep.h2("4.3 KNN：分類高、中、低車流")
    thr = R["knn_thr"]
    rep.p("KNN 把每個月分成「低、中、高」三類，分界值**只用訓練資料的三等分點**決定。做了兩個版本：")
    rep.bullets([
        f"**相對版（主要）**：依「當月 ÷ 過去 12 個月平均」分類，分界值為 {thr.iloc[0, 1]:.3f} 倍與 {thr.iloc[0, 2]:.3f} 倍，"
        "意思是這個月比最近一年的平常水準高、差不多、還是低。特徵使用日曆、疫情，以及上個月、去年同月的相對值。",
        f"**絕對版（對照）**：直接依延車公里分類，分界值為 {thr.iloc[1, 1]:.2f} 億與 {thr.iloc[1, 2]:.2f} 億。",
    ])
    n_k = rep.fig("knn_k_selection.png", "以時間序列交叉驗證選 k（macro-F1 越高越好）", width_cm=12)
    rows = [[r["版本"].split("（")[0], r["方法"], "" if pd.isna(r["驗證 macro-F1"]) else f"{r['驗證 macro-F1']:.2f}",
             f"{r['測試 正確率']:.0%}", f"{r['測試 macro-F1']:.2f}", r["測試期各類月數"]] for _, r in R["knn"].iterrows()]
    n_kt = rep.table(["版本", "方法", "驗證 macro-F1", "測試正確率", "測試 macro-F1", "測試期實際各類月數"], rows,
                     [1.8, 4.6, 2.2, 2.0, 2.2, 3.2], "KNN 成績（macro-F1：三類 F1 的平均，亂猜約 0.33）",
                     align=["c", "l", "r", "r", "r", "c"])
    n_cm = rep.fig("knn_confusion.png", "KNN 測試期混淆矩陣（列：實際類別；欄：預測類別）")
    rep.p(f"k 值依圖 {n_k} 的交叉驗證結果選擇。表 {n_kt} 與圖 {n_cm} 顯示：")
    rep.bullets([
        f"**相對版**的測試正確率 {knn_rel['測試 正確率']:.0%}、macro-F1 {knn_rel['測試 macro-F1']:.2f}，"
        f"高於基準「和去年同月同一類」的 {knn_rel_base['測試 macro-F1']:.2f}。實際為「中」的 6 個月猜對 4 個；實際為「高」的 5 個月有 3 個被猜成「中」，高車流月份最難判斷。",
        f"**絕對版**的正確率高達 {knn_abs['測試 正確率']:.0%}，但測試期 24 個月有 21 個月是「高」，全部猜「高」就有 88% 的正確率，"
        f"macro-F1 只有 {knn_abs['測試 macro-F1']:.2f}。這是類別不平衡造成的「正確率陷阱」：車流逐年成長，用訓練期定的絕對分界，測試期幾乎都會落在「高」。",
    ])
    rep.p("結論是：資料有長期趨勢時，應先扣掉趨勢再分類，並用 macro-F1 而不是只看正確率。相對版的 macro-F1 雖然只有 0.48，"
          "但「比最近一年高或低」本來就受天氣、連假安排等沒有放進模型的因素影響，這個成績合理反映了可預測的程度。")

    rep.h2("4.4 k-means：月份分群")
    rep.p("k-means 使用三個特徵：大型車占延車公里比例、聯結車比例、當月延車公里（小型車比例 ＝ 1 − 另外兩個，放進去會重複計算）。"
          "三者先用 StandardScaler 縮放。這裡的目的是**描述**資料有哪些型態，不拿來預測，所以使用全部 144 個月。")
    n_ks = rep.fig("kmeans_k_selection.png", "選 k：手肘法（左）與輪廓係數（右）")
    rep.p(f"圖 {n_ks} 左邊的手肘法沒有明顯的轉折點；右邊的輪廓係數在 k = {int(km_best['k'])} 時最高（{km_best['輪廓係數']:.2f}），因此選 k = {int(km_best['k'])}。")
    km = R["km"]
    rows = [[f"第 {int(r['群'])} 群", int(r["月數"]), f"{r['平均延車公里_億']:.1f}", f"{r['小型車比例']:.1%}",
             f"{r['大型車比例']:.1%}", f"{r['聯結車比例']:.1%}", f"{r['最早']}～{r['最晚']}"] for _, r in km.iterrows()]
    n_kmt = rep.table(["群", "月數", "平均延車公里（億）", "小型車", "大型車", "聯結車", "期間"], rows,
                      [1.6, 1.3, 2.8, 1.8, 1.8, 1.8, 4.6], "k-means 各群摘要（比例為延車公里占比）",
                      align=["c", "r", "r", "r", "r", "r", "c"])
    n_sc2 = rep.fig("kmeans_scatter.png", "k-means 分群散佈圖（x：大型車＋聯結車比例；y：延車公里）", width_cm=13.5)
    n_cal = rep.fig("kmeans_calendar.png", "每個月被分到哪一群（年 × 月）", width_cm=13.5)
    g1, g2 = km.iloc[0], km.iloc[1]
    rep.p(f"由表 {n_kmt}、圖 {n_sc2} 與圖 {n_cal} 可以看出：第 1 群 {int(g1['月數'])} 個月，以 103～108 年為主，加上 110 年三級警戒的 3 個月與 111 年 5 月，"
          f"大型車＋聯結車占 {g1['大型車比例'] + g1['聯結車比例']:.1%}；第 2 群 {int(g2['月數'])} 個月，以 109 年以後為主，也包含 103～108 年的部分月份，"
          f"大車比例降到 {g2['大型車比例'] + g2['聯結車比例']:.1%}，平均車流也較多。"
          "每年 2 月（春節連假、貨運減少）大車比例平均只有 10.1%，比其他月份的 12.3% 低，因此 12 年的 2 月全部被分到第 2 群；兩群的界線並不是剛好切在某一年。"
          "整體而言，分群主要反映「小型車增加、大型車比例逐年下降」的結構變化，而不是季節差異。")

    rep.h2("4.5 春節連假車流預測")
    sp, sf = R["sp"], S["f"]
    best_sp = S["best"]; nm = SP_NAMES[best_sp]
    dly = R["daily"]
    rep.h3("為什麼另外做、用什麼資料")
    rep.p("前面的月資料把春節連假和同月份的平常日混在一起，看不出連假本身有多擠。高公局另外公布「百萬車公里統計」，"
          "每個月一個 CSV，列出每天各條國道的百萬車公里與合計。本報告下載民國 101 年 1 月至 115 年 10 月共 178 個檔，"
          f"整理成一天一列的 daily_mvk.csv（{len(dly)} 天，{dly.date.min():%Y-%m-%d}～{dly.date.max():%Y-%m-%d}），檢查結果：")
    rep.bullets([
        "沒有缺少或重複的日期；每天的「合計」和各路線加總最多只差 0.4（四捨五入），每月每日加總也和檔案最下面的「總計」一致。",
        "每月加總和 ETC 月報表的延車公里相關係數 0.99，但數值約是月報表的 1.03～1.09 倍，兩者統計口徑不完全相同，"
        "所以春節預測**只用每日資料**，不和月報表混用。",
        "官方檔案 114 年 7 月把日期寫成 2024 年；數字和 113 年 7 月不同（7/6～7/7 有颱風造成的低點），判斷是年份打錯，依檔名改為 2025 年並記錄。",
    ])
    rep.h3("預測目標與「真實預測」的規則")
    rep.p("春節連假的定義和第 3.3 節相同：包含正月初一、連在一起的放假日，日期來自人事總處辦公日曆表。"
          "連假長度每年不同（6～10 天），所以預測目標是**連假期間平均每天的百萬車公里（春節日均）**，再乘上天數得到整個連假的總量。"
          "為了模擬真正事前預測，預測第 Y 年春節時**只能用到前一年 10 月底的資料**，也就是在前一年 11 月就做得出來；"
          "「平常日均」定義為春節前一年 11 月到當年 10 月這 12 個月的每日平均。")
    rep.p("比較三種做法，每一年都只用比它早的年份來學（滾動回測）：")
    rep.bullets([
        "**照抄去年**：今年春節日均 ＝ 去年春節日均（基準）。",
        "**倍數法**：先算「去年春節日均是平常日均的幾倍」，再乘上今年的平常日均。",
        "**線性迴歸**：以平常日均、連假天數、年份為特徵預測春節日均，StandardScaler 只用訓練年份 fit。",
    ])
    rows = []
    for roc, r in sp.iterrows():
        pred = r[f"pred_{best_sp}"]
        rows.append([str(roc), f"{r.start:%m/%d}～{r.end:%m/%d}", str(int(r.days)),
                     "未發生" if pd.isna(r.avg) else f"{r.avg:.1f}", f"{r.normal:.1f}",
                     "" if pd.isna(r.ratio) else f"{r.ratio:.2f}",
                     "" if pd.isna(pred) else f"{pred:.1f}",
                     "" if pd.isna(r[f'err_{best_sp}']) else f"{r[f'err_{best_sp}']:+.1f}"])
    n_spt = rep.table(["民國年", "連假日期", "天數", "春節日均", "平常日均", "倍數", f"{nm}預測", "誤差(%)"], rows,
                      [1.5, 2.8, 1.2, 2.0, 2.0, 1.5, 2.2, 1.8],
                      f"歷年春節連假車流與{nm}的滾動回測（單位：百萬車公里／天；誤差為正表示高估）",
                      align=["c", "c", "c", "r", "r", "r", "r", "r"])
    rows = [[SP_NAMES[k], f"{S['val'][k]:.2f}", f"{sp.loc[114, f'err_{k}']:+.1f}", f"{sp.loc[115, f'err_{k}']:+.1f}",
             f"{sf[f'pred_{k}']:.1f}"] for k in SP_NAMES]
    rows = [[f"**{r[0]}**", *r[1:]] if r[0] == nm else r for r in rows]
    n_spm = rep.table(["做法", "驗證平均誤差率(%)（108～113 年）", "114 年誤差(%)", "115 年誤差(%)", "116 年預測日均"], rows,
                      [3.0, 4.4, 2.6, 2.6, 3.0], "三種春節預測做法的比較", align=["l", "r", "r", "r", "r"])
    rep.p(f"依驗證期（108～113 年）的平均誤差率挑做法，結果是**{nm}**（{S['val'][best_sp]:.2f}%），"
          f"優於線性迴歸（{S['val']['C']:.2f}%）與照抄去年（{S['val']['A']:.2f}%）（表 {n_spm}）。"
          "春節每年只有一筆資料，13 年的資料放進三個特徵的線性迴歸太少，簡單的倍數反而比較穩。")
    n_spb = rep.fig("spring_backtest.png", f"歷年春節日均：實際值與{nm}的滾動回測預測，以及 116 年預測")
    r114, r115 = sp.loc[114], sp.loc[115]
    rep.h3("114 年春節準不準")
    rep.p(f"114 年春節連假為 {r114.start:%Y/%m/%d}～{r114.end:%m/%d}，共 {int(r114.days)} 天。只用 113 年 10 月底以前的資料，"
          f"{nm}預測每天 {r114[f'pred_{best_sp}']:.1f} 百萬車公里，實際為 {r114.avg:.1f}，高估 {S['e114']:.1f}%，"
          f"**準確率 {100 - abs(S['e114']):.1f}%**（準確率 ＝ 100% − |誤差|）；整個連假預測 {r114[f'pred_{best_sp}'] * r114.days / 100:.2f} 億車公里，"
          f"實際 {r114.total / 100:.2f} 億。高估的主要原因是連假從 113 年的 {int(sp.loc[113, 'days'])} 天變成 {int(r114.days)} 天，"
          "返鄉與出遊車流被分散到更多天，每天平均反而比較少；倍數法只看去年的倍數，沒有考慮天數的差別（表 "
          f"{n_spt} 中 9～10 天連假的倍數普遍比 6～7 天低）。"
          f"115 年春節（{r115.start:%Y/%m/%d}～{r115.end:%m/%d}）也已經發生，預測誤差 {S['e115']:+.1f}%，準確率 {100 - abs(S['e115']):.1f}%（圖 {n_spb}）。")
    rep.h3("116 年春節預測（尚未發生）")
    d116 = R["sp116"]
    peak = d116.loc[d116.pred.idxmax()]; low = d116.loc[d116.pred.idxmin()]
    rep.p(f"人事總處公布的 116 年春節連假為 {sf.start:%Y/%m/%d}（小年夜）～{sf.end:%m/%d}，共 {int(sf.days)} 天。"
          f"只用到 115 年 10 月底的資料，{nm}預測春節日均 **{S['pf']:.1f} 百萬車公里**，整個連假約 **{S['total']:.2f} 億車公里**。"
          f"以過去 {S['n_back']} 次回測的平均誤差 ±{S['band']:.1f}% 估計，可能範圍為 {S['lo']:.2f}～{S['hi']:.2f} 億車公里。"
          f"另外兩種做法的預測日均為：照抄去年 {sf['pred_A']:.1f}、線性迴歸 {sf['pred_C']:.1f}，都落在這個範圍內。")
    n_sp6 = rep.fig("spring_116_daily.png", "116 年春節每日預測（虛線：連假結構相同的 109、110、113 年，縮放到 116 年水準）")
    rep.p(f"每天的起伏參考連假結構和 116 年相同（7 天、從小年夜開始）的 109、110、113 年：把這三年每天的車流除以當年連假日均得到「形狀」，"
          f"平均後乘上 116 年的預測日均（圖 {n_sp6}）。預測除夕最空（約 {low.pred:.0f}），"
          f"{peak.label}前後最塞（約 {peak.pred:.0f}），初二到初四都在 128～129 左右，這三年的形狀非常接近。")
    rep.p("要注意的地方：116 年連假比 115 年短（9 天變 7 天），依表 "
          f"{n_spt} 的經驗，短連假每天的車流較集中，實際值可能偏向範圍的上半部；"
          "另外颱風、寒流、收費政策（例如春節期間的收費優惠）都沒有放進模型。春節每年只有一筆資料，13 年的回測樣本很少，以上數字僅供參考。")

    # ---------------- 5. 遇到的困難與解決方法 ----------------
    rep.h1("5. 遇到的困難與解決方法")
    rep.p("整理資料和建模的過程中遇到不少問題，下表依「資料取得、資料整理、建模評估」三個階段整理，並說明如何解決。")
    rep.table(["階段", "遇到的困難", "怎麼解決"], [
        ["資料取得", "**105 年假日資料找不到**：人事總處官網的 105 年公告已經沒有附件，政府資料開放平臺也只從 106 年開始。",
         "改從 Internet Archive（網路檔案館）找到 2016 年保存的人事總處原始附件，並核對標題、檔案格式、上傳日期、366 天星期、補班日與春節，確認是官方檔案才使用。"],
        ["資料取得", "**高公局原始報表太大**：144 個月的報表約 186 MB、1,700 多個檔案，無法隨作業繳交。",
         "繳交整理好的 monthly.csv 與檢查報告，程式可從第 2 步開始重跑；原始報表放回指定資料夾即可從頭重現。"],
        ["資料整理", "**報表格式年年不同**：114 年 5 月起表號從 2522010xx 改為 20623-01-xx，欄位位置也改變。",
         "不寫死儲存格位置，改用「表格標題文字」找到正確的表，再用欄位標題（例如「總計」）找欄位；新舊表號用對照表處理。"],
        ["資料整理", "**檔名不一致、有雜檔**：107 年 3～10 月檔名少了開頭的「1」，有些檔名多了「_」「.」，資料夾內還有 .DS_Store、csv、htm、jpg。",
         "依檔名前綴比對並允許這些變化，只讀需要的 .xls；111 年全年資料夾同一張表有兩個版本，只取需要的表號。"],
        ["資料整理", "**114 年全年統計表的標題列缺漏**，無法用標題文字辨認。",
         "改用檔名判斷是哪一張表，並在執行時印出提醒。"],
        ["資料整理", "**103～105 年辦公日曆是月曆排版**，放假日只用儲存格底色表示，沒有文字；114 年的 CSV 又是 Big5 編碼。",
         "讀取每個儲存格的填色，以圖例「放假日」旁的顏色為準，並逐日核對星期；CSV 先試 UTF-8，失敗再改用 Big5（cp950）。"],
        ["資料整理", "**沒有「春節」欄位**：103、104 年的日曆只有農曆日期。",
         "定義春節為「包含農曆正月初一的連續放假期間」，12 年的春節日期都和官方公告核對一致。"],
        ["資料整理", "**原始報表有錯**：105 年 9 月「計程收費天數」寫 31 天，但 9 月只有 30 天。",
         "保留原值不自行修改，在檢查報告中標註，並且不拿這個欄位當特徵。"],
        ["資料整理", "**每日百萬車公里檔格式不一**：一個檔裡有三張表，有的 Big5、有的 UTF-8，舊檔的總計列叫「合計」、數字還有千分位逗號。",
         "只讀第一張表（從「日期」欄名列到「總計／合計」列），先試 UTF-8 再試 Big5，用 csv 模組正確切開千分位；每月加總和檔案的總計列核對。"],
        ["資料整理", "**官方每日檔年份打錯**：114 年 7 月的檔案日期寫成 2024 年，合併後日期重複、2025 年 7 月整個缺掉。",
         "比對發現數字和 113 年 7 月不同、7/6～7/7 有颱風低點，判斷只是年份打錯；程式依檔名改成 2025 年，並寫進檢查報告。"],
        ["建模評估", "**疫情造成極端值**：110 年 6 月延車公里只有 17.6 億，比前一年同月少約 34%，會把模型拉歪。",
         "依衛福部新聞稿加入「三級警戒天數」標記；交叉驗證評分時排除這 3 個月，因為在此之前從未發生過，任何模型都無法預測。"],
        ["建模評估", "**容易不小心偷看答案**：同一個月的輛次、通行費和延車公里幾乎同步，放進去成績會好得不真實。",
         "只用當月開始前就知道的特徵，程式自動檢查特徵清單中沒有同月車流欄位；StandardScaler 只用訓練資料 fit。"],
        ["建模評估", "**測試期 R² 很低（0.19）**，看起來模型很差。",
         "查明原因是測試期每月數字很接近、變異小；改以誤差率（MAPE）與「比基準進步多少」為主要指標，並同時報告 R²。"],
        ["建模評估", "**KNN 正確率 83% 但其實沒學到東西**：車流逐年成長，測試期 24 個月有 21 個落在「高」。",
         "改成和「過去 12 個月平均」比較的相對版分類，並改用 macro-F1 評估。"],
        ["建模評估", "**隨機森林、梯度提升過度配適**，而且不會延續成長趨勢。",
         "用時間序列交叉驗證挑模型、不看測試成績；另做「相對預測」扣掉趨勢；最後選擇較穩定的 Ridge 迴歸。"],
        ["建模評估", "**春節每年只有一筆**，13 年資料很難訓練複雜模型；預測 114 年時還高估了 5.4%。",
         "改用簡單的「倍數法」並以滾動回測挑做法；查出高估是連假從 7 天變 9 天造成，在報告中說明並提醒 116 年可能偏低。"],
    ], [2.0, 6.6, 7.4], "遇到的困難與解決方法", align=["c", "l", "l"])

    # ---------------- 6. 結論 ----------------
    rep.h1("6. 結論與限制")
    rep.h2("6.1 結論")
    rep.bullets([
        f"**迴歸可以合理預測每月延車公里**：{zh_name(best['模型'])}測試期平均誤差率 {best['測試MAPE(%)']:.2f}%，比直接用去年同月少 {best['比基準進步(%)']:.0f}% 的誤差；"
        "在只有約 100 筆訓練資料時，簡單的線性模型比隨機森林、梯度提升穩定。",
        "**分類前要先扣掉長期趨勢**：KNN 絕對版正確率 83% 是類別不平衡造成的假象；相對版 macro-F1 0.48，贏過基準 0.36。",
        "**月份的主要差異在車種結構**：k-means 把 144 個月分成「早期、大車比例高」與「近年、大車比例低」兩群。",
        "**異常期間要特別處理**：110 年三級警戒讓車流掉了三成多，加入疫情標記後，線性迴歸的測試誤差明顯下降。",
        f"**春節連假可以事先預測**：用每日資料與倍數法，114 年春節準確率 {100 - abs(S['e114']):.1f}%、115 年 {100 - abs(S['e115']):.1f}%；"
        f"預測 116 年春節 7 天約 {S['total']:.2f} 億車公里，初二到初四最塞。",
    ], numbered=True)
    rep.h2("6.2 應用面")
    rep.p("本報告的預測結果可以延伸成以下幾種實際應用（括號內為用到的分析結果）：")
    rep.table(["應用", "用到的結果", "怎麼用"], [
        ["連假疏運規劃", "春節預測（4.5 節）", "提前約 3 個月估出連假總量與最塞的日子，預先安排交控人力、匝道儀控、高乘載管制時段。"],
        ["用路人避塞建議", "116 年春節每日預測", "做成 App 或推播提醒，例如「除夕最空、初二～初四最塞」，鼓勵用路人錯開出發日。"],
        ["道路施工排程", "KNN 高中低分類（4.3 節）", "把養護、施工排在預測為「低車流」的月份，減少施工造成的壅塞。"],
        ["通行費收入預估", "迴歸預測（4.2 節）", "ETC 採計程收費，延車公里越多、收入通常越多，可作為下個月收入與預算編列的參考。"],
        ["異常警示", "實際值 vs. 預測值", "實際比預測低很多（例如疫情、颱風）時自動提醒，方便事後查明原因。"],
        ["貨運與路面規劃", "k-means 分群（4.4 節）", "大型車比例逐年下降，可追蹤貨運趨勢；大車對路面磨損較大，也可作為路面維修規劃的參考。"],
    ], [3.2, 4.0, 8.8], "可延伸的應用", align=["l", "l", "l"])
    rep.p("要注意的是，本報告只有全國總量，時間單位是月與日；若要實際上線，還需要分路段、分方向、每小時的資料（例如 ETC 門架資料），"
          "並持續用新資料檢驗預測準確度。")
    rep.h3("實作：116 年春節避塞小工具")
    dr = pd.read_csv(TABLE_DIR / "spring_116_direction.csv")
    n_app = rep.fig("app_screenshot.png", "春節避塞小工具畫面（app/春節避塞小工具.html）", width_cm=14)
    rep.p(f"上表的「用路人避塞建議」已實際做成網頁小工具（圖 {n_app}），用瀏覽器直接開啟即可。使用者先選方向（南下或北上）、再選出發日，"
          "工具會顯示那天預測的車流量與擁擠程度，並推薦前後 1～2 天內車比較少的日子。做法沿用 4.5 節的結果，不另外訓練模型：")
    rep.bullets([
        f"高公局每日檔案的第二張表有全國「南向、北向」車公里，整理後兩個方向相加和合計最多只差 0.2。",
        f"以連假結構和 116 年相同的 {', '.join(str(x) for x in [109, 110, 113])} 年為參考，計算除夕前 3 天到收假後 1 天，"
        "每天南向、北向車公里 ÷ 當年春節日均的「形狀」，三年平均後乘上 116 年預測的春節日均。",
        "擁擠程度 ＝ 預測值 ÷ 同方向平常日均：低於 0.95 為順暢、0.95～1.10 普通、1.10～1.25 車多、1.25 以上壅塞。",
        "輪流拿其中一年當答案、用另外兩年的形狀預測（已知當年春節日均），每天每方向的平均誤差約 1.7%。",
    ])
    peak_s = dr.loc[dr.south.idxmax()]; peak_n = dr.loc[dr.north.idxmax()]
    rep.p(f"結果顯示：南下最多車的是 {peak_s.md}（{peak_s.label}），北上最多車的是 {peak_n.md}（{peak_n.label}），"
          "兩個方向的除夕都相對順暢。限制是這只是全國、全天的總量，不分路段與時段，「車多」也不等於一定塞車。")
    rep.h2("6.3 限制與未來改進")
    rep.bullets([
        "資料只有 144 個月，測試期只有 24 個月，成績會受少數月份影響，結論不宜過度推論。",
        "三級警戒天數是事後才知道的資訊，真正做預測時無法事先取得；未來若再有類似事件，模型無法預先反應。",
        "颱風、連假調整、油價、國道施工等可能影響車流的因素沒有放進模型，例如 113 年 10 月的大誤差原因尚待查證。",
        "延車公里是全國總量，沒有區分路段或方向；未來可改用門架或路段資料做更細的預測。",
        "春節預測只有 13 年的資料，倍數法也沒有考慮連假天數的變化；未來可以累積更多年份，或把其他國定連假（清明、端午、中秋）一起放進模型。",
    ])

    # ---------------- 附錄 ----------------
    rep.h1("附錄 A：程式檔案與執行順序")
    rep.p("所有程式放在 src 資料夾，在專案資料夾執行 `.venv/bin/python src/檔名.py`，依下表順序執行即可重現所有結果。", indent=False)
    rep.table(["順序", "程式", "做什麼", "主要輸出"], [
        ["1", "build_monthly.py", "讀 144 份月報表，整理成一個月一列，並檢查缺月、重複、全年加總", "data/processed/monthly.csv"],
        ["2", "build_holidays.py", "讀人事總處辦公日曆表，算每月放假天數、春節", "holidays_monthly.csv"],
        ["3", "build_features.py", "合併資料、做落後值與疫情特徵、切分訓練／測試", "features.csv"],
        ["4", "eda_plots.py", "趨勢、年×月、相關係數、縮放前後圖", "outputs/figures/eda_*.png"],
        ["5", "model_regression.py", "線性迴歸與基準比較、係數圖", "regression_*.csv／png"],
        ["6", "model_compare.py", "5 種模型 × 2 種做法的交叉驗證比較", "model_comparison*.csv／png"],
        ["7", "model_knn.py", "KNN 高中低分類（相對版、絕對版）", "knn_*.csv／png"],
        ["8", "model_kmeans.py", "k-means 分群、手肘法、輪廓係數", "kmeans_*.csv／png"],
        ["9", "download_mvk_daily.py", "下載高公局每日百萬車公里統計（101～115 年）", "data/raw/百萬車公里統計_每日/"],
        ["10", "build_daily_mvk.py", "整理成一天一列，並和月報表核對", "daily_mvk.csv"],
        ["11", "spring_forecast.py", "春節連假預測：回測 114、115 年，預測 116 年", "spring_*.csv／png"],
        ["12", "make_app.py", "產生 116 年春節避塞小工具網頁（分南下、北上）", "app/春節避塞小工具.html"],
        ["13", "make_pptx.py、make_report.py", "產生簡報 PPTX 與本報告", "slides/、report/"],
    ], [1.2, 4.2, 6.6, 4.0], "程式清單", align=["c", "l", "l", "l"])
    rep.p("共用設定（特徵欄位、切分年份、疫情期間、畫圖設定）集中在 common.py。使用套件：pandas、numpy、scikit-learn、matplotlib、xlrd、python-pptx、python-docx。", indent=False)

    rep.h1("附錄 B：資料來源")
    rep.bullets([
        "交通部高速公路局，電子收費公務統計報表（含通行費收入），民國 103～114 年。",
        "行政院人事行政總處，政府行政機關辦公日曆表：103、104 年 https://www.dgpa.gov.tw/information?uid=30&pid=4988 、pid=4987；"
        "105 年官方附件（Internet Archive 存檔）https://web.archive.org/web/20160630135409/http://www.dgpa.gov.tw/public/attachment/55414183085.xls ；"
        "106～116 年 https://data.gov.tw/dataset/14718 。",
        "交通部高速公路局，百萬車公里統計（每日），民國 101～115 年 https://www.freeway.gov.tw/Publish.aspx?cnid=1656 。",
        "衛生福利部，全國提升疫情警戒至第三級新聞稿 https://mohw.gov.tw/cp-5016-60820-1.html ；調降至第二級新聞稿 https://mohw.gov.tw/cp-5018-62355-1.html 。",
    ])

    OUT_DIR.mkdir(exist_ok=True)
    doc.save(OUT)
    print(f"已輸出 {OUT.relative_to(PROJECT)}（圖 {rep.fig_no} 張、表 {rep.tab_no} 張）")


if __name__ == "__main__":
    build()
