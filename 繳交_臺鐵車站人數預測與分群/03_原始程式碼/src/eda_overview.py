"""
步驟 2（初看資料）：畫兩張總覽圖，看這份資料能回答什麼問題

  1. tra_trend.png：全國與臺中主要車站，每月「平均每天進站人數」的長期趨勢（2005/1～2026/11）
  2. tra_taichung_weekend.png：臺中市各站「假日 ÷ 平日」進站人數比 vs. 每天平均進站人數（2024～2025）
     比值 > 1 → 假日人比較多（觀光型）；比值 < 1 → 平日人比較多（通勤型）。之後 k-means 分群的雛形。
2026/12 只有 1 天資料，畫月資料時排除。

執行方式：python src/eda_overview.py
"""
import pandas as pd

from common import COLORS, FIG_DIR, PROCESSED, TEXT_2, setup_plot

plt = setup_plot()
d = pd.read_csv(PROCESSED / "tra_daily.csv.gz", parse_dates=["date"], dtype={"sta_code": str})
d = d[d.date < "2026-12-01"]  # 最後一個月不完整

# ---------- 1. 長期趨勢 ----------
month = d.date.dt.to_period("M")
nat = d.groupby(month).entries.sum() / d.groupby(month).date.nunique() / 1e4          # 全國：每天平均（萬人）
tc = d[d.county == "臺中市"]
top = tc.groupby("sta_name").entries.sum().nlargest(5).index.tolist()                  # 臺中進站最多的 5 站
tcm = tc[tc.sta_name.isin(top)]
tcm = tcm.groupby([tcm.date.dt.to_period("M"), "sta_name"]).entries.mean().unstack()[top] / 1e3  # 每天平均（千人）

fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True, gridspec_kw={"height_ratios": [1, 1.3]})
x = nat.index.to_timestamp()
a1.plot(x, nat.values, color=COLORS[0])
a1.set_title("全國臺鐵：每月平均每天進站人數（萬人）", loc="left")
a1.axvspan(pd.Timestamp("2021-05-19"), pd.Timestamp("2021-07-26"), color="#cccccc", alpha=.6)
a1.annotate("三級警戒\n2021/5/19～7/26", (pd.Timestamp("2021-06-20"), nat.loc["2021-06"]), xytext=(15, -5),
            textcoords="offset points", fontsize=9, color=TEXT_2)
for i, s in enumerate(top):
    a2.plot(tcm.index.to_timestamp(), tcm[s].values, color=COLORS[i], lw=1.6, label=s)
a2.axvspan(pd.Timestamp("2021-05-19"), pd.Timestamp("2021-07-26"), color="#cccccc", alpha=.6)
a2.set_title("臺中市進站人數前 5 名車站：每天平均進站（千人）", loc="left")
a2.legend(ncol=5, frameon=False, loc="upper left")
fig.savefig(FIG_DIR / "tra_trend.png")
plt.close(fig)

# ---------- 2. 臺中各站：假日 ÷ 平日 ----------
r = tc[(tc.date >= "2024-01-01") & (tc.date < "2026-01-01")].copy()
r["假日"] = r.date.dt.day_of_week >= 5          # 先用週六日當假日（之後會換成人事總處的放假日）
g = r.groupby(["sta_name", "假日"]).entries.mean().unstack()
g.columns = ["平日", "假日"]
g["比值"] = g["假日"] / g["平日"]
g["每天平均"] = r.groupby("sta_name").entries.mean()
fig, ax = plt.subplots(figsize=(9, 6))
ax.scatter(g["每天平均"], g["比值"], s=40, color=COLORS[0], edgecolor="white", linewidth=1.5, zorder=3)
for name, row in g.iterrows():
    ax.annotate(name, (row["每天平均"], row["比值"]), xytext=(5, 3), textcoords="offset points", fontsize=9)
ax.axhline(1, color=TEXT_2, lw=1, ls="--")
ax.set_xscale("log")
ax.set_xlabel("每天平均進站人數（對數刻度）")
ax.set_ylabel("週末 ÷ 平日 進站人數")
ax.set_title("臺中市 23 站（2024～2025）：虛線以上＝週末人比較多", loc="left")
fig.savefig(FIG_DIR / "tra_taichung_weekend.png")
plt.close(fig)
print(g.sort_values("比值").round(2).to_string())

# ---------- 3. 為什麼要取 log：臺中各站每月進站人數（訓練期 2015～2023） ----------
mm = tc[(tc.date >= "2015-01-01") & (tc.date < "2024-01-01")]
mm = mm.groupby([mm.date.dt.to_period("M"), "sta_name"]).entries.sum().reset_index()
order = mm.groupby("sta_name").entries.median().sort_values().index.tolist()
data = [mm[mm.sta_name == s].entries.values for s in order]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 6.2), sharey=True)
for ax, logx, title in ((a1, False, "原始人數：臺中站一枝獨秀，其他站擠在左邊"),
                        (a2, True, "取 log 之後：大站小站都看得清楚")):
    ax.boxplot(data, orientation="horizontal", widths=.6, showfliers=False, patch_artist=True,
               boxprops=dict(facecolor=COLORS[0], edgecolor=COLORS[0], alpha=.35),
               medianprops=dict(color=COLORS[0], lw=2), whiskerprops=dict(color=TEXT_2), capprops=dict(color=TEXT_2))
    ax.set_yticks(range(1, len(order) + 1), order)
    ax.set_title(title, loc="left", fontsize=12)
    if logx:
        ax.set_xscale("log")
        ax.set_xlabel("每月進站人數（對數刻度）")
    else:
        ax.set_xlabel("每月進站人數（萬人）")
        ax.xaxis.set_major_formatter(lambda v, _: f"{v / 1e4:.0f}")
    ax.grid(axis="y", visible=False)
fig.savefig(FIG_DIR / "eda_log.png")
plt.close(fig)

# ---------- 4. 有地方活動的車站（大甲、白沙屯、光復）：每天進出站人數（2024～2025），標上新聞查證過的事件 ----------
dd = d[(d.date >= "2024-01-01") & (d.date < "2026-01-01")]
events = [("大甲", [("2024-04-05", "大甲媽祖遶境起駕\n2024/4/5"), ("2025-04-04", "遶境起駕\n2025/4/4")]),
          ("白沙屯", [("2024-03-17", "白沙屯媽祖進香\n2024/3"), ("2025-05-01", "進香出發\n2025/5/1")]),
          ("光復", [("2025-09-28", "花蓮堰塞湖災後\n志工湧入 2025/9 底")])]
fig, axes = plt.subplots(3, 1, figsize=(12, 7.4), sharex=True)
for ax, (name, evs) in zip(axes, events):
    g = dd[dd.sta_name == name].set_index("date")
    tot = (g.entries + g.exits) / 1e4
    ax.plot(tot.index, tot.values, color=COLORS[0], lw=1)
    med = tot.median()
    ax.axhline(med, color=TEXT_2, lw=1, ls="--")
    for day, label in evs:
        y = tot.loc[pd.Timestamp(day) - pd.Timedelta(days=3):pd.Timestamp(day) + pd.Timedelta(days=3)].max()
        ax.annotate(label, (pd.Timestamp(day), y), xytext=(14, -6), textcoords="offset points", fontsize=10,
                    va="top", color="#191919")
    ax.set_title(f"{name}站：每天進＋出站（萬人次）　平常約 {med * 1e4:,.0f} 人次（虛線）", loc="left", fontsize=12)
    ax.set_ylim(0, tot.max() * 1.15)
fig.tight_layout()
fig.savefig(FIG_DIR / "event_peaks.png")
plt.close(fig)
