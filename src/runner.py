"""
簡報底部的進度條：主題一是臺鐵新自強，主題二換成電寶；依「該主題的第幾頁」往右前進。
換頁時都會從上一頁的位置跑過來：火車平順滑過來，電寶用小跳步跑過來（圖是使用者提供的原圖，只移動、不改圖）。
PPTX（make_pptx.py）和網頁版（power_slides.py）共用同一組位置。
"""
from talk_script import SCRIPT, TPC_START

TOTAL = len(SCRIPT)
TRAIN = {"img": "runner_train.png", "w": 400, "h": 64, "name": "臺鐵新自強", "hops": 0, "bar": "F2B705", "bg": "D9D5CB"}
TPC = {"img": "runner_tpc.png", "w": 65, "h": 88, "name": "電寶", "hops": 4, "bar": "F59E0B", "bg": "C5D8D1"}
BAR_Y, BAR_H, MARGIN = 1070, 10, 24
RUN_MS, HOP = 1200, 12                                            # 跑過來的時間（毫秒）、每一步跳多高（px）


def motion_path(r):
    """PowerPoint 的移動路徑：火車走直線；電寶分成幾個小拋物線，看起來像一步一步跑。"""
    x0, n = r["dx"] / 1920, r["hops"]
    if not n:
        return f"M {x0:.5f} 0 L 0 0"
    up = -HOP * 4 / 3 / 1080                                      # 控制點要比最高點再高 1/3，曲線頂點才會剛好是 HOP
    d, path = -x0 / n, f"M {x0:.5f} 0"
    for i in range(n):
        a = x0 + d * i
        path += f" C {a + d / 3:.5f} {up:.5f} {a + d * 2 / 3:.5f} {up:.5f} {a + d:.5f} 0"
    return path


def place(page):
    """回傳這一頁的角色、位置和上一頁的位置（設計稿 px）。"""
    tra = page < TPC_START
    r = TRAIN if tra else TPC
    lo, hi = (1, TPC_START - 1) if tra else (TPC_START, TOTAL)
    span = 1920 - 2 * MARGIN - r["w"]
    at = lambda p: MARGIN + span * (p - lo) / (hi - lo)
    x = at(page)
    prev = at(page - 1) if page > lo else -r["w"] - 10          # 主題第一頁：從畫面左邊跑進來
    bottom = 1012 if page == 1 else 1048 if tra else 1070         # 封面的鐵軌比較高；電寶站在進度條上
    return {**r, "x": x, "y": bottom - r["h"], "dx": prev - x, "fill": x + r["w"] / 2 if page < hi else 1920}
