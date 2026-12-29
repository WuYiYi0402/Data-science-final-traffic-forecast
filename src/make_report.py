"""
步驟 8：產生 Word 書面報告 report/臺鐵車站人數預測與分群_期末報告.docx

精簡版（8 頁、不另做封面，方便和主題一合併成一份報告）。版面：全文微軟正黑體、固定行高 18 點、左右對齊；
標題 18／16／14 點、內文 12 點、表格與圖說 10 點；圖片兩張左右並排。章節：
  1. 研究主題　2. 資料集介紹與整理（前處理、標準化與正規化、相關分析 r 與 R²）　3. 研究方法
  4. 結果與視覺化分析（迴歸、KNN、k-means、116 春節預測與應用）　5. 結論與建議　參考資料

表格與內文的模型數字直接讀 outputs/tables 的 CSV、檢查報告與 processed 資料，模型重跑後再執行一次就會更新。
第 4.4 節的活動日期（大甲媽祖遶境、白沙屯媽祖進香、光復災後志工）是查新聞確認後寫進去的，來源列在附錄。

版面小工具（Report 類別）從主題一 make_report.py 複製；論文樣式：黑色標題、淺灰表頭、以條列為主。
執行方式：python src/make_report.py
"""

import re

import numpy as np
import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app_data import build_data   # 應用小工具的資料（各站春節預測＋時刻表）

from common import (COVID_LV3_END, COVID_LV3_START, FIG_DIR, PROCESSED, PROJECT, REG_FEATURES, TABLE_DIR,
                    load_model_table)

OUT_DIR = PROJECT / "report"
OUT = OUT_DIR / "臺鐵車站人數預測與分群_期末報告.docx"

BODY_EA = "微軟正黑體"        # 全文中文字型：微軟正黑體
HEAD_EA = "微軟正黑體"
LATIN = "Microsoft JhengHei"  # 英數字也用微軟正黑體
HEAD_LATIN = "Microsoft JhengHei"
LINE = Pt(18)                 # 固定行高 18 點
GREEN = RGBColor(0x1D, 0x1D, 0x1D)  # 標題用黑色（論文樣式，不用彩色）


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
XTRA_COLOR = RGBColor(0x59, 0x59, 0x59)  # 灰色，不搶眼


def add_rich(paragraph, text, **font):
    """支援 **粗體** 的簡單標記；文字裡的「（多做的）」自動改成橘色粗體。"""
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        for j, piece in enumerate(part.split(XTRA)):
            if j:  # 每個分隔點就是一個「（多做的）」
                r = paragraph.add_run(XTRA)
                set_run_font(r, **{**font, "bold": False, "color": XTRA_COLOR})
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
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY       # 固定行高
        pf.line_spacing = LINE
        pf.space_after = Pt(3)
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY            # 左右對齊
        for name, size, before, after in (("Heading 1", 18, 12, 4), ("Heading 2", 16, 8, 2), ("Heading 3", 14, 6, 2)):
            s = st[name]
            style_font(s, HEAD_EA, HEAD_LATIN, size, bold=True, color=RGBColor(0x1D, 0x1D, 0x1D))
            s.paragraph_format.space_before = Pt(before)
            s.paragraph_format.space_after = Pt(after)
            s.paragraph_format.keep_with_next = True
            s.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            s.paragraph_format.line_spacing = Pt(max(18, size + 4))   # 標題字比 18 大時，行高跟著加，字才不會被切掉
        style_font(st["Caption"], HEAD_EA, HEAD_LATIN, 10, color=RGBColor(0x40, 0x40, 0x40))
        st["Caption"].paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        st["Caption"].paragraph_format.line_spacing = Pt(14)
        st["Caption"].paragraph_format.space_after = Pt(4)
        for name in ("List Bullet", "List Number"):
            style_font(st[name], BODY_EA, LATIN, 12)
            st[name].paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            st[name].paragraph_format.line_spacing = LINE
            st[name].paragraph_format.space_after = Pt(1)
            st[name].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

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
        """條列。numbered=True 時自己寫「1. 2. 3.」，每一組都從 1 開始（Word 內建編號會接續上一組）。"""
        for i, t in enumerate(items, start=1):
            if not numbered:
                add_rich(self.doc.add_paragraph(style="List Bullet"), t)
                continue
            para = self.doc.add_paragraph()
            para.paragraph_format.left_indent = Cm(0.95)          # 和項目符號清單對齊
            para.paragraph_format.first_line_indent = Cm(-0.6)    # 凸排：編號突出，換行後對齊文字
            add_rich(para, f"{i}. " + t)

    def note(self, t):
        """灰色小字補充說明（靠左：裡面常有長網址，左右對齊會把字拉開）。"""
        para = self.doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.LEFT
        para.paragraph_format.line_spacing = Pt(14)
        add_rich(para, t, size=10, color=RGBColor(0x40, 0x40, 0x40))

    # ---------- 圖 ----------
    def fig(self, name, caption, width_cm=15.5):
        self.fig_no += 1
        para = self.doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.keep_with_next = True
        para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE   # 固定行高會把圖切掉
        para.add_run().add_picture(str(FIG_DIR / name), width=Cm(width_cm))
        cap = self.doc.add_paragraph(f"圖 {self.fig_no}　{caption}", style="Caption")
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        return self.fig_no

    def figs(self, items, total_cm=16.0):
        """多張圖左右並排（無框線表格，一格一張圖＋圖說）。items：[(檔名, 圖說), ...]；回傳圖號清單。"""
        t = self.doc.add_table(rows=1, cols=len(items))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        w = total_cm / len(items)
        nos = []
        for i, (name, caption) in enumerate(items):
            self.fig_no += 1
            nos.append(self.fig_no)
            cell = t.cell(0, i)
            cell.width = Cm(w)
            cell.vertical_alignment = 1   # 置中（WD_CELL_VERTICAL_ALIGNMENT.CENTER）
            para = cell.paragraphs[0]
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE   # 放圖的段落不能用固定行高，不然圖會被切掉
            para.paragraph_format.space_after = Pt(2)
            para.add_run().add_picture(str(FIG_DIR / name), width=Cm(w - 0.4))
            cap = cell.add_paragraph(f"圖 {self.fig_no}　{caption}", style="Caption")
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self.doc.add_paragraph().paragraph_format.space_after = Pt(0)
        return nos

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
                para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                para.paragraph_format.line_spacing = Pt(14)
                para.paragraph_format.space_after = Pt(0)
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER if r_i == 0 else amap[align[c_i]]
                if r_i == 0:
                    shade(cell, "EDEDED")
                    run = para.add_run(str(val))
                    set_run_font(run, ea=HEAD_EA, latin=HEAD_LATIN, size=10, bold=True)
                else:
                    add_rich(para, str(val), size=10)
        for row in t.rows[:-1]:          # 表格整個留在同一頁，不要拆成兩半
            for cell in row.cells:
                for para in cell.paragraphs:
                    para.paragraph_format.keep_with_next = True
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
    pct_mae = (1 - ridge['MAE（人/月）'] / base12['MAE（人/月）']) * 100
    n_st = int(km['站數'].sum())
    s25, s26 = hs.loc[(2025, "全國")], hs.loc[(2026, "全國")]
    peak_hit = int(s25["尖峰日猜中"] + s26["尖峰日猜中"]); peak_n = int(s25["尖峰日總數"] + s26["尖峰日總數"])

    # ---------------- 封面（兩個主題共用：題目、組員、分工表） ----------------
    sec = doc.sections[0]
    sec.different_first_page_header_footer = True           # 封面不印頁碼
    foot = sec.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    page_number_field(foot)
    NAVY, GREY = RGBColor(0x1F, 0x3A, 0x5F), RGBColor(0x6B, 0x72, 0x80)

    def cover_line(text, size, bold=False, color=None, before=0, after=0, rule=False, spacing=None):
        """封面一行字；rule=True 時下面加一條細線。"""
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pf = para.paragraph_format
        pf.line_spacing_rule = WD_LINE_SPACING.SINGLE        # 封面大字不能用固定行高，不然會被切掉
        pf.space_before, pf.space_after = Pt(before), Pt(after)
        run = para.add_run(text)
        set_run_font(run, ea=HEAD_EA, latin=HEAD_LATIN, size=size, bold=bold, color=color)
        if spacing:                                          # 字距（像英文標題那樣拉開一點）
            rpr = run._r.get_or_add_rPr(); sp = OxmlElement("w:spacing"); sp.set(qn("w:val"), str(spacing)); rpr.append(sp)
        if rule:
            ppr = para._p.get_or_add_pPr(); bdr = OxmlElement("w:pBdr"); bot = OxmlElement("w:bottom")
            for k, v in (("w:val", "single"), ("w:sz", "12"), ("w:space", "8"), ("w:color", "1F3A5F")):
                bot.set(qn(k), v)
            bdr.append(bot); ppr.append(bdr)
        return para

    def cover_table(header, rows, widths, merge=()):
        """封面用的表：深藍表頭、白字；merge＝[(起列, 迄列, 欄), ...] 要上下合併的格子（列從 0 算、不含表頭）。"""
        t = doc.add_table(rows=1 + len(rows), cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False                                        # 固定欄寬，Word 才不會自己把欄擠窄
        lay = OxmlElement("w:tblLayout"); lay.set(qn("w:type"), "fixed"); t._tbl.tblPr.append(lay)
        for c_i, w in enumerate(widths):
            t.columns[c_i].width = Cm(w)
        for r_i, row in enumerate([header] + rows):
            for c_i, val in enumerate(row):
                cell = t.cell(r_i, c_i)
                cell.width = Cm(widths[c_i])
                cell.vertical_alignment = 1                      # 垂直置中
                para = cell.paragraphs[0]
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                para.paragraph_format.line_spacing = Pt(20)
                para.paragraph_format.space_before = para.paragraph_format.space_after = Pt(2)
                if r_i == 0:
                    shade(cell, "1F3A5F")
                    set_run_font(para.add_run(val), ea=HEAD_EA, latin=HEAD_LATIN, size=11, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
                else:
                    if r_i % 2 == 0:
                        shade(cell, "F2F5F9")                     # 隔列淡底，好對齊
                    muted = "待定" in val or "暫定" in val
                    set_run_font(para.add_run(val), ea=HEAD_EA, latin=HEAD_LATIN, size=11, color=GREY if muted else None)
        for r0, r1, c in merge:                                  # 合併「主題」「主題比例」那兩欄
            top = t.cell(r0 + 1, c)
            keep = top.text
            merged = top.merge(t.cell(r1 + 1, c))
            for para in merged.paragraphs[1:]:                  # 合併後多出來的空段落刪掉
                para._p.getparent().remove(para._p)
            para = merged.paragraphs[0]
            for r in para.runs[1:]:
                r._r.getparent().remove(r._r)
            para.runs[0].text = keep
            shade(merged, "FFFFFF")
        return t

    cover_line("資料科學　期末報告　｜　第六組", 13, color=GREY, before=40, spacing=40)
    cover_line("Final Project", 32, bold=True, color=NAVY, before=6, after=4, rule=True)
    cover_line("主題一", 11, color=GREY, before=30)
    cover_line("臺鐵運輸量預測（116 春節）", 20, bold=True, after=8)
    cover_line("主題二", 11, color=GREY, before=12)
    cover_line("臺電預測明天的最大用電負載", 20, bold=True, after=56)
    # 組員名單＋分工寫在同一張表（主題、主題比例上下合併）
    cover_table(["主題", "比例", "職稱", "姓名", "學號", "個人比例", "負責內容"], [
        ["臺鐵", "50%", "組長", "吳承誼", "1411435015", "30%", "專案製作\n資料整理、模型、分析"],
        ["臺鐵", "50%", "組員", "曾仁宥", "1411435014", "20%", "文件、簡報、數據驗證\n主要上台報告"],
        ["臺電", "50%", "組員", "章惟善", "1411435022", "30%", "專案製作\n資料整理、模型、分析"],
        ["臺電", "50%", "組員", "林冠廷", "1411435033", "20%", "文件、簡報、數據驗證\n主要上台報告"],
    ], [1.6, 1.4, 1.4, 1.9, 2.7, 2.1, 4.9], merge=[(0, 1, 0), (0, 1, 1), (2, 3, 0), (2, 3, 1)])
    cover_line("每個主題各占 50%（30%＋20%），四人合計 100%。", 9.5, color=GREY, before=6)
    rep.page_break()

    # ---------------- 主題一標題 ----------------
    for text, size in (("主題一　臺鐵運輸量預測（116 春節）", 18), ("臺鐵車站人數預測與分群：比較迴歸、KNN 與 k-means", 12)):
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.line_spacing = Pt(max(18, size + 6))
        set_run_font(para.add_run(text), ea=HEAD_EA, latin=HEAD_LATIN, size=size, bold=size > 12)

    # ---------------- 摘要 ----------------
    rep.h1("摘要")
    rep.p(f"本研究整理臺鐵 {d.date.min():%Y}～{d.date.max():%Y} 年每日各站進出站人數（{d.sta_code.nunique()} 站、{len(d):,} 筆），"
          f"以臺中市 23 站為主。**脊迴歸**（多做的）預測下個月進站人數，測試期平均誤差率 **{ridge['MAPE（%）']:.1f}%**，"
          f"優於照抄去年同月的 {base12['MAPE（%）']:.1f}%；**KNN** 旺淡月分類正確率 {knn['正確率']:.0%}，但未贏過「和去年同月同一類」；"
          f"**k-means** 把全國 {n_st} 站分成 {k_sel} 型。延伸預測 116 年春節全國約 **{sp27.loc['全國', '平均法總人次'] / 1e4:.0f} 萬**人次，"
          "並做成疏運小工具。標示「（多做的）」者為課本（F2745）範圍以外的方法。")

    # ---------------- 1. 研究主題 ----------------
    rep.h1("1. 研究主題")
    rep.bullets([
        "**動機**：車站排班、清潔保全與地方接駁，都要事先知道「哪一站、哪個月有多少人」。",
        "**問題**：（1）迴歸：能否用月初前已知的資訊預測臺中各站下個月進站人數？（2）KNN：下個月是旺月、平月或淡月？"
        "（3）k-means：全國車站可分成哪幾型？（4）預測與應用：116 年春節每天多少人、要不要加開、何時要接駁？",
        "**目標**：某站某月的**進站人數**。同月出站和進站幾乎相等，所以**同月出站不可當特徵**（等於偷看答案）。",
    ])

    # ---------------- 2. 資料集介紹與整理 ----------------
    rep.h1("2. 資料集介紹與整理")
    rep.h2("2.1 資料來源與規模")
    rep.bullets([
        f"**臺鐵每日各站點進出站人數**（政府資料開放平臺）：{d.date.min():%Y/%-m/%-d}～{d.date.max():%Y/%-m/%-d}，"
        f"{d.sta_code.nunique()} 站、{len(d):,} 筆；另用車站基本資料（縣市、經緯度）與辦公日曆表（放假天數、春節）。",
        f"**規模**：全國每天平均進站 {wan(nat.loc[2005])}（2005）→ {wan(nat.loc[2019])}（2019）→ {wan(nat.loc[2021])}（2021 疫情）→ "
        f"{wan(nat.loc[2025])}（2025）；臺中站每天約 {st.loc['臺中', '每天平均進站'] / 1e4:.1f} 萬人，臺中港約 {st.loc['臺中港', '每天平均進站']:.0f} 人。",
    ])

    rep.h2("2.2 資料前處理（Preprocessing）")
    rep.table(["步驟", "做了什麼", "處理完變成怎樣"], [
        ["① 合併", "四種格式（欄位名稱、檔案格式不同）依欄位名稱自動合併；原始檔不修改", f"1 張表、{len(d):,} 列（一站一天）"],
        ["② 統一站碼", "舊站碼改用站名對應（台→臺、改名站）；站碼補成 4 碼", f"對不到的只剩 {n_unmatched} 個站名（約 0.6%），現在的車站名單裡沒有"],
        ["③ 清理", "負數改缺值；檢查重複、缺漏與格式交界處", f"{n_neg} 列負數改缺值；重複 0、缺漏 0 天"],
        ["④ 加總成月", "加總成一站一個月；做出上個月、去年同月、放假天數等特徵", f"臺中 18 站 × 155 個月＋5 個新站 × 98 個月＝{len(m):,} 列"],
        ["⑤ 取 log（多做的）", "人數取自然對數，學「比例」關係", "467～91 萬人（差約 2,000 倍）→ 6.1～13.7"],
        ["⑥ 標準化", "Z-score；平均、標準差只用訓練資料算", "訓練資料每個特徵平均 0、標準差 1"],
        ["⑦ 依時間切分（多做的）", "2015～2023 訓練、2024/1～2026/11 測試，不打散", f"訓練 {len(train):,} 列、測試 {len(test):,} 列"],
    ], [3.4, 7.0, 5.6], "資料前處理：做了什麼 → 變成怎樣", align=["l", "l", "l"])

    rep.h2("2.3 特徵縮放：標準化與正規化")
    ba = pd.read_csv(TABLE_DIR / "scaling_before_after.csv")
    sc = R["scale"]
    rep.bullets([
        "**標準化（Standardization，Z-score；課本 13-2-1）**：z ＝（x − 平均）÷ 標準差 → 平均 0、標準差 1。",
        "**正規化（Normalization，Min-Max；課本 13-2-2）**：x′ ＝（x − 最小）÷（最大 − 最小）→ 0～1。",
        "**為什麼縮放**：KNN、k-means 用距離判斷相似，不縮放時數值大的特徵（當月天數 28～31、警戒天數 0～30）會主導距離。",
    ])
    rep.table(["特徵", "原始：平均／標準差", "原始：最小～最大", "標準化後：最小～最大", "正規化後"],
              [[x["特徵"], f"{x['原始 平均']:.2f}／{x['原始 標準差']:.2f}", f"{x['原始 最小']:g}～{x['原始 最大']:g}",
                f"{x['標準化後 最小']:.2f}～{x['標準化後 最大']:.2f}", f"{x['正規化後 最小']:.0f}～{x['正規化後 最大']:.0f}"]
               for _, x in ba.iterrows()],
              [4.4, 3.2, 2.8, 3.4, 2.2], "標準化與正規化前後（訓練資料；標準化後平均 0、標準差 1）", align=["l", "c", "c", "c", "c"])
    rep.bullets([
        "**解讀**：標準化與正規化**只改變刻度、不改變分布形狀**；尺只用訓練資料算，所以測試資料標準化後平均約 "
        f"{ba.iloc[0]['測試資料標準化後 平均']:+.2f}（不是 0），代表沒有偷看測試資料。",
        f"**選標準化**：KNN 模擬考 macro-F1 標準化 **{sc['標準化（StandardScaler）']:.2f}** ＞ 正規化 {sc['最小最大值縮放']:.2f} ＞ 不縮放 {sc['不縮放']:.2f}；"
        "正規化會被疫情、活動月份的極端值拉開。",
    ])

    rep.h2("2.4 相關分析：皮爾森相關係數 r 與決定係數 R²")
    rep.bullets([
        "**r**（課本 13-1）：兩個數一起變的程度（−1～+1），正值為正相關、負值為負相關、接近 0 為無相關；"
        "|r| ≥ 0.7 強、0.4～0.7 中度、0.1～0.4 弱、＜ 0.1 幾乎無相關。**R² ＝ r²**：只靠這個特徵能解釋幾成。",
        "**同站比**（多做的）：每站先減掉自己的平均再算 r，扣掉「大站一直大」的影響。只用訓練資料。",
    ])
    cr = pd.read_csv(TABLE_DIR / "correlation_r_r2.csv").set_index("特徵")
    sgn = lambda v: f"{v:+.2f}".replace("-0.00", "0.00").replace("+0.00", "0.00")   # 避免出現 −0.00
    why = {"上個月進站人數": "人潮有慣性", "去年同月進站人數": "季節規律每年重複", "當月放假天數": "返鄉站多、通勤站少，互相抵銷",
           "當月春節天數": "同上", "當月天數": "每月只差 1～3 天", "當月三級警戒天數": "警戒時不出門；只有 3 個月"}
    rep.table(["特徵", "r", "R²", "判讀", "同站比 r", "原因"],
              [[k, sgn(cr.loc[k, 'r']), f"{cr.loc[k, 'R²']:.2f}", cr.loc[k, "判讀"], sgn(cr.loc[k, '同一站自己比 r']), v]
               for k, v in why.items()],
              [3.6, 1.4, 1.3, 2.4, 1.8, 5.5], "主要特徵和目標（log 當月進站人數）的相關分析", align=["l", "c", "c", "l", "c", "l"])
    n_pre, n_corr = rep.figs([("preprocess_slide.png", "前處理每一步的分布（上個月進站人數）"),
                              ("corr_heatmap.png", "特徵之間的相關係數熱力圖（課本 13-1-3）")])
    rep.bullets([
        f"**上個月、去年同月人數為強正相關**（r ＝ +0.98、+0.96）；同站比仍有 {sgn(cr.loc['上個月進站人數', '同一站自己比 r'])}，不全是大小站造成的假象。",
        "**放假、春節、當月天數幾乎無相關**，但和去年同月一起看，可校正今年與去年日曆的差異。",
        f"**上個月和去年同月彼此 r ＝ 0.96**（圖 {n_corr}），兩者幾乎說同一件事，一般線性迴歸係數會互相拉扯，所以選脊迴歸。",
    ])

    # ---------------- 3. 研究方法 ----------------
    mc = R["cmp"]
    rg_, lr_, kr_ = mc.loc["脊迴歸"], mc.loc["線性迴歸"], mc.loc["KNN 迴歸"]
    rf_, gb_ = mc.loc["隨機森林"], mc.loc["梯度提升"]
    TR, VA = "訓練期 MAPE（%）", "驗證期 MAPE（%）"
    rep.h1("3. 研究方法")
    rep.bullets([
        "**依問題選方法**：猜數字（下個月幾人）→ 脊迴歸；猜類別（旺／平／淡月）→ KNN；沒有答案（車站分幾型）→ k-means。",
        f"**為什麼是脊迴歸**（多做的）：比較 5 種迴歸模型，驗證期誤差率脊迴歸 {rg_[VA]:.1f}% 最低（線性迴歸 {lr_[VA]:.1f}%、KNN 迴歸 {kr_[VA]:.1f}%）；"
        f"隨機森林、梯度提升訓練期 {rf_[TR]:.1f}%、{gb_[TR]:.1f}%，驗證期變成 {rf_[VA]:.1f}%、{gb_[VA]:.1f}%，等於背答案。",
        "**依時間切分、只用過去挑參數**（多做的）：2015～2023 訓練、2024/1～2026/11 測試；alpha、k 用 2019～2023 逐年模擬考挑選，測試期不回頭調整。",
        "**都和最簡單的猜法比**（多做的）：迴歸、KNN、連假都和「照抄去年」比較，沒贏的也照實寫出。",
    ])

    # ---------------- 4. 結果與視覺化分析 ----------------
    rep.h1("4. 結果與視覺化分析")
    rep.h2("4.1 迴歸：預測各站下個月的進站人數")
    rep.table(["方法", "MAE（人/月）", "RMSE（人/月）", "R²", "MAPE"],
              [[i, f"{r['MAE（人/月）']:,.0f}", f"{r['RMSE（人/月）']:,.0f}", f"{r['R²']:.3f}", f"{r['MAPE（%）']:.1f}%"]
               for i, r in reg.iterrows()],
              [5, 2.8, 2.8, 2, 2], "測試期（2024/1～2026/11）臺中 23 站整體誤差", align=["l", "r", "r", "c", "c"])
    n1, n3 = rep.figs([("tra_trend.png", "全國與臺中前 5 大站每天進站人數（灰色為三級警戒）"),
                       ("regression_taichung_station.png", "臺中站：實際 vs 脊迴歸 vs 去年同月")])
    worst = st["模型"].nlargest(3)
    rep.bullets([
        f"**資料總覽**（圖 {n1}）：全國每天約 {nat.loc[2005] / 1e4:.0f} 萬人（2005）成長到 {nat.loc[2019] / 1e4:.0f} 萬人（2019），"
        "2021 年三級警戒掉到 15 萬人以下，2024 年起超過疫情前。",
        f"**整體**：脊迴歸 MAPE **{ridge['MAPE（%）']:.1f}%**（照抄去年 {base12['MAPE（%）']:.1f}%），MAE 少 {pct_mae:.0f}%，{win}/23 站比基準準；"
        "R² 都在 0.98 以上是因為大小站差距大，所以改看 MAE、MAPE。",
        f"**實際 vs 預測**（圖 {n3}）：臺中站 MAPE 從 {st.loc['臺中', '去年同月']:.1f}% 降到 {st.loc['臺中', '模型']:.1f}%；疫後回升時照抄去年會猜太少。",
        "**誤差最大**：" + "、".join(f"{s}（{v:.0f}%）" for s, v in worst.items())
        + "，人少或有地方活動。",
    ])
    rs = R["resid"]
    n4, n_res = rep.figs([("regression_station_mape.png", "臺中各站測試期 MAPE：脊迴歸 vs 去年同月"),
                          ("regression_residuals.png", "殘差圖（課本 15-3-4）：（實際 − 預測）÷ 實際")])
    rep.bullets([
        f"**各站**（圖 {n4}）：人數較多的站誤差大多在 6% 以內，小站百分比容易跳動。",
        f"**殘差**（圖 {n_res}）：平均 {rs.loc['全部', '平均殘差']:+.1f}%，點平均分布在 0 上下、沒有一直猜太多或太少；"
        "最大的 10 筆有 8 筆在海線 4 站的 4、5 月（媽祖遶境），加入活動日期是最值得的改進。",
    ])

    rep.h2("4.2 KNN：預測下個月是旺月、平月還是淡月")
    rep.bullets([
        f"**定義**：rel ＝ 當月每天平均進站 ÷ 該站過去 12 個月平均；分界值只用訓練資料三等分（＜ {cuts[0]:.3f} 淡月、＞ {cuts[1]:.3f} 旺月）。",
        f"**特徵與 k**：月份、天數、放假與春節天數、上個月與去年同月的 rel、警戒天數，先標準化；k ＝ 1～41 用模擬考 macro-F1（多做的）挑出 **k ＝ 5**。",
    ])
    rep.table(["方法", "測試期正確率", "測試期 macro-F1", "驗證期 macro-F1"],
              [[i, f"{r['正確率']:.0%}", "—" if pd.isna(r["macro-F1"]) else f"{r['macro-F1']:.2f}",
                "—" if pd.isna(r["驗證期 macro-F1（2019～2023）"]) else f"{r['驗證期 macro-F1（2019～2023）']:.2f}"]
               for i, r in R["knn"].iterrows()],
              [5.6, 3.2, 3.4, 3.4], "KNN 與基準的比較", align=["l", "c", "c", "c"])

    rep.h2("4.3 k-means：全國車站分群")
    rep.bullets([
        f"**特徵**（2024～2025，{n_st} 站）：每天平均進站（取 log10）、假日比、春節比、每日變異係數，先標準化。",
        f"**選 k**：手肘法與輪廓係數（多做的）；k=2 最高（{sil[2]:.2f}）但只分出大小站，k=4（{sil[4]:.2f}）只略低，依事先訂的規則選 **k ＝ {k_sel}**。",
    ])
    rows = []
    for name in ["大型轉運站", "通勤站", "假日／返鄉站", "活動尖峰站"]:
        r = km.loc[name]
        rows.append([name, f"{int(r['站數'])}", f"{r['每天平均進站中位數']:,.0f}", f"{r['假日比']:.2f}", f"{r['春節比']:.2f}", r["代表車站"]])
    rep.table(["類型", "站數", "每天進站中位數", "假日比", "春節比", "代表車站"], rows,
              [2.8, 1.2, 2.6, 1.6, 1.6, 6.2], "k-means 分群結果", align=["l", "r", "r", "c", "c", "l"])
    nk1, nk2 = rep.figs([("knn_k_selection.png", "KNN 選 k：模擬考 macro-F1（k ＝ 5 最好）"),
                         ("kmeans_k_selection.png", "k-means 選 k：手肘法與輪廓係數")])
    n6, n7 = rep.figs([("knn_confusion.png", "混淆矩陣：KNN（左）與去年同月基準（右）"),
                       ("kmeans_scatter.png", "分群散佈圖：每天進站（對數）× 假日比")])
    rep.bullets([
        f"**KNN**：驗證期優於基準（{knn['驗證期 macro-F1（2019～2023）']:.2f} 對 {knn_b['驗證期 macro-F1（2019～2023）']:.2f}），"
        f"測試期輸給基準（{knn['macro-F1']:.2f} 對 {knn_b['macro-F1']:.2f}）；猜錯的大多只差一級（圖 {n6}）；選 k 見圖 {nk1}、圖 {nk2}。"
        "2024 年後各站回到穩定的季節規律，「去年同月」就是很強的預測。",
        f"**k-means**（圖 {n7}）：通勤站假日比小於 1；假日／返鄉站假日與春節明顯增加；活動尖峰站（白沙屯、光復）的尖峰日和媽祖進香、"
        "災後志工的日期相符（新聞查證）。輪廓係數約 0.3，屬於粗略分類。",
    ])

    # ---------------- 4.4 預測與應用 ----------------
    A = build_data()
    days, meta = A["days"], A["meta"]
    tcx = {x["name"]: x for x in A["stations"]}["臺中"]
    k8 = next(i for i, x in enumerate(days) if x["tag"] == "初三")
    res = tcx["arr"][days[k8]["key"]]["res"]
    top = [h for h in range(24) if res[h] == max(res)]
    spans = []                                        # 連續的小時合併：18、19 點 → 18～20 點
    for h in top:
        if spans and spans[-1][1] == h:
            spans[-1][1] = h + 1
        else:
            spans.append([h, h + 1])
    hrs = "、".join(f"{a}～{b} 點" for a, b in spans)
    E = meta["extra"]
    tot10 = round(E["total"], -1)
    rep.h2("4.4 預測與應用：116 年春節")
    rep.bullets([
        "**連假預測**：每天人數 ÷ 平常水準＝倍數，用前一年的連假訓練脊迴歸；基準為照抄去年同一個連假（春節對齊除夕）。"
        f"回測全國總量誤差 114 年 **{s25['模型平均誤差%']:.1f}%**、115 年（扣掉颱風）**{s26['扣掉颱風']:.1f}%**，最擠那天 {peak_n} 次猜中 {peak_hit} 次。",
        f"**116 年春節**：回測時「脊迴歸與照抄去年取平均」春節每天誤差最小（全國約 8%，全國與臺中市平均 {sp_err['平均法每天誤差%']:.1f}%），預估全國 2/3～2/11 約 "
        f"**{sp27.loc['全國', '平均法總人次'] / 1e4:.0f} 萬**人次，最擠是 **2/8 初三約 {sp27.loc['全國', '平均法尖峰人次'] / 1e4:.0f} 萬**。",
        f"**疏運小工具**：初二～初五比平常多 1～2 成，但已公布時刻表加開 0 班；照 115 年比例粗估**約 {tot10} 班**（回測多估 "
        f"{min(E['backtest_err'])}～{max(E['backtest_err'])}%，只當量級參考）。臺中站初三下車約 {tcx['pred_out'][k8]:,} 人，"
        f"對號列車到站最多在 {hrs}，接駁可對準這些時段（班次是供給，不是人數）。",
    ])
    n11, n12 = rep.figs([("holiday_spring_2027.png", "116 年春節每天進站預測與參考範圍"),
                         ("app_national.png", "疏運小工具：每天預測與加開建議")])

    # ---------------- 5. 結論與建議 ----------------
    rep.h1("5. 結論與建議")
    rep.bullets([
        f"**結論**：脊迴歸比照抄去年準（MAPE {ridge['MAPE（%）']:.1f}% 對 {base12['MAPE（%）']:.1f}%）；KNN 沒贏過去年同月，顯示季節規律很固定；"
        f"車站可分 {k_sel} 型，活動站的尖峰和地方活動相符；116 春節預估約 {sp27.loc['全國', '平均法總人次'] / 1e4:.0f} 萬人次、初三最擠。",
        "**建議**：依預測提早排班；把媽祖遶境等活動日期加入特徵改善海線小站；春節初二～初五加開並對準到站尖峰安排接駁。",
        "**限制**：只有每天每站總數（沒有時段、起訖站），閘門計數不等於旅客數；測試期 35 個月；三級警戒天數是事後標記；連假樣本少、颱風無法預測。",
    ])

    # ---------------- 參考資料 ----------------
    rep.h1("參考資料")
    for t in [
        "國營臺灣鐵路公司：臺鐵每日各站點進出站人數 https://data.gov.tw/dataset/8792 ；車站基本資料 https://data.gov.tw/dataset/33425 ；鐵路時刻表（2026/12/11 下載）。",
        "行政院人事行政總處：政府行政機關辦公日曆表 https://data.gov.tw/dataset/14718 ；衛生福利部三級警戒新聞稿 https://mohw.gov.tw/cp-5016-60820-1.html 。",
        "事件查證：大甲媽祖遶境 https://www.chinatimes.com/realtimenews/20240328001463-260405 ；白沙屯媽祖進香 https://news.pts.org.tw/article/749042 ；"
        "光復災後志工 https://udn.com/news/story/6656/9034585 、https://www.gvm.com.tw/article/124850 ；薔琵颱風 https://www.cna.com.tw/news/ahel/202610220398.aspx 。",
        "加開班次：115 年 271 班 https://www.ctee.com.tw/news/20260109700885-431401 ；114 年 https://newtalk.tw/news/view/2025-01-16/953326 、https://applealmond.com/posts/260279 。"
        "簡報封面標誌為國營臺灣鐵路公司標誌，僅用於標示資料來源與主題。",
        "程式：臺鐵運輸量預測.py（和原始資料放在同一個壓縮檔）；套件 pandas、numpy、scikit-learn、matplotlib、xlrd。",
    ]:
        rep.note(t)

    OUT_DIR.mkdir(exist_ok=True)
    doc.save(OUT)
    print(f"已輸出 {OUT.relative_to(PROJECT)}（圖 {rep.fig_no} 張、表 {rep.tab_no} 張）")

if __name__ == "__main__":
    build()
