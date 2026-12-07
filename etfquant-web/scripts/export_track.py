#!/usr/bin/env python3
"""回本跟踪导出：positions.json + tournament_summary + symbol 日线 → data/track.json

每只持仓产出：最新价 / 成本 / 盈亏 / 回本所需涨幅 / risk_gate 等级 / bottom_hunter
等级与 sig_low / 接回计划（数据驱动，不主观荐股）。成本留 null 时跳过盈亏计算。
用法：python3 scripts/export_track.py
"""
import json
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent
DATA = WEB / "data"
POS_FILE = WEB / "positions.json"

RISK_NAMES = {0: "安全", 1: "警戒", 2: "危险", 3: "重大风险"}
BOTTOM_NAMES = {0: "无信号", 1: "L1 观察", 2: "L2 阶段底", 3: "L3 大级别底"}


def load_json(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def build_plan(risk: int, bottom: int, sig_low, support) -> dict:
    """接回计划：完全由 risk_gate/bottom_hunter 状态驱动。"""
    if risk >= 3:
        return {"action": "禁止接回", "level": "bad",
                "detail": "risk_gate 破位级风险（3级）：趋势破坏未修复，任何接回都是接飞刀，等降级到 ≤2 且底部信号出现"}
    if bottom >= 3:
        return {"action": "L3 大级别底：可分 3 批接回（每批 1/3）", "level": "good",
                "detail": f"数月级别底部信号已确认；止损纪律：收盘跌破信号窗低点 {sig_low} 全部退出"}
    if bottom >= 2:
        return {"action": "L2 阶段底：可分 2 批试探（每批 1/4 仓）", "level": "good",
                "detail": f"放量反转已确认，小仓试错；止损=信号窗低点 {sig_low}，跌破即止损不抗单"}
    if bottom >= 1:
        return {"action": "等 L2 确认再接", "level": "wait",
                "detail": "底部观察中（跌够但未反转确认），不抢跑；出现放量反转升级 L2 后按试探计划执行"}
    if risk >= 2:
        return {"action": "不接，等机会", "level": "bad",
                "detail": "风险区（≥2级）且无底部信号：空仓等待是仓位，硬接是送钱"}
    return {"action": "观望", "level": "wait",
            "detail": "风险可控但无机会证据：等 bottom_hunter ≥L1 观察或 ≥L2 试探"}


def main() -> int:
    cfg = load_json(POS_FILE, {})
    positions = cfg.get("positions", [])
    if not positions:
        print("positions.json 无持仓", file=sys.stderr)
        return 1
    summary = load_json(DATA / "tournament_summary.json", [])
    by_code = {r.get("code"): r for r in summary}

    rows, missing = [], []
    for p in positions:
        code = p["code"]
        info = by_code.get(code)
        sym = load_json(DATA / "symbols" / f"{code}.json", {})
        if not info or not sym:
            missing.append(code)
            continue
        ts = sym.get("ts") or []
        closes = sym.get("close") or sym.get("bars") or []
        if not ts or not closes:
            missing.append(code)
            continue
        price = float(closes[-1])
        cost, qty = p.get("cost"), p.get("qty")
        row = {
            "code": code, "name": info.get("name"), "kind": info.get("kind", "ETF"),
            "date": ts[-1], "price": round(price, 4),
            "cost": cost, "qty": qty,
            "risk_level": info.get("risk_level"), "risk_reason": info.get("risk_reason"),
            "risk_support": info.get("risk_support"), "risk_since": info.get("risk_since"),
            "bull_level": info.get("bull_level"),
            "bottom_level": info.get("bottom_level", 0),
            "bottom_since": info.get("bottom_since"),
            "bottom_sig_low": info.get("bottom_sig_low"),
            "bottom_reason": info.get("bottom_reason"),
            "winner": info.get("winner"),
            # 近 60 日收盘（迷你走势图用）
            "spark": [round(float(c), 4) for c in closes[-60:]],
        }
        if cost:
            row["recover_pct"] = round(cost / price - 1, 4)      # 回本所需涨幅
            row["pnl_pct"] = round(price / cost - 1, 4)          # 当前浮亏
            if qty:
                row["pnl_amt"] = round((price - cost) * float(qty), 2)
        row["plan"] = build_plan(row["risk_level"] or 0, row["bottom_level"] or 0,
                                 row["bottom_sig_low"], row["risk_support"])
        rows.append(row)

    # 汇总
    have_pos = [r for r in rows if r.get("qty") and r.get("cost")]
    tot = {
        "n": len(rows), "as_of": max((r["date"] for r in rows), default=None),
        "pnl_amt": round(sum(r["pnl_amt"] for r in have_pos), 2) if have_pos else None,
        "mkt_value": round(sum(r["price"] * r["qty"] for r in have_pos), 2) if have_pos else None,
        "n_cost_filled": len(have_pos),
        "n_l2plus": sum(1 for r in rows if (r["bottom_level"] or 0) >= 2),
        "n_risk3": sum(1 for r in rows if (r["risk_level"] or 0) >= 3),
    }
    out = {"summary": tot, "rows": rows, "missing": missing}
    (DATA / "track.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"track.json: {len(rows)} 持仓 (缺失 {missing or '无'})，"
          f"成本已填 {tot['n_cost_filled']}/{tot['n']}，≥L2 {tot['n_l2plus']}，risk3 {tot['n_risk3']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
