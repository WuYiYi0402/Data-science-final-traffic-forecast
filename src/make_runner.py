"""
簡報底部的進度角色圖：
  runner_train.png：臺鐵新自強（EMU3000）側面，自己畫的簡化版（白車身、黑車頭）
執行方式：python src/make_runner.py
（電寶 runner_tpc.png 和臺電標誌 tpc_logo.png 是把使用者提供的圖去背、縮小而成，不由程式繪製）
"""
from PIL import Image, ImageDraw

from common import PROJECT

S = 6                                    # 先畫 6 倍大再縮小，邊緣才平滑
W, H = 400, 64                           # 設計稿上的大小（px）
WHITE, BLACK, GREY, GLASS, RED = "#FBFBF9", "#1B1E22", "#8C9196", "#2D3742", "#C8372D"


def main():
    im = Image.new("RGBA", (W * S, H * S)); d = ImageDraw.Draw(im)
    s = lambda *v: [round(a * S) for a in v]
    pts = lambda p: [(round(x * S), round(y * S)) for x, y in p]
    # 車輪與轉向架
    for x in (18, 34, 96, 112, 152, 168, 230, 246, 286, 302, 352, 368):
        d.ellipse(s(x - 6, 50, x + 6, 62), fill="#3A3F45"); d.ellipse(s(x - 2, 54, x + 2, 58), fill=GREY)
    # 兩節車廂
    for x0 in (2, 136):
        d.rounded_rectangle(s(x0, 8, x0 + 129, 54), radius=4 * S, fill=WHITE, outline=BLACK, width=round(1.6 * S))
        d.rectangle(s(x0 + 3, 48, x0 + 126, 52), fill=GREY)
        d.rounded_rectangle(s(x0 + 24, 18, x0 + 105, 32), radius=3 * S, fill=GLASS)          # 車窗帶
        for k in range(1, 5):
            d.rectangle(s(x0 + 24 + k * 16.2 - .8, 18, x0 + 24 + k * 16.2 + .8, 32), fill=WHITE)
        for dx in (8, 111):                                                                 # 車門
            d.rounded_rectangle(s(x0 + dx, 15, x0 + dx + 10, 47), radius=2 * S, outline=GREY, width=S)
            d.rectangle(s(x0 + dx + 3, 19, x0 + dx + 7, 30), fill=GLASS)
        d.rectangle(s(x0 + 45, 4, x0 + 85, 8), fill=GREY)                                    # 車頂設備
    # 車頭：流線型，黑色面罩
    curve = lambda p0, p1, p2, n=30: [((1 - t) ** 2 * p0[0] + 2 * t * (1 - t) * p1[0] + t * t * p2[0],
                                       (1 - t) ** 2 * p0[1] + 2 * t * (1 - t) * p1[1] + t * t * p2[1]) for t in [i / n for i in range(n + 1)]]
    nose = curve((338, 8), (378, 10), (396, 40)) + curve((396, 40), (399, 52), (386, 54))
    body = [(270, 8)] + nose + [(270, 54)]
    d.polygon(pts(body), fill=WHITE)
    d.polygon(pts([(334, 8)] + curve((338, 8), (378, 10), (395, 38)) + curve((395, 38), (366, 38), (334, 8))), fill=BLACK)
    d.polygon(pts([(352, 14), (366, 17), (380, 28), (368, 27)]), fill="#5E7A8C")             # 擋風玻璃反光
    d.line(pts(body + [body[0]]), fill=BLACK, width=round(1.6 * S), joint="curve")
    d.rectangle(s(273, 48, 384, 52), fill=GREY)
    d.rounded_rectangle(s(296, 18, 330, 32), radius=3 * S, fill=GLASS)
    d.rounded_rectangle(s(279, 15, 289, 47), radius=2 * S, outline=GREY, width=S); d.rectangle(s(282, 19, 286, 30), fill=GLASS)
    d.ellipse(s(384, 38, 391, 43), fill="#FFE27A", outline=BLACK, width=S // 2)              # 頭燈
    d.rectangle(s(4, 40, 7, 46), fill=RED)                                                   # 車尾燈
    im.resize((W * 3, H * 3), Image.LANCZOS).save(PROJECT / "slides" / "assets" / "runner_train.png")


if __name__ == "__main__":
    main()
