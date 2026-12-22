"""
步驟 14：把臺鐵專題整理成一包可以獨立繳交的資料夾 繳交_臺鐵車站人數預測與分群/

  01_書面報告：Word 報告
  02_簡報：PPTX（附講稿）＋網頁版 HTML（要和 assets 放在一起）
  03_原始程式碼：程式、原始與整理後資料、圖表、結果表（可以從頭重跑）
  04_應用小工具：春節疏運小工具.html
  說明.txt

每次執行都會先刪掉舊的繳交資料夾再重建，所以要先跑完 make_report.py、make_pptx.py、make_app.py。
執行方式：python src/make_package.py
"""
import shutil

from common import PROJECT

PKG = PROJECT / "繳交_臺鐵車站人數預測與分群"
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", "~$*")   # 不放快取與 Office 暫存檔

NOTE = """資料科學期末報告：臺鐵車站人數預測與分群

01_書面報告：FinalProject＿第六組＿報告書.docx（主題一臺鐵＋主題二臺電，共 14 頁）
02_簡報：
  FinalProject＿第六組＿簡報.pptx：PowerPoint 簡報，可匯入 Canva 編輯，每頁備忘稿附講稿
  臺鐵車站人數預測.html：網頁版簡報，用瀏覽器開啟（要和 assets 資料夾放在一起）；方向鍵換頁
  講稿_8分鐘.md：25 頁的計時講稿（臺鐵、臺電各 4 分鐘以內），以及老師可能會問的問題
03_原始程式碼：Python 程式、原始資料、整理後的資料、所有圖表與結果表；執行方式見 03_原始程式碼/README.md
  ※ 原始資料都在 data/raw/（臺鐵每日各站進出站人數、車站基本資料、辦公日曆表、116 春節時刻表），可從第 0 步重跑
04_應用小工具：春節疏運小工具.html，用瀏覽器直接開啟；看 116 年春節哪幾天要加開班次、臺中各站哪天哪個時段最需要接駁
"""


def main():
    if PKG.exists():
        shutil.rmtree(PKG)
    (PKG / "01_書面報告").mkdir(parents=True)
    # 只放兩個主題合併的最終版；report/ 裡的臺鐵單獨版是舊稿，不放進繳交資料夾
    shutil.copy2(PROJECT / "report" / "FinalProject＿第六組＿報告書.docx", PKG / "01_書面報告")
    shutil.copytree(PROJECT / "slides", PKG / "02_簡報", ignore=SKIP)
    code = PKG / "03_原始程式碼"
    for d in ("src", "data", "outputs", "app", "slides"):
        shutil.copytree(PROJECT / d, code / d, ignore=SKIP)
    for f in ("README.md", "requirements.txt", ".gitignore"):
        shutil.copy2(PROJECT / f, code)
    shutil.copytree(PROJECT / "app", PKG / "04_應用小工具", ignore=SKIP)
    (PKG / "說明.txt").write_text(NOTE, encoding="utf-8")
    n = sum(1 for p in PKG.rglob("*") if p.is_file())
    size = sum(p.stat().st_size for p in PKG.rglob("*") if p.is_file()) / 1e6
    print(f"已輸出 {PKG.relative_to(PROJECT)}（{n} 個檔案，約 {size:.0f} MB）")


if __name__ == "__main__":
    main()
