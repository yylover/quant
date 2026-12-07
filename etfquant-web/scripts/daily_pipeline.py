# -*- coding: utf-8 -*-
"""每日收盘管线（P1）：数据同步 → 风险/机会导出 → 组合持仓单 → 快照 → 企微推送。

流程：
  1. 交易日判定（周末直接跳过；节假日按指数最新日线判断）
  2. etfquant.data.sync：日线 + 60 分钟增量同步
  3. export_risk.py：risk_gate / bottom_hunter 结果注入 web 静态数据
  3.5 信号变化即时推送（60min 主口径 signal60_pipeline，日线 signal.json 仅供 track.html）
  3.6 follow_pool.run + report：每日回测刷新，sync_reports 同步报告到 web
  4. portfolio_sim build_panel + simulate：重建面板、生成当日目标持仓单（P3 口径）
  5. 快照：regime 状态 / 风险升降级 / 底部机会 / 今日买卖单，落 data/snapshots/
  6. 企微机器人推送快照（webhook 未配置则降级为仅本地快照）

用法：
  python3 scripts/daily_pipeline.py [--skip-sync] [--no-push] [--no-risk-export]
建议由 launchd（com.etfquant.daily）每交易日 16:30 调度。
"""
import argparse
import csv
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1]
QUANT_ROOT = Path("/Users/quickyang/Documents/workspace/develop/mycode/quant/etf-quant")
PY = "/Users/quickyang/.workbuddy/binaries/python/envs/default/bin/python"
sys.path.insert(0, str(QUANT_ROOT))

SNAP_DIR = WEB_ROOT / "data" / "snapshots"
SIM_REPORTS = QUANT_ROOT / "etfquant" / "strategies" / "portfolio_sim" / "reports"


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def latest_daily_date() -> str:
    """指数日线最新交易日（节假日同步后仍停在上一交易日）。"""
    from etfquant import config
    from etfquant.data.loader import load_daily
    df = load_daily(config.REGIME_INDEX)
    if df is None or df.empty:
        return ""
    return str(df.index[-1].date())


def run_step(cmd: list, cwd: Path | None = None) -> None:
    log("执行 " + " ".join(cmd[-3:]))
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    tail = (r.stdout or "").strip().splitlines()[-2:]
    for line in tail:
        log("  " + line)
    if r.returncode != 0:
        raise RuntimeError(f"步骤失败(rc={r.returncode}): {(r.stderr or r.stdout)[-500:]}")


def build_snapshot(today: str) -> tuple[str, str]:
    """读取最新导出结果组装快照。返回 (markdown 推送文本, 纯文本存档)。"""
    import pandas as pd

    summary = json.loads((WEB_ROOT / "data" / "tournament_summary.json")
                         .read_text(encoding="utf-8"))
    rows = {r["code"]: r for r in summary}

    # ---- 与昨日状态对比：风险升降级 ----
    prev_path = SNAP_DIR / "prev_state.json"
    prev = json.loads(prev_path.read_text(encoding="utf-8")) if prev_path.exists() else {}
    prev_risk, prev_bottom = prev.get("risk", {}), prev.get("bottom", {})

    ups, downs = [], []
    dist = [0, 0, 0, 0]
    for code, r in rows.items():
        lvl = int(r.get("risk_level", 0) or 0)
        dist[lvl] += 1
        plvl = int(prev_risk.get(code, lvl))
        if lvl > plvl:
            ups.append((code, r["name"], plvl, lvl, (r.get("risk_reason") or "")[:38]))
        elif lvl < plvl:
            downs.append((code, r["name"], plvl, lvl, ""))
    ups.sort(key=lambda x: (-x[3], x[0]))
    bottoms = [(code, r["name"], int(r.get("bottom_level") or 0),
                r.get("bottom_since", ""), r.get("bottom_sig_low"))
               for code, r in rows.items() if int(r.get("bottom_level") or 0) >= 2]
    bottoms.sort(key=lambda x: (-x[2], x[0]))

    # ---- 回本跟踪（positions.json 持仓）----
    track_path = WEB_ROOT / "data" / "track.json"
    track_rows = []
    if track_path.exists():
        try:
            track_rows = json.loads(track_path.read_text(encoding="utf-8")).get("rows", [])
        except Exception:
            track_rows = []
    track_alerts = []
    for r in track_rows:
        code = r["code"]
        name = r.get("name") or code
        bl, rl = int(r.get("bottom_level") or 0), int(r.get("risk_level") or 0)
        plan = r.get("plan") or {}
        if plan.get("level") == "good" and int(prev_bottom.get(code, 0)) < 2 and bl >= 2:
            track_alerts.append(f"> 🟢 {name}：底部信号升级 L{bl}——{plan.get('action','')}（止损 {r.get('bottom_sig_low')}）")
        if rl >= 3:
            track_alerts.append(f"> 🔴 {name}：risk 3级——{plan.get('action','禁止接回')}")
        sig = r.get("bottom_sig_low")
        if sig and r.get("price") and 0 < (float(sig) / float(r["price"]) - 1) < 0.03:
            track_alerts.append(f"> 🟡 {name}：现价距止损位 {sig} 不足 3%，注意信号窗纪律")
        if r.get("pnl_pct") is not None:
            track_alerts.append(f"> {name} 现价 {r['price']}（成本 {r['cost']}）浮亏 {r['pnl_pct']:.1%}，回本需涨 {r.get('recover_pct', 0):.1%} ｜ {plan.get('action','')}")
        else:
            track_alerts.append(f"> {name} 现价 {r['price']} 风险{rl}级 机会L{bl} ｜ {plan.get('action','')}")

    # ---- 跟随信号（60min 模式为主口径，回退日线 signal.json）----
    sig_rows, sig_src = [], "60min"
    sig60_path = WEB_ROOT / "data" / "signal60.json"
    sig_path = WEB_ROOT / "data" / "signal.json"
    if sig60_path.exists():
        try:
            sig_rows = json.loads(sig60_path.read_text(encoding="utf-8")).get("rows", [])
        except Exception:
            sig_rows = []
    if not sig_rows and sig_path.exists():
        try:
            sig_rows = json.loads(sig_path.read_text(encoding="utf-8")).get("rows", [])
            sig_src = "日线"
        except Exception:
            sig_rows = []
    buy_marks = ("🟢 下根bar开盘买入", "🟢 明日开盘买入")
    sell_marks = ("🔴 下根bar开盘卖出", "🔴 明日开盘卖出")
    sig_changed = []
    for r in sig_rows:
        if r["action"] in buy_marks + sell_marks:
            sig_changed.append(f"> **{r['name']}({r['code']})**：{r['action']}（{r['champ']}）")

    # ---- 今日目标持仓（最新 holdings CSV 的最后一个交易日 vs 前一日）----
    holds_files = sorted(SIM_REPORTS.glob("*_portfolio_holdings.csv"))
    buys, sells, gross = [], [], 0.0
    if holds_files:
        with open(holds_files[-1], encoding="utf-8-sig") as f:
            hrows = [r for r in csv.DictReader(f)]
        dates = sorted({r["date"] for r in hrows})
        if dates:
            d_today = dates[-1]
            d_prev = dates[-2] if len(dates) > 1 else None
            cur = {r["code"]: float(r["weight"]) for r in hrows if r["date"] == d_today
                   and float(r["weight"]) > 0}
            old = ({r["code"]: float(r["weight"]) for r in hrows if r["date"] == d_prev
                    and float(r["weight"]) > 0} if d_prev else {})
            gross = sum(cur.values())
            buys = sorted(cur.items(), key=lambda x: -x[1])
            sells = sorted(c for c in old if c not in cur)

    # ---- regime ----
    from etfquant.regime import classify_history
    regime = str(classify_history()["regime"].iloc[-1])
    regime_cn = {"bull": "牛市", "chop": "震荡", "down_early": "下行初期",
                 "bear_end": "熊末"}[regime]

    # ---- 组装 ----
    lines = [f"## 📊 etfquant 每日快照 {today}",
             f"**Regime**：{regime_cn} ｜ **风险分布** 0级 {dist[0]} / 1级 {dist[1]} / "
             f"2级 {dist[2]} / 3级 {dist[3]}"]
    if ups:
        lines.append("**⚠️ 风险升级**（共 %d）" % len(ups))
        for code, name, a, b, why in ups[:8]:
            lines.append(f"> {name}({code}) {a}→{b}级 ｜ {why}")
        if len(ups) > 8:
            lines.append(f"> …另 {len(ups)-8} 只，详见 web 风险页")
    else:
        lines.append("风险升级：无")
    if downs:
        names = "、".join(f"{n} {a}→{b}" for _, n, a, b, _ in downs[:6])
        lines.append(f"**✅ 风险降级**（共 {len(downs)}）：{names}")
    if bottoms:
        lines.append("**🍀 底部机会 ≥L2**（共 %d）" % len(bottoms))
        for code, name, lv, since, low in bottoms[:8]:
            lines.append(f"> {name}({code}) L{lv} 自 {since} 止损参考 {low}")
    if track_alerts:
        lines.append("**🎯 回本跟踪**（positions.json 持仓，详见 web 回本跟踪页）")
        lines.extend(track_alerts[:12])
    # ---- 跟随信号段（lines 组装后追加）----
    if sig_changed:
        lines.append(f"**🔔 跟随信号（6 标的持仓池 · {sig_src} 口径）**")
        lines.extend(sig_changed[:6])
    elif sig_rows:
        states = "、".join(
            f"{r['name']} {'持有' if r['eff'] >= 1 else '空仓'}" for r in sig_rows)
        lines.append(f"**🔔 跟随信号（{sig_src} 口径）**：无操作（{states}）")
    if buys:
        lines.append(f"**📋 今日目标持仓**（{len(buys)} 只，总仓 {gross:.0%}）")
        for code, wt in buys[:10]:
            lines.append(f"> {rows.get(code, {}).get('name', code)}({code}) {wt:.1%}")
        if len(buys) > 10:
            lines.append(f"> …另 {len(buys)-10} 只，详见持仓单 CSV")
        if sells:
            sn = "、".join(rows.get(c, {}).get("name", c) for c in sells[:8])
            lines.append(f"**🚪 今日卖出**：{sn}")
    else:
        lines.append("今日目标持仓：空仓（regime 帽或信号空窗）")
    lines.append("*数据源 baostock ｜ 参考 portfolio_sim P3 口径 ｜ 不构成投资建议*")

    text = "\n".join(lines)
    return text, text.replace("> ", "").replace("**", "")


def signal_changes() -> list:
    """对比 prev_signal.json 与最新 signal.json，返回仓位变化的行。"""
    sig_path = WEB_ROOT / "data" / "signal.json"
    prev_path = SNAP_DIR / "prev_signal.json"
    if not sig_path.exists():
        return []
    try:
        rows = json.loads(sig_path.read_text("utf-8")).get("rows", [])
    except Exception:
        return []
    prev = {}
    if prev_path.exists():
        try:
            prev = {r["code"]: r for r in
                    json.loads(prev_path.read_text("utf-8")).get("rows", [])}
        except Exception:
            prev = {}
    else:
        # 首次运行：以当前状态为基线，此后才开始比对变化
        prev_path.write_text(sig_path.read_text("utf-8"), encoding="utf-8")
        log("prev_signal.json 基线已建立")
    out = []
    for r in rows:
        p = prev.get(r["code"])
        if p is not None and int(p.get("eff") or 0) != int(r.get("eff") or 0):
            act = r.get("action", "")
            out.append(f"> {act.split(' ')[0]} **{r['name']}({r['code']})**："
                       f"{r['champ']} 信号 {'0→1 建仓' if int(r['eff']) == 1 else '1→0 清仓'}"
                       f"（收盘价 {r.get('close')}）")
    return out


def push_signal_changes(changes: list, no_push: bool) -> None:
    """信号变化即时推送（独立于每日快照）。"""
    if not changes:
        return
    # 更新 prev_signal.json（无论是否推送，状态都要推进）
    sig_path = WEB_ROOT / "data" / "signal.json"
    (SNAP_DIR / "prev_signal.json").write_text(
        sig_path.read_text("utf-8"), encoding="utf-8")
    if no_push:
        log("信号有变化但 --no-push，跳过即时通知")
        return
    from notify_wecom import send_markdown
    today = dt.date.today().strftime("%m-%d")
    text = ("## 🔔🔔 跟随信号变化（" + today + " 收盘）\n"
            + "\n".join(changes)
            + "\n> 执行：明日开盘买入/卖出；仓位 = 该标的 1/6 资金独立满仓"
            + "\n> 明细见 web「回本跟踪」页顶部信号卡片"
            + "\n*信号口径 follow_pool champ，回测为历史模拟不构成投资建议*")
    ok, info = send_markdown(text)
    log(("信号变化已即时推送企微" if ok else f"信号变化推送失败（{info}）"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-sync", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--no-risk-export", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="跳过周末/节假日判定（试跑用）")
    args = ap.parse_args()

    today = dt.date.today().strftime("%Y-%m-%d")
    log(f"=== daily_pipeline start {today} ===")
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    if not args.force and dt.date.today().weekday() >= 5:
        log("周末，跳过")
        return 0

    # 1. 同步
    # 同日防重复：已有当日快照且状态已更新则跳过（launchd 与内置调度并存时避免双推）
    prev_path_early = SNAP_DIR / "prev_state.json"
    if not args.force and prev_path_early.exists():
        try:
            if json.loads(prev_path_early.read_text("utf-8")).get("date") == today \
                    and (SNAP_DIR / f"{today}.md").exists():
                log("今日快照已生成过，跳过（--force 可强制重跑）")
                return 0
        except Exception:
            pass

    if not args.skip_sync:
        from etfquant.data import sync
        log("同步日线/60 分钟…")
        sync.sync_daily()
        sync.sync_minute(60)

    # 交易日判定：指数最新日线必须是今天，否则是节假日
    last = latest_daily_date()
    if not args.force and last != today:
        log(f"非交易日（指数最新日线 {last}），跳过")
        return 0

    # 2. 风险/机会导出进 web 数据
    if not args.no_risk_export:
        run_step([PY, str(WEB_ROOT / "scripts" / "export_risk.py")], cwd=WEB_ROOT)
        run_step([PY, str(WEB_ROOT / "scripts" / "export_track.py")], cwd=WEB_ROOT)
        run_step([PY, str(WEB_ROOT / "scripts" / "export_signal.py")], cwd=WEB_ROOT)

    # 2.5 主口径信号推送：60min 模式（bar 收盘决策，下根 bar 开盘执行）
    #     signal.json（日线口径）仍导出，供 track.html 兼容展示
    sig60_cmd = [PY, str(WEB_ROOT / "scripts" / "signal60_pipeline.py")]
    if args.no_push:
        sig60_cmd.append("--no-push")
    run_step(sig60_cmd, cwd=WEB_ROOT)

    # 2.6 follow_pool 每日回测刷新 + 报告同步到 web（reports/ 固定文件名）
    run_step([PY, "-m", "etfquant.strategies.follow_pool.run"], cwd=QUANT_ROOT)
    run_step([PY, "-m", "etfquant.strategies.follow_pool.report"], cwd=QUANT_ROOT)
    run_step([PY, str(WEB_ROOT / "scripts" / "sync_reports.py")], cwd=WEB_ROOT)

    # 3. 组合面板 + 持仓单
    run_step([PY, "-m", "etfquant.strategies.portfolio_sim.build_panel", "--date", today],
             cwd=QUANT_ROOT)
    run_step([PY, "-m", "etfquant.strategies.portfolio_sim.simulate", "--date", today],
             cwd=QUANT_ROOT)

    # 4. 快照落盘 + 状态留存
    text, plain = build_snapshot(today)
    snap_md = SNAP_DIR / f"{today}.md"
    snap_md.write_text(plain, encoding="utf-8")
    summary = json.loads((WEB_ROOT / "data" / "tournament_summary.json").read_text("utf-8"))
    (SNAP_DIR / "prev_state.json").write_text(json.dumps(
        {"date": today,
         "risk": {r["code"]: int(r.get("risk_level") or 0) for r in summary},
         "bottom": {r["code"]: int(r.get("bottom_level") or 0) for r in summary}},
        ensure_ascii=False), encoding="utf-8")
    log(f"快照已写入 {snap_md}")

    # 5. 推送
    if args.no_push:
        log("--no-push，跳过推送")
        return 0
    from notify_wecom import send_markdown
    ok, info = send_markdown(text)
    log(("已推送企微" if ok else f"未推送（{info}）"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
