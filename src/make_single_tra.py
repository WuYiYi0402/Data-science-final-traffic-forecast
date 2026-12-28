"""
把臺鐵專題 src/ 裡的分析程式，依執行順序合併成「一個可以直接執行的 .py」。
演算法不改，只做：同名的函式／變數改名（避免互相蓋掉）、import 集中到最上面、路徑改成以這個檔案所在資料夾為準。
不包含：做簡報、報告書的程式，以及下載原始資料的程式（原始資料已附在 data/raw/）。
執行方式：python src/make_single_tra.py（或直接跑 make_package.py）
"""
import ast, io, re, shutil, tokenize
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
OUT = PROJ / "繳交_FinalProject_第六組" / "臺鐵" / "臺鐵運輸量預測"
PY = OUT / "臺鐵運輸量預測.py"

# (原檔名, 這一步的函式名稱, 改名用的後綴, 標題)
MODS = [
    ("common", None, "", "共用設定"),
    ("build_tra_daily", "step01_build_daily", "daily", "步驟 1　前置處理：四種格式的原始檔合併成每日資料"),
    ("build_holidays", "step02_build_holidays", "holi", "步驟 2　前置處理：辦公日曆表 → 假日資料"),
    ("eda_overview", "step03_eda", "eda", "步驟 3　初看資料：總覽圖"),
    ("build_monthly", "step04_build_monthly", "monthly", "步驟 4　前置處理：每日加總成每月"),
    ("build_features", "step05_build_features", "feat", "步驟 5　轉換：建立特徵"),
    ("model_regression", "step06_regression", "reg", "步驟 6　迴歸：預測臺中各站下個月進站人數"),
    ("model_compare", "step07_model_compare", "cmp", "步驟 7　比較 5 種迴歸模型"),
    ("model_knn", "step08_knn", "knn", "步驟 8　KNN：預測旺月／平月／淡月"),
    ("model_kmeans", "step09_kmeans", "km", "步驟 9　k-means：全國車站分群"),
    ("extra_figures", "step10_extra", "extra", "步驟 10　相關分析、特徵縮放、殘差圖"),
    ("holiday_forecast", "step11_holiday", "hf", "步驟 11　應用：連假與 116 年春節預測"),
    ("app_data", None, "app", "步驟 12　應用：春節疏運小工具的資料"),
    ("make_app", "step12_make_app", "web", "步驟 12　應用：產生春節疏運小工具網頁"),
]
NAMES = [m[0] for m in MODS]


def top_names(tree):
    """這支程式最外層定義了哪些名稱。"""
    out = set()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, ast.Assign):
            out |= {x.id for t in n.targets for x in ast.walk(t) if isinstance(x, ast.Name)}
    return out


def rename(src, mp, mods):
    """依對照表改名：跳過「.屬性」和「參數名=」；mods 是整支匯入的模組（mk.XXX → 改名後的 XXX）。"""
    toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    edits, depth = [], 0
    for i, t in enumerate(toks):
        if t.type == tokenize.OP:
            depth += (t.string in "([{") - (t.string in ")]}")
        if t.type != tokenize.NAME or toks[i - 1].string == ".":
            continue
        nxt = toks[i + 1].string
        if t.string in mods and nxt == ".":
            a = toks[i + 2]
            edits.append((t.start, a.end, mods[t.string].get(a.string, a.string)))
        elif t.string in mp and not (depth > 0 and nxt == "=" and toks[i - 1].string in ("(", ",", "\n")):
            edits.append((t.start, t.end, mp[t.string]))
    lines = src.split("\n")
    for (r, c), (r2, c2), new in reversed(edits):
        assert r == r2
        lines[r - 1] = lines[r - 1][:c] + new + lines[r - 1][c2:]
    return "\n".join(lines)


def main():
    src = {m: (PROJ / "src" / f"{m}.py").read_text(encoding="utf-8") for m in NAMES}
    # 路徑：單一檔案放在資料夾最外層；假日程式原本自己定義了一次專案路徑，拿掉、共用同一個
    def swap(m, a, b):
        assert src[m].count(a) == 1, (m, a); src[m] = src[m].replace(a, b)
    swap("common", "PROJECT = Path(__file__).resolve().parents[1]", "PROJECT = Path(__file__).resolve().parent")
    swap("common", 'RAW = PROJECT / "data" / "raw"', 'RAW = PROJECT / "原始資料"')
    swap("build_holidays", 'RAW = PROJECT / "data" / "raw" / "holidays"', 'RAW = PROJECT / "原始資料" / "holidays"')
    swap("build_holidays", "PROJECT = Path(__file__).resolve().parent.parent\n", "")
    swap("common", "共用設定：專案路徑、資料夾位置。其他程式都從這裡 import。", "專案路徑、資料夾位置、圖表樣式與建模設定。")
    swap("common", "# 建模設定（和主題一國道專案同樣的原則）", "# 建模設定")
    swap("build_holidays", "這支程式從主題一（國道）專案複製過來，只把年份延長到 116 年。\n", "")
    for m in NAMES:
        src[m] = re.sub(r"[，；]?同主題一(?=[）)])", "", src[m]).replace("（）", "")

    trees = {m: ast.parse(s) for m, s in src.items()}
    own = {m: (set() if m == "eda_overview" else top_names(t)) for m, t in trees.items()}   # eda 沒有函式，整段會包進一個函式
    count = {}
    for s in own.values():
        for n in s:
            count[n] = count.get(n, 0) + 1
    maps = {}
    for m, step, suf, _ in MODS:
        maps[m] = {n: f"{n}_{suf}" for n in own[m] if count[n] > 1 and suf}
        if step:
            maps[m]["main"] = step
    body, imports = [], set()
    for m, step, suf, title in MODS:
        tree, lines, mp, mods = trees[m], src[m].split("\n"), dict(maps[m]), {}
        drop = set()
        doc = ast.get_docstring(tree)
        drop |= set(range(tree.body[0].lineno, tree.body[0].end_lineno + 1))
        for n in tree.body[1:]:
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                drop |= set(range(n.lineno, n.end_lineno + 1))
                if isinstance(n, ast.ImportFrom) and n.module in NAMES:
                    for a in n.names:
                        new = maps[n.module].get(a.name, a.name)
                        if new != (a.asname or a.name):
                            mp[a.asname or a.name] = new
                elif isinstance(n, ast.Import) and n.names[0].name in NAMES:
                    mods[n.names[0].asname or n.names[0].name] = maps[n.names[0].name]
                else:
                    imports.add(ast.unparse(n))
            elif isinstance(n, ast.If) and "__main__" in ast.unparse(n.test):
                drop |= set(range(n.lineno, n.end_lineno + 1))
        code = "\n".join(l for i, l in enumerate(lines, 1) if i not in drop).strip("\n")
        code = rename(code, mp, mods)
        if m == "eda_overview":
            code = f"def {step}():\n" + "\n".join("    " + l if l.strip() else "" for l in code.split("\n"))
        doc = "\n".join(l for l in doc.split("\n") if "python src/" not in l and "執行方式" not in l).strip()
        head = "# " + "=" * 75 + f"\n# {title}\n# " + "=" * 75 + "\n" + "\n".join(("# " + l).rstrip() for l in doc.split("\n"))
        body.append(head + "\n" + code)
    # import 合併：同一個套件的寫在一起
    frm, plain = {}, set()
    for s in imports:
        k = re.match(r"from (\S+) import (.+)", s)
        if k: frm.setdefault(k[1], set()).update(k[2].split(", "))
        else: plain.add(s)
    plain.discard("import matplotlib.pyplot as plt")
    imp = "\n".join(sorted(plain) + [f"from {k} import {', '.join(sorted(v))}" for k, v in sorted(frm.items())])
    imp += '\nimport matplotlib\nmatplotlib.use("Agg")          # 不開視窗，圖直接存檔\nimport matplotlib.pyplot as plt'
    steps = [(s, t) for _, s, _, t in MODS if s]
    text = ('"""\n主題一：臺鐵運輸量預測（116 春節）（第六組：吳承誼、曾仁宥）\n\n'
            "一次跑完整個專題：原始資料 → 整理 → 迴歸、KNN、k-means → 圖表 → 春節預測。\n"
            "原始資料放在「原始資料」資料夾（只讀不改）；執行後產生 data/processed/（整理後資料）、outputs/（圖和表）、app/（小工具網頁）。\n\n"
            "執行方式：\n  1. 安裝 Python 3.12 以上，再安裝套件：python -m pip install \"pandas>=3.0\" numpy scikit-learn matplotlib \"xlrd>=2.0\"\n  2. python 臺鐵運輸量預測.py\n"
            f'"""\n{imp}\n\n\n' + "\n\n\n".join(body)
            + "\n\n\n# " + "=" * 75 + "\n# 主程式：依順序執行每一步\n# " + "=" * 75 + "\nif __name__ == \"__main__\":\n"
            + "    PROCESSED.mkdir(parents=True, exist_ok=True)\n    for name, step in [\n"
            + "".join(f'        ("{t}", {s}),\n' for s, t in steps)
            + '    ]:\n        print(f"\\n{\'=\' * 20} {name} {\'=\' * 20}", flush=True)\n        step()\n    print("\\n全部完成！圖在 outputs/figures/，表在 outputs/tables/")\n')
    text = text.replace("data/raw/", "原始資料/").replace("台鐵", "臺鐵").replace("台電", "臺電")
    ast.parse(text)
    if OUT.exists():
        shutil.rmtree(OUT)                                      # 這個資料夾是本程式產生的，每次重做
    OUT.mkdir(parents=True)
    PY.write_text(text, encoding="utf-8")
    shutil.copytree(PROJ / "data" / "raw", OUT / "原始資料", ignore=shutil.ignore_patterns(".DS_Store"))
    print("改名：", {m: v for m, v in maps.items() if v})
    print("已輸出", PY, len(text.splitlines()), "行")


if __name__ == "__main__":
    main()
