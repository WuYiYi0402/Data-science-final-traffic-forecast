"""
步驟 8：產生 Word 書面報告 report/臺鐵車站人數預測與分群_期末報告.docx

章節依作業要求排列（同主題一）：
  1. 主題定義
  2. 資料集介紹（含關聯性、特徵縮放）
  3. 資料集整理
  4. 視覺化分析與預測結果（資料總覽、迴歸、KNN、k-means、連假預測、春節疏運小工具）
  5. 遇到的困難與解決方法
  6. 結論、應用與限制
  附錄：程式檔案與執行順序、資料來源

表格與內文的模型數字直接讀 outputs/tables 的 CSV、檢查報告與 processed 資料，模型重跑後再執行一次就會更新。
第 4.4 節的活動日期（大甲媽祖遶境、白沙屯媽祖進香、光復災後志工）是查新聞確認後寫進去的，來源列在附錄 B。

版面小工具（Report 類別）從主題一 make_report.py 複製，只把標題顏色改成藍色。
執行方式：python src/make_report.py
"""

import re

import numpy as np
import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app_data import build_data   # 應用小工具的資料（各站春節預測＋時刻表）

from common import (COVID_LV3_END, COVID_LV3_START, FIG_DIR, PROCESSED, PROJECT, REG_FEATURES, TABLE_DIR,
                    load_model_table)

OUT_DIR = PROJECT / "report"
OUT = OUT_DIR / "臺鐵車站人數預測與分群_期末報告.docx"

BODY_EA = "新細明體"          # 內文中文字型
HEAD_EA = "微軟正黑體"        # 標題中文字型
LATIN = "Times New Roman"     # 內文英數字型
HEAD_LATIN = "Arial"
GREEN = RGBColor(0x0B, 0x4F, 0x8A)  # 標題用深藍（和主題一的綠色區分）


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


XTRA = "（多做的）"                   # 標在課本（F2745 教學投影片）範圍以外的方法後面
XTRA_COLOR = RGBColor(0xC2, 0x41, 0x0C)  # 橘色，和簡報相同


def add_rich(paragraph, text, **font):
    """支援 **粗體** 的簡單標記；文字裡的「（多做的）」自動改成橘色粗體。"""
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        for j, piece in enumerate(part.split(XTRA)):
            if j:  # 每個分隔點就是一個「（多做的）」
                r = paragraph.add_run(XTRA)
                set_run_font(r, **{**font, "bold": True, "color": XTRA_COLOR})
            if piece:
                r = paragraph.add_run(piece)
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
    def _heading(self, t, level):
        if XTRA not in t:
            self.doc.add_heading(t, level=level)
        else:  # 標題裡有（多做的）：用標題字型，但那三個字改成橘色
            add_rich(self.doc.add_heading("", level=level), t, ea=HEAD_EA, latin=HEAD_LATIN)

    def h1(self, t):
        self._heading(t, 1)

    def h2(self, t):
        self._heading(t, 2)

    def h3(self, t):
        self._heading(t, 3)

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
        # 表頭列設成「跨頁重複」：表格分到下一頁時，新的一頁也會有欄名
        hdr = OxmlElement("w:tblHeader"); hdr.set(qn("w:val"), "true")
        t.rows[0]._tr.get_or_add_trPr().append(hdr)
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
                    shade(cell, "E3ECF5")
                    run = para.add_run(str(val))
                    set_run_font(run, ea=HEAD_EA, latin=HEAD_LATIN, size=10.5, bold=True)
                else:
                    add_rich(para, str(val), size=10.5)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(0)
        return self.tab_no

    def page_break(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)




# ===================================================================
# 讀結果
# ===================================================================
def load():
    r = {}
    r["reg"] = pd.read_csv(TABLE_DIR / "regression_metrics.csv", index_col=0)
    r["reg_st"] = pd.read_csv(TABLE_DIR / "regression_by_station.csv", index_col=0)
    r["coef"] = pd.read_csv(TABLE_DIR / "regression_coefficients.csv", index_col=0).iloc[:, 0]
    r["ridge_cv"] = pd.read_csv(TABLE_DIR / "regression_ridge_cv.csv")
    r["scale"] = pd.read_csv(TABLE_DIR / "scaling_compare.csv", index_col=0).iloc[:, 0]   # extra_figures.py
    r["resid"] = pd.read_csv(TABLE_DIR / "regression_residuals_summary.csv", index_col=0)
    r["knn_cv"] = pd.read_csv(TABLE_DIR / "knn_cv_scores.csv")
    r["cmp"] = pd.read_csv(TABLE_DIR / "model_comparison.csv", index_col=0)
    r["knn"] = pd.read_csv(TABLE_DIR / "knn_metrics.csv", index_col=0)
    r["knn_thr"] = pd.read_csv(TABLE_DIR / "knn_thresholds.csv")
    r["km"] = pd.read_csv(TABLE_DIR / "kmeans_summary.csv")
    r["km_k"] = pd.read_csv(TABLE_DIR / "kmeans_k_selection.csv")
    r["km_c"] = pd.read_csv(TABLE_DIR / "kmeans_clusters.csv", dtype={"sta_code": str})
    r["daily"] = pd.read_csv(PROCESSED / "tra_daily.csv.gz", parse_dates=["date"], dtype={"sta_code": str})
    r["log"] = (PROCESSED / "tra_daily_檢查報告.txt").read_text(encoding="utf-8")
    r["model"] = load_model_table()
    r["hol"] = pd.read_csv(TABLE_DIR / "holiday_forecast_summary.csv")
    r["hol_d"] = pd.read_csv(TABLE_DIR / "holiday_forecast_daily.csv", parse_dates=["date"])
    r["hol_score"] = pd.read_csv(TABLE_DIR / "holiday_forecast_score.csv")
    return r


def grab(text, pattern):
    """從檢查報告抓數字（找不到就讓程式停下來，避免報告寫錯）。"""
    m = re.search(pattern, text)
    if not m:
        raise ValueError(f"檢查報告找不到：{pattern}")
    return m.group(1)


FEAT_ZH = {"log_lag1_entries": "上個月進站人數（log）", "log_lag12_entries": "去年同月進站人數（log）",
           "holiday_days": "當月放假天數", "holiday_days_lag12": "去年同月放假天數",
           "spring_days": "當月春節連假天數", "spring_days_lag12": "去年同月春節連假天數",
           "days_in_month": "當月天數", "covid_lv3_days": "當月三級警戒天數",
           "covid_lv3_days_lag1": "上個月三級警戒天數", "covid_lv3_days_lag12": "去年同月三級警戒天數"}


def wan(x):
    """人數 → 「x.x 萬」"""
    return f"{x / 1e4:.1f} 萬"


# ===================================================================
# 報告內容
# ===================================================================
def build():
    R = load()
    d = R["daily"]
    reg, st = R["reg"], R["reg_st"]
    ridge, base12, base1 = reg.loc["脊迴歸"], reg.loc["基準：跟去年同月一樣"], reg.loc["基準：跟上個月一樣"]
    win = int((st["模型"] < st["去年同月"]).sum())
    knn_name = [i for i in R["knn"].index if i.startswith("KNN")][0]
    knn, knn_b = R["knn"].loc[knn_name], R["knn"].loc["基準：和去年同月同一類"]
    knn_maj = R["knn"].loc["基準：全部猜最多的那類"]
    cuts = R["knn_thr"]["rel"].values
    km, kk = R["km"].set_index("群名"), R["km_k"]
    k_sel = len(km)
    sil = kk.set_index("k")["輪廓係數"]
    m = R["model"]
    train, test = m[m.split == "train"], m[m.split == "test"]
    tc = R["km_c"][R["km_c"].county == "臺中市"]
    n_unmatched = grab(R["log"], r"對不到現在車站的：(\d+) 個站名")
    rows_unmatched = grab(R["log"], r"個站名，([\d,]+) 列")
    n_neg = grab(R["log"], r"負數：(\d+) 列")
    nat = d.groupby(d.date.dt.year).entries.sum() / d.groupby(d.date.dt.year).date.nunique()
    hol, hd, hs = R["hol"], R["hol_d"], R["hol_score"].set_index(["預測年", "範圍"])
    sp27 = hol[(hol.預測年 == 2027)].set_index("範圍")
    ok = hol[hol.備註.isna() & hol["誤差%"].notna() & hol["照抄去年總人次"].notna()]
    sp_err = ok[ok.連假 == "春節"][["每天平均誤差%", "基準每天平均誤差%", "平均法每天誤差%"]].mean()

    rep = Report()
    doc = rep.doc

    # ---------------- 封面 ----------------
    sec = doc.sections[0]
    sec.different_first_page_header_footer = True
    for _ in range(5):
        doc.add_paragraph()
    for text, size, bold, color in (("資料科學期末報告", 30, True, None),
                                    ("臺鐵車站人數預測與分群", 24, True, GREEN),
                                    ("以臺鐵每日各站進出站人數比較迴歸、KNN 與 k-means", 14, False, None)):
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
    foot = sec.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    page_number_field(foot)
    rep.page_break()

    # ---------------- 摘要 ----------------
    rep.h1("摘要")
    rep.p(f"本報告使用國營臺灣鐵路公司在政府資料開放平臺公開的「每日各站點進出站人數」，整理 {d.date.min():%Y 年 %-m 月 %-d 日}至"
          f"{d.date.max():%Y 年 %-m 月 %-d 日}、{d.sta_code.nunique()} 個車站、共 {len(d):,} 筆每日資料，並以臺中市 23 個車站為主要對象。"
          f"**迴歸**：只用「這個月開始前就知道」的資訊預測各站下個月的進站人數，2015～2023 年訓練、2024 年 1 月～2026 年 11 月測試。"
          f"脊迴歸（多做的）測試期平均誤差率（MAPE）**{ridge['MAPE（%）']:.1f}%**，比「跟去年同月一樣」的基準（{base12['MAPE（%）']:.1f}%）準，"
          f"平均絕對誤差少 **{(1 - ridge['MAE（人/月）'] / base12['MAE（人/月）']) * 100:.0f}%**，23 站中有 {win} 站比基準準。"
          f"**KNN**：預測下個月對該站而言是旺月、平月或淡月，驗證期 macro-F1 {knn['驗證期 macro-F1（2019～2023）']:.2f} 高於基準 "
          f"{knn_b['驗證期 macro-F1（2019～2023）']:.2f}，但測試期 {knn['macro-F1']:.2f} **低於**基準 {knn_b['macro-F1']:.2f}，"
          f"顯示各站的季節規律相當固定，「去年同月」已是很強的預測。"
          f"**k-means**：依人數規模、假日比、春節比與每日變動，把全國 {int(km['站數'].sum())} 個車站分成 {k_sel} 種類型"
          f"（大型轉運站、通勤站、假日／返鄉站、活動尖峰站）；其中「活動尖峰站」的尖峰日期，與白沙屯媽祖進香、"
          f"2025 年花蓮光復災後志工湧入等事件的日期相符；大甲站雖分在假日／返鄉站，大甲媽祖遶境那幾天也同樣暴增。"
          f"**連假預測**：用前一年的連續假期預測下一年每個連假每天的進站人數，114 年全國 8 個連假的總量誤差平均 "
          f"**{hs.loc[(2025, '全國'), '模型平均誤差%']:.1f}%**、115 年（扣掉遇到颱風的連假）**{hs.loc[(2026, '全國'), '扣掉颱風']:.1f}%**；"
          f"116 年春節（2027/2/4～2/10 放 7 天）預估全國前一天到後一天共約 **{sp27.loc['全國', '平均法總人次'] / 1e4:.0f} 萬**人次。"
          f"**應用**：把預測做成「春節疏運小工具」網頁，回答春節哪幾天要加開班次（照 115 年比例粗估共約 190 班，回測誤差約三成，只當量級參考）、臺中各站哪天哪個時段最需要接駁。"
          f"資料只有每日每站的進出總數，沒有起訖站與時段，結論僅供參考。")
    rep.p("**閱讀說明**：報告中標示「（多做的）」的地方，是**課本（F2745 教學投影片）範圍以外**、我們自己多學多做的方法或延伸；"
          "沒有標示的都是課本教過的內容。每一項對應課本哪一章，整理在附錄 C。", indent=False)

    # ---------------- 1. 主題定義 ----------------
    rep.h1("1. 主題定義")
    rep.h2("1.1 研究動機")
    rep.p("臺鐵每天載運六、七十萬人次，是台灣城際與通勤運輸的骨幹。車站要排站務人力、清潔與保全，地方政府要安排公車、"
          "YouBike 等接駁，都需要知道「哪一站、哪個月會有多少人」。過去的進出站資料每天公開，如果能用它事先估計下個月的人潮，"
          "並找出不同類型的車站（通勤為主、觀光假日為主、遇到活動才暴增），就能讓人力與接駁資源放在真正需要的地方。")
    rep.h2("1.2 研究問題")
    rep.bullets([
        "**迴歸**：只用當月開始前就知道的資訊，能多準確地預測臺中各站下個月的進站人數？能不能贏過「跟去年同月一樣」這種最簡單的猜法？",
        "**KNN 分類**：能不能事先判斷下個月對某一站來說是旺月、平月還是淡月？（排班用）",
        "**k-means 分群**：依人數規模與假日、春節的變化，全國車站會自然分成哪幾種類型？臺中各站屬於哪一型？",
        "**連假預測**：用前一年的連續假期，能多準確地預測下一年每個連假每天的進站人數？還沒發生的 116 年春節大約會有多少人？",
        "**應用**：116 年春節臺鐵需不需要加開班次？臺中車站春節每天、哪個時段最需要加強公共運輸接駁？",
    ])
    rep.h2("1.3 預測目標的定義")
    rep.p("預測目標是**某一站某一個月的「進站人數」**，也就是經過該站進站閘門的人次加總。只預測進站、不預測出站，"
          "因為一個月內同一站的進站與出站幾乎一樣多（全國車站出站÷進站的中位數約 1.0），兩者擇一即可；"
          "也因為如此，**同一個月的出站人數不能當特徵**，否則等於偷看答案。")

    # ---------------- 2. 資料集介紹 ----------------
    rep.h1("2. 資料集介紹")
    rep.h2("2.1 資料來源")
    rep.bullets([
        "**主要資料**：國營臺灣鐵路公司「臺鐵每日各站點進出站人數」（政府資料開放平臺資料集 8792），"
        f"{d.date.min():%Y/%-m/%-d}～{d.date.max():%Y/%-m/%-d}，每天每站一筆，欄位為日期、站碼、進站人數、出站人數。",
        "**車站資料**：「臺鐵車站基本資料集」（資料集 33425），提供站碼、站名、地址（用來判斷縣市）與經緯度。",
        "**假日資料**：行政院人事行政總處「政府行政機關辦公日曆表」103～116 年（沿用主題一整理好的檔案與程式），"
        "提供每天是否放假、春節連假是哪幾天。",
        f"**疫情期間**：衛生福利部新聞稿，全國第三級疫情警戒期間為 {COVID_LV3_START} 至 {COVID_LV3_END}。",
    ])
    rep.h2("2.2 資料規模與欄位")
    rep.table(["項目", "內容"], [
        ["期間", f"{d.date.min():%Y-%m-%d}～{d.date.max():%Y-%m-%d}（共 {d.date.nunique():,} 天，沒有缺日期）"],
        ["車站", f"{d.sta_code.nunique()} 站（有些站已裁撤、有些是新站，所以每年站數不同）"],
        ["筆數", f"{len(d):,} 筆（一天一站一筆）"],
        ["全國每天平均進站", f"2005 年 {wan(nat.loc[2005])} → 2019 年 {wan(nat.loc[2019])} → 2021 年 {wan(nat.loc[2021])}（疫情）→ 2025 年 {wan(nat.loc[2025])}"],
        ["臺中市", f"23 站；最大站臺中站每天約 {st.loc['臺中', '每天平均進站'] / 1e4:.1f} 萬人進站，最小站臺中港約 {st.loc['臺中港', '每天平均進站']:.0f} 人"],
    ], [4, 12], "資料規模", align=["l", "l"])

    rep.h2("2.3 特徵與關聯性（相關分析：皮爾森 r 與決定係數 R²）")
    rep.p(f"迴歸使用的特徵如表 {rep.tab_no + 1}，全部是「這個月開始前就知道」的資訊。三級警戒天數和主題一相同，是事後解釋疫情用的標記，"
          "真正預測時無法事先知道會不會升級。")
    rep.table(["特徵", "說明"],
              [[FEAT_ZH[c], {"log_lag1_entries": "上個月實際進站人數，取自然對數",
                             "log_lag12_entries": "去年同一個月實際進站人數，取自然對數",
                             "holiday_days": "辦公日曆表上當月放假的天數（含週末）",
                             "holiday_days_lag12": "去年同月的放假天數，用來和今年比較",
                             "spring_days": "當月屬於春節連假的天數",
                             "spring_days_lag12": "去年同月屬於春節連假的天數",
                             "days_in_month": "28～31 天",
                             "covid_lv3_days": "當月落在全國三級警戒的天數",
                             "covid_lv3_days_lag1": "上個月落在三級警戒的天數",
                             "covid_lv3_days_lag12": "去年同月落在三級警戒的天數"}[c]]
               for c in REG_FEATURES],
              [5.2, 10.8], "迴歸特徵", align=["l", "l"])

    rep.h3("相關分析的做法")
    rep.bullets([
        "**皮爾森相關係數 r**（課本 13-1）：看兩個數「一起變」的程度，範圍 −1～+1。"
        "**r ＞ 0 是正相關**（一個變多，另一個也變多）、**r ＜ 0 是負相關**（一個變多，另一個變少）、**r 接近 0 是無相關**（看不出直線關係）。"
        "算法：r ＝ 兩者的共變異數 ÷（x 的標準差 × y 的標準差）。",
        "**判讀強弱**（常用的經驗法則）：|r| ≥ 0.7 強、0.4～0.7 中度、0.1～0.4 弱、＜ 0.1 幾乎無相關。",
        "**決定係數 R²**：只用一個特徵時，R² ＝ r²，意思是「只靠這個特徵畫一條直線，能解釋目標變化的幾成」。"
        "例如 R² ＝ 0.96 表示 96% 的變化可以用它解釋。第 4 章模型的 R² 是同一個概念，只是用了全部特徵。",
        "**只用訓練資料（2015～2023）算**，目標是 log 當月進站人數；人數特徵也先取 log（見 2.4 節）。",
        "**同一站自己比**（多做的）：臺中站每月約 80 萬人、臺中港站只有幾千人，大站不管哪個月都大，會把 r 撐高。"
        "所以另外把每一站先減掉自己的平均再算一次 r，看的是「同一站裡面」的關係。",
    ])
    cr = pd.read_csv(TABLE_DIR / "correlation_r_r2.csv")
    sgn = lambda v: f"{v:+.2f}".replace("-0.00", "0.00").replace("+0.00", "0.00")   # 避免出現 −0.00
    rep.table(["特徵", "r", "R²", "判讀", "同一站自己比 r", "R²", "判讀"],
              [[x["特徵"], sgn(x['r']), f"{x['R²']:.2f}", x["判讀"], sgn(x['同一站自己比 r']),
                f"{x['同一站自己比 R²']:.2f}", x["同一站判讀"]] for _, x in cr.iterrows()],
              [4.4, 1.5, 1.4, 2.6, 2.4, 1.4, 2.6], "相關分析：每個特徵和目標（log 當月進站人數）的皮爾森 r 與 R²（訓練資料）",
              align=["l", "c", "c", "l", "c", "c", "l"])
    g = cr.set_index("特徵")
    lag1, lag12, lv3 = g.loc["上個月進站人數"], g.loc["去年同月進站人數"], g.loc["當月三級警戒天數"]
    rep.p(f"**結果與原因**（表 {rep.tab_no}）：")
    rep.bullets([
        f"**上個月人數：強正相關**（r ＝ {lag1['r']:+.2f}、R² ＝ {lag1['R²']:.2f}）。人潮有慣性：這個月人多，下個月通常也多。"
        f"其中一部分來自「大站一直大」，同一站自己比降到 r ＝ {lag1['同一站自己比 r']:+.2f}（R² ＝ {lag1['同一站自己比 R²']:.2f}），**仍是強正相關**，"
        "所以這個關係不全是大小站造成的假象。",
        f"**去年同月人數：強正相關**（r ＝ {lag12['r']:+.2f}、R² ＝ {lag12['R²']:.2f}）。寒暑假、連假等季節規律每年重複。"
        f"同一站自己比只剩 {lag12['同一站自己比 r']:+.2f}（中度），因為訓練期包含疫情前後，人數一年和一年差很多。",
        "**放假天數、春節天數、當月天數：幾乎無相關**（|r| ＜ 0.1）。放假多的月份，返鄉、觀光站人多，但通勤站人少，兩者互相抵銷；"
        "當月天數只差 1～3 天（約 3～10%），比站與站、月與月的差別小太多。同一站自己比時，放假天數變成弱正相關（+0.13）。"
        "相關很弱不代表沒用：它們和「去年同月」一起看，可以校正「今年和去年的日曆不一樣」。",
        f"**三級警戒天數：弱負相關**（r ＝ {lv3['r']:+.2f}、R² ＝ {lv3['R²']:.2f}）。警戒時大家不出門，人數掉一半以上；"
        f"但只有 2021 年 3 個月，全部一起看不明顯。同一站自己比就變成 {lv3['同一站自己比 r']:+.2f}（中度負相關）。",
    ])
    n_corr = rep.fig("corr_heatmap.png", "特徵之間的相關係數熱力圖（課本 13-1-3；藍＝正相關、紅＝負相關）", width_cm=13.5)
    rep.p(f"圖 {n_corr} 把相關分析擴大成「每兩個特徵之間」的 r。除了第一列（和目標的關係），還看得出兩件事："
          "**（1）上個月和去年同月人數彼此相關 0.96**，兩個線索幾乎說同一件事，一般線性迴歸的係數會互相拉扯，這是 3.4 節選脊迴歸的原因；"
          "**（2）放假天數和春節天數相關 0.69**（有春節的月份放假天數就多），當月天數和春節天數是負相關（春節多在 28 天的二月）。"
          "也因為大站小站差很多，第 4 章除了看整體 R²，也看「每一站」的誤差率，避免被很高的 R² 誤導。")

    rep.h2("2.4 資料前處理：做了什麼、變成怎樣（含標準化與正規化）")
    rep.p(f"表 {rep.tab_no + 1} 是從原始檔到模型輸入的每一步；第 3 章有每一步的細節與檢查結果。")
    rep.table(["步驟", "做了什麼", "處理完變成怎樣"], [
        ["① 合併", "四種格式（欄位名稱改過四次）依欄位名稱自動判斷、合併", f"1 張表、{len(d):,} 列（一站一天）"],
        ["② 統一站碼", "舊站碼用站名對應、站碼補 0、台→臺", f"對不到的只剩 {n_unmatched} 個已裁撤站名（約 0.6%）"],
        ["③ 清理", "負數改成缺值；檢查重複與缺漏", f"{n_neg} 列負數改缺值；重複 0 列、缺漏 0 天"],
        ["④ 加總成月", "每天加總成「一站一個月」；做出上個月、去年同月、放假天數等特徵", f"臺中 23 站 × 月 {len(m):,} 列"],
        ["⑤ 取 log（多做的）", "人數取自然對數", "467～91 萬人（差約 2,000 倍）→ 6.1～13.7"],
        ["⑥ 標準化（Z-score）", "每個特徵 z ＝（x − 平均）÷ 標準差；平均、標準差只用訓練資料算", "訓練資料每個特徵都是平均 0、標準差 1"],
        ["⑦ 依時間切分", "2015～2023 訓練、2024/1～2026/11 測試，不打散", f"訓練 {len(train):,} 列、測試 {len(test):,} 列"],
    ], [3.0, 7.0, 6.0], "資料前處理總表：做了什麼 → 變成怎樣", align=["l", "l", "l"])
    rep.h3("標準化與正規化")
    rep.bullets([
        "**取 log**（多做的）：目標與人數特徵先取自然對數。這樣模型學的是「比例」關係（例如比去年同月多 5%），大站小站都適用，"
        "誤差也不會幾乎全被臺中站決定。預測完再用指數換回人數計算誤差。",
        "**標準化（Standardization，Z-score；課本 13-2-1，StandardScaler）**：z ＝（x − 平均）÷ 標準差，每個特徵變成**平均 0、標準差 1**。"
        "迴歸、KNN、k-means 都用它。KNN 與 k-means 用「距離」判斷相似，不縮放的話，數值範圍大的特徵（例如天數 0～31）"
        "會蓋過數值範圍小的特徵（例如比值 0.5～1.5）。",
        "**正規化（Normalization，最小最大值縮放；課本 13-2-2，MinMaxScaler）**：x′ ＝（x − 最小）÷（最大 − 最小），每個特徵壓到 **0～1**。"
        "我們拿來和標準化比較（下面），最後沒有採用。",
        "**只用訓練資料 fit**：StandardScaler 包在 scikit-learn 的 Pipeline（多做的）裡，fit 時只看到訓練資料，"
        "再用同一組平均與標準差轉換測試資料，避免測試資料的資訊漏進訓練。k-means 是描述現況、不預測未來，因此用全部車站 fit。",
    ])
    ba = pd.read_csv(TABLE_DIR / "scaling_before_after.csv")
    rep.table(["特徵", "原始：平均／標準差", "原始：最小～最大", "標準化後：平均／標準差", "標準化後：最小～最大", "正規化後：最小～最大"],
              [[x["特徵"], f"{x['原始 平均']:.2f}／{x['原始 標準差']:.2f}", f"{x['原始 最小']:g}～{x['原始 最大']:g}",
                f"{x['標準化後 平均']:.0f}／{x['標準化後 標準差']:.0f}", f"{x['標準化後 最小']:.2f}～{x['標準化後 最大']:.2f}",
                f"{x['正規化後 最小']:.0f}～{x['正規化後 最大']:.0f}"] for _, x in ba.iterrows()],
              [3.6, 2.7, 2.3, 2.8, 2.6, 2.4], "標準化與正規化前後的數字（訓練資料 2015～2023）", align=["l", "c", "c", "c", "c", "c"])
    t_ba = rep.tab_no
    lag1b = ba.set_index("特徵").iloc[0]
    n_pre = rep.fig("preprocess_steps.png", "前處理每一步的分布：以「上個月進站人數」為例（原始 → 取 log → 標準化 → 正規化）", width_cm=16)
    rep.p(f"**處理完變成怎樣**（表 {t_ba}、圖 {n_pre}）：原始人數大多擠在左邊（大站少、小站多），取 log 後大小站被拉近、分布變得比較勻；"
          "標準化和正規化**不改變分布的形狀，只改變刻度**——標準化後每個特徵都是平均 0、標準差 1，正規化後都在 0～1。"
          "要注意的是，**平均和標準差只用訓練資料算**，所以測試資料標準化後的平均不會剛好是 0"
          f"（上個月人數約 {lag1b['測試資料標準化後 平均']:+.2f}，因為 2024 年起人數比訓練期多），這是正常的，代表沒有偷看測試資料。"
          "另外「三級警戒天數」大多是 0、少數是 30，標準化後最大值變成 6.93，這種極端值正是正規化的弱點（見下段）。")
    sc = R["scale"]
    n_sc = rep.fig("scaling_compare.png", "特徵縮放比較：不縮放、正規化（最小最大值縮放，課本 13-2-2）、標準化（課本 13-2-1）", width_cm=16)
    rep.p(f"**為什麼選標準化、不選正規化？** 課本 13-2 介紹了兩種縮放方法，我們兩種都試，用 KNN 在模擬考（驗證期 2019～2023）的 macro-F1 比較（圖 {n_sc}）："
          f"不縮放 {sc['不縮放']:.2f}、正規化（最小最大值縮放）{sc['最小最大值縮放']:.2f}、**標準化 {sc['標準化（StandardScaler）']:.2f} 最好**。"
          "不縮放時，「當月天數」（28～31）、「三級警戒天數」（0～30）的數字大，距離幾乎由它們決定；"
          "正規化用「最小值、最大值」當尺，但「上個月相對值」有疫情、活動月份的極端值（0.09、3.89），"
          "一般月份（0.8～1.2）全被擠在 0.2～0.3 之間，旺淡的差別反而看不出來；標準化用平均和標準差當尺，比較不受極端值影響。"
          "迴歸與 k-means 也用同樣的標準化，前後一致。三種分數差距不大，只能說標準化「比較好一點」，不是決定性的差別。")

    # ---------------- 3. 資料集整理 ----------------
    rep.h1("3. 資料集整理")
    rep.h2("3.1 四種格式合併")
    rep.p("開放平臺提供兩個壓縮檔與一個 JSON 檔，裡面其實有**四種格式**，欄位名稱與站碼寫法都不同。程式依欄位名稱判斷格式，不寫死檔名，"
          "並直接從壓縮檔讀取，原始檔不解壓、不修改。")
    rep.table(["期間", "檔案", "欄位", "站碼寫法"], [
        ["2005～2019/4/22", "zip 內 3 個 CSV", "BOARD_DATE、TKT_BEG、STOP_NAME、進站、出站", "舊的一套編號（例如 4＝台東）＋站名"],
        ["2019/4/23～2024", "zip 內 6 個 CSV", "trnOpDate、staCode、gateInComingCnt、gateOutGoingCnt", "數字，前面的 0 被去掉（900）"],
        ["2025", "zip 內 1 個 CSV", "TRN_OP_DATE、STA_CODE、GATE_IN_COMING_CNT、GATE_OUT_GOING_CNT", "4 碼字串（0900）"],
        ["2026", "JSON", "trnOpDate、staCode、gateInComingCnt、gateOutGoingCnt（全部是字串）", "4 碼字串"],
    ], [3, 2.8, 6.2, 4], "原始檔的四種格式", align=["l", "l", "l", "l"])
    rep.h2("3.2 清理步驟與檢查結果")
    rep.bullets([
        f"**舊站碼對應**：2019/4/22 以前的站碼和現在的 4 碼站碼對不起來，改用**站名**對應到車站基本資料。"
        "先統一「台→臺」、去掉空白，2018 年新站在舊資料寫成「五權站」也去掉結尾的「站」；"
        "改名的站手動對應（長榮→長榮大學、科工→科工館、林榮新→林榮新光）。"
        f"最後仍對不到的 {n_unmatched} 個站名（{rows_unmatched} 列，約佔 0.6%）都是已裁撤或非營業站，例如舊臺東、月美。",
        "**站碼補 0**：2019～2024 的站碼把前面的 0 去掉了，一律補成 4 碼。",
        f"**不合理數值**：有 {n_neg} 列進站或出站是負數，人數不可能是負的，改成缺值。",
        "**重複與缺漏**：同一天同一站重複 0 列；從第一天到最後一天沒有缺任何日期。",
        "**格式交界處的連續性**：比較格式切換前後幾天的全國總數（例如 2019/4/22 約 58.5 萬、4/23 約 57.6 萬），沒有斷層，新舊資料可以接起來。",
        "**不完整的月份**：2026 年 12 月只有 1 天，做月資料時排除；某站某月只要有一天沒有資料（例如新站開幕的月份），那個月就不當目標、也不當落後值。",
    ])
    rep.h2("3.3 建模用的資料表")
    rep.table(["資料表", "一列代表", "列數", "用途"], [
        ["tra_daily.csv.gz", "一站一天", f"{len(d):,}", "清理後的總表"],
        ["tra_monthly.csv", "一站一個月", "約 5.9 萬", "加總成月資料，月表與日表加總核對一致"],
        ["features_taichung.csv", "臺中一站一個月", f"{len(m):,}", f"迴歸、KNN；訓練 {len(train):,} 列、測試 {len(test):,} 列"],
        ["station_profile.csv", "全國一站", f"{int(km['站數'].sum())}", "k-means；2024～2025 年、平均每天 ≥ 50 人的站"],
    ], [4.2, 3.4, 2.4, 6], "整理出的資料表", align=["l", "l", "r", "l"])
    rep.p("**依時間切分**（多做的）：2015～2023 年訓練、2024 年 1 月～2026 年 11 月測試，不隨機打散，模擬「用過去預測未來」。"
          "課本 15-3-3 用 train_test_split 隨機切分；但時間資料隨機切，會變成用未來的月份猜過去，所以改成依時間切。"
          "2014 年因為缺少前一年的辦公日曆表（去年同月放假天數）而不進模型；"
          "2018 年 10 月才有資料的五權、精武、松竹、栗林、頭家厝，開站後第一年沒有「去年同月」，那一年也不進模型。")

    # ---------------- 3.4 模型選擇原因 ----------------
    mc = R["cmp"]                                            # model_compare.py：5 種迴歸模型比較
    rg_, lr_, kr_ = mc.loc["脊迴歸"], mc.loc["線性迴歸"], mc.loc["KNN 迴歸"]
    rf_, gb_, b12_ = mc.loc["隨機森林"], mc.loc["梯度提升"], mc.loc["基準：跟去年同月一樣"]
    TR, VA, TE = "訓練期 MAPE（%）", "驗證期 MAPE（%）", "測試期 MAPE（%）"
    rep.h2("3.4 模型選擇原因：先看問題，再挑方法")
    rep.p("選方法前，先問「要回答的是哪一種問題」：答案是一個數字（下個月幾人）→ **迴歸**；答案是幾個選項之一（旺月、平月、淡月）→ **分類**；"
          f"沒有人給答案、只想把相似的東西分成幾堆 → **分群**。表 {rep.tab_no + 1} 是一句話版本，後面再逐項說明。")
    rep.table(["要回答的問題", "問題類型", "選用方法", "一句話理由"], [
        ["下個月臺中各站有多少人進站？", "猜數字", "脊迴歸（多做的）", "5 種迴歸模型實際比較，模擬考（驗證期）最準；係數看得出哪個線索最重要"],
        ["下個月是旺月、平月還是淡月？", "猜類別", "KNN（k 鄰近）", "找過去最像的 5 個例子投票，和人「看很像就猜一樣」的直覺相同，好解釋"],
        ["全國車站可以分成哪幾種？", "沒有答案", "k-means 分群", "讓電腦自己分堆；每群有一個中心，群的特色一看就懂"],
        ["連假每天有多少人？", "猜數字", "脊迴歸＋照抄去年，取平均（多做的）", "回測時兩者平均的春節每天誤差最小"],
    ], [4.4, 2.0, 3.8, 6.0], "問題 → 方法（一句話版）", align=["l", "c", "l", "l"])

    rep.h3("三個共同原則")
    rep.bullets([
        f"**資料不多，選簡單、看得懂的**：臺中 23 站訓練期只有 {len(train):,} 列、全國 {int(km['站數'].sum())} 站、每年 8～9 個連假。"
        "複雜模型可以調整的地方遠多於資料能支撐的程度，容易連雜訊都背起來；簡單模型的結果也比較容易向別人說明。",
        "**都和最簡單的猜法比**（多做的）：迴歸、KNN、連假預測都和「照抄去年同月（或去年同一個連假）」比，才知道模型有沒有真的學到東西；沒贏的也照實寫出（例如 KNN 的測試期）。",
        "**只用過去挑模型**（多做的）：模型和參數（alpha、k）都用訓練期內的時間序列交叉驗證挑——每次用較早的年份訓練、驗證後面一年，"
        "就像「拿過去考未來」的模擬考；測試期（2024～2026/11）只用來看最後成績，不回頭調整。課本 16-2-3 教的是 K-fold 交叉驗證，這裡改成照時間順序切。",
    ])

    rep.h3("迴歸為什麼選脊迴歸：5 種模型實際比一比（多做的）")
    rep.p("課本第 15 章只教線性迴歸；脊迴歸、KNN 迴歸、隨機森林、梯度提升都是課本以外、我們自己查資料學的。"
          "為了確認不是憑感覺選，我們用完全相同的特徵、目標（log 人數）與切分方式，比較線性迴歸、脊迴歸、KNN 迴歸、隨機森林、梯度提升 5 種模型"
          "（程式 src/model_compare.py）。「訓練期」是模型背過的資料，「驗證期」是 2019～2023 年輪流當作沒看過的年份；兩者差距越大，代表越會背答案。")
    n_cmp = rep.fig("model_comparison.png", "5 種迴歸模型：訓練期與驗證期誤差率（多做的）", width_cm=14.5)
    rep.bullets([
        f"**脊迴歸驗證期最準**：驗證期誤差率 {rg_[VA]:.1f}%，是 5 種之中最低（圖 {n_cmp}）。一般線性迴歸 {lr_[VA]:.1f}% 只差一點；"
        "兩者的差別在脊迴歸多了懲罰項：「上個月人數」和「去年同月人數」高度相關（r＝0.96），一般線性迴歸的係數容易互相拉扯，"
        "脊迴歸像加了煞車，係數比較穩，也比較好解釋。"
        + (lambda c: f"實際驗證（表在 outputs/tables/ridge_vs_linear_coef.csv）：模擬考 5 年每年重新訓練一次，"
                     f"線性迴歸「上個月人數」的係數在 {c.iloc[0]['最小']:.2f}～{c.iloc[0]['最大']:.2f} 之間跳（標準差 {c.iloc[0]['標準差']:.2f}），"
                     f"脊迴歸只在 {c.iloc[2]['最小']:.2f}～{c.iloc[2]['最大']:.2f}（標準差 {c.iloc[2]['標準差']:.2f}），跳動不到一半。"
                     "誤差幾乎一樣時，選係數比較穩的那一個。")(pd.read_csv(TABLE_DIR / "ridge_vs_linear_coef.csv")),
        f"**隨機森林、梯度提升會「背答案」**：預測背過的訓練資料，誤差率只有 {rf_[TR]:.1f}%、{gb_[TR]:.1f}%；"
        f"換成沒看過的年份就變成 {rf_[VA]:.1f}%、{gb_[VA]:.1f}%。脊迴歸只從 {rg_[TR]:.1f}% 變成 {rg_[VA]:.1f}%，"
        "差距小，表示它學到的是一般規律，不是把每個月的雜訊記下來。",
        f"**KNN 迴歸最不準**（驗證期 {kr_[VA]:.1f}%）：它只會取訓練資料裡「最像的幾筆」的平均，"
        "遇到比過去都多或都少的情況（例如疫後人數回升）就猜不到。",
        f"5 種模型都贏過基準「跟去年同月一樣」（驗證期 {b12_[VA]:.1f}%）。驗證期包含 2020～2023 年疫情起伏，所以誤差率比測試期高。",
    ])
    rep.table(["模型", "訓練期", "驗證期（挑模型用）", "測試期（只當參考）"],
              [[i, "—" if pd.isna(r[TR]) else f"{r[TR]:.1f}%", f"{r[VA]:.1f}%", f"{r[TE]:.1f}%"]
               for i, r in mc.sort_values(VA).iterrows()],
              [5.6, 3.0, 3.8, 3.8], "5 種迴歸模型與基準的誤差率（MAPE）", align=["l", "c", "c", "c"])
    rep.p(f"測試期的結果和驗證期一致：脊迴歸仍最低（{rg_[TE]:.1f}%），隨機森林（{rf_[TE]:.1f}%）和梯度提升（{gb_[TE]:.1f}%）"
          f"甚至輸給「跟去年同月一樣」（{b12_[TE]:.1f}%）。但我們挑模型時只看驗證期，測試期只是事後確認。")

    rep.h3("各方法的詳細理由")
    rep.table(["問題 → 選用模型", "為什麼選它", "為什麼不用別的（比較基準）"], [
        ["**下個月各站進站人數**（一個數字）\n→ **脊迴歸**（多做的）",
         "目標是數字 → 迴歸。係數可以直接看出上個月、去年同月、放假天數各有多重要，方便解釋。",
         "上個月和去年同月人數高度相關（r＝0.96），一般線性迴歸的係數會不穩定；脊迴歸加懲罰項讓係數穩定；5 種迴歸模型比較時驗證期最準，測試期 MAPE 也略好"
         f"（{ridge['MAPE（%）']:.2f}% 對 {reg.loc['線性迴歸', 'MAPE（%）']:.2f}%）。隨機森林、梯度提升訓練期很準、驗證期變差（背答案），所以不用。"
         "基準：跟去年同月一樣、跟上個月一樣。"],
        ["**下個月是旺月、平月還是淡月**（類別）\n→ **KNN（k 鄰近）**",
         "目標是類別 → 分類。KNN 是「找過去最像的 k 個站×月來投票」，和人判斷「這個月很像去年那幾個月」的直覺一樣，不需要假設資料的形狀。",
         "KNN 靠距離找鄰居，特徵單位不同會失真，所以先用 StandardScaler 縮放；k 用驗證期 macro-F1（多做的）挑，不挑測試期最好的。"
         "基準：和去年同月同一類、全部猜最多的那類。"],
        ["**車站可以分成哪幾種**（沒有答案）\n→ **k-means 分群**",
         "沒有人告訴我們每站是哪一型 → 非監督式分群。每一群有一個「中心」，可以直接讀出該群的平均人數、假日比、春節比，好解釋。",
         "群數 k 要先決定，所以用手肘法加輪廓係數（多做的），並事先訂好選 k 的規則；172 站資料量小，k-means 快又穩定。"
         "分群沒有標準答案，改用新聞事件驗證有地方活動的車站。"],
        ["**連假每天的進站人數**（一個數字）\n→ **脊迴歸＋照抄去年，116 春節取兩者平均**（多做的）",
         "每年只有 8～9 個連假、約 40～60 天可訓練，特徵（位置、離除夕幾天）又互相重疊，需要脊迴歸的懲罰項；迴歸還能預測「去年沒有的新連假」。",
         "回測發現有去年可比時「照抄去年」很準，所以 116 春節不硬選一種：事先訂規則「回測時春節每天誤差最小者」，結果是兩者平均。"
         "基準：照抄去年同一個連假（春節對齊除夕）。"],
    ], [4.0, 6.0, 6.0], "各問題選用的模型與原因", align=["l", "l", "l"])

    # ---------------- 4. 視覺化分析與預測結果 ----------------
    rep.h1("4. 視覺化分析與預測結果")
    rep.h2("4.1 資料總覽")
    n1 = rep.fig("tra_trend.png", "全國與臺中前 5 大站每月平均每天進站人數（灰色為全國三級警戒期間）")
    rep.p(f"圖 {n1} 上半是全國的長期趨勢：每天平均進站從 2005 年的約 {nat.loc[2005] / 1e4:.0f} 萬人成長到 2019 年的約 {nat.loc[2019] / 1e4:.0f} 萬人，"
          "2021 年 5～7 月三級警戒期間掉到 15 萬人以下，之後逐步恢復，2024 年起超過疫情前。"
          "下半是臺中進站最多的 5 站：臺中站一路領先；新烏日站人數逐年上升，2023 年起全年進站超過豐原站。"
          "疫情造成的斷崖說明了為什麼模型要加上三級警戒天數，以及為什麼結論不能說得太滿。")
    n2 = rep.fig("tra_taichung_weekend.png", "臺中市 23 站：週末 ÷ 平日 進站人數（2024～2025）", width_cm=13.5)
    rep.p(f"圖 {n2} 把臺中各站依「週末人數是平日的幾倍」排開：大慶、后里、栗林、五權等站接近或低於 1，平日人比較多，偏通勤；"
          "臺中、大甲、烏日、豐原等站超過 1.4，週末人比較多。同一個城市的車站就有明顯不同的型態，這是第 4.4 節 k-means 分群的出發點。")

    rep.h2("4.2 迴歸：預測各站下個月的進站人數")
    rep.p(f"比較四種方法：兩個基準（跟去年同月一樣、跟上個月一樣），以及線性迴歸與脊迴歸。"
          f"脊迴歸的懲罰強度 alpha 用訓練期內的時間序列交叉驗證（多做的）選擇（每次用較早的年份訓練、驗證 2019～2023 其中一年），"
          f"選出 alpha = {R['ridge_cv'].loc[R['ridge_cv'].iloc[:, 1].idxmin(), 'alpha']:g}。預測方式是「往前一個月」：預測某月時，已知上個月與去年同月的實際人數。")
    rep.table(["方法", "MAE（人/月）", "RMSE（人/月）", "R²", "MAPE"],
              [[i, f"{r['MAE（人/月）']:,.0f}", f"{r['RMSE（人/月）']:,.0f}", f"{r['R²']:.3f}", f"{r['MAPE（%）']:.1f}%"]
               for i, r in reg.iterrows()],
              [5, 2.8, 2.8, 2, 2], "測試期（2024/1～2026/11）臺中 23 站整體誤差", align=["l", "r", "r", "c", "c"])
    rep.p(f"脊迴歸的 MAE 為每站每月約 {ridge['MAE（人/月）']:,.0f} 人，比「跟去年同月一樣」少 "
          f"{(1 - ridge['MAE（人/月）'] / base12['MAE（人/月）']) * 100:.0f}%；MAPE {ridge['MAPE（%）']:.1f}%，也低於基準的 {base12['MAPE（%）']:.1f}%。"
          f"四種方法的 R² 都在 0.98 以上，正好呼應第 2.3 節：大站小站差距太大，R² 幾乎一定很高，**比較時要看 MAE 與 MAPE**（多做的）。"
          "課本 15-3-3 只介紹 MSE 與 R²；MAE 是「平均每站每月差幾人」、MAPE 是「平均差幾 %」，比較好懂。")
    n3 = rep.fig("regression_taichung_station.png", "臺中站每月進站人數：實際 vs 脊迴歸 vs 去年同月")
    rep.p(f"圖 {n3} 以臺中站為例：測試期藍線（模型）比橘色虛線（去年同月）更貼近實際，臺中站的 MAPE 從 "
          f"{st.loc['臺中', '去年同月']:.1f}% 降到 {st.loc['臺中', '模型']:.1f}%。基準的問題是 2024 年還在疫後回升，"
          "「照抄去年」平均低估約 6%；到了 2026 年人數持平，又變成高估約 6%。模型同時參考上個月，兩年的平均偏差都比較小（約 4% 與 2%）。")
    worst = st["模型"].nlargest(3)
    n4 = rep.fig("regression_station_mape.png", "臺中各站測試期 MAPE：脊迴歸 vs 去年同月", width_cm=13.5)
    rep.p(f"圖 {n4} 是每一站的誤差率：{win}/23 站模型比基準準，人數較多的站大多在 6% 以內。誤差最大的是"
          + "、".join(f"{s}（{v:.0f}%）" for s, v in worst.items())
          + "：臺中港、追分每天只有幾百人，多幾百人百分比就跳很大；大甲、臺中港在媽祖遶境期間又會暴增（見 4.4 節）。"
          "模型只知道日曆，不知道「這個月有沒有地方活動」，這是之後可以改進的方向。")
    rs = R["resid"]
    n_res = rep.fig("regression_residuals.png", "殘差圖（課本 15-3-4）：脊迴歸測試期每站每月的（實際 − 預測）÷ 實際", width_cm=15.5)
    rep.p(f"圖 {n_res} 是課本 15-3-4 的殘差圖：每一點是一站一個月，越靠近 0 越準。整體平均殘差 {rs.loc['全部', '平均殘差']:+.1f}%，"
          "點大致平均分布在 0 的上下，**沒有一直猜太多或太少**；約 8 成的點在 ±10% 以內，臺中站（右邊藍點）全部在 ±13% 內。"
          "散得最開的是左邊的小站，而**最大的 10 個誤差有 8 個落在海線 4 站（大甲、臺中港、日南、追分）的 4、5 月**——"
          "正好是大甲媽祖遶境（每年 4 月）的季節：4 月人數暴增，模型猜太少；5 月模型參考「上個月」暴增的人數，又猜太多。"
          "這和 4.4 節「有地方活動的車站」互相呼應，也說明加入「活動日期」特徵是最值得做的改進。")
    coef = R["coef"].sort_values(key=abs, ascending=False)
    n5 = rep.fig("regression_coefficients.png", "脊迴歸標準化係數", width_cm=12.5)
    rep.p(f"圖 {n5} 是標準化後的係數，可以直接比較影響大小：最重要的是上個月人數（{coef['log_lag1_entries']:+.2f}）與去年同月人數"
          f"（{coef['log_lag12_entries']:+.2f}）；當月三級警戒天數為負（{coef['covid_lv3_days']:+.2f}），符合疫情期間人數大減；"
          f"當月放假天數為正（{coef['holiday_days']:+.3f}）、去年同月放假天數為負（{coef['holiday_days_lag12']:+.3f}），"
          "意思是「今年這個月比去年多放幾天假，人就會比去年多一點」。")

    rep.h2("4.3 KNN：預測下個月是旺月、平月還是淡月")
    rep.p("如果直接分「人多／人少」，臺中站永遠是人多、臺中港永遠是人少，只是在分大站小站，沒有用。"
          "因此改看「這個月對這一站來說算不算忙」：")
    rep.bullets([
        "**相對值** rel ＝ 當月每天平均進站 ÷ 該站過去 12 個月的每天平均進站。",
        f"**分界值只用訓練資料決定**（rel 三等分）：低於 {cuts[0]:.3f} 為淡月、高於 {cuts[1]:.3f} 為旺月，中間為平月。",
        "**特徵**：月份、當月天數、放假天數、春節天數、上個月的 rel、去年同月的 rel、三級警戒天數，全部先以 StandardScaler 縮放。",
        "**選 k**：課本 16-2-2 用迴圈試不同 k、看正確率；我們同樣用迴圈試 k，但改用訓練期內的時間序列交叉驗證（2019～2023）"
        "與 macro-F1（多做的）選 k——macro-F1 是三類各自算分再平均，避免「全部猜最多的那類」也拿高分；三級警戒月份不評分。",
    ])
    rep.table(["方法", "測試期正確率", "測試期 macro-F1", "驗證期 macro-F1"],
              [[i, f"{r['正確率']:.0%}", "—" if pd.isna(r["macro-F1"]) else f"{r['macro-F1']:.2f}",
                "—" if pd.isna(r["驗證期 macro-F1（2019～2023）"]) else f"{r['驗證期 macro-F1（2019～2023）']:.2f}"]
               for i, r in R["knn"].iterrows()],
              [5.6, 3.2, 3.4, 3.4], "KNN 與基準的比較", align=["l", "c", "c", "c"])
    kcv = R["knn_cv"]
    n_k = rep.fig("knn_k_selection.png", "KNN 選 k：不同 k 的模擬考 macro-F1（課本 16-2-2、16-2-3 的做法）", width_cm=12.5)
    rep.p(f"圖 {n_k} 照課本 16-2-2 用迴圈試 k = 1～41（只試奇數，避免投票平手）：k = 1 只看最像的 1 個例子，容易被雜訊帶走"
          f"（{kcv.loc[kcv.k == 1, 'macro-F1'].iloc[0]:.2f}）；k = 5 最好（{kcv['macro-F1'].max():.2f}）；k 再大，鄰居裡混進不像的例子，分數慢慢下降。")
    n6 = rep.fig("knn_confusion.png", "混淆矩陣：KNN（左）與「和去年同月同一類」基準（右）")
    rep.p(f"KNN 在驗證期的 macro-F1（{knn['驗證期 macro-F1（2019～2023）']:.2f}）高於基準（{knn_b['驗證期 macro-F1（2019～2023）']:.2f}），"
          f"但到了測試期反而輸給基準（{knn['macro-F1']:.2f} 對 {knn_b['macro-F1']:.2f}），兩者都比「全部猜最多的那類」（正確率 {knn_maj['正確率']:.0%}）好。"
          f"圖 {n6} 顯示 KNN 最常把「平月」錯猜成「旺月」或「淡月」，基準則較能抓到旺月。"
          "我們試過其他特徵組合，仍以驗證期成績挑選，沒有用測試期成績回頭調整（否則等於偷看答案）。"
          "可能的解釋是：驗證期包含 2020～2022 疫情前後，去年同月常常不準，KNN 因此佔優；"
          "到了 2024 年以後各站回到穩定的季節規律，「去年同月」就成了很強的預測。")

    rep.h2("4.4 k-means：全國車站分群")
    rep.p("用 2024～2025 兩年的每日資料，替每個車站算出 4 個特徵，再用 StandardScaler 縮放後分群：")
    rep.bullets([
        "**每天平均進站（取 log10）**（多做的）：臺北站每天 6 萬多人、小站只有幾十人，不取 log 大站會自成一群。",
        "**假日比**：放假日 ÷ 上班日的平均進站（不含春節）。大於 1 偏觀光假日，小於 1 偏通勤。",
        "**春節比**：春節連假 ÷ 上班日的平均進站，返鄉站會特別高。",
        "**每日變異係數**（多做的）：上班日每天人數的標準差 ÷ 平均，平常穩定、偶爾暴增的站會很高。",
    ])
    rep.p(f"只保留兩年每天都有資料、平均每天至少 50 人的 {int(km['站數'].sum())} 站（太小的站比例會亂跳）。"
          f"課本 16-3 的 k-means 是直接指定 k；我們多用了手肘法與輪廓係數（多做的）來選 k。"
          f"k = 2～8 都試過：輪廓係數 k=2 最高（{sil[2]:.2f}），但 k=3、4 只略低（{sil[3]:.2f}、{sil[4]:.2f}），"
          f"k=2 只會分出大站與小站；因此事先訂好規則——在輪廓係數和最高值差不到 0.02 的 k 裡，選最接近手肘的那一個——選出 k = {k_sel}。"
          "輪廓係數只有 0.3 左右，表示各群之間的界線並不明顯，分群結果應當作「粗略分類」看待。")
    rep.fig("kmeans_k_selection.png", "選 k：手肘法（左）與輪廓係數（右）（多做的）", width_cm=14.5)
    rows = []
    for name in ["大型轉運站", "通勤站", "假日／返鄉站", "活動尖峰站"]:
        r = km.loc[name]
        rows.append([name, f"{int(r['站數'])}", f"{r['每天平均進站中位數']:,.0f}", f"{r['假日比']:.2f}", f"{r['春節比']:.2f}",
                     f"{r['變異係數']:.2f}", r["代表車站"]])
    rep.table(["類型", "站數", "每天進站中位數", "假日比", "春節比", "變異係數", "代表車站（人數多到少）"], rows,
              [2.6, 1.2, 2.2, 1.4, 1.4, 1.6, 5.6], "k-means 分群結果", align=["l", "r", "r", "c", "c", "c", "l"])
    n7 = rep.fig("kmeans_scatter.png", "分群散佈圖：橫軸每天平均進站（對數刻度）、縱軸假日比", width_cm=14.5)
    n8 = rep.fig("kmeans_map.png", "車站類型分布（依經緯度畫點，點越大人越多）", width_cm=9.5)
    tc_groups = tc.groupby("群名").sta_name.apply("、".join)
    rep.p(f"圖 {n7}、圖 {n8} 顯示四種類型各有清楚的特色：**大型轉運站**多半是各縣市的主要車站；"
          "**通勤站**的假日比小於 1，數量最多，在新北、基隆、新竹、臺南、高雄等都會區特別多；"
          "**假日／返鄉站**人不多，但假日與春節人數明顯增加，多在臺中海線、苗栗、宜蘭、花東與屏東；"
          "**活動尖峰站**平常人少，但每年有幾天會暴增數十倍。臺中市的 23 站分布如下：")
    rep.bullets([f"**{g}**：{tc_groups[g]}" for g in ["大型轉運站", "通勤站", "假日／返鄉站", "活動尖峰站"] if g in tc_groups.index])

    rep.h3("有地方活動的車站：尖峰日期與事件對照")
    ev = []
    for name, a, b, event in [("大甲", "2024-04-05", "2024-04-14", "大甲媽祖遶境：2024/4/5 深夜起駕、4/14 回鑾"),
                              ("白沙屯", "2025-05-01", "2025-05-11", "白沙屯媽祖進香：2025/5/1 深夜出發、5/11 回宮"),
                              ("光復", "2025-09-24", "2025-10-11", "花蓮馬太鞍溪堰塞湖溢流後，志工（「鏟子超人」）搭火車到光復協助清理")]:
        g = d[d.sta_name == name].set_index("date")
        med = g.loc["2024-01-01":"2025-12-31", "entries"].median()
        peak = (g.entries + g.exits).loc[a:b]
        ev.append([name, f"{med:,.0f}", f"{peak.idxmax():%Y/%-m/%-d}：進 {int(g.loc[peak.idxmax(), 'entries']):,}、出 {int(g.loc[peak.idxmax(), 'exits']):,}", event])
    rep.table(["車站", "平常每天進站（中位數）", "資料中的尖峰日", "同期事件（新聞查證）"], ev, [1.6, 3.2, 5, 6.2],
              "有地方活動的車站：尖峰日與事件", align=["l", "r", "l", "l"])
    rep.fig("event_peaks.png", "有地方活動的車站每天進出站人數（2024～2025）：尖峰日期和新聞事件對得上", width_cm=15.5)
    gf = d[d.sta_name == "光復"]
    gy = gf.groupby(gf.date.dt.year).apply(lambda s: (s.entries + s.exits).sum(), include_groups=False)
    gf12 = gf.set_index("date").loc["2025-09-24":"2025-10-05"]
    rep.p(f"三站之中，白沙屯、光復屬於活動尖峰站；大甲站平常人就不少、假日也多，所以被分在假日／返鄉站，但遶境那幾天一樣暴增。"
          f"大甲站在遶境起駕當天出站人數是平常的十倍以上，回鑾當天則是進站暴增；白沙屯也是出發日出站多、回宮日進站多，"
          f"和「搭火車來參加、結束後搭火車離開」的行為一致。光復站 2025 年進出人次比 2024 年多 {(gy.loc[2025] / gy.loc[2024] - 1) * 100:.0f}%；"
          f"而災後前 12 天（9/24～10/5）資料中的進出合計約 {gf12.entries.sum() / 1e4 + gf12.exits.sum() / 1e4:.1f} 萬人次，"
          "低於新聞報導的 35.7 萬人次。當時臺鐵開放站票並簡化進站流程，可能有部分旅客沒有經過閘門，"
          "這提醒我們：**這份資料是「閘門計數」，不一定等於實際旅客人數**。")


    # ---------------- 4.5 連假預測 ----------------
    rep.h2("4.5 延伸：連假預測（113→114、114→115、115→116 春節）")
    rep.p("前面的迴歸是「每個月」的人數，但車站最忙的是連續假期。這一節改用**每天**的資料，"
          "預測每個連續假期（連放 3 天以上）每天的進站人數，範圍是全臺鐵（全國）和臺中市各站合計。民國 113～116 年即西元 2024～2027 年。")
    rep.bullets([
        "**看哪幾天**：放假日，加上**前一天**和**後一天**（返鄉、收假人潮）。",
        "**倍數**：每天的人數 ÷「平常水準」。平常水準＝連假開始前**至少 60 天**、最近一個完整月份的每天平均。"
        "116 年春節（2027/2/4 開始）現在只有到 2026/11 的資料，所以回測也用同一條規則，公平比較。",
        "**脊迴歸**：學前一年「哪種日子是幾倍」，特徵是位置（前一天／第一天／中間／最後一天／後一天）、"
        "春節的除夕前／除夕／初一／初二～初三／初四以後、放假天數、是不是週末；StandardScaler 只用訓練年 fit。"
        "alpha 只用訓練年挑：每次拿一個連假當驗證，但**春節一定留在訓練組**（每年只有一個春節，拿去驗證等於要模型沒看過春節就猜春節）。",
        "**比較基準**：照抄去年同一個連假（每天對到去年同位置那天的倍數，春節對齊除夕）× 今年平常水準。",
        "**三組預測**：用 113 年預測 114 年所有連假；用 114 年預測 115 年所有連假；用 115 年預測 116 年春節（尚未發生）。",
    ])

    def hol_rows(year):
        rows = []
        a = hol[(hol.預測年 == year) & (hol.範圍 == "全國")].reset_index(drop=True)
        b = hol[(hol.預測年 == year) & (hol.範圍 == "臺中市")].set_index("連假")
        for _, r in a.iterrows():
            fmt = lambda v: "—" if pd.isna(v) else f"{v:+.1f}%"
            name = r.連假 + ("＊" if isinstance(r.備註, str) else "")
            rows.append([name, r.放假日期, f"{r.放假天數}",
                         "尚未發生" if pd.isna(r.實際總人次) else f"{r.實際總人次 / 1e4:.0f}",
                         f"{r.預測總人次 / 1e4:.0f}", fmt(r["誤差%"]), fmt(r["基準（照抄去年）誤差%"]),
                         fmt(b.loc[r.連假, "誤差%"])])
        return rows
    head = ["連假", "放假日期", "放假天數", "全國實際（萬人次）", "全國預測（萬人次）", "全國誤差", "照抄去年誤差", "臺中市誤差"]
    widths = [2.6, 2.7, 1.4, 2.1, 2.1, 1.7, 1.8, 1.7]
    al = ["l", "c", "c", "r", "r", "r", "r", "r"]

    rep.h3("114 年（2025）：用 113 年預測")
    t1 = rep.table(head, hol_rows(2025), widths, "114 年各連續假期：預測 vs 實際（前一天～後一天合計）", align=al)
    n9 = rep.fig("holiday_backtest_2025.png", "114 年各連續假期每天進站：實際（柱）、脊迴歸（橘線）、照抄去年（灰虛線）")
    s25, s25t = hs.loc[(2025, "全國")], hs.loc[(2025, "臺中市")]
    rep.p(f"表 {t1}、圖 {n9}：全國 8 個連假的總量誤差平均 **{s25['模型平均誤差%']:.1f}%**，全部在 ±10% 以內；臺中市平均 {s25t['模型平均誤差%']:.1f}%，"
          "端午、教師節高估最多（臺中站周邊人數少，比例容易跳動）。114 年的二二八、教師節、中秋、光復節在 113 年**不是連續假期**，"
          "照抄去年沒得抄，只有迴歸能預測，這是迴歸的好處；但在有去年可比的 3 個連假，"
          f"照抄去年（{s25['可比：照抄去年%']:.1f}%）反而比迴歸（{s25['可比：模型%']:.1f}%）準。")

    rep.h3("115 年（2026）：用 114 年預測")
    t2 = rep.table(head, hol_rows(2026), widths, "115 年各連續假期：預測 vs 實際（＊遇到薔琵颱風）", align=al)
    n10 = rep.fig("holiday_backtest_2026.png", "115 年各連續假期每天進站（行憲紀念日尚未發生，只有預測）")
    s26 = hs.loc[(2026, "全國")]
    rep.p(f"表 {t2}、圖 {n10}：全國扣掉颱風的 {int(s26['尖峰日總數'])} 個連假，總量誤差平均 **{s26['扣掉颱風']:.1f}%**，"
          f"人最多的那一天猜中 {int(s26['尖峰日猜中'])} 個（多半是連假前一天）。"
          "**光復節連假遇到薔琵颱風**：2026/10/23、24 多個縣市停班停課，臺鐵 23 日對號列車全線停駛（中央社報導），"
          "10/23 全國進站只剩約 28 萬人次（平常約 70 萬），模型因此高估 26%。這不是正常的連假型態，"
          "所以不算進平均，也不拿來訓練 116 年的模型。另外 115 年迴歸普遍**高估**（二二八、端午約 +12%），"
          "可能是平常日的人變多，但連假人潮沒有跟著一起成長。")

    # 臺中市的連假預測比全國差：照實寫出
    s26t = hs.loc[(2026, "臺中市")]
    tq = hol[(hol.範圍 == "臺中市") & (hol.實際尖峰日 != "尚未發生") & (hol.備註.fillna("") == "")].copy()
    gap = [abs((pd.to_datetime(f"{y}/{a}") - pd.to_datetime(f"{y}/{b}")).days)
           for a, b, y in zip(tq.預測尖峰日, tq.實際尖峰日, tq.預測年)]
    hit, n1 = sum(g == 0 for g in gap), sum(g == 1 for g in gap)
    rep.p(f"**臺中市比全國難猜**：兩年扣掉颱風共 {len(tq)} 個連假，臺中市「人最多的那一天」猜中 **{hit} 次**，"
          f"但有 {n1} 次只差 1 天、其餘差 2 天；有去年可比的連假，照抄去年（{s25t['可比：照抄去年%']:.1f}%、{s26t['可比：照抄去年%']:.1f}%）"
          f"也比迴歸（{s25t['可比：模型%']:.1f}%、{s26t['可比：模型%']:.1f}%）準很多。"
          "臺中市人數比全國少、每天起伏大，所以臺中市的數字（包括 4.6 節的接駁建議）**只當參考**，日期要對照去年實際人數。")

    rep.h3("116 年（2027）春節：用 115 年預測（尚未發生）")
    rep.p("最後預測採用事先訂好的規則：在 114、115 年的回測裡，看哪一種做法「春節每天的誤差」最小。結果如下（全國與臺中市平均）："
          f"脊迴歸 {sp_err['每天平均誤差%']:.1f}%、照抄去年 {sp_err['基準每天平均誤差%']:.1f}%、**兩者平均 {sp_err['平均法每天誤差%']:.1f}%**，"
          "因此 116 年春節的最後預測取兩者平均。")
    f27 = hd[hd.test_year == 2027]
    lunar = {-1: "小年夜", 0: "除夕", 1: "初一", 2: "初二", 3: "初三", 4: "初四", 5: "初五"}
    rows27 = []
    for (_, a), (_, b) in zip(f27[f27.scope == "全國"].iterrows(), f27[f27.scope == "臺中市"].iterrows()):
        tag = a.pos if a.pos in ("前一天", "後一天") else lunar.get(int(a.eve_off), a.pos)
        rows27.append([f"{a.date:%-m/%-d}（{'一二三四五六日'[a.date.day_of_week]}）", tag, f"{a.avg / 1e4:.1f}", f"{b.avg / 1e4:.2f}"])
    rows27.append(["合計", "9 天", f"{sp27.loc['全國', '平均法總人次'] / 1e4:.0f}", f"{sp27.loc['臺中市', '平均法總人次'] / 1e4:.1f}"])
    t3 = rep.table(["日期", "農曆／位置", "全國預測（萬人次）", "臺中市預測（萬人次）"], rows27, [3.2, 3.0, 4.2, 4.2],
                   "116 年春節每天進站人數預測（放假 2/4～2/10 共 7 天）", align=["c", "c", "r", "r"])
    n11 = rep.fig("holiday_spring_2027.png", "116 年春節預測：最後預測（兩者平均）與參考範圍")
    rep.p(f"表 {t3}、圖 {n11}：預估全國 2/3～2/11 共約 **{sp27.loc['全國', '平均法總人次'] / 1e4:.0f} 萬**人次，"
          f"人最多的是 **2/8（初三）約 {sp27.loc['全國', '平均法尖峰人次'] / 1e4:.0f} 萬**，最少的是除夕；"
          f"臺中市約 {sp27.loc['臺中市', '平均法總人次'] / 1e4:.0f} 萬人次，尖峰同樣在初三。"
          "陰影是 114、115 年回測時的平均誤差（全國約 ±8%、臺中市約 ±6%），**不是保證**；"
          "2026 年 12 月以後若有颱風、寒流、新班次或票價調整，模型都不知道。")

    # ---------------- 4.6 應用小工具 ----------------
    rep.h2("4.6 應用：116 年春節疏運小工具")
    A = build_data()
    days, meta = A["days"], A["meta"]
    tc = {x["name"]: x for x in A["stations"]}["臺中"]
    rep.p("把 4.5 節的預測再往前一步，做成一個網頁小工具（app/春節疏運小工具.html，雙擊就能用瀏覽器開），回答兩個實際的問題："
          "**（1）臺鐵春節期間需不需要加開班次？（2）臺中車站春節每天、哪個時段下車的人最多，最需要加強公車、計程車與 YouBike 接駁？**")
    rep.h3("資料與做法")
    rep.bullets([
        "**全國每天人數**：直接用 4.5 節 116 年春節的最後預測，和「平常一天」（2026 年 11 月每天平均，約 "
        f"{days[0]['nat_normal'] / 1e4:.1f} 萬人次）相比，算出比平常多或少幾 %。",
        "**各車站每天出站**：臺中市每天合計 × 去年春節「同位置那天」（對齊除夕）該站所佔比例；出站 ＝ 預測進站 × 該站那天的「出站 ÷ 進站」。"
        f"用同樣方法拿 114 年分 115 年回測，臺中站出站每天誤差約 {tc['err_out']:.0f}%，23 站中位數約 {meta['err_out_median']:.0f}%；"
        "小站（成功、臺中港、泰安、日南）超過 20%。",
        "**班次**：臺鐵開放資料「鐵路時刻表」（JSON），2026/12/11 下載；當時只公布到 2027/2/8，2/9～2/11 先用一般週三的時刻表代替。"
        "每班車有「是否加開」的欄位，可以直接數加開班次。",
        "**時段**：臺鐵**沒有公開每小時的進出站人數**（開放資料只有每天每站的總數），所以時段改看時刻表「每小時有幾班對號列車（自強、莒光）到站」。"
        "對號列車多半載長途、返鄉的旅客，是最需要接駁的一群。這是「供給」的代理指標，**不是人數**，網頁和本報告都明確標示。",
        "**人潮等級**（預測 ÷ 平常）：0.95 以下「比平常少」、0.95～1.10「差不多」、1.10～1.25「人多」、1.25 以上「爆量」。",
    ])
    rows = []
    for i, x in enumerate(days):
        r_nat = x["nat_pred"] / x["nat_normal"]
        r_tc = tc["pred_out"][i] / tc["normal_out"]
        tt = f"{x['trains']}（{x['extra']}）" if not x["tt_stand_in"] else "尚未公布"
        rows.append([f"{x['md']}（{x['dow']}）", x["tag"], f"{x['nat_pred'] / 1e4:.1f}", f"{(r_nat - 1) * 100:+.0f}%", tt,
                     f"{tc['pred_out'][i]:,}", f"{(r_tc - 1) * 100:+.0f}%"])
    t4 = rep.table(["日期", "農曆", "全國進站（萬）", "比平常", "班次（加開）", "臺中站出站", "比平常"], rows,
                   [2.3, 1.7, 2.9, 1.6, 2.7, 2.6, 1.6],
                   f"116 年春節：全國進站、已公布班次與臺中站出站預測（平常：全國 {days[0]['nat_normal'] / 1e4:.1f} 萬、臺中站出站 {tc['normal_out']:,} 人）",
                   align=["c", "c", "r", "r", "c", "r", "r"])
    n12 = rep.fig("app_national.png", "小工具第 1 區：全國每天進站預測與加開建議（圖為 2/8 初三）", width_cm=15)
    # 臺中站 2/8 對號列車到站最多的時段
    k8 = next(i for i, x in enumerate(days) if x["tag"] == "初三")
    res = tc["arr"][days[k8]["key"]]["res"]
    top = [h for h in range(24) if res[h] == max(res)]
    spans = []                                        # 連續的小時合併：18、19 點 → 18～20 點
    for h in top:
        if spans and spans[-1][1] == h:
            spans[-1][1] = h + 1
        else:
            spans.append([h, h + 1])
    hrs = "、".join(f"{a}～{b} 點" for a, b in spans)
    busy = [x for x in days if x["nat_pred"] / x["nat_normal"] >= 1.10]
    rep.p(f"**（1）要不要加開？** 表 {t4}、圖 {n12}：全國人數比平常多 10% 以上的是 "
          + "、".join(f"{x['md']} {x['tag']}" for x in busy)
          + f"，最多是初三（+{(days[k8]['nat_pred'] / days[k8]['nat_normal'] - 1) * 100:.0f}%）。"
          f"但 2026/12/11 已公布的春節時刻表，每天 {min(x['trains'] for x in days if not x['tt_stand_in'])}～{max(x['trains'] for x in days if not x['tt_stand_in'])} 班，"
          f"和一般平日（{meta['normal_trains_weekday']} 班）差不多，**加開班次是 0**。班次不變的話，初三每班車平均要多載約兩成旅客，"
          "因此建議初二到初五加開對號列車或加掛車廂（要加開幾班，見下一小節的粗估）。臺鐵通常在 1 月才公布春節加開班次（115 年是 2026/1/9 公布加開 271 班），"
          "所以這個結論要等正式公告後再對照；小年夜、除夕、初一全國人數比平常少，可以維持平常班次。")
    # ---- 要加開幾班？照 115 年比例粗估 ----
    E = meta["extra"]
    tot10 = round(E["total"], -1)
    rep.h3(f"要加開幾班？粗估約 {tot10} 班")
    rep.p("時刻表還沒有任何加開班次，所以我們再往前一步，粗估「大概要加開幾班」。臺鐵沒有公開每班車的載客數，"
          "所以不從座位數去算，而是**照 115 年臺鐵實際加開的比例換算**：")
    rep.bullets([
        f"**115 年的比例**：115 年春節（前一天～後一天）每天實際人數減掉平常一天，只加比平常多的日子，共多出約 "
        f"**{E['excess_115'] / 1e4:.0f} 萬人次**；臺鐵 115 年春節首波公布加開 **{E['extra_115']} 班** → 平均每多約 "
        f"**{round(E['per_train'], -2):,} 人次**加開 1 班。",
        f"**116 年換算**：每天的預測減掉平常一天，多出來的人次 ÷ {round(E['per_train'], -2):,}，就是那天的粗估加開班次（表 {rep.tab_no + 1}）。"
        "比平常少的日子（小年夜、除夕、初一、後一天）不用加開。",
        f"**範圍**：4.5 節回測的每天平均誤差約 8%。若每天預測全部偏低 8%，只要加開約 {E['lo']} 班；全部偏高 8%，要加開約 {E['hi']} 班。",
    ], numbered=True)
    erows = []
    for x in days:
        if x["extra_est"] > 0:
            erows.append([f"{x['md']}（{x['dow']}）", x["tag"], f"{(x['nat_pred'] - x['nat_normal']) / 1e4:.1f}", f"{x['extra_est']}"])
    erows.append(["合計", "", f"{E['excess_116'] / 1e4:.1f}", f"{E['total']}（約 {tot10}）"])
    rep.table(["日期", "農曆", "比平常多（萬人次）", "粗估加開（班）"], erows, [3.2, 2.2, 4.0, 4.0],
              f"116 年春節每天粗估加開班次（照 115 年比例：每多約 {round(E['per_train'], -2):,} 人次加開 1 班）",
              align=["c", "c", "r", "r"])
    rep.p(f"**準不準？回測 115 年**：用同樣方法，拿 114 年春節（多出約 {E['excess_114'] / 1e4:.0f} 萬人次）和臺鐵 114 年加開的班次算出比例，"
          f"再乘上 115 年的**預測**多出人次（約 {E['excess_115_pred'] / 1e4:.0f} 萬），猜 115 年要加開幾班。"
          "114 年的加開班次有兩個來源、數字不一致，所以兩個都試：")
    brows = [[k, f"{E['per_114'][k]:,}", f"{v}", f"{E['extra_115']}", f"{(v / E['extra_115'] - 1) * 100:+.0f}%"]
             for k, v in E["backtest"].items()]
    rep.table(["114 年加開班次（來源）", "每幾人次加 1 班", "猜 115 年", "115 年實際", "誤差"], brows,
              [5.2, 3.2, 2.4, 2.6, 2.0], "加開班次粗估的回測（114 年比例 → 115 年）", align=["l", "r", "r", "r", "r"])
    rep.p(f"兩種來源都**多估 {min(E['backtest_err'])}～{max(E['backtest_err'])}%**，原因有三：(1) 加開班次是臺鐵的決策，還要看車輛、司機與路線容量，"
          f"不完全照需求比例——114 年約每 {min(E['per_114'].values()):,}～{max(E['per_114'].values()):,} 人次加 1 班，115 年約每 "
          f"{round(E['per_train'], -2):,} 人次 1 班，每年就差了約三成；(2)「多出來的人」是兩個大數字相減，每天預測只要差幾 %，多出來的人就差很多；"
          "(3) 115 年預測本身多估了多出來的人次（預測約 "
          f"{E['excess_115_pred'] / 1e4:.0f} 萬、實際約 {E['excess_115'] / 1e4:.0f} 萬）。"
          f"另外，271 班是 115 年首波公布的數字，之後還有再加開。因此「**約 {tot10} 班**」應看成**量級參考**："
          f"大約是 115 年首波（{E['extra_115']} 班）的七成，集中在初二到初五，初三最多；116 年連假只有 7 天、人潮更集中，實際比例可能不同，"
          "正式數字要等臺鐵 1 月公告後對照。")
    n13 = rep.fig("app_station.png", "小工具第 3 區：臺中站每天出站預測與 2/8 每小時到站班次（深藍＝對號列車）", width_cm=15)
    rep.p(f"**（2）臺中站哪天、哪個時段最需要接駁？** 圖 {n13}：臺中站下車人數以初三最多，約 **{tc['pred_out'][k8]:,} 人，比平常多 "
          f"{(tc['pred_out'][k8] / tc['normal_out'] - 1) * 100:.0f}%**；小年夜、初一到初五都屬於「爆量」，除夕和收假後一天比平常少。"
          f"初三對號列車到站最多的時段是 **{hrs}**（每小時 {max(res)} 班對號列車），公車、計程車排班與 YouBike 調度可以對準這些時段。"
          "要注意：這只代表「到站的長途列車最多」，不等於實際下車人數最多；要知道真正的尖峰時段，需要臺鐵內部的票證資料。"
          "另外，4.5 節回測時臺中市的最擠日一次都沒猜中（多半只差 1 天），所以「初三最擠」要和去年春節的實際人數一起看。"
          "小工具也可以切換臺中市其他 22 站，看各站的每日預測與到站班次。")

    # ---------------- 5. 困難 ----------------
    rep.h1("5. 遇到的困難與解決方法")
    rep.table(["困難", "解決方法"], [
        ["同一個資料集裡有四種格式，欄位名稱、站碼寫法都不同", "用欄位名稱判斷格式並統一欄名；站碼一律補成 4 碼；直接從 zip 讀取，原始檔不修改"],
        ["2019 年以前的站碼是另一套編號", "改用站名對應，處理「台／臺」、結尾「站」字與改名站；對不到的站列在檢查報告"],
        ["大站小站人數差上百倍，R² 一定很高", "目標取 log；除了整體 R² 也看 MAE、MAPE 與每一站的誤差"],
        ["「人多／人少」分類只是在分大站小站", "改用相對值 rel（和該站過去 12 個月比），分出旺月／平月／淡月"],
        ["KNN 測試期輸給簡單基準", "照實呈現，不用測試期成績回頭調整；分析驗證期與測試期差異的原因"],
        ["k = 2～4 的輪廓係數差不多", "事先訂好選 k 規則（輪廓係數接近最高者中選手肘），並說明分群界線不明顯"],
        ["尖峰日是否真的是活動造成", "對照新聞報導的活動日期；不確定的（例如枋寮 2024/1/31 的尖峰）不下結論"],
        ["連假預測：116 年春節還沒發生，平常水準要用哪個月？", "訂「連假開始前至少 60 天的最近完整月份」，回測也用同一條規則"],
        ["連假預測：一開始除夕預測 69 萬，比過去三年（約 47 萬）高很多", "發現挑 alpha 時把春節拿去驗證；改成春節一定留在訓練組，除夕回到合理的低點"],
        ["115 年光復節連假誤差 26%", "查證是薔琵颱風停班停課、對號列車停駛；標成異常，不算平均、不拿來訓練"],
        ["臺中市連假的最擠日一次都沒猜中", "照實寫出（15 次有 12 次只差 1 天）；臺中市數字與接駁建議標成「參考」"],
        ["線性迴歸和脊迴歸誤差幾乎一樣，選哪個？", "比較模擬考每年重訓的係數：脊迴歸跳動不到一半，選比較穩的脊迴歸"],
        ["想知道臺中站春節「哪個時段」下車最多，但沒有每小時人數", "改用臺鐵時刻表每小時的對號列車到站班次當代理指標，並在網頁與報告明確標示「不是人數」"],
    ], [6.5, 9.5], "困難與解決方法", align=["l", "l"])

    # ---------------- 6. 結論 ----------------
    rep.h1("6. 結論、應用與限制")
    rep.h2("6.1 結論")
    rep.bullets([
        f"**迴歸**：脊迴歸預測臺中各站下個月進站人數，測試期 MAPE {ridge['MAPE（%）']:.1f}%，"
        f"每月猜錯的人數（MAE）比「跟去年同月一樣」少 {(1 - ridge['MAE（人/月）'] / base12['MAE（人/月）']) * 100:.0f}%，{win}/23 站比基準準；小站與有地方活動的站仍不準。",
        f"**KNN**：旺月／平月／淡月的分類在測試期沒有贏過「和去年同月同一類」，表示各站季節規律很固定，簡單方法就很有用。",
        f"**k-means**：全國 {int(km['站數'].sum())} 站可粗分為大型轉運站、通勤站、假日／返鄉站、活動尖峰站；"
        "活動尖峰站（白沙屯、光復）的尖峰日期和媽祖進香、災後志工的日期相符；大甲屬假日／返鄉站，遶境期間也同樣暴增。",
        f"**連假預測**：用前一年的連假預測下一年，全國總量誤差約 {hs.loc[(2025, '全國'), '模型平均誤差%']:.0f}～{hs.loc[(2026, '全國'), '扣掉颱風']:.0f}%；"
        "迴歸能預測去年沒有的新連假，但有去年可比時，照抄去年往往更準。116 年春節預估全國約 "
        f"{sp27.loc['全國', '平均法總人次'] / 1e4:.0f} 萬人次，尖峰在初三。",
    ])
    rep.h2("6.2 應用與延伸")
    rep.bullets([
        "**站務排班**：用迴歸預測的下個月人數與旺／淡月，提早安排各站人力、清潔與保全。",
        "**活動站預警**：有地方活動的車站，尖峰可以從活動行事曆事先得知，把「活動日期」加入特徵，可望改善大甲、臺中港這類站的誤差。",
        "**春節疏運小工具（已完成，4.6 節）**：預測顯示 116 年春節初二～初五全國人數比平常多 10～19%，但已公布時刻表尚無加開班次，建議加開（照 115 年比例粗估約 190 班，集中在初二～初五）；臺中站初三下車約比平常多五成，接駁可對準對號列車到站最多的下午與傍晚。",
        "**接駁缺口（延伸）**：把車站類型與交通部 TDX 平臺的公車站、YouBike 站位置疊在一起，找出「人很多、但周邊接駁很少」的車站，作為地方政府加開接駁的參考。",
    ])
    rep.h2("6.3 限制")
    rep.bullets([
        "**只有每天每站的總數**：沒有起訖站、沒有時段，無法知道旅客從哪裡來、尖峰在幾點（小工具的時段只能用到站班次代替）。",
        "**閘門計數不等於旅客人數**：簡化進站、站票等情況可能讓部分旅客沒被計入（見光復站的例子）。",
        f"**測試期不長**：測試期 35 個月、23 站，且疫後回升期間的規律未必能延續；分群的輪廓係數只有約 {sil[k_sel]:.2f}。",
        "**三級警戒天數是事後標記**：實際預測時無法事先知道會不會再發生類似事件。",
        "**連假預測只用前一年訓練**：每年只有 8～9 個連續假期、1 個春節，樣本很少；颱風等天氣事件無法事先預測；臺中市的最擠日回測沒猜中過。",
    ])

    # ---------------- 附錄 ----------------
    rep.h1("附錄 A：程式檔案與執行順序")
    rep.table(["順序", "程式", "做什麼", "主要輸出"], [
        ["0", "download_tra.py", "從開放平臺 API 查下載網址並下載原始檔", "data/raw/"],
        ["1", "build_tra_daily.py", "四種格式合併、站碼對應、資料檢查", "tra_daily.csv.gz、檢查報告"],
        ["2", "eda_overview.py", "資料總覽圖", "tra_trend.png 等"],
        ["3", "build_holidays.py", "辦公日曆表整理（沿用主題一）", "holidays_daily / monthly.csv"],
        ["4", "build_monthly.py", "加總成一站一個月", "tra_monthly.csv"],
        ["5", "build_features.py", "建模特徵表", "features_taichung.csv、station_profile.csv"],
        ["6", "model_regression.py", "迴歸與基準比較", "regression_*.csv / .png"],
        ["6b", "model_compare.py", "5 種迴歸模型比較（選脊迴歸的依據）", "model_comparison.csv / .png"],
        ["6c", "extra_figures.py", "相關分析（皮爾森 r、R²）、前處理前後（標準化、正規化）、相關係數熱力圖、特徵縮放比較、殘差圖；線性迴歸 vs 脊迴歸係數穩定度", "corr_heatmap、preprocess_steps、scaling_compare、regression_residuals.png；correlation_r_r2、scaling_before_after、ridge_vs_linear_coef.csv"],
        ["7", "model_knn.py", "KNN 旺／平／淡月", "knn_*.csv / .png"],
        ["8", "model_kmeans.py", "k-means 車站分群", "kmeans_*.csv / .png"],
        ["9", "holiday_forecast.py", "連假預測：回測與 116 年春節", "holiday_*.csv / .png"],
        ["10", "make_report.py", "產生本報告", "report/*.docx"],
        ["11", "make_pptx.py", "產生 PPTX 簡報", "slides/*.pptx"],
        ["12", "download_timetable.py", "下載 116 春節前後的臺鐵時刻表", "data/raw/臺鐵時刻表_116春節/"],
        ["13", "app_data.py、make_app.py", "各站春節預測＋時刻表統計，產生小工具網頁", "app/春節疏運小工具.html"],
    ], [1.2, 4.2, 6.6, 4.0], "程式清單", align=["c", "l", "l", "l"])
    rep.p("共用設定（切分年份、疫情期間、特徵欄位、畫圖設定）集中在 common.py。使用套件：pandas、numpy、scikit-learn、matplotlib、xlrd、python-docx。", indent=False)

    rep.h1("附錄 B：資料來源")
    rep.bullets([
        "國營臺灣鐵路公司，臺鐵每日各站點進出站人數，政府資料開放平臺 https://data.gov.tw/dataset/8792 。",
        "國營臺灣鐵路公司，臺鐵車站基本資料集，政府資料開放平臺 https://data.gov.tw/dataset/33425 。",
        "簡報封面標誌：國營臺灣鐵路公司（臺鐵）標誌，權利屬於該公司，本報告只用來標示資料來源與主題。",
        "行政院人事行政總處，政府行政機關辦公日曆表 103～116 年（來源細節見主題一報告與 data/raw/holidays/來源說明.md）；106～116 年 https://data.gov.tw/dataset/14718 。",
        "衛生福利部，全國提升疫情警戒至第三級新聞稿 https://mohw.gov.tw/cp-5016-60820-1.html ；調降至第二級新聞稿 https://mohw.gov.tw/cp-5018-62355-1.html 。",
        "大甲媽祖遶境 2024 年 4 月 5 日起駕、14 日回鑾：中時新聞網 https://www.chinatimes.com/realtimenews/20240328001463-260405 。",
        "白沙屯媽祖進香 2025 年 5 月 1 日出發、5 月 11 日回宮：公視新聞網 https://news.pts.org.tw/article/749042 。",
        "薔琵颱風 2026 年 10 月 23 日臺鐵對號列車全線停駛、多縣市停班停課：中央社 https://www.cna.com.tw/news/ahel/202610220398.aspx 。",
        "國營臺灣鐵路公司，鐵路時刻表（JSON），2026/12/11 下載 https://ods.railway.gov.tw/tra-ods-web/ods/download/dataResource/railway_schedule/JSON/list 。",
        "115 年春節臺鐵加開 271 班（2026/1/9 公布）：工商時報 https://www.ctee.com.tw/news/20260109700885-431401 。",
        "114 年春節臺鐵加開班次（只用於回測，兩個來源不一致）：326 班，新頭殼轉載交通部 https://newtalk.tw/news/view/2025-01-16/953326 ；"
        "302 班，蘋果仁 https://applealmond.com/posts/260279 。",
        "光復站災後進出人次（12 天 35.7 萬）與臺鐵疏運措施：聯合新聞網 https://udn.com/news/story/6656/9034585 ；遠見雜誌 https://www.gvm.com.tw/article/124850 。",
    ])

    rep.page_break()   # 對照表很長，從新的一頁開始，避免表頭和內容分在兩頁
    rep.h1("附錄 C：和課本的對照（F2745 教學投影片）")
    rep.p("左邊是本專題用到的方法，右邊是課本出處；課本沒有教、我們自己多學多做的，標成「（多做的）」並說明為什麼要多做。", indent=False)
    rep.table(["用到的方法", "課本出處／（多做的）", "用在哪裡"], [
        ["KDD 資料採礦步驟", "第 1 章 1-3-1", "整份報告與簡報的順序"],
        ["Web API、開放資料下載、JSON", "第 3 章、第 6 章 6-1", "download_tra.py、download_timetable.py"],
        ["資料清理、存成 CSV／JSON", "第 5 章 5-1、5-2", "3.1、3.2 節"],
        ["Pandas 合併、分組加總、樞紐", "第 8 章", "日資料加總成月資料"],
        ["Matplotlib 折線圖、散佈圖、長條圖", "第 9 章", "第 4 章所有圖"],
        ["相關係數、相關係數熱力圖", "第 13 章 13-1-3", "2.3 節"],
        ["資料標準化（StandardScaler）", "第 13 章 13-2-1（Z 分數見 12-2-2）", "2.4 節；迴歸、KNN、k-means"],
        ["最小最大值縮放（拿來比較）", "第 13 章 13-2-2", "2.4 節圖"],
        ["遺漏值、重複資料", "第 13 章 13-3", "3.2 節（負數改缺值、0 重複）"],
        ["線性複迴歸、訓練／測試資料、MSE、R²", "第 15 章 15-3", "4.2 節"],
        ["殘差圖", "第 15 章 15-3-4", "4.2 節圖"],
        ["KNN 分類、用迴圈選 k、交叉驗證", "第 16 章 16-2", "4.3 節"],
        ["混淆矩陣", "第 16 章", "4.3 節圖"],
        ["k-means 分群", "第 16 章 16-3", "4.4 節"],
        ["脊迴歸（英文 Ridge regression）", "（多做的）上個月和去年同月人數太像，一般線性迴歸係數會亂跳", "4.2 節、連假預測"],
        ["KNN 迴歸、隨機森林、梯度提升", "（多做的）只拿來比較，證明脊迴歸最適合", "3.4 節"],
        ["取 log（對數）", "（多做的）大站小站差上百倍，改看比例", "2.4 節、k-means 特徵"],
        ["依時間切分、時間序列交叉驗證", "（多做的）課本是隨機切、K-fold；時間資料要用過去猜未來", "3.3、3.4 節"],
        ["和「照抄去年」基準比較", "（多做的）贏過最簡單的猜法才算有用", "4.2、4.3、4.5 節"],
        ["MAE、MAPE、macro-F1", "（多做的）比 MSE、正確率更好懂、更公平", "4.2、4.3 節"],
        ["手肘法、輪廓係數", "（多做的）課本直接指定 k，我們用資料決定 k", "4.4 節"],
        ["變異係數", "（多做的）找出平常穩定、偶爾暴增的站", "4.4 節"],
        ["scikit-learn Pipeline", "（多做的）確保縮放只用訓練資料", "2.4 節"],
        ["連假每天預測、116 春節預測", "作業要求的「預測」：延伸到每天、每個連假（課本沒有這個例子）", "4.5 節"],
        ["春節疏運小工具、加開班次粗估、時刻表當時段代理", "作業要求的「應用」：把預測做成實際能用的工具（課本沒有這個例子）", "4.6 節"],
    ], [5.0, 6.6, 4.4], "本專題方法和課本的對照", align=["l", "l", "l"])

    OUT_DIR.mkdir(exist_ok=True)
    doc.save(OUT)
    print(f"已輸出 {OUT.relative_to(PROJECT)}（圖 {rep.fig_no} 張、表 {rep.tab_no} 張）")


if __name__ == "__main__":
    build()
