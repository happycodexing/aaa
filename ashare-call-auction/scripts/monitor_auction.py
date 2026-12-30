#!/usr/bin/env python3
"""
A股集合竞价（9:15–9:25）多节点实时监控与竞昨比量化工具
零第三方依赖（仅 Python 标准库）。

功能：
  1. 自动拉取目标股昨日全天成交额（用于计算“竞昨比 = 竞价成交额 / 昨日全天成交额”）。
  2. 支持 --once 单次实时快照，或 --watch 自动在关键时间节点（9:18:00, 9:19:50, 9:20:30, 9:23:00, 9:24:30, 9:25:15）
     抓取并对比 9:20 前后撤单差、9:20->9:25 曲线斜率与最终竞价定性。

用法示例：
  python3 monitor_auction.py --codes 002685,000045,000158,600410 --once
  python3 monitor_auction.py --codes 002685,000045,000158,600410 --watch
"""

import argparse
import datetime
import json
import time
import urllib.request
from typing import Dict, List


def to_tc_code(code: str) -> str:
    c = code.strip().lower()
    if c.startswith(("sh", "sz")):
        return c
    if c.startswith(("6", "9")):
        return "sh" + c
    return "sz" + c


def to_em_secid(code: str) -> str:
    c = code.strip().lower().replace("sh", "").replace("sz", "")
    if c.startswith(("6", "9")):
        return f"1.{c}"
    return f"0.{c}"


def fetch_prev_day_amounts(codes: List[str]) -> Dict[str, float]:
    """获取各股票最近一个已收盘交易日的全天成交额（单位：万元）。"""
    out: Dict[str, float] = {}
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    now = datetime.datetime.now()
    # 盘前（9:15 之前）腾讯实时接口里的成交额就是上一交易日全天成交额，最快最稳
    pre_snap = fetch_snapshot([to_tc_code(c) for c in codes]) if (now.hour < 9 or (now.hour == 9 and now.minute < 15)) else {}
    for raw in codes:
        tc = to_tc_code(raw)
        if tc in pre_snap and pre_snap[tc]["amt_wan"] > 0:
            out[tc] = pre_snap[tc]["amt_wan"]
            continue
        secid = to_em_secid(raw)
        url = (
            f"https://push2his.eastmoney.com/api/qt/stock/kline/get?"
            f"secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57&klt=101&fqt=0&end=20500101&lmt=5"
        )
        prev_amt = 0.0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                kl = json.loads(resp.read().decode("utf-8"))["data"]["klines"]
            for row in reversed(kl):
                parts = row.split(",")
                if parts[0] < today_str:
                    prev_amt = float(parts[6]) / 1e4  # 万元
                    break
            if prev_amt == 0.0 and kl:
                prev_amt = float(kl[-1].split(",")[6]) / 1e4
        except Exception:
            pass
        out[tc] = prev_amt
    return out


def fetch_snapshot(tc_codes: List[str]) -> Dict[str, dict]:
    url = "https://qt.gtimg.cn/q=" + ",".join(tc_codes)
    text = ""
    for _ in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                text = resp.read().decode("gbk", errors="ignore")
            break
        except Exception:
            time.sleep(0.5)
    if not text:
        return {}
    res: Dict[str, dict] = {}
    for line in text.strip().splitlines():
        if '="' not in line:
            continue
        k, v = line.split('="', 1)
        tc = k.replace("v_", "").strip()
        p = v.rstrip('";').split("~")
        if len(p) < 49:
            continue
        cur = float(p[3] or 0)
        prev = float(p[4] or 0)
        op = float(p[5] or 0)
        b1_p, b1_v = float(p[9] or 0), float(p[10] or 0)
        b2_p, b2_v = float(p[11] or 0), float(p[12] or 0)
        s1_p, s1_v = float(p[19] or 0), float(p[20] or 0)
        s2_p, s2_v = float(p[21] or 0), float(p[22] or 0)
        amt_wan = float(p[37] or 0)
        # During 9:15-9:25, Tencent reports virtual match price in b1_p/s1_p or cur/op
        eff_p = cur if cur > 0 else (op if op > 0 else (b1_p if b1_p > 0 else s1_p))
        eff_pct = ((eff_p / prev) - 1.0) * 100.0 if prev > 0 and eff_p > 0 else float(p[32] or 0)
        # Estimate matched amount during 9:15-9:25 when amt_wan is still 0
        est_match_wan = amt_wan if amt_wan > 0 else (eff_p * min(b1_v, s1_v) * 100 / 1e4 if eff_p > 0 else 0.0)
        res[tc] = {
            "name": p[1],
            "code": p[2],
            "prev": prev,
            "price": eff_p,
            "pct": eff_pct,
            "amt_wan": amt_wan,
            "est_match_wan": est_match_wan,
            "b1_p": b1_p,
            "b1_wan": b1_p * b1_v * 100 / 1e4,
            "b2_wan": (eff_p or b2_p) * b2_v * 100 / 1e4,  # 集合竞价阶段常映射未匹配买量
            "s1_p": s1_p,
            "s1_wan": s1_p * s1_v * 100 / 1e4,
            "s2_wan": (eff_p or s2_p) * s2_v * 100 / 1e4,  # 集合竞价阶段常映射未匹配卖量
            "limit_up": float(p[47] or 0),
            "limit_dn": float(p[48] or 0),
        }
    return res


def print_snapshot(label: str, snap: Dict[str, dict], prev_amts: Dict[str, float]) -> None:
    print(f"\n[{label}]")
    for tc, d in snap.items():
        p_amt = prev_amts.get(tc, 0.0)
        use_amt = d["amt_wan"] if d["amt_wan"] > 0 else d["est_match_wan"]
        ratio = (use_amt / p_amt * 100.0) if p_amt > 0 else 0.0
        print(
            f"  {d['name']}({d['code']}) | 价={d['price']:.2f} ({d['pct']:+.2f}%) "
            f"| 竞价额={use_amt/1e4:.2f}亿 (竞昨比={ratio:.2f}%) "
            f"| 买一={d['b1_p']:.2f}({d['b1_wan']:.0f}万) 卖一={d['s1_p']:.2f}({d['s1_wan']:.0f}万) "
            f"| 买二/未匹买={d['b2_wan']:.0f}万 卖二/未匹卖={d['s2_wan']:.0f}万"
        )


def wait_until(hh: int, mm: int, ss: int) -> bool:
    now = datetime.datetime.now()
    target = now.replace(hour=hh, minute=mm, second=ss, microsecond=0)
    diff = (target - now).total_seconds()
    if diff < -5:
        return False  # Already passed
    if diff > 0:
        time.sleep(diff)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="A股集合竞价多节点监控工具")
    parser.add_argument("--codes", required=True, help="逗号分隔股票代码，如 002685,000045,000158,600410")
    parser.add_argument("--once", action="store_true", help="单次即时快照")
    parser.add_argument("--watch", action="store_true", help="自动在 9:18/9:19:50/9:20:30/9:23/9:24:30/9:25:15 采样对比")
    args = parser.parse_args()

    raw_codes = [c.strip() for c in args.codes.split(",") if c.strip()]
    tc_codes = [to_tc_code(c) for c in raw_codes]
    prev_amts = fetch_prev_day_amounts(raw_codes)

    print("=== 昨日全天成交额基准 ===")
    for tc in tc_codes:
        print(f"  {tc}: 昨全天成交 {prev_amts.get(tc, 0)/1e4:.2f} 亿元")

    if args.once or not args.watch:
        now_lbl = datetime.datetime.now().strftime("%H:%M:%S")
        snap = fetch_snapshot(tc_codes)
        print_snapshot(now_lbl, snap, prev_amts)
        return

    checkpoints = [
        (9, 18, 0, "09:18:00 虚盘基准"),
        (9, 19, 50, "09:19:50 撤单前瞬间"),
        (9, 20, 30, "09:20:30 撤单后真盘"),
        (9, 23, 0, "09:23:00 中段博弈"),
        (9, 24, 30, "09:24:30 尾秒抢筹/砸盘"),
        (9, 25, 15, "09:25:15 最终竞价定格"),
    ]
    history = {}
    for hh, mm, ss, label in checkpoints:
        if wait_until(hh, mm, ss):
            snap = fetch_snapshot(tc_codes)
            history[label] = snap
            print_snapshot(label, snap, prev_amts)

    # Summary diff between 9:19:50 -> 9:20:30 -> 9:25:15
    k_pre = "09:19:50 撤单前瞬间"
    k_post = "09:20:30 撤单后真盘"
    k_end = "09:25:15 最终竞价定格"
    if k_end in history:
        print("\n=== 集合竞价演进汇总 (9:19:50 -> 9:20:30 -> 9:25:15) ===")
        for tc in tc_codes:
            end_d = history[k_end].get(tc)
            if not end_d:
                continue
            pre_pct = history.get(k_pre, {}).get(tc, {}).get("pct")
            post_pct = history.get(k_post, {}).get(tc, {}).get("pct")
            end_pct = end_d["pct"]
            p_amt = prev_amts.get(tc, 0.0)
            ratio = (end_d["amt_wan"] / p_amt * 100.0) if p_amt > 0 else 0.0
            s_pre = f"{pre_pct:+.2f}%" if pre_pct is not None else "N/A"
            s_post = f"{post_pct:+.2f}%" if post_pct is not None else "N/A"
            print(
                f"  {end_d['name']}({end_d['code']}): {s_pre} -> {s_post} -> {end_pct:+.2f}% "
                f"| 终价={end_d['price']:.2f} | 竞价额={end_d['amt_wan']/1e4:.2f}亿 | 竞昨比={ratio:.2f}%"
            )


if __name__ == "__main__":
    main()
