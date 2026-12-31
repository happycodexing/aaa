#!/usr/bin/env python3
import json
import os
import urllib.request
from datetime import datetime

BASE_DIR = "/Users/wangnan/workspace/ashare-realtime-monitor"
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)
SNAP_PATH = os.path.join(DATA_DIR, "latest_snapshot.json")
PREV_PATH = os.path.join(DATA_DIR, "prev_snapshot.json")

HOLDINGS = ["603232", "002268", "600410", "002101", "000721"]

THEMES = [
    ("港股·大模型双雄", ["hk00100", "hk02513"]),
    ("第一波·量子网安线", [
        "sh688561", "sh688262", "sh688023", "sz003029", "sh603232", "sz002212",
        "sh688489", "sz300369", "sz300895", "sz300311", "sh688027", "sz300520",
        "sz300250", "sz002439", "sz002104", "sz002268", "sz000555", "sz002583",
        "sh600120", "sz002467", "sh600487", "sz002222", "sz002281", "sz002935"
    ]),
    ("第二波·华为算力", [
        "sz002197", "sz000158", "sz002261", "sh600410", "sz002642", "sh600839",
        "sz000034", "sz002771", "sz002685", "sz000628"
    ]),
    ("第二波·华为国产", [
        "sz000066", "sh600536", "sz300339", "sz301236", "sz003032", "sz000062",
        "sz002456", "sz000586", "sz300184", "sz000536"
    ]),
    ("支线·机器人医药核电消费", [
        "sh603667", "sz301368", "sz301080", "sh688017", "sh601689", "sh688222",
        "sz002050", "sh603009", "sh603127", "sz000573", "sz002101",
        "sh603169", "sz002255", "sz000721"
    ]),
    ("第三波·羊年题材线", [
        "sz002292", "sh603307", "sh600261", "sz300313", "sz300106", "sz002172",
        "sz002910", "sz002570", "sz002696", "sz002969", "sz002242", "sz002724", "sz002086"
    ]),
]

INDICES = ["sh000001", "sz399001", "sz399006"]

def fetch_batch(codes):
    out = {}
    chunk_size = 50
    for i in range(0, len(codes), chunk_size):
        chunk = codes[i:i+chunk_size]
        url = f"http://qt.gtimg.cn/q={','.join(chunk)}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        text = urllib.request.urlopen(req, timeout=10).read().decode("gbk", errors="ignore")
        for line in text.strip().split(";"):
            if "=" not in line:
                continue
            parts = line.split("=")[1].strip('"').split("~")
            if len(parts) < 40:
                continue
            code = parts[2]
            is_hk = line.strip().startswith("v_hk")
            price = float(parts[3]) if parts[3] else 0.0
            prev_c = float(parts[4]) if parts[4] else 0.0
            opn = float(parts[5]) if parts[5] else 0.0
            pct = float(parts[32]) if parts[32] else 0.0
            high = float(parts[33]) if parts[33] else 0.0
            low = float(parts[34]) if parts[34] else 0.0
            amt_raw = float(parts[37]) if parts[37] else 0.0
            amt_yi = (amt_raw / 1e8) if is_hk else (amt_raw / 1e4)
            turn = float(parts[38]) if parts[38] else 0.0
            vol_hand = float(parts[6]) if parts[6] else 0.0
            vwap = (amt_raw * 10000.0) / (vol_hand * 100.0) if (not is_hk and vol_hand > 0) else price
            b1_v = int(float(parts[10])) if parts[10] else 0
            s1_v = int(float(parts[20])) if parts[20] else 0
            # limit up / down check
            limit_up = (not is_hk) and (
                (code.startswith(("688", "30")) and pct >= 19.8) or
                (not code.startswith(("688", "30")) and pct >= 9.85 and s1_v == 0)
            )
            limit_down = (not is_hk) and (
                (code.startswith(("688", "30")) and pct <= -19.8) or
                (not code.startswith(("688", "30")) and pct <= -9.85 and b1_v == 0)
            )
            out[code] = {
                "code": f"{code}.HK" if is_hk else code,
                "raw_code": code,
                "name": parts[1],
                "price": price,
                "prev": prev_c,
                "open": opn,
                "pct": pct,
                "high": high,
                "low": low,
                "vwap": round(vwap, 2),
                "amt_yi": round(amt_yi, 2),
                "turn": turn,
                "b1_v": b1_v,
                "s1_v": s1_v,
                "limit_up": limit_up,
                "limit_down": limit_down,
            }
    return out

def main():
    prev_snap = None
    if os.path.exists(SNAP_PATH):
        with open(SNAP_PATH, "r", encoding="utf-8") as f:
            prev_snap = json.load(f)
        with open(PREV_PATH, "w", encoding="utf-8") as f:
            json.dump(prev_snap, f, ensure_ascii=False, indent=2)

    all_codes = list(INDICES)
    for _, clist in THEMES:
        all_codes.extend(clist)
    data = fetch_batch(list(dict.fromkeys(all_codes)))

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sh = data.get("000001", {})
    sz = data.get("399001", {})
    cyb = data.get("399006", {})
    total_amt = round(sh.get("amt_yi", 0) + sz.get("amt_yi", 0), 1)

    snap = {
        "timestamp": now_str,
        "market": {
            "sh_price": sh.get("price"), "sh_pct": sh.get("pct"),
            "sz_pct": sz.get("pct"), "cyb_pct": cyb.get("pct"),
            "total_amount_yi": total_amt
        },
        "holdings": [data[c] for c in HOLDINGS if c in data],
        "themes": []
    }

    prev_map = {}
    if prev_snap:
        for t in prev_snap.get("themes", []):
            for s in t.get("stocks", []):
                prev_map[s["raw_code"]] = s

    print(f"=== 快照时间: {now_str} ===")
    m_diff = ""
    if prev_snap:
        pm = prev_snap["market"]
        m_diff = f" (较上期 {prev_snap['timestamp'][11:16]}: 上证{sh.get('pct',0)-pm.get('sh_pct',0):+.2f}pct, 两市额+{total_amt-pm.get('total_amount_yi',0):.1f}亿)"
    print(f"大盘: 上证 {sh.get('price')} ({sh.get('pct'):+.2f}%) | 深成 {sz.get('pct'):+.2f}% | 创指 {cyb.get('pct'):+.2f}% | 两市成交 {total_amt}亿{m_diff}")

    print("\n--- 置顶实盘持仓 (5只) ---")
    for h in snap["holdings"]:
        p = prev_map.get(h["raw_code"])
        dp = f" [较上期 {h['pct']-p['pct']:+.2f}pct]" if p else ""
        lu = " [涨停封死]" if h["limit_up"] else (" [跌停]" if h["limit_down"] else "")
        print(f"  {h['name']}({h['code']}): {h['price']:.2f} ({h['pct']:+.2f}%){lu} | 均{h['vwap']:.2f} | 额{h['amt_yi']:.2f}亿 换{h['turn']}% | 买1={h['b1_v']}手 卖1={h['s1_v']}手{dp}")

    for tname, clist in THEMES:
        stocks = [data[c[2:]] for c in clist if c[2:] in data]
        stocks.sort(key=lambda x: x["pct"], reverse=True)
        avg_pct = round(sum(s["pct"] for s in stocks) / len(stocks), 2) if stocks else 0.0
        lu_cnt = sum(1 for s in stocks if s["limit_up"])
        ld_cnt = sum(1 for s in stocks if s["limit_down"])
        snap["themes"].append({
            "name": tname, "avg_pct": avg_pct, "limit_up": lu_cnt, "limit_down": ld_cnt, "stocks": stocks
        })
        print(f"\n【{tname}】均涨 {avg_pct:+.2f}% | 涨停 {lu_cnt} / 跌停 {ld_cnt}")
        # print top 6 + any bottom 2 if notable
        show = stocks[:6]
        for s in stocks[-2:]:
            if s not in show and (s["pct"] <= -3 or s["raw_code"] in HOLDINGS):
                show.append(s)
        for s in show:
            p = prev_map.get(s["raw_code"])
            dp = f"({s['pct']-p['pct']:+.2f})" if p else ""
            tag = "★" if s["limit_up"] else ("▼" if s["limit_down"] else "")
            print(f"  {tag}{s['name']}({s['code']}): {s['price']:.2f} ({s['pct']:+.2f}%){dp} 额{s['amt_yi']:.1f}亿 换{s['turn']}%")

    with open(SNAP_PATH, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
