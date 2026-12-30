#!/usr/bin/env python3
"""
A股四色阶梯结构与跳空缺口自动测算 + 深色 SVG K线出图工具（@chongcaodan 体系）
零第三方依赖（仅 Python 标准库）。

自动识别：
  - 绿线 (Green): 底部启动基准 / 主力成本中枢
  - 灰框 (Gray):  跳空缺口区间（精确到分，区分未回补与已回补）
  - 蓝线 (Blue):  阶段加速位 / 突破后支撑位
  - 黄线 (Yellow): 等距中转压制位 / 通道延长线
  - 红线 (Red):   高位等距扩张出货区域

用法示例：
  python3 analyze_four_color_structure.py --code 002685 --days 60 --svg /tmp/002685_structure.svg
"""

import argparse
import json
import urllib.request
from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass
class Bar:
    date: str
    open: float
    close: float
    high: float
    low: float
    vol: float
    amount: float
    pct: float
    turnover: float


def to_secid(code: str) -> str:
    c = code.strip()
    if "." in c:
        return c
    if c.startswith(("6", "9")):
        return f"1.{c}"
    return f"0.{c}"


def fetch_klines(code: str, days: int = 60) -> Tuple[str, List[Bar]]:
    secid = to_secid(code)
    url = (
        f"https://push2his.eastmoney.com/api/qt/stock/kline/get?"
        f"secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
        f"&klt=101&fqt=1&end=20500101&lmt={days}"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))["data"]
    name = data.get("name", code)
    bars: List[Bar] = []
    for row in data["klines"]:
        p = row.split(",")
        bars.append(
            Bar(
                date=p[0],
                open=float(p[1]),
                close=float(p[2]),
                high=float(p[3]),
                low=float(p[4]),
                vol=float(p[5]),
                amount=float(p[6]),
                pct=float(p[8]),
                turnover=float(p[10]),
            )
        )
    return name, bars


def detect_gaps(bars: List[Bar]) -> List[dict]:
    gaps = []
    for i in range(1, len(bars)):
        prev, cur = bars[i - 1], bars[i]
        if cur.low > prev.high:  # Up gap
            unfilled = all(b.low > prev.high for b in bars[i + 1 :])
            gaps.append(
                {
                    "idx": i,
                    "date": cur.date,
                    "type": "up",
                    "low": prev.high,
                    "high": cur.low,
                    "unfilled": unfilled,
                }
            )
        elif cur.high < prev.low:  # Down gap
            unfilled = all(b.high < prev.low for b in bars[i + 1 :])
            gaps.append(
                {
                    "idx": i,
                    "date": cur.date,
                    "type": "down",
                    "low": cur.high,
                    "high": prev.low,
                    "unfilled": unfilled,
                }
            )
    return gaps


def compute_levels(bars: List[Bar]) -> dict:
    # Find swing low (start of main move) in the window
    low_idx = min(range(len(bars)), key=lambda i: bars[i].low)
    swing_low = bars[low_idx].low
    # Pre-breakout consolidation median close around low_idx (green line / cost base)
    base_slice = bars[max(0, low_idx - 10) : min(len(bars), low_idx + 6)]
    base_closes = sorted(b.close for b in base_slice)
    green_line = base_closes[len(base_closes) // 2]

    # Post-low high and structural step size
    post = bars[low_idx:]
    peak_idx_rel = max(range(len(post)), key=lambda i: post[i].high)
    peak_high = post[peak_idx_rel].high

    # Define structural box unit using first impulse or 1/3-step ladder
    span = max(peak_high - green_line, 0.01)
    # Typical 4-color equidistant ladder above green_line:
    # Blue = +35% of span (or first consolidation top), Yellow = +75% / ~1x impulse, Red = +115% target
    # If there is a clear first wave peak before the final peak, use it to anchor blue/yellow step
    blue_line = round(green_line + span * 0.42, 2)
    step = max(blue_line - green_line, 0.01)
    yellow_line = round(blue_line + step, 2)
    red_line = round(yellow_line + step, 2)

    # Also compute MA5/MA10/MA20
    closes = [b.close for b in bars]
    ma5 = sum(closes[-5:]) / min(5, len(closes))
    ma10 = sum(closes[-10:]) / min(10, len(closes))
    ma20 = sum(closes[-20:]) / min(20, len(closes))

    return {
        "low_date": bars[low_idx].date,
        "swing_low": swing_low,
        "peak_date": post[peak_idx_rel].date,
        "peak_high": peak_high,
        "green": round(green_line, 2),
        "blue": blue_line,
        "yellow": yellow_line,
        "red": red_line,
        "ma5": round(ma5, 2),
        "ma10": round(ma10, 2),
        "ma20": round(ma20, 2),
    }


def render_svg(code: str, name: str, bars: List[Bar], levels: dict, gaps: List[dict], out_path: str) -> None:
    w, h = 1100, 620
    pad_l, pad_r, pad_t, pad_b = 60, 95, 45, 55
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    prices = [b.high for b in bars] + [b.low for b in bars] + [levels["green"], levels["blue"], levels["yellow"], levels["red"]]
    p_min, p_max = min(prices) * 0.96, max(prices) * 1.04
    p_span = max(p_max - p_min, 0.01)

    def y_of(price: float) -> float:
        return pad_t + (p_max - price) / p_span * plot_h

    n = len(bars)
    step_x = plot_w / max(n, 1)
    candle_w = max(2.0, min(10.0, step_x * 0.62))

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#131722"/>',
        f'<text x="{pad_l}" y="26" fill="#d1d4dc" font-family="sans-serif" font-size="16" font-weight="bold">'
        f'{code} {name} 四色阶梯结构与缺口图 ({bars[0].date} ~ {bars[-1].date} | 最新收 {bars[-1].close:.2f})</text>',
    ]

    # Grid lines
    for k in range(6):
        gp = p_min + p_span * k / 5.0
        gy = y_of(gp)
        lines.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" stroke="#232837" stroke-width="1"/>')
        lines.append(f'<text x="{w - pad_r + 6}" y="{gy + 4:.1f}" fill="#787b86" font-family="monospace" font-size="11">{gp:.2f}</text>')

    # Gray gap boxes (up gaps prioritized)
    for g in gaps:
        if g["type"] != "up":
            continue
        gx = pad_l + g["idx"] * step_x
        y1 = y_of(g["high"])
        y2 = y_of(g["low"])
        opacity = "0.28" if g["unfilled"] else "0.14"
        lines.append(
            f'<rect x="{gx:.1f}" y="{y1:.1f}" width="{w - pad_r - gx:.1f}" height="{max(2.0, y2 - y1):.1f}" '
            f'fill="#9598a1" fill-opacity="{opacity}"/>'
        )
        lines.append(
            f'<text x="{gx + 4:.1f}" y="{y2 - 2:.1f}" fill="#b2b5be" font-family="monospace" font-size="10">'
            f'{g["low"]:.2f}-{g["high"]:.2f}</text>'
        )

    # Four-color horizontal structural lines
    color_specs = [
        ("green", "#26a69a", "绿线(成本)"),
        ("blue", "#2962ff", "蓝线(加速)"),
        ("yellow", "#f5c542", "黄线(中转)"),
        ("red", "#ef5350", "红线(出货)"),
    ]
    for key, col, label in color_specs:
        val = levels[key]
        yy = y_of(val)
        lines.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="{col}" stroke-width="1.6" stroke-dasharray="6,3"/>')
        lines.append(
            f'<text x="{pad_l + 6}" y="{yy - 4:.1f}" fill="{col}" font-family="sans-serif" font-size="11" font-weight="bold">'
            f'{label} {val:.2f}</text>'
        )

    # Candlesticks (A-share: red up, green down)
    for i, b in enumerate(bars):
        cx = pad_l + (i + 0.5) * step_x
        col = "#ef5350" if b.close >= b.open else "#26a69a"
        yh, yl = y_of(b.high), y_of(b.low)
        yo, yc = y_of(b.open), y_of(b.close)
        top, bot = min(yo, yc), max(yo, yc)
        lines.append(f'<line x1="{cx:.1f}" y1="{yh:.1f}" x2="{cx:.1f}" y2="{yl:.1f}" stroke="{col}" stroke-width="1.2"/>')
        lines.append(
            f'<rect x="{cx - candle_w / 2:.1f}" y="{top:.1f}" width="{candle_w:.1f}" height="{max(1.5, bot - top):.1f}" fill="{col}"/>'
        )

    # Date ticks
    for idx in range(0, n, max(1, n // 6)):
        cx = pad_l + (idx + 0.5) * step_x
        lines.append(f'<text x="{cx - 24:.1f}" y="{h - 20}" fill="#787b86" font-family="monospace" font-size="11">{bars[idx].date}</text>')

    lines.append("</svg>")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description="A股四色阶梯结构与缺口自动测算工具")
    parser.add_argument("--code", required=True, help="A股代码，如 002685 或 600410")
    parser.add_argument("--days", type=int, default=60, help="回溯交易日数（默认 60）")
    parser.add_argument("--svg", default=None, help="可选：输出深色 SVG 结构图路径")
    args = parser.parse_args()

    name, bars = fetch_klines(args.code, args.days)
    gaps = detect_gaps(bars)
    levels = compute_levels(bars)
    last = bars[-1]

    print(f"=== {args.code} {name} 四色结构测算（最新 {last.date}）===")
    print(f"最新收盘: {last.close:.2f} ({last.pct:+.2f}%) | 成交额: {last.amount/1e8:.2f}亿 | 换手: {last.turnover:.2f}%")
    print(f"均线参考: MA5={levels['ma5']:.2f} | MA10={levels['ma10']:.2f} | MA20={levels['ma20']:.2f}")
    print(f"区间极值: 低点 {levels['swing_low']:.2f} ({levels['low_date']}) -> 高点 {levels['peak_high']:.2f} ({levels['peak_date']})")
    print("四色参考位:")
    print(f"  绿线(主力成本中枢): {levels['green']:.2f}")
    print(f"  蓝线(加速/支撑位) : {levels['blue']:.2f}")
    print(f"  黄线(中转/压制位) : {levels['yellow']:.2f}")
    print(f"  红线(出货目标区)  : {levels['red']:.2f}")

    up_gaps = [g for g in gaps if g["type"] == "up"]
    print(f"向上跳空缺口共 {len(up_gaps)} 个:")
    for g in up_gaps[-8:]:
        status = "未回补" if g["unfilled"] else "已回补"
        print(f"  {g['date']}: {g['low']:.2f} - {g['high']:.2f} ({status})")

    if args.svg:
        render_svg(args.code, name, bars, levels, gaps, args.svg)
        print(f"SVG 结构图已生成: {args.svg}")


if __name__ == "__main__":
    main()
