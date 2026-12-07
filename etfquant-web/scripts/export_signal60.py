# -*- coding: utf-8 -*-
"""60min 模式跟随信号导出（follow_pool champ，锦标赛同引擎口径）→ data/signal60.json。

对 6 只持仓标的，在最新 60min bar 收盘时刻输出：
  champ    该标的锦标赛冠军策略（动态读 summary）
  eff      最新 bar 收盘决策仓位（0/1）
  prev     上一根 bar 决策仓位
  bar_time 最新 bar 收盘时刻（用于新鲜度判定）
  action   下一根 bar 开盘操作（0→1 买入 / 1→0 卖出 / 不变）
  reason   决策理由（策略 fn 输出，若无则空）

用法：python3 scripts/export_signal60.py
数据源：本地 MySQL（baostock 同步），绝不联网实时源。
"""
import json
import sys
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1]
QUANT_ROOT = Path("/Users/quickyang/Documents/workspace/develop/mycode/quant/etf-quant")
sys.path.insert(0, str(QUANT_ROOT))

from etfquant.strategies.follow_pool.core import (  # noqa: E402
    POOL_CODES, POOL_NAMES, champ_map, TRAIL_K, trail_gate_60,
)
from etfquant.strategies.tournament.family import CANDIDATES, FamilyStrategy  # noqa: E402
from etfquant.data.loader import load_minute  # noqa: E402

ACT_BUY = "🟢 下根bar开盘买入"
ACT_SELL = "🔴 下根bar开盘卖出"
ACT_HOLD = "持有"
ACT_WAIT = "空仓"


def _atr_last(df, n=14):
    import pandas as pd
    tr = pd.concat([df["high"] - df["low"],
                    (df["high"] - df["close"].shift()).abs(),
                    (df["low"] - df["close"].shift()).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1 / n, adjust=False).mean().iloc[-1])


def build() -> dict:
    champs = champ_map()
    fn_of = {k: fn for k, _, fn in CANDIDATES}
    label_of = {k: lb for k, lb, _ in CANDIDATES}
    rows = []
    for code in POOL_CODES:
        key = champs[code]
        df = load_minute(code, 60).dropna(subset=["open", "close"])
        if df.empty:
            continue
        if key == "jq_mom":
            from etfquant.strategies.tournament.family import dec_jq_mom
            dec = dec_jq_mom(df)
        else:
            dec = fn_of[key](df)
        pos = dec["target"].astype(float)
        # 2026-12-06: 腿级 ATR 移动止损叠加（与 run60/聚宽版同口径）
        gate = trail_gate_60(df, pos, TRAIL_K)
        eff = float(pos.iloc[-1] * gate.iloc[-1])
        prev = float(pos.iloc[-2] * gate.iloc[-2]) if len(pos) > 1 else 0.0
        reason = str(dec["reason"].iloc[-1]) if "reason" in dec.columns and len(dec) else ""
        bar_time = df.index[-1]
        close = float(df["close"].iloc[-1])
        # 止损参考价：持仓期收盘高点 - K×ATR14（仅有效持仓时给出）
        trail_stop = None
        if eff >= 1 and gate.iloc[-1] >= 1:
            import numpy as np
            c = df["close"]
            p = pos.reindex(df.index).fillna(0.0).values
            hi = 0.0
            for i in range(len(df)):
                if p[i] >= 1.0:
                    hi = max(hi, float(c.iloc[i]))
                else:
                    hi = 0.0
            if hi > 0:
                trail_stop = round(hi - TRAIL_K * _atr_last(df), 4)
                if reason:
                    reason += " ｜ 止损参考 %.4f" % trail_stop
        if eff >= 1 and prev == 0:
            action = ACT_BUY
        elif eff == 0 and prev >= 1:
            action = ACT_SELL
            if pos.iloc[-1] >= 1 and gate.iloc[-1] == 0:
                reason = "ATR移动止损（收盘 %.4f < 高点-%.1f×ATR）" % (close, TRAIL_K)
        elif eff >= 1:
            action = ACT_HOLD
        else:
            action = ACT_WAIT
        rows.append({
            "code": code, "name": POOL_NAMES[code], "champ": key,
            "eff": eff, "prev": prev, "close": round(close, 4),
            "trail_stop": trail_stop,
            "action": action, "reason": reason,
            "bar_time": str(bar_time),
        })
    rows.sort(key=lambda r: r["code"])
    out = {"mode": "60min", "bar_time": rows[0]["bar_time"] if rows else None,
           "rows": rows}
    path = WEB_ROOT / "data" / "signal60.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main() -> int:
    out = build()
    print(f"信号已写入 data/signal60.json（最新 bar: {out['bar_time']}）")
    for r in out["rows"]:
        print(f"  {r['code']} {r['name']:<12} [{r['champ']}] {r['action']} ｜ bar {r['bar_time']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
