"""
步驟 7：資料探索圖（報告與簡報用）

畫四張圖：
  1. eda_trend.png        ：每月延車公里趨勢折線（標出訓練／測試分界、三級警戒期間）
  2. eda_year_month.png   ：年 × 月 熱力圖（看季節性與疫情）
  3. eda_correlation.png  ：特徵與目標的相關係數熱力圖（只用訓練資料算）
  4. eda_scaling.png      ：特徵縮放前後對照（StandardScaler 只用訓練資料 fit）

執行方式（在專案資料夾）：
  .venv/bin/python src/eda_plots.py
"""

import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from sklearn.preprocessing import StandardScaler

from common import (PROCESSED, TARGET, FEATURE_COLS, FIG_DIR, COLORS, TEXT, TEXT_2,
                    COVID_LV3_START, COVID_LV3_END, setup_plot)

UNIT = 1e8  # 換成「億車公里」

# 特徵的中文名稱（圖上顯示用）
NAMES = {
    "year": "年", "month": "月", "days_in_month": "當月天數", "holiday_days": "放假天數",
    "has_spring": "含春節", "lag1_vkm": "上個月延車公里", "lag12_vkm": "去年同月延車公里",
    "covid_lv3_days": "三級警戒天數", "covid_lv3_days_lag1": "三級警戒（上個月）",
    "covid_lv3_days_lag12": "三級警戒（去年同月）", TARGET: "★ 當月延車公里",
}


def main():
    plt = setup_plot()
    df = pd.read_csv(PROCESSED / "features.csv")
    df["date"] = pd.to_datetime(df["ym"])
    v = df[TARGET] / UNIT

    # ---------- 圖 1：趨勢折線 ----------
    fig, ax = plt.subplots(figsize=(11, 4.2))
    ax.axvspan(pd.Timestamp("2024-01-01"), df["date"].max() + pd.Timedelta(days=20),
               color=COLORS[1], alpha=0.08, lw=0)
    ax.axvspan(pd.Timestamp(COVID_LV3_START), pd.Timestamp(COVID_LV3_END), color=TEXT_2, alpha=0.15, lw=0)
    ax.plot(df["date"], v, color=COLORS[0], lw=1.6, label="每月延車公里")
    roll = v.rolling(12).mean()  # 只是畫圖用的 12 個月移動平均，看長期趨勢
    ax.plot(df["date"], roll, color=TEXT, lw=1.2, ls="--", label="12 個月移動平均")
    low = df.loc[v.idxmin()]
    ax.annotate(f"三級警戒\n{low['ym']}：{low[TARGET] / UNIT:.1f} 億", (low["date"], low[TARGET] / UNIT),
                xytext=(-95, 0), textcoords="offset points", fontsize=9, color=TEXT_2, va="center",
                arrowprops=dict(arrowstyle="-", color=TEXT_2, lw=0.8))
    ax.text(pd.Timestamp("2024-01-15"), v.min() + 0.3, "測試期\n113～114 年", fontsize=9, color=TEXT_2)
    ax.set_ylabel("延車公里（億車公里）")
    ax.set_title("國道每月延車公里（民國 103～114 年）", loc="left", fontsize=12)
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    fig.savefig(FIG_DIR / "eda_trend.png")
    plt.close(fig)

    # ---------- 圖 2：年 × 月 熱力圖 ----------
    grid = df.pivot(index="roc_year", columns="month", values=TARGET) / UNIT
    cmap = LinearSegmentedColormap.from_list("blue", ["#f4f8fe", "#9dc8f7", "#257de0", "#0e3d7e"])
    fig, ax = plt.subplots(figsize=(9, 5.6))
    im = ax.imshow(grid.values, cmap=cmap, aspect="auto")
    ax.grid(False)
    vmid = (np.nanmax(grid.values) + np.nanmin(grid.values)) / 2
    for i in range(grid.shape[0]):
        for j in range(12):
            val = grid.values[i, j]
            ax.text(j, i, f"{val:.1f}", ha="center", va="center", fontsize=7.5,
                    color="white" if val > vmid + 0.8 else TEXT)
    ax.set_xticks(range(12), [f"{m}月" for m in range(1, 13)])
    ax.set_yticks(range(len(grid)), [f"{y}年" for y in grid.index])
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.set_label("億車公里")
    cb.outline.set_visible(False)
    ax.set_title("年 × 月 延車公里：顏色越深車流越多", loc="left", fontsize=12)
    fig.savefig(FIG_DIR / "eda_year_month.png")
    plt.close(fig)

    # ---------- 圖 3：相關係數熱力圖（只用訓練資料） ----------
    train = df[df["split"] == "train"]
    cols = FEATURE_COLS + [TARGET]
    corr = train[cols].corr()
    # 發散色：藍（負）— 灰（0）— 橘（正）
    div = LinearSegmentedColormap.from_list("div", ["#257de0", "#f2f2f2", "#f47230"])
    fig, ax = plt.subplots(figsize=(8.6, 7.2))
    ax.imshow(corr.values, cmap=div, vmin=-1, vmax=1)
    ax.grid(False)
    for i in range(len(cols)):
        for j in range(len(cols)):
            r = corr.values[i, j]
            ax.text(j, i, f"{r:.2f}", ha="center", va="center", fontsize=7.5,
                    color="white" if abs(r) > 0.7 else TEXT)
    labels = [NAMES[c] for c in cols]
    ax.set_xticks(range(len(cols)), labels, rotation=45, ha="right")
    ax.set_yticks(range(len(cols)), labels)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("相關係數（訓練期 104～112 年；橘＝正相關、藍＝負相關）", loc="left", fontsize=11)
    fig.savefig(FIG_DIR / "eda_correlation.png")
    plt.close(fig)

    # ---------- 圖 4：縮放前後 ----------
    show = ["lag12_vkm", "holiday_days", "days_in_month", "month"]
    raw = train[show]
    scaled = pd.DataFrame(StandardScaler().fit(raw).transform(raw), columns=show)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.6))
    for ax, data, title in ((a1, raw, "縮放前：單位差很多（對數座標）"),
                            (a2, scaled, "StandardScaler 後：平均 0、標準差 1")):
        ax.boxplot([data[c] for c in show], orientation="horizontal", widths=0.5, patch_artist=True,
                   boxprops=dict(facecolor="#d7e8fb", edgecolor=COLORS[0]),
                   medianprops=dict(color=COLORS[0], lw=2),
                   whiskerprops=dict(color=TEXT_2), capprops=dict(color=TEXT_2),
                   flierprops=dict(marker="o", markersize=3, markerfacecolor=TEXT_2, markeredgecolor="none"))
        ax.set_yticks(range(1, len(show) + 1), [NAMES[c] for c in show])
        ax.grid(axis="y", visible=False)
        ax.set_title(title, loc="left", fontsize=11)
    a1.set_xscale("log")
    a2.axvline(0, color=TEXT_2, lw=0.8, ls=":")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "eda_scaling.png")
    plt.close(fig)

    # 印出相關係數，報告用
    print("訓練期各特徵與目標的相關係數：")
    print(corr[TARGET].drop(TARGET).sort_values(key=abs, ascending=False).round(3).to_string())
    print("\n已輸出 outputs/figures/eda_trend.png、eda_year_month.png、eda_correlation.png、eda_scaling.png")


if __name__ == "__main__":
    main()
