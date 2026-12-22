"""
臺電原稿（v2.3）只修排版：讀組員原檔，另存「_排版修正」版，原檔不動。
文字和數字都不改，唯一例外：第 5 頁圖說刪掉「repo方法已改為…」這句修改紀錄。
執行方式：python src/fix_power_layout.py（之後再跑 power_slides.py、make_pptx.py）
"""
from pptx import Presentation
from pptx.util import Pt

from common import PROJECT

SRC = PROJECT / "src" / "power-peak-ml-v2.3.pptx"
OUT = PROJECT / "src" / "power-peak-ml-v2.3_排版修正.pptx"
PX = 6350     # 1 個設計像素 = 6350 EMU


def move(sh, x=None, y=None, w=None, h=None):
    for k, v in (("left", x), ("top", y), ("width", w), ("height", h)):
        if v is not None:
            setattr(sh, k, round(v * PX))


def size(sh, pt, para=None):
    for i, p in enumerate(sh.text_frame.paragraphs):
        if para is None or i == para:
            for r in p.runs:
                r.font.size = Pt(pt)


def main():
    prs = Presentation(str(SRC))
    page = lambda n: list(prs.slides[n - 1].shapes)

    # 第 4 頁：左邊三張卡片稍微變矮、往上收，讓「核三 2 號機停機」標籤有自己的位置
    s = page(4)
    for k, ids in enumerate((range(11, 16), range(16, 21), range(21, 26))):
        for i in ids:
            s[i].top -= round(14 * k * PX)
        move(s[list(ids)[0]], h=140)
    move(s[32], x=231, y=697, h=34)                       # 標籤置中對準 2025/5/17 在時間軸上的位置
    move(s[29], x=419, y=731, w=6, h=16)                  # 紅色小刻度，移到最上層才看得到
    s[29]._element.getparent().append(s[29]._element)

    # 第 5 頁：標題框加寬放得下一行；刪掉修改紀錄；右圖放大
    s = page(5)
    move(s[1], w=1172); move(s[2], w=1152); move(s[3], w=1116); size(s[3], 25)
    runs = s[24].text_frame.paragraphs[0].runs
    runs[0].text = "各模型誤差比較（圖 14）"
    for r in runs[1:]:
        r.text = ""
    # 右圖「實際 vs 預測」是重點，放大；左圖的重點上面已有大字，縮小
    move(s[24], x=106, y=474, w=630); move(s[25], x=748, y=474, w=1066)
    move(s[23], x=748, y=546, w=1066, h=1066 * 563 / 2238)
    move(s[22], x=106, y=546 + (1066 * 563 / 2238 - 630 * 654 / 2401) / 2, w=630, h=630 * 654 / 2401)

    # 第 6 頁：第三段內文和上面兩段一樣不用粗體，句號才不會自己掉到下一行
    s = page(6)
    move(s[16], w=612)
    for r in s[16].text_frame.paragraphs[1].runs:
        r.font.bold = False
        r.font.size = Pt(10.8)

    size(page(7)[13], 12.4, para=0)                       # 第 7 頁：小標題縮成一行
    size(page(8)[28], 11.2)                               # 第 8 頁：最後一行縮成一行
    size(page(10)[15], 12); size(page(10)[31], 12)        # 第 10 頁：兩列縮成一行
    prs.save(str(OUT))
    print(f"已輸出 {OUT.relative_to(PROJECT)}")


if __name__ == "__main__":
    main()
