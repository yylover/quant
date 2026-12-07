# -*- coding: utf-8 -*-
"""把 etf-quant 的全池数据导出为 etfquant-web 静态站可用的 JSON。

用法：python scripts/export_data.py [--only sh.515450]
输出：
  data/symbols.json                     全部标的清单 + 锦标赛冠军/超额
  data/strategies.json                  策略库元数据 + 锦标赛统计（夺冠数/超额中位/适用品种）
  data/tournament_summary.json          锦标赛冠军汇总
  data/tournament_candidates.json       全候选明细（164×10）
  data/symbols/<code>.json              单标的：60min收盘 + 10策略买卖点/指标/叠加线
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

from etfquant.data.loader import load_minute  # noqa: E402
from etfquant.backtest.engine import run_backtest  # noqa: E402
from etfquant.strategies.bs_gate.validate_pool import universe  # noqa: E402
from etfquant.strategies.tournament.family import CANDIDATES, FamilyStrategy  # noqa: E402

DATA = WEB_ROOT / "data"
SYM_DIR = DATA / "symbols"
CAP = 1_000_000
MIN_BARS = 300

STRATEGY_META = {
    "bs_gate": {
        "family": "bs_gate", "name": "bs_gate（B点概率门）",
        "desc": "底分型/笔结构产生候选B点，用历史统计的上涨概率门（th=0.35）过滤低胜率信号，只有概率达标才开仓。",
        "rules": ["底分型+B点结构 → 计算历史同构上涨概率", "概率 ≥ th(0.35) → 入场", "S点/止损离场"],
        "params": {"th": 0.35},
        "profile": "震荡反转类品种；高波动单边趋势市易被止损磨损",
    },
    "jq_mom": {
        "family": "jq_mom", "name": "jq_mom（25日动量分）",
        "desc": "经典价格动量：25日收盘价 log 回归年化收益 × R² 作为动量分，挑趋势最流畅的标的，赚趋势延续的钱。",
        "rules": ["动量分 > 0 且 收盘 ≥ MA4 → 入场", "单日收盘较昨收 -4% → 止损清仓", "动量分 < 0（动量失效）→ 离场"],
        "params": {"动量窗口": 25, "确认均线": 4, "日止损": "-4%"},
        "profile": "高波动科技/半导体/科技互联等强趋势品种；低波红利上磨损",
    },
    "redlow": {
        "family": "redlow", "name": "redlow（宽趋势+ATR移动止损）",
        "desc": "为低波红利慢牛专用设计：宽均线确认趋势，宽 ATR 移动止损拿住主升、防暴跌。",
        "rules": ["MA_f > MA_s（趋势成立）→ 入场", "收盘 < 入场后最高收盘 - ATR(14)×mult → 移动止损离场", "MA_f 死叉 MA_s → 趋势破坏离场"],
        "params": {"变体": "60/150×3.5、40/120×3.5、30/120×3.0"},
        "profile": "低波动慢牛（红利低波、银行等）；横盘市磨损",
    },
    "ma_wide": {
        "family": "ma_wide", "name": "ma_wide（宽双均线）",
        "desc": "最朴素的趋势跟随：快慢宽均线金叉持有、死叉离场。参数放宽以适配低波品种。",
        "rules": ["MA_f > MA_s → 持仓", "MA_f 死叉 MA_s → 离场"],
        "params": {"变体": "40/120、60/120、80/150"},
        "profile": "慢趋势品种；震荡市假信号磨损",
    },
    "dip_trail": {
        "family": "dip_trail", "name": "dip_trail（超跌买入+宽止损）",
        "desc": "均值回归+趋势持有结合体：收盘跌破 MA20 一定幅度视为超跌买入，用宽 ATR 移动止损抓深V反弹。",
        "rules": ["收盘 < MA20×(1-dip) → 入场", "收盘 < 高点 - ATR(14)×mult → 移动止损离场"],
        "params": {"变体": "dip2%×3.0、dip3%×4.0"},
        "profile": "急跌深V类品种；单边阴跌会连续接刀",
    },
    "rsi_rev": {
        "family": "rsi_rev", "name": "rsi_rev（RSI 超卖回归）",
        "desc": "经典均值回归：RSI(14) 跌破 30 视为超卖入场，回升过 55 视为回归完成离场。2026-12-06 挑战者测试胜出入族（26 标的冠军）。优势场景：波动大但均值回归强的标的（矿业/周期股、超跌科技ETF）。注意：rsi_rev 无显式止损，依赖 RSI 回归条件离场。",
        "rules": ["RSI(14) < 30 → 入场", "RSI(14) > 55 → 回归离场"],
        "params": {"RSI周期": 14, "入场": "<30", "离场": ">55"},
        "profile": "均值回归强的周期/矿业股、超跌主题ETF；持续单边下跌会一路持有",
    },
    "squeeze": {
        "family": "squeeze", "name": "squeeze（布林挤压突破）",
        "desc": "波动收缩→爆发模式：布林带宽创 60bar 新低后，收盘上穿上轨入场（挤压释放），跌破中轨离场。挑战者测试胜出入族（23 标的冠军，回撤中位仅 -5.1%，全场最浅）。",
        "rules": ["带宽 = 上下轨距/中轨，创 60bar 新低", "次日收盘 > 上轨 → 入场", "收盘 < 中轨（MA20）→ 离场"],
        "params": {"布林": "20,2", "带宽新低窗口": 60},
        "profile": "长期横盘后爆发的品种（超跌反弹、单边下跌后企稳）；宽幅震荡市假突破",
    },
    "turtle": {
        "family": "turtle", "name": "turtle（海龟突破）",
        "desc": "经典唐奇安通道海龟系统：收盘突破 55bar 高点入场，跌破 20bar 低点或吊灯止损（高点-ATR20×2）离场。挑战者测试胜出入族（15 标的冠军）。适合波动大、趋势持续久的品种。",
        "rules": ["收盘 > 55bar 最高价 → 入场", "收盘 < 20bar 最低价 → 唐奇安离场", "收盘 < 高点 - ATR(20)×2 → 吊灯止损"],
        "params": {"入场通道": 55, "离场通道": 20, "吊灯": "ATR20×2"},
        "profile": "大级别趋势品种（周期股/新能源链）；宽幅震荡反复止损",
    },
    "vol_break": {
        "family": "vol_break", "name": "vol_break（放量突破）",
        "desc": "量价确认突破：收盘创 60bar 新高且成交量 > 1.5×20bar 均量才入场，ATR×3.0 移动止损离场。放量过滤掉无量假突破，但信号较稀（挑战者 5 标的冠军）。",
        "rules": ["收盘 > 60bar 最高价 且 量 > 1.5×20bar均量 → 入场", "收盘 < 高点 - ATR(14)×3.0 → 移动止损离场"],
        "params": {"突破窗口": 60, "放量倍数": 1.5, "止损": "ATR14×3.0"},
        "profile": "题材驱动放量品种；缩量阴跌/慢牛不给信号",
    },
}

FAMILY_OF = {
    "bs_gate": "bs_gate", "jq_mom": "jq_mom",
    "redlow_60_150": "redlow", "redlow_40_120": "redlow", "redlow_30_120": "redlow",
    "ma_wide_40_120": "ma_wide", "ma_wide_60_120": "ma_wide", "ma_wide_80_150": "ma_wide",
    "dip_trail_2_3": "dip_trail", "dip_trail_3_4": "dip_trail",
    "rsi_rev_14": "rsi_rev", "squeeze_20_60": "squeeze",
    "turtle_55_20": "turtle", "vol_break_60": "vol_break",
}


def rounds(vals, nd=4):
    return [None if (v is None or (isinstance(v, float) and np.isnan(v))) else round(float(v), nd)
            for v in vals]


def export_symbol(code: str, name: str, kind: str) -> dict | None:
    df = load_minute(code, 60).dropna(subset=["open", "close"])
    if len(df) < MIN_BARS:
        return None
    ts = [t.strftime("%Y-%m-%d %H:%M") for t in df.index]
    closes = rounds(df["close"].tolist())
    bh = float(df["close"].iloc[-1] / df["close"].iloc[0] - 1)
    bh_eq = [round(1e6 * c / closes[0]) for c in closes]

    strat_out, summary = {}, {}
    for key, label, fn in CANDIDATES:
        strat = FamilyStrategy(key, label, fn)
        r = run_backtest(strat, df, capital=CAP)
        m = r["metrics"]
        tr = [[t.strftime("%Y-%m-%d %H:%M"), side, round(float(p), 4)]
              for t, side, _q, p, _f in r["trades"].itertuples(index=False)]
        dd = float(m["max_drawdown"])
        score = (m["total_return"] / abs(dd) if dd < 0 else
                 (m["total_return"] / 1e-4 if m["total_return"] > 0 else -np.inf))
        entry = {"label": label, "ret": round(float(m["total_return"]), 4),
                 "dd": round(dd, 4), "excess": round(float(m["total_return"]) - bh, 4),
                 "rdd": round(float(m["total_return"]) / abs(dd), 3) if dd < 0 else None,
                 "trades_n": int(m["trade_count"]), "win": round(float(m["win_rate"]), 3),
                 "sharpe": round(float(m["sharpe"]), 2) if m.get("sharpe") is not None else None,
                 "score": round(float(score), 3) if np.isfinite(score) else None,
                 "buy_sell": tr}
        # 叠加线（决策表自带则导出）
        try:
            dec = fn(df)
        except Exception:
            dec = None
        ov = {}
        if dec is not None:
            for col, out in (("ma_f", "ma_f"), ("ma_s", "ma_s"), ("stop", "stop")):
                if col in dec.columns:
                    ov[out] = rounds(dec[col].tolist())
        if ov:
            entry["overlay"] = ov
        strat_out[key] = entry

    winner = max(strat_out, key=lambda k: strat_out[k]["score"] or -9)
    w = strat_out[winner]
    doc = {
        "code": code, "name": name, "kind": kind,
        "bars": len(df), "first": ts[0], "last": ts[-1],
        "ts": ts, "close": closes,
        "bh": round(bh, 4),
        "bh_eq": bh_eq,
        "winner": winner,
        "strategies": strat_out,
    }
    summary = {"code": code, "name": name, "kind": kind, "winner": winner,
               "ret": w["ret"], "bh": doc["bh"], "excess": w["excess"],
               "dd": w["dd"], "rdd": w["rdd"], "trades": w["trades_n"]}
    return doc, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    args = ap.parse_args()

    etfs, stocks = universe()
    targets = [(c, n, "ETF") for c, n in etfs] + [(c, n, "个股") for c, n in stocks]
    if args.only:
        targets = [t for t in targets if t[0] == args.only]

    SYM_DIR.mkdir(parents=True, exist_ok=True)
    symbols, t0 = [], time.time()
    for k, (code, name, kind) in enumerate(targets, 1):
        try:
            res = export_symbol(code, name, kind)
            if res is None:
                symbols.append({"code": code, "name": name, "kind": kind, "note": "数据不足"})
                print(f"[{k}/{len(targets)}] {code} 跳过(数据不足)", flush=True)
                continue
            doc, summary = res
            (SYM_DIR / f"{code}.json").write_text(
                json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            symbols.append(summary)
            print(f"[{k}/{len(targets)}] {code} {name} 冠军={summary['winner']} "
                  f"超额={summary['excess']:+.1%} ({time.time()-t0:.0f}s)", flush=True)
        except Exception as e:
            symbols.append({"code": code, "name": name, "kind": kind, "note": f"错误:{e}"})
            print(f"[{k}/{len(targets)}] {code} ❌ {e}", flush=True)

    # --- 汇总 ---
    valid = [s for s in symbols if "winner" in s]
    (DATA / "tournament_summary.json").write_text(
        json.dumps(symbols, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # 策略统计
    stats = {}
    for key in FAMILY_OF:
        wins = [s for s in valid if s["winner"] == key]
        fam = FAMILY_OF[key]
        stats[key] = {
            "family": fam,
            "meta": STRATEGY_META[fam],
            "label": dict((k2, l2) for k2, l2, _ in CANDIDATES)[key],
            "wins": len(wins),
            "win_rate_pool": round(len(wins) / max(len(valid), 1), 3),
            "median_excess": round(float(np.median([s["excess"] for s in wins])), 4) if wins else None,
            "median_rdd": round(float(np.median([s["rdd"] for s in wins])), 3) if wins else None,
            "beat_bh": round(sum(1 for s in wins if s["excess"] > 0) / max(len(wins), 1), 3) if wins else None,
            "top": sorted(wins, key=lambda s: -s["excess"])[:8],
        }
    (DATA / "strategies.json").write_text(
        json.dumps(stats, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(f"\n完成：{len(valid)} 标的导出，用时 {time.time()-t0:.0f}s")
    print(f"  symbols.json（{len(symbols)} 条） strategies.json（{len(stats)} 策略）")

    # ⚠️ 本脚本重写 symbols/*.json 会把 export_risk.py 注入的 risk/bottom 块清掉，
    # 导致 track.html 的风险等级/机会等级变成 None/0。导出后必须重注入。
    import subprocess
    print("  补注入 risk/bottom 块（export_risk.py）…")
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("export_risk.py"))])
    if r.returncode != 0:
        print("  ⚠️ export_risk 失败，请手动重跑 scripts/export_risk.py 后再跑 export_track.py")

    # 估值模块：导出 market_valuation / index_quote 到 data/valuation.json
    print("  导出估值模块（export_valuation.py）…")
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("export_valuation.py"))])
    if r.returncode != 0:
        print("  ⚠️ export_valuation 失败，请手动重跑 scripts/export_valuation.py")


if __name__ == "__main__":
    main()
