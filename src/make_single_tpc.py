"""
把組員的 Jupyter 筆記本轉成「一個可以直接執行的 .py」。
分析的程式碼照抄；只有「在筆記本外面跑不動」的地方才改（顯示表格、字型、路徑、關閉圖視窗）。
執行方式：python src/make_single_tpc.py（或直接跑 make_package.py）
"""
import ast, json, shutil, textwrap
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
SRC = PROJ.parent / "臺電尖峰負載＿資料科學期末報告"        # 組員 GitHub（ymhs0208/Taiwan-Next-Day-Peak-Forecast）下載的專案，只讀不改
FP = SRC / "final_project"
OUT = PROJ / "繳交_FinalProject_第六組" / "臺電" / "臺電用電分析"
PY = OUT / "臺電用電分析.py"

HEAD = '''"""
主題二：臺電預測明天的最大用電負載（第六組：章惟善、林冠廷）

由 Jupyter 筆記本「台灣用電尖峰_機器學習期末專題.ipynb」轉成的單一程式檔。
原始資料放在「原始資料」資料夾；執行後會產生整理好的資料 data/ 和 24 張圖 figs/，數字印在畫面上。

執行方式：
  1. 安裝 Python 3.12 以上，再安裝套件：python -m pip install "pandas>=3.0" numpy scikit-learn matplotlib scipy seaborn
  2. python 臺電用電分析.py
"""
import os
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)      # 不管從哪裡執行，都以這個檔案所在的資料夾為準
Path("data").mkdir(exist_ok=True)
Path("figs").mkdir(exist_ok=True)


def display(x):
    """筆記本用 display() 顯示表格；一般 .py 沒有這個功能，改成印在畫面上。"""
    print(x.to_string() if hasattr(x, "to_string") else x)
    print()


# =====================================================================
# 0. 原始資料 raw/ → 整理好的每日資料 data/（原本的 scripts/build_data.py）
# =====================================================================
def build_data():
'''


def swap(s, a, b):
    assert s.count(a) == 1, (a, s.count(a))
    return s.replace(a, b)


def main():
    nb = json.loads((FP / "台灣用電尖峰_機器學習期末專題.ipynb").read_text(encoding="utf-8"))
    build = (FP / "scripts" / "build_data.py").read_text(encoding="utf-8")
    out = [HEAD + textwrap.indent(build.rstrip(), "    ") + "\n\n\nbuild_data()\n"]
    for c in nb["cells"]:
        s = "".join(c["source"]).strip("\n")
        if c["cell_type"] == "markdown":                       # 說明文字 → 註解
            out.append("\n# %% [說明]\n" + "\n".join(("# " + x).rstrip() for x in s.split("\n")) + "\n")
            continue
        last = ast.parse(s).body[-1]                           # 筆記本會自動顯示最後一行的結果，.py 要自己印
        if isinstance(last, ast.Expr) and not (isinstance(last.value, ast.Call) and getattr(last.value.func, "id", "") in ("print", "display", "savefig")):
            b = s.encode("utf-8").split(b"\n")
            i, j = last.lineno - 1, last.end_lineno - 1
            b[j] = b[j][:last.end_col_offset] + b")" + b[j][last.end_col_offset:]
            b[i] = b[i][:last.col_offset] + b"display(" + b[i][last.col_offset:]
            s = b"\n".join(b).decode("utf-8")
        out.append("\n# %% [程式]\n" + s + "\n")
    t = "".join(out)
    t = swap(t, "import matplotlib\nimport matplotlib.pyplot as plt\n",
             'import matplotlib\nmatplotlib.use("Agg")                          # 不開視窗，圖直接存到 figs/\nimport matplotlib.pyplot as plt\n')
    t = swap(t, 'plt.rcParams["font.family"] = ["Noto Sans CJK TC"]\n',
             'from matplotlib import font_manager\n'
             '_has = {f.name for f in font_manager.fontManager.ttflist}   # 選電腦裡有的中文字型（Windows／Mac 都可以）\n'
             '_font = [n for n in ["Noto Sans CJK TC", "Microsoft JhengHei", "PingFang TC", "Heiti TC", "Arial Unicode MS"] if n in _has]\n'
             'if not _font: print("[警告] 找不到中文字型，圖上的中文可能變成方塊")\n'
             'plt.rcParams["font.family"] = (_font[:1] or []) + ["DejaVu Sans"]\n')
    t = swap(t, "from IPython.display import HTML\n", "")
    t = swap(t, 'return HTML(df.to_html(na_rep="—"))', 'return df.to_string(na_rep="—")')
    t = swap(t, 'bbox_inches="tight"); plt.show()', 'bbox_inches="tight"); plt.close("all")')
    assert t.count('RAW = "raw"') == 2
    t = t.replace('RAW = "raw"', 'RAW = "原始資料"').replace("raw/", "原始資料/")
    t = t.replace("台鐵", "臺鐵").replace("台電", "臺電")          # 全專題統一用「臺」
    ast.parse(t)

    if OUT.exists():
        shutil.rmtree(OUT)                                      # 這個資料夾是本程式產生的，每次重做
    OUT.mkdir(parents=True)
    PY.write_text(t, encoding="utf-8")
    shutil.copytree(FP / "raw", OUT / "原始資料", ignore=shutil.ignore_patterns(".DS_Store"))
    for f in ("data/official_2025_aug_nov.csv", "data/official_check.csv", "results/validation.json"):
        (OUT / "原始資料/repo" / f).parent.mkdir(parents=True, exist_ok=True)   # 筆記本第 7 圖要用的 3 個比對檔
        shutil.copy2(SRC / f, OUT / "原始資料/repo" / f)
    print("已輸出", PY, len(t.splitlines()), "行")


if __name__ == "__main__":
    main()
