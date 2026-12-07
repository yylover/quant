# -*- coding: utf-8 -*-
"""60min 信号管线：同步 6 标的分钟数据 → 导出信号60 → 变化检测 → 企微即时推送。

设计：
  - 每个盯盘点（10:30/11:30/14:00/15:00 bar 收盘）后 10 分钟运行：
    10:40 / 11:40 / 14:10 / 15:10（避开 :35 的全池入库任务，防同步写竞争）
  - 新鲜度闸门：最新 bar 必须是今日（bar_time.date() == today），
    否则视为数据源未更新（baostock 盘中不更新），静默跳过，不用陈旧信号误报
  - 变化检测基于 data/prev_signal60.json 基线（code → eff），变化只推一次
  - 同步用文件锁与全池入库任务互斥

用法：python3 scripts/signal60_pipeline.py [--no-push]
"""
import argparse
import fcntl
import json
import sys
from datetime import date
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1]
QUANT_ROOT = Path("/Users/quickyang/Documents/workspace/develop/mycode/quant/etf-quant")
sys.path.insert(0, str(QUANT_ROOT))
sys.path.insert(0, str(WEB_ROOT / "scripts"))

from notify_wecom import send_markdown  # noqa: E402

LOCK_PATH = Path("/tmp/etfquant_sync.lock")
BASELINE = WEB_ROOT / "data" / "prev_signal60.json"


def try_pool_sync(timeout_fail=False) -> bool:
    """同步 6 标的 60min+日线（增量）。持锁失败时不阻塞（全池任务可能正在跑）。"""
    from etfquant.data import sync
    from etfquant.strategies.follow_pool.core import POOL_CODES

    syms = list(POOL_CODES)  # POOL_CODES 即 baostock 代码格式（sz./sh.）
    with open(LOCK_PATH, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("同步锁被占用（全池入库运行中），跳过小池同步")
            return False
        try:
            sync.sync_minute(60, symbols=syms)
            sync.sync_daily(symbols=syms)
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)
    return True


def load_baseline() -> dict:
    if BASELINE.exists():
        try:
            return json.loads(BASELINE.read_text("utf-8"))
        except Exception:
            pass
    return {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-push", action="store_true", help="只更新基线，不推送")
    ap.add_argument("--force-push", action="store_true", help="绕过新鲜度闸门（调试用）")
    args = ap.parse_args()

    try_pool_sync()

    from export_signal60 import build
    out = build()
    rows = out["rows"]
    if not rows:
        print("无信号数据，退出")
        return 1

    bar_time = out["bar_time"]
    bar_day = str(bar_time)[:10] if bar_time else ""
    today = str(date.today())
    fresh = bar_day == today
    if not fresh and not args.force_push:
        print(f"最新 bar {bar_time} 非今日（数据源未更新，baostock 盘中不提供实时数据），跳过")
        return 0

    prev = load_baseline()
    prev_map = {r["code"]: r.get("eff") for r in prev.get("rows", [])}
    changes = [r for r in rows if prev_map.get(r["code"]) is not None
               and r["eff"] != prev_map[r["code"]]]
    first_run = not prev_map

    if changes:
        lines = ["## 🔔🔔 60min 跟随信号变化（下一根 bar 开盘执行）",
                 f"> 最新 bar 收盘：{bar_time}"]
        for r in changes:
            arrow = "0 → 1" if r["eff"] == 1 else "1 → 0"
            lines.append(f"> **{r['name']}（{r['code']}）** {arrow}：{r['action']}"
                         f"（{r['champ']}，收盘 {r['close']}）")
        lines.append("> 其余标的仓位不变，继续持有/观望")
        text = "\n".join(lines)
        print(text)
        if not args.no_push:
            ok, info = send_markdown(text[:3800])
            print("push:", ok, info)
    else:
        why = "首次运行建基线" if first_run else "信号无变化"
        print(f"{why}（{len(rows)} 标的，bar {bar_time}）")

    # 更新基线
    BASELINE.write_text(json.dumps(
        {"updated": today, "bar_time": bar_time, "rows": rows},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
