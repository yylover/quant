# -*- coding: utf-8 -*-
"""把 risk_gate 风险状态机结果导出进 etfquant-web 静态数据。

用法：python scripts/export_risk.py [--only sh.515450]
写入（增量，不重跑策略回测）：
  data/symbols/<code>.json   合并 "risk" 块（当前状态 + 日线序列，供详情页长历史风险图）
  data/tournament_summary.json  每条记录追加 risk_level / bull_level / risk_reason /
                                risk_support / risk_tests / risk_date（供风险监测页与标的池徽章）
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

QUANT_ROOT = Path("/Users/quickyang/Documents/workspace/develop/mycode/quant/etf-quant")
WEB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(QUANT_ROOT))

from etfquant.data.loader import load_daily  # noqa: E402
from etfquant.strategies.risk_gate.core import compute_risk  # noqa: E402
from etfquant.strategies.bottom_hunter.core import compute_bottom  # noqa: E402

DATA = WEB_ROOT / "data"
SYM_DIR = DATA / "symbols"
MAX_DAILY_BARS = 1200  # 导出最近约 5 年日线，覆盖主要风险周期


def build_risk_block(df: pd.DataFrame) -> dict | None:
    """df: load_daily 输出的日线 OHLCV。计算 risk_gate 并组装轻量导出块。"""
    if df is None or len(df) < 120:
        return None
    rk = compute_risk(df)
    # 只取尾部 MAX_DAILY_BARS 根
    rk_tail = rk.tail(MAX_DAILY_BARS)
    ts = [t.strftime("%Y-%m-%d") for t in rk_tail.index]
    close = [round(float(v), 4) for v in rk_tail["close"]]
    support = [None if np.isnan(v) else round(float(v), 4) for v in rk_tail["support"]]
    risk = [int(v) for v in rk_tail["risk_level"]]
    bull = [int(v) for v in rk_tail["bull_level"]]

    # 当前状态：沿当前等级段回溯，找最近一次等级变化与段内最近一次非空 reason
    lvl = int(rk["risk_level"].iloc[-1])
    bl = int(rk["bull_level"].iloc[-1])
    reasons = rk["reason"].tolist()
    levels = rk["risk_level"].tolist()
    dates = [t.strftime("%Y-%m-%d") for t in rk.index]
    since_date = dates[-1]
    cur_reason = reasons[-1]
    for i in range(len(levels) - 1, -1, -1):
        if levels[i] != lvl:
            since_date = dates[i + 1]
            break
        if reasons[i]:
            cur_reason = reasons[i]
    # 等级变化事件（最近 40 条：从后往前找变化点）
    events = []
    for i in range(len(levels) - 1, 0, -1):
        if levels[i] != levels[i - 1]:
            events.append({"date": dates[i], "from": int(levels[i - 1]),
                           "to": int(levels[i]), "reason": reasons[i] or "（等级变化）"})
        if len(events) >= 40:
            break
    cur = {
        "level": lvl, "bull": bl,
        "reason": cur_reason or "—",
        "since": since_date,
        "support": None if np.isnan(rk["support"].iloc[-1]) else round(float(rk["support"].iloc[-1]), 4),
        "tests": int(rk["support_tests"].iloc[-1]),
        "drawdown": round(float(rk["drawdown"].iloc[-1]), 4),
        "date": dates[-1],
    }
    return {"cur": cur, "events": events, "ts": ts, "close": close,
            "support": support, "risk": risk, "bull": bull}


def build_bottom_block(bk: pd.DataFrame) -> dict:
    """bk: compute_bottom 输出表。组装轻量底部机会导出块（时间轴复用 risk 块的 ts）。"""
    # 序列必须与 risk 块同窗（tail MAX_DAILY_BARS），否则与 ts 错位会导致前端 markArea 画错区间
    tail = bk.tail(MAX_DAILY_BARS)
    lvl_list = [int(v) for v in tail["bottom_level"]]
    siglow = [None if np.isnan(v) else round(float(v), 4) for v in tail["sig_low"]]
    levels = bk["bottom_level"].tolist()
    reasons = bk["reason"].tolist()
    dates = [t.strftime("%Y-%m-%d") for t in bk.index]

    cur_lvl = int(bk["bottom_level"].iloc[-1])
    cur_reason = reasons[-1] or "—"
    since = dates[-1]
    for i in range(len(levels) - 1, -1, -1):
        if int(levels[i]) != cur_lvl:
            since = dates[i + 1]
            break
        if reasons[i]:
            cur_reason = reasons[i]
    cur = {
        "level": cur_lvl,
        "reason": cur_reason,
        "since": since,
        "sig_low": None if np.isnan(bk["sig_low"].iloc[-1]) else round(float(bk["sig_low"].iloc[-1]), 4),
        "dd250": round(float(bk["dd250"].iloc[-1]), 4),
        "days_high": None if np.isnan(bk["days_high"].iloc[-1]) else int(bk["days_high"].iloc[-1]),
        "date": dates[-1],
    }
    events = []
    for i in range(len(levels) - 1, 0, -1):
        if int(levels[i]) != int(levels[i - 1]):
            events.append({"date": dates[i], "from": int(levels[i - 1]),
                           "to": int(levels[i]), "reason": reasons[i] or "（等级变化）"})
        if len(events) >= 40:
            break
    return {"cur": cur, "events": events, "level": lvl_list, "sig_low": siglow}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    args = ap.parse_args()

    summary = json.loads((DATA / "tournament_summary.json").read_text(encoding="utf-8"))
    codes = [(s["code"], s.get("name", "")) for s in summary]
    if args.only:
        codes = [c for c in codes if c[0] == args.only]

    by_code = {s["code"]: s for s in summary}
    t0 = time.time()
    ok = 0
    for k, (code, name) in enumerate(codes, 1):
        try:
            df = load_daily(code)
            block = build_risk_block(df)
            if block is None:
                print(f"[{k}/{len(codes)}] {code} {name} 跳过（日线不足）", flush=True)
                continue
            bblock = build_bottom_block(compute_bottom(df))
            block["bottom_level"] = bblock["level"]
            block["bottom_sig_low"] = bblock["sig_low"]
            block["bottom"] = {"cur": bblock["cur"], "events": bblock["events"]}
            # 1) 合并进单标的 JSON
            sym_path = SYM_DIR / f"{code}.json"
            if sym_path.exists():
                doc = json.loads(sym_path.read_text(encoding="utf-8"))
                doc["risk"] = block
                sym_path.write_text(json.dumps(doc, ensure_ascii=False,
                                               separators=(",", ":")), encoding="utf-8")
            # 2) 汇总表追加当前风险字段
            cur = block["cur"]
            bcur = bblock["cur"]
            s = by_code.setdefault(code, {"code": code, "name": name})
            s.update({
                "risk_level": cur["level"], "bull_level": cur["bull"],
                "risk_reason": cur["reason"], "risk_since": cur["since"],
                "risk_support": cur["support"], "risk_tests": cur["tests"],
                "risk_drawdown": cur["drawdown"], "risk_date": cur["date"],
                "bottom_level": bcur["level"], "bottom_reason": bcur["reason"],
                "bottom_since": bcur["since"], "bottom_sig_low": bcur["sig_low"],
                "bottom_date": bcur["date"],
            })
            ok += 1
            lv = cur["level"]
            mark = {0: "🟢", 1: "🟡", 2: "🟠", 3: "🔴"}[lv]
            print(f"[{k}/{len(codes)}] {code} {name} {mark} {lv}级 "
                  f"支撑={cur['support']} 考验={cur['tests']} ({time.time()-t0:.0f}s)", flush=True)
        except Exception as e:
            print(f"[{k}/{len(codes)}] {code} {name} ❌ {e}", flush=True)

    (DATA / "tournament_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    dist = {}
    bdist = {}
    for s in summary:
        lv = s.get("risk_level")
        if lv is not None:
            dist[lv] = dist.get(lv, 0) + 1
        bl = s.get("bottom_level")
        if bl is not None:
            bdist[bl] = bdist.get(bl, 0) + 1
    print(f"\n完成：{ok}/{len(codes)} 标的注入风险+机会块，用时 {time.time()-t0:.0f}s")
    print(f"  当前风险分布：{dict(sorted(dist.items()))}（0安全/1警戒/2危险/3重大风险）")
    print(f"  当前机会分布：{dict(sorted(bdist.items()))}（0无/1观察/2阶段底/3大底）")


if __name__ == "__main__":
    main()
