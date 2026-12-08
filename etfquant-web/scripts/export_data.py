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

# 池内实际采用策略（与实盘配置同源，失败则留空不影响导出）
try:
    from etfquant.strategies.follow_pool.core import champ_map as _champ_map  # noqa: E402
    _POOL_CHAMPS = _champ_map()
except Exception:  # pragma: no cover
    _POOL_CHAMPS = {}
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
    "llt_trend": {
        "family": "llt_trend", "name": "llt_trend（LLT低延迟趋势线）",
        "desc": "聚宽2022精选移植：二阶 IIR 低通滤波构造 LLT 低延迟趋势线，比均线拐点更早、比MA更平滑。以 LLT 斜率方向为趋势开关：斜率上行持仓、下行离场、中间维持原状态。全池横评综合第2、收益均值最高（+118.6%）。",
        "rules": ["LLT[i] = 二阶IIR滤波(收盘价, α)", "LLT斜率 > +th → 入场/持仓", "LLT斜率 < -th → 离场", "斜率介于±th → 维持原状态"],
        "params": {"平滑系数α": "0.2 / 0.1", "斜率阈值": "±0.15%/±0.10% 每bar"},
        "profile": "趋势流畅、噪音中等的品种（宽基/行业ETF、强趋势个股）；横盘市反复开关磨损",
    },
    "pv_macd": {
        "family": "pv_macd", "name": "pv_macd（量价MACD三态）",
        "desc": "聚宽2022精选移植：价 MACD 与量 MACD 双确认三态仓位——价柱正且量柱正满仓、价柱正但量柱负降半仓、价柱负空仓，连续映射无未来函数。注意：信号频繁换手高（全池中位1348次），实盘需配低费率通道。",
        "rules": ["价MACD柱>0 且 量MACD柱>0 → 满仓", "价MACD柱>0 但 量MACD柱<0 → 半仓", "价MACD柱<0 → 空仓"],
        "params": {"MACD参数": "12/26/9（价与量各一组）", "仓位三态": "1.0 / 0.5 / 0"},
        "profile": "量价配合的波段品种；高换手依赖低费率，慢牛/低波品种不适用",
    },
    "ma55_rev": {
        "family": "ma55_rev", "name": "ma55_rev（MA55贴地反转）",
        "desc": "聚宽2023精选移植（buy_point_filter 单标的化）：长期贴地（近40bar站上MA55不足5bar）且近3bar刚重新站上 → 超跌反转入场，跌破MA55离场。ETF超额第1（+17.0%）；宽版(MA80)回撤全场最浅（-24.4%）。",
        "rules": ["近40bar站上MA55的天数 < 5（长期贴地/阴跌后）", "近3bar内重新站上MA55 → 入场", "收盘跌破MA55 → 离场", "宽版：MA80，窗口放宽"],
        "params": {"MA周期": "55（宽版80）", "贴地窗口": "40bar内<5bar", "反转确认": "近3bar站上"},
        "profile": "深跌后企稳反转的品种（超跌ETF、周期股）；单边阴跌中会反复接刀",
    },
    "kell_wedge": {
        "family": "kell_wedge", "name": "kell_wedge（Kell 楔形循环）",
        "desc": "Oliver Kell 价格行为循环（2020 全美投资冠军 +941%）60min 适配：股价整体处于 EMA10/EMA20 下方后，首次收盘收复双均线（Wedge Pop）入场；收盘跌破 EMA20（Wedge Drop）离场。2026 共同窗口全场第1：超额中位 +14.4%、跑赢率 70%、回撤最浅。",
        "rules": ["近5bar整体处于EMA10与EMA20下方（压缩/超跌）", "首次收盘站上双均线 → 入场", "收盘跌破EMA20 → 离场"],
        "params": {"均线": "EMA10/EMA20", "入场": "Wedge Pop", "离场": "Wedge Drop"},
        "profile": "深跌后启动反转的品种；单边下跌/横盘磨损",
    },
    "holy_grail": {
        "family": "holy_grail", "name": "holy_grail（Raschke 圣杯）",
        "desc": "Linda Raschke（Street Smarts 1995）圣杯形态 60min 适配：ADX(14) 近10bar曾>30 的强趋势中，首次回踩 EMA20 且收盘突破前 bar 高点 → 入场；收盘跌破 EMA20 或 ADX<25 离场。2026 共同窗口超额中位 +11.0%。",
        "rules": ["ADX(14) 近10bar内 > 30（强趋势）", "价格回踩触及 EMA20", "收盘突破前一根bar最高价 → 入场", "收盘<EMA20 或 ADX<25 → 离场"],
        "params": {"ADX": "14, >30", "回踩均线": "EMA20", "确认": "突破前bar高点"},
        "profile": "强趋势品种的首次回调；震荡市 ADX 不达标不给信号",
    },
    "vcp_break": {
        "family": "vcp_break", "name": "vcp_break（Minervini VCP枢轴）",
        "desc": "Mark Minervini（全美投资冠军）SEPA 技术面 60min 适配：趋势在 EMA60 上方 + 波动收缩（近10bar振幅<60bar均值×0.75）+ 突破前缩量 + 收盘创 20bar 新高（枢轴）→ 入场；跌破 EMA60 离场。信号极稀（全池中位仅 8 笔），仅供参考。",
        "rules": ["收盘 > EMA60（趋势过滤）", "近10bar振幅 < 60bar均值×0.75（收缩）", "突破前5bar均量 < 前20bar均量×0.8（缩量）", "收盘创20bar新高 → 入场", "收盘<EMA60 → 离场"],
        "params": {"趋势均线": 60, "收缩窗口": "10/60bar×0.75", "枢轴": "20bar新高"},
        "profile": "长期横盘缩量后突破的品种；信号稀少是主要短板",
    },
    "willr_rev": {
        "family": "willr_rev", "name": "willr_rev（Williams %R超卖回归）",
        "desc": "Larry Williams（1987 世界交易冠军 +11376%，%R 原作者）策略 60min 适配：%R(14) < -90 极端超卖入场，> -30 回归离场。SPY 日频公开回测利润因子 2.2，但 A股60min 全池测试垫底（跑赢率仅 30%），已验证水土不服。",
        "rules": ["%R(14) < -90 → 入场", "%R(14) > -30 → 离场"],
        "params": {"%R周期": 14, "入场": "<-90", "离场": ">-30"},
        "profile": "经测试在A股60min无效，保留仅作对照",
    },
}

FAMILY_OF = {
    "bs_gate": "bs_gate", "jq_mom": "jq_mom",
    "redlow_60_150": "redlow", "redlow_40_120": "redlow", "redlow_30_120": "redlow",
    "ma_wide_40_120": "ma_wide", "ma_wide_60_120": "ma_wide", "ma_wide_80_150": "ma_wide",
    "dip_trail_2_3": "dip_trail", "dip_trail_3_4": "dip_trail",
    "rsi_rev_14": "rsi_rev", "squeeze_20_60": "squeeze",
    "turtle_55_20": "turtle", "vol_break_60": "vol_break",
    "llt_trend_a20": "llt_trend", "llt_trend_a10": "llt_trend",
    "pv_macd": "pv_macd",
    "ma55_rev": "ma55_rev", "ma55_rev_wide": "ma55_rev",
    "kell_wedge": "kell_wedge", "holy_grail": "holy_grail",
    "vcp_break": "vcp_break", "willr_rev": "willr_rev",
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
    # 池内实际采用的策略（POOL_CHAMPS，按总收益选），与上面的 rdd 口径冠军可能不同
    pc = _POOL_CHAMPS.get(code)
    if pc:
        summary["pool_champ"] = pc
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
