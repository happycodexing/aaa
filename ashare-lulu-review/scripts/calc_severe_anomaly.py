#!/usr/bin/env python3
"""
沪深主板严重异常波动（上涨方向）精确核算工具
依据上交所/深交所《交易规则》：
  1. 连续 10 个交易日内上涨方向价格异常波动达 4 次
     （单次上涨异动：连续 1~3 个交易日内收盘价涨幅累计偏离值 >= +20%）
  2. 连续 10 个交易日内收盘价涨幅累计偏离值 >= +100%
  3. 连续 30 个交易日内收盘价涨幅累计偏离值 >= +200%

输入 CSV 格式（按交易日升序排列，含表头）：
  date,stock_close,index_close
  2026-09-28,10.33,2511.39
  ...

用法示例：
  python3 calc_severe_anomaly.py --csv data.csv
  python3 calc_severe_anomaly.py --csv data.csv --sim-price 29.43
"""

import argparse
import csv
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class DayRow:
    date: str
    stock_close: float
    index_close: float


def load_csv(path: str) -> List[DayRow]:
    rows: List[DayRow] = []
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(
                DayRow(
                    date=r["date"].strip(),
                    stock_close=float(r["stock_close"]),
                    index_close=float(r["index_close"]),
                )
            )
    return rows


def pct_change(curr: float, base: float) -> float:
    return (curr / base - 1.0) * 100.0


def deviation(curr_stock: float, base_stock: float, curr_idx: float, base_idx: float) -> float:
    return pct_change(curr_stock, base_stock) - pct_change(curr_idx, base_idx)


def max_1_to_3_day_deviation(rows: List[DayRow], idx: int) -> float:
    best = float("-inf")
    for k in (1, 2, 3):
        if idx - k >= 0:
            dev = deviation(
                rows[idx].stock_close,
                rows[idx - k].stock_close,
                rows[idx].index_close,
                rows[idx - k].index_close,
            )
            if dev > best:
                best = dev
    return best


def analyze(rows: List[DayRow], sim_price: Optional[float] = None, sim_index: Optional[float] = None) -> None:
    if len(rows) < 2:
        raise ValueError("至少需要 2 个交易日的数据")

    n = len(rows)
    last_idx = n - 1

    print("=== 1. 最近 10 个交易日同向异动（单次 1~3 日偏离 >= +20%，10 日门槛 4 次）===")
    start_10 = max(1, n - 10)
    anomaly_count = 0
    print(f"{'交易日':<12} {'个股收盘':>10} {'基准指数':>10} {'前1-3日最大偏离':>14} {'上涨异动':>8}")
    for i in range(start_10, n):
        max_dev = max_1_to_3_day_deviation(rows, i)
        is_anom = max_dev >= 20.0
        if is_anom:
            anomaly_count += 1
        print(
            f"{rows[i].date:<12} {rows[i].stock_close:>10.2f} {rows[i].index_close:>10.2f} "
            f"{max_dev:>+13.2f}% {'是' if is_anom else '无':>8}"
        )
    print(f"实际收盘 10 日同向异动次数: {anomaly_count} 次 (门槛 4 次 -> {'触发' if anomaly_count >= 4 else '未达到'})")

    if sim_price is not None:
        sim_rows = rows[:-1] + [
            DayRow(
                date=rows[-1].date + "*",
                stock_close=sim_price,
                index_close=sim_index if sim_index is not None else rows[-1].index_close,
            )
        ]
        sim_last_dev = max_1_to_3_day_deviation(sim_rows, last_idx)
        sim_count = anomaly_count - (1 if max_1_to_3_day_deviation(rows, last_idx) >= 20.0 else 0) + (
            1 if sim_last_dev >= 20.0 else 0
        )
        print(
            f"模拟收盘({sim_price:.2f}) 前1-3日最大偏离: {sim_last_dev:+.2f}% | "
            f"10日同向异动: {sim_count} 次 ({'触发' if sim_count >= 4 else '未达到'})"
        )

    for window, threshold in ((10, 100.0), (30, 200.0)):
        print(f"\n=== {window} 日累计涨幅偏离值（门槛 +{threshold:.0f}%）===")
        if n <= window:
            print(f"数据不足：当前仅 {n} 行，需要至少 {window + 1} 行（含基期前一日）。")
            continue
        base = rows[last_idx - window]
        curr = rows[last_idx]
        s_chg = pct_change(curr.stock_close, base.stock_close)
        i_chg = pct_change(curr.index_close, base.index_close)
        dev = s_chg - i_chg
        gap = threshold - dev
        print(
            f"基期 {base.date}: 个股 {base.stock_close:.2f} | 指数 {base.index_close:.2f}\n"
            f"实际 {curr.date}: 个股 {curr.stock_close:.2f} ({s_chg:+.2f}%) | 指数 {curr.index_close:.2f} ({i_chg:+.2f}%) "
            f"-> 偏离值 {dev:+.2f}% (距门槛 {gap:+.2f} pct -> {'触发' if dev >= threshold else '未达到'})"
        )
        if sim_price is not None:
            idx_val = sim_index if sim_index is not None else curr.index_close
            sim_s_chg = pct_change(sim_price, base.stock_close)
            sim_i_chg = pct_change(idx_val, base.index_close)
            sim_dev = sim_s_chg - sim_i_chg
            sim_gap = threshold - sim_dev
            print(
                f"模拟 {curr.date}*: 个股 {sim_price:.2f} ({sim_s_chg:+.2f}%) | 指数 {idx_val:.2f} ({sim_i_chg:+.2f}%) "
                f"-> 偏离值 {sim_dev:+.2f}% (距门槛 {sim_gap:+.2f} pct -> {'触发' if sim_dev >= threshold else '未达到'})"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="沪深主板严重异常波动偏离值核算工具")
    parser.add_argument("--csv", required=True, help="CSV 文件路径 (columns: date,stock_close,index_close)")
    parser.add_argument("--sim-price", type=float, default=None, help="最后一日模拟收盘价（如涨停价）")
    parser.add_argument("--sim-index", type=float, default=None, help="最后一日模拟基准指数收盘点位（默认不变）")
    args = parser.parse_args()
    rows = load_csv(args.csv)
    analyze(rows, sim_price=args.sim_price, sim_index=args.sim_index)


if __name__ == "__main__":
    main()
