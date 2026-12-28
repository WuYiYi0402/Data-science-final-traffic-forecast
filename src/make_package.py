"""
步驟 14：整理繳交資料夾 繳交_FinalProject_第六組/

  臺鐵/臺鐵運輸量預測/（可執行的 .py ＋ 原始資料）、臺鐵/臺鐵運輸量預測.zip（同樣內容的壓縮檔）
  臺電/臺電用電分析/（可執行的 .py ＋ 原始資料）、臺電/臺電用電分析.zip
  FinalProject_第六組_簡報.pptx
  FinalProject_第六組_報告書.docx

兩支 .py 由 make_single_tra.py（合併臺鐵程式）和 make_single_tpc.py（轉換組員的 Jupyter 筆記本）產生。
每次執行都會重做整個資料夾，所以要先跑完 make_pptx.py。
執行方式：python src/make_package.py
"""
import shutil
import zipfile

import make_single_tpc
import make_single_tra
from common import PROJECT

PKG = PROJECT / "繳交_FinalProject_第六組"


def zip_folder(folder):
    """把整個資料夾壓成同名的 zip（不放 Mac 的隱藏檔）。"""
    z = folder.parent / f"{folder.name}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for p in sorted(folder.rglob("*")):
            if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts:
                f.write(p, p.relative_to(folder.parent))
    print(f"已輸出 {z.relative_to(PROJECT)}（{z.stat().st_size / 1e6:.1f} MB）")


def main():
    if PKG.exists():
        shutil.rmtree(PKG)
    PKG.mkdir()
    for m in (make_single_tra, make_single_tpc):
        m.main()
        zip_folder(m.OUT)
    shutil.copy2(PROJECT / "slides" / "FinalProject_第六組_簡報.pptx", PKG)
    shutil.copy2(PROJECT / "report" / "FinalProject_第六組_報告書.docx", PKG)


if __name__ == "__main__":
    main()
