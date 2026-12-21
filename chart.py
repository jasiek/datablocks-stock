#!/usr/bin/env python3
"""Build charts and README from data/snapshots.csv.

Outputs:
  charts/focus.png      8-14 TB white-label + recertified SATA, units in stock
                        over time, one panel per capacity, one line per kind.
  charts/all_sata.png   All 3.5" SATA drives, total units in stock by kind.
  README.md             Latest snapshot, per-SKU sell-out table, chart embeds.
  summary.txt           Short plain-text summary for the daily notification.
"""
import csv
import datetime as dt
import os
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "data", "snapshots.csv")
CHARTS = os.path.join(HERE, "charts")

FOCUS_CAPS = (8.0, 10.0, 12.0, 14.0)
FOCUS_KINDS = ("white_label", "recertified")
KIND_LABEL = {"white_label": "White label", "recertified": "Recertified", "new": "New"}
# Fixed categorical order (reference palette, light mode): slot 1 blue, slot 2 orange, slot 3 aqua.
KIND_COLOR = {"white_label": "#257de0", "recertified": "#f47230", "new": "#00b894"}
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"

plt.rcParams.update({
    "font.size": 10, "text.color": INK, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.edgecolor": AXIS,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.axisbelow": True, "figure.facecolor": "#ffffff", "axes.facecolor": "#ffffff",
})


def load():
    rows = list(csv.DictReader(open(CSV_PATH)))
    for r in rows:
        r["ts"] = dt.datetime.fromisoformat(r["snapshot_utc"].replace("Z", "+00:00"))
        r["capacity_tb"] = float(r["capacity_tb"]) if r["capacity_tb"] else None
        r["available"] = r["available"] == "1"
        r["stock_n"] = int(r["stock"]) if r["stock"] not in ("", None) else None
    return rows


def units(r):
    # Unknown count while available (page showed no number) -> treat as 0 for sums, flagged in table.
    return r["stock_n"] if r["stock_n"] is not None else 0


def is_focus(r):
    return r["capacity_tb"] in FOCUS_CAPS and r["kind"] in FOCUS_KINDS


def series(rows, key_fn):
    """{key: [(ts, units)]} summed per snapshot."""
    acc = defaultdict(lambda: defaultdict(int))
    for r in rows:
        k = key_fn(r)
        if k is not None:
            acc[k][r["ts"]] += units(r)
    return {k: sorted(v.items()) for k, v in acc.items()}


XLIM = None


def style_time_axis(ax):
    if XLIM:
        ax.set_xlim(*XLIM)
    loc = mdates.AutoDateLocator(minticks=3, maxticks=7)
    ax.xaxis.set_major_locator(loc)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
    ax.set_ylim(bottom=0)


def draw_lines(ax, data, kinds):
    for k in kinds:
        pts = data.get(k)
        if not pts:
            continue
        xs, ys = zip(*pts)
        ax.step(xs, ys, where="post", color=KIND_COLOR[k], lw=2, label=KIND_LABEL[k])
        ax.plot(xs, ys, "o", color=KIND_COLOR[k], ms=5, mec="#ffffff", mew=1.5)
        # direct label at the last point (<= 4 series); skip zeros so they don't collide
        if ys[-1]:
            ax.annotate(f"{ys[-1]}", (xs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points",
                        va="center", fontsize=9, color=INK)


def focus_chart(rows, stamp):
    fr = [r for r in rows if is_focus(r)]
    fig, axes = plt.subplots(1, len(FOCUS_CAPS), figsize=(13, 3.8), sharey=True)
    for ax, cap in zip(axes, FOCUS_CAPS):
        sub = [r for r in fr if r["capacity_tb"] == cap]
        draw_lines(ax, series(sub, lambda r: r["kind"]), FOCUS_KINDS)
        ax.set_title(f"{cap:g} TB", loc="left", fontsize=11, color=INK)
        style_time_axis(ax)
    axes[0].set_ylabel("Units in stock")
    handles = [plt.Line2D([], [], color=KIND_COLOR[k], lw=2, marker="o", label=KIND_LABEL[k])
               for k in FOCUS_KINDS]
    fig.legend(handles=handles, loc="upper right", frameon=False, ncol=2)
    fig.suptitle("datablocks.dev — 3.5\" SATA 8–14 TB, units in stock (summed across SKUs)",
                 x=0.01, ha="left", fontsize=12)
    fig.text(0.01, 0.01, f"Daily snapshot; last {stamp}. Sold-out SKUs count as 0.",
             fontsize=8, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 0.92))
    fig.savefig(os.path.join(CHARTS, "focus.png"), dpi=140)
    plt.close(fig)


def all_chart(rows, stamp):
    data = series(rows, lambda r: r["kind"])
    kinds = [k for k in ("white_label", "recertified", "new") if k in data]
    fig, ax = plt.subplots(figsize=(10, 4))
    draw_lines(ax, data, kinds)
    style_time_axis(ax)
    ax.set_ylabel("Units in stock")
    ax.legend(frameon=False, loc="upper left")
    ax.set_title("datablocks.dev — all 3.5\" SATA drives, total units in stock", loc="left", fontsize=12)
    fig.text(0.01, 0.01, f"Daily snapshot; last {stamp}.", fontsize=8, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(os.path.join(CHARTS, "all_sata.png"), dpi=140)
    plt.close(fig)


def sku_table(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["handle"]].append(r)
    snaps = sorted({r["ts"] for r in rows})
    last = snaps[-1]
    out = []
    for h, rs in by.items():
        rs.sort(key=lambda r: r["ts"])
        cur = rs[-1]
        if cur["ts"] != last:
            continue  # delisted
        def at_or_before(days):
            target = last - dt.timedelta(days=days)
            prev = [r for r in rs if r["ts"] <= target + dt.timedelta(hours=6)]
            return prev[-1] if prev else None
        d1, d7 = at_or_before(1), at_or_before(7)
        n = cur["stock_n"]
        delta1 = (n - d1["stock_n"]) if (d1 and d1 is not cur and n is not None and d1["stock_n"] is not None) else None
        delta7 = (n - d7["stock_n"]) if (d7 and d7 is not cur and n is not None and d7["stock_n"] is not None) else None
        rate = None
        if d7 and d7 is not cur and delta7 is not None:
            days = (cur["ts"] - d7["ts"]).total_seconds() / 86400
            if days > 0 and delta7 < 0:
                rate = -delta7 / days
        eta = f"~{n / rate:.0f} d" if (rate and n) else ""
        last_in = max((r["ts"] for r in rs if r["available"]), default=None)
        out.append({
            "cap": cur["capacity_tb"], "kind": cur["kind"], "sku": cur["sku"], "price": cur["price_eur"],
            "n": n, "avail": cur["available"], "d1": delta1, "d7": delta7, "eta": eta,
            "last_in": last_in, "focus": is_focus(cur), "handle": h,
        })
    out.sort(key=lambda x: (not x["focus"], x["cap"] or 0, x["kind"], x["sku"]))
    return out, last


def per_gb(x):
    """Price per GB, decimal (1 TB = 1000 GB, as drives are marketed)."""
    try:
        return float(x["price"]) / (x["cap"] * 1000) if x["cap"] else None
    except (TypeError, ValueError):
        return None


def fmt_gb(x):
    v = per_gb(x)
    return "" if v is None else f"€{v:.4f}"


def fmt_d(v):
    return "" if v is None else (f"+{v}" if v > 0 else str(v))


def write_readme(table, last, n_snaps):
    stamp = last.strftime("%Y-%m-%d %H:%M UTC")
    def rows_md(items):
        lines = ["| TB | Kind | SKU | € | €/GB | In stock | Δ 1d | Δ 7d | Sells out in | Last in stock (UTC) |",
                 "|---:|---|---|---:|---:|---:|---:|---:|---|---|"]
        for x in items:
            stock = ("?" if x["n"] is None else str(x["n"])) if x["avail"] else "sold out"
            li = x["last_in"].strftime("%Y-%m-%d") if x["last_in"] else "—"
            lines.append(f"| {x['cap']:g} | {KIND_LABEL[x['kind']]} | "
                         f"[{x['sku']}](https://datablocks.dev/products/{x['handle']}) | {x['price']} | {fmt_gb(x)} | "
                         f"{stock} | {fmt_d(x['d1'])} | {fmt_d(x['d7'])} | {x['eta']} | {li} |")
        return "\n".join(lines)
    focus = [x for x in table if x["focus"]]
    others_in = [x for x in table if not x["focus"] and x["avail"]]
    md = f"""# datablocks.dev 3.5" SATA stock tracker

Daily snapshot of every 3.5" SATA drive in
[datablocks.dev/collections/3-5-inch-hard-drives](https://datablocks.dev/collections/3-5-inch-hard-drives).
Focus: white-label and recertified drives, 8–14 TB. Last snapshot **{stamp}** ({n_snaps} snapshots so far).

![8–14 TB stock](charts/focus.png)

## 8–14 TB white label / recertified

{rows_md(focus)}

![All SATA stock](charts/all_sata.png)

## Other 3.5" SATA drives currently in stock

{rows_md(others_in) if others_in else "_None._"}

Raw data: [`data/snapshots.csv`](data/snapshots.csv) (one row per SKU per snapshot; `stock` is the
unit count shown on the product page, 0 when sold out, blank if the page showed no number).
€/GB is the listed price divided by decimal capacity (1 TB = 1000 GB).
"Sells out in" extrapolates the last 7 days' decline.
"""
    open(os.path.join(HERE, "README.md"), "w").write(md)

    # notification summary
    fin = [x for x in focus if x["avail"]]
    lines = [f"datablocks.dev SATA 3.5\" — {stamp}"]
    if fin:
        lines.append("8–14 TB in stock: " + "; ".join(
            f"{x['cap']:g}TB {KIND_LABEL[x['kind']].lower()} {x['sku']} €{x['price']} ({fmt_gb(x)}/GB): "
            f"{'?' if x['n'] is None else x['n']} units"
            + (f" ({fmt_d(x['d1'])} 1d)" if x['d1'] is not None else "") for x in fin))
    else:
        lines.append("8–14 TB white label/recertified: all sold out.")
    restocked = [x for x in focus if x["d1"] is not None and x["d1"] > 0]
    if restocked:
        lines.append("Restocked since yesterday: " + ", ".join(f"{x['cap']:g}TB {x['sku']} ({fmt_d(x['d1'])})" for x in restocked))
    soldout = [x for x in focus if not x["avail"] and x["last_in"] and (last - x["last_in"]).days <= 1 and x["last_in"] != last]
    if soldout:
        lines.append("Sold out since yesterday: " + ", ".join(f"{x['cap']:g}TB {x['sku']}" for x in soldout))
    tot = sum((x["n"] or 0) for x in table if x["avail"])
    lines.append(f"All SATA 3.5\": {sum(x['avail'] for x in table)} SKUs in stock, {tot} units.")
    open(os.path.join(HERE, "summary.txt"), "w").write("\n".join(lines) + "\n")


def main():
    os.makedirs(CHARTS, exist_ok=True)
    rows = load()
    table, last = sku_table(rows)
    global XLIM
    first = min(r["ts"] for r in rows)
    XLIM = (min(first, last - dt.timedelta(days=7)) - dt.timedelta(hours=12), last + dt.timedelta(days=1))
    stamp = last.strftime("%Y-%m-%d %H:%M UTC")
    focus_chart(rows, stamp)
    all_chart(rows, stamp)
    write_readme(table, last, len({r["ts"] for r in rows}))
    print(open(os.path.join(HERE, "summary.txt")).read())


if __name__ == "__main__":
    main()
