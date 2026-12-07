# -*- coding: utf-8 -*-
"""每日跟随信号导出（follow_pool champ 口径）→ data/signal.json。

对 6 只持仓标的输出：
  champ   该标的锦标赛冠军策略（动态读 summary）
  eff     今日收盘决策仓位（0/1，risk gate 已弃用——小池回测无改善）
  prev    昨日收盘决策仓位
  action  明日开盘操作（0→1 买入 / 1→0 卖出 / 不变 持有·观望）
  reason  今日决策理由

用法：python3 scripts/export_signal.py
数据源：NeoData 金融数据服务（MySQL），绝不联网。
"""
import json
import sys
from datetime import date
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1]
QUANT_ROOT = Path("/Users/quickyang/Documents/workspace/develop/mycode/quant/etf-quant")
sys.path.insert(0, str(QUANT_ROOT))

from etfquant.strategies.follow_pool.core import (  # noqa: E402
    POOL_CODES, POOL_NAMES, champ_map, daily_target, daily_gate,
)
from etfquant.data.loader import load_daily  # noqa: E402

ACT_BUY = "🟢 明日开盘买入"
ACT_SELL = "🔴 明日开盘卖出"
ACT_HOLD = "持有不动"
ACT_WAIT = "空仓观望"


def build() -> dict:
    champs = champ_map()
    rows = []
    changed = []
    for code in POOL_CODES:
        t = daily_target(code, champs[code])
        eff = float(t["target"].iloc[-1])
        prev = float(t["target"].iloc[-2]) if len(t) > 1 else 0.0
        reason = str(t["reason"].iloc[-1] or "")
        d = load_daily(code)
        close = float(d["close"].iloc[-1])
        if eff >= 1 and prev == 0:
            action = ACT_BUY
        elif eff == 0 and prev >= 1:
            action = ACT_SELL
        elif eff >= 1:
            action = ACT_HOLD
        else:
            action = ACT_WAIT
        row = {
            "code": code, "name": POOL_NAMES[code], "champ": champs[code],
            "eff": eff, "prev": prev, "close": close,
            "action": action, "reason": reason,
            "date": str(t.index[-1].date()),
        }
        rows.append(row)
        if action in (ACT_BUY, ACT_SELL):
            changed.append(row)
    out = {"date": str(date.today()), "rows": rows, "changed": changed}
    path = WEB_ROOT / "data" / "signal.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main() -> int:
    out = build()
    print(f"信号已写入 {WEB_ROOT / 'data' / 'signal.json'}（{out['rows'][0]['date']} 收盘口径）")
    for r in out["rows"]:
        print(f"  {r['code']} {r['name']:<12} [{r['champ']}] {r['action']} ｜ {r['reason'][:36]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
