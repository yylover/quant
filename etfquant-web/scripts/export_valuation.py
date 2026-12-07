# -*- coding: utf-8 -*-
"""从 etfquant MySQL 导出估值数据到 web 静态 JSON。

输出 data/valuation.json：
  {
    "updated": "2026-12-07 15:00",
    "snapshot": [ {indicator,name,grp,date,value,quantile_10y,quantile_all,pos_label,pos_color} ],
    "series":   { indicator: {dates:[], values:[], quote_dates:[], quotes:[]} },
    "quotes":   { symbol: {name, dates:[], close:[], volume:[]} },
    "activity": {date, items:[...]}
  }
用法：python scripts/export_valuation.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

QUANT_ROOT = Path("/Users/quickyang/Documents/workspace/develop/mycode/quant/etf-quant")
WEB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(QUANT_ROOT))

from etfquant.db import query_df  # noqa: E402

DATA = WEB_ROOT / "data"

# 指标显示配置：key -> (显示名, 单位, 是否越高越便宜/底部信号)
LABELS = {
    "BoardPE_上证": ("上证 平均PE", "倍", False),
    "BoardPE_深证": ("深证 平均PE", "倍", False),
    "BoardPE_创业板": ("创业板 平均PE", "倍", False),
    "BoardPE_科创版": ("科创版 平均PE", "倍", False),
    "BoardPB_上证": ("上证 市净率", "倍", False),
    "BoardPB_深证": ("深证 市净率", "倍", False),
    "BoardPB_创业板": ("创业板 市净率", "倍", False),
    "BoardPB_科创版": ("科创版 市净率", "倍", False),
    "IndexPE_上证50": ("上证50 PE", "倍", False),
    "IndexPE_沪深300": ("沪深300 PE", "倍", False),
    "IndexPE_上证380": ("上证380 PE", "倍", False),
    "IndexPE_创业板50": ("创业板50 PE", "倍", False),
    "IndexPE_中证500": ("中证500 PE", "倍", False),
    "IndexPE_上证180": ("上证180 PE", "倍", False),
    "IndexPE_深证红利": ("深证红利 PE", "倍", False),
    "IndexPE_深证100": ("深证100 PE", "倍", False),
    "IndexPE_中证1000": ("中证1000 PE", "倍", False),
    "IndexPE_上证红利": ("上证红利 PE", "倍", False),
    "IndexPE_中证100": ("中证100 PE", "倍", False),
    "IndexPE_中证800": ("中证800 PE", "倍", False),
    "IndexPB_上证50": ("上证50 PB", "倍", False),
    "IndexPB_沪深300": ("沪深300 PB", "倍", False),
    "IndexPB_上证380": ("上证380 PB", "倍", False),
    "IndexPB_创业板50": ("创业板50 PB", "倍", False),
    "IndexPB_中证500": ("中证500 PB", "倍", False),
    "IndexPB_上证180": ("上证180 PB", "倍", False),
    "IndexPB_深证红利": ("深证红利 PB", "倍", False),
    "IndexPB_深证100": ("深证100 PB", "倍", False),
    "IndexPB_中证1000": ("中证1000 PB", "倍", False),
    "IndexPB_上证红利": ("上证红利 PB", "倍", False),
    "IndexPB_中证100": ("中证100 PB", "倍", False),
    "IndexPB_中证800": ("中证800 PB", "倍", False),
    "DivYield_上证A股": ("上证A股 股息率", "%", True),
    "DivYield_深证A股": ("深证A股 股息率", "%", True),
    "DivYield_创业板": ("创业板 股息率", "%", True),
    "DivYield_科创板": ("科创板 股息率", "%", True),
    "BelowNet_全部A股": ("全A 破净率", "%", True),
    "BelowNet_沪深300": ("沪深300 破净率", "%", True),
    "BelowNet_上证50": ("上证50 破净率", "%", True),
    "BelowNet_中证500": ("中证500 破净率", "%", True),
    "AllA_PE": ("全A 中位PE(TTM)", "倍", False),
    "AllA_PB": ("全A 中位PB", "倍", False),
    "Congestion": ("大盘拥挤度", "", False),
}

# 估值指标 -> 对应行情symbol（用于关系图叠加点位）
QUOTE_OF = {
    "BoardPE_上证": "sh000001", "BoardPB_上证": "sh000001",
    "BoardPE_深证": "sz399001", "BoardPB_深证": "sz399001",
    "BoardPE_创业板": "sz399006", "BoardPB_创业板": "sz399006",
    "BoardPE_科创版": "sh000688", "BoardPB_科创版": "sh000688",
    "IndexPE_上证50": "sh000016", "IndexPB_上证50": "sh000016",
    "IndexPE_沪深300": "sh000300", "IndexPB_沪深300": "sh000300",
    "IndexPE_上证380": "sh000038", "IndexPB_上证380": "sh000038",
    "IndexPE_创业板50": "sz399673", "IndexPB_创业板50": "sz399673",
    "IndexPE_中证500": "sh000905", "IndexPB_中证500": "sh000905",
    "IndexPE_上证180": "sh000010", "IndexPB_上证180": "sh000010",
    "IndexPE_深证红利": "sz399324", "IndexPB_深证红利": "sz399324",
    "IndexPE_深证100": "sz399330", "IndexPB_深证100": "sz399330",
    "IndexPE_中证1000": "sh000852", "IndexPB_中证1000": "sh000852",
    "IndexPE_上证红利": "sh000015", "IndexPB_上证红利": "sh000015",
    "IndexPE_中证100": "sh000903", "IndexPB_中证100": "sh000903",
    "IndexPE_中证800": "sh000906", "IndexPB_中证800": "sh000906",
}


def pos_label(pct, higher_is_cheap):
    """估值位置标签。pct 为当前值在自身历史的分位(0-100)。"""
    if higher_is_cheap:  # 股息率/破净率：越高越便宜
        if pct >= 70: return ("低估/底部区", "low")
        if pct <= 30: return ("高估/顶部区", "high")
    else:
        if pct <= 30: return ("低估/底部区", "low")
        if pct >= 70: return ("高估/顶部区", "high")
    return ("中性", "mid")


def main():
    print("读取 market_valuation …")
    mv = query_df("SELECT * FROM market_valuation")
    if mv.empty:
        print("WARN: market_valuation 为空，估值数据尚未入库")
        snapshot, series = [], {}
    else:
        mv["date"] = pd.to_datetime(mv["date"]).dt.strftime("%Y-%m-%d")
        snapshot, series = [], {}
        for ind, g in mv.groupby("indicator"):
            g = g.sort_values("date")
            v = g["v1"].dropna()
            if v.empty:
                continue
            latest = float(v.iloc[-1])
            q10 = g["quantile_10y"].dropna()
            qall = g["quantile_all"].dropna()
            # 源自带分位优先，否则自算
            pct = float(qall.iloc[-1]) if not qall.empty else (float(q10.iloc[-1]) if not q10.empty else float((v <= latest).mean() * 100))
            # 个股等未配置 LABELS 的指标，优先用入库时的中文 name；单位按 PE/PB 后缀推断
            if ind in LABELS:
                name, unit, hic = LABELS[ind]
            else:
                db_name = str(g["name"].iloc[0]) if "name" in g.columns else ind
                name = db_name or ind
                unit = "倍" if (ind.startswith("StockPE") or ind.startswith("StockPB")) else ""
                hic = False
            plabel, pcolor = pos_label(pct, hic)
            snapshot.append(dict(indicator=ind, name=name, grp=g["grp"].iloc[0], unit=unit,
                                 date=g["date"].iloc[-1], value=round(latest, 4),
                                 pct=round(pct, 1), pos=plabel, color=pcolor,
                                 min=round(float(v.min()), 4), max=round(float(v.max()), 4),
                                 median=round(float(v.median()), 4), n=len(v)))
            # 估值序列（抽稀控制体积：月频全量，日频按周）
            step = 1 if len(g) <= 400 else max(1, len(g) // 400)
            gs = g.iloc[::step]
            series[ind] = dict(dates=gs["date"].tolist(),
                               values=[None if pd.isna(x) else round(float(x), 4) for x in gs["v1"]],
                               v2=[None if pd.isna(x) else round(float(x), 4) for x in gs["v2"]],
                               v3=[None if pd.isna(x) else round(float(x), 4) for x in gs["v3"]],
                               quote=QUOTE_OF.get(ind))
        snapshot.sort(key=lambda x: (x["grp"], x["indicator"]))

    print("读取 index_quote …")
    iq = query_df("SELECT * FROM index_quote")
    quotes = {}
    if not iq.empty:
        iq["date"] = pd.to_datetime(iq["date"]).dt.strftime("%Y-%m-%d")
        for sym, g in iq.groupby("symbol"):
            g = g.sort_values("date")
            step = max(1, len(g) // 500)
            gs = g.iloc[::step]
            quotes[sym] = dict(name=g["name"].iloc[0], dates=gs["date"].tolist(),
                               close=[None if pd.isna(x) else round(float(x), 2) for x in gs["close"]],
                               volume=[None if pd.isna(x) else int(x) for x in gs["volume"]])

    act = {}
    try:
        ac = query_df("SELECT * FROM market_activity ORDER BY date DESC")
        if not ac.empty:
            d = ac["date"].iloc[0]
            d = pd.to_datetime(d).strftime("%Y-%m-%d %H:%M") if str(d).find(" ") >= 0 else str(d)
            act = dict(date=d, items=[dict(item=r["item"], value=None if pd.isna(r["value"]) else float(r["value"]))
                                      for _, r in ac[ac["date"] == ac["date"].iloc[0]].iterrows()])
    except Exception:
        pass

    # ---- 流动性/资金流/ERP/综合打分（market_flow）----
    flow = dict(erp={}, bond={}, north={}, ff={}, score={})
    try:
        mf = query_df("SELECT * FROM market_flow")
        if not mf.empty:
            mf["date"] = pd.to_datetime(mf["date"]).dt.strftime("%Y-%m-%d")
            for grp, g in mf.groupby("grp"):
                for ind, ig in g.groupby("indicator"):
                    ig = ig.sort_values("date")
                    step = max(1, len(ig) // 500)
                    gs = ig.iloc[::step]
                    item = dict(name=ig["name"].iloc[-1],
                                dates=gs["date"].tolist(),
                                values=[None if pd.isna(x) else round(float(x), 4) for x in gs["v1"]])
                    v2 = gs["v2"].dropna()
                    if not v2.empty:
                        item["v2"] = [None if pd.isna(x) else round(float(x), 4) for x in gs["v2"]]
                    if grp == "erp":
                        flow["erp"][ind] = item
                    elif grp in ("bond", "中期利率", "长期利率", "长端利率", "超长利率", "短期利率", "期限结构", "美债"):
                        flow["bond"][ind] = item
                    elif grp == "north":
                        flow["north"][ind] = item
                    elif grp == "flow":
                        flow["ff"][ind] = item
                    elif grp == "score":
                        # 打分序列不抽样，保留全量日频（18870行≈3指标x6290日，JSON可承受）
                        item = dict(name=ig["name"].iloc[-1],
                                    dates=ig["date"].tolist(),
                                    values=[None if pd.isna(x) else round(float(x), 2) for x in ig["v1"]])
                        flow["score"][ind] = item
    except Exception as e:
        print(f"WARN: market_flow 导出失败: {e}")

    # 综合打分判定文案（与 composite_score.py 口径一致）
    try:
        sc = flow["score"]
        if "Score_MidCheap" in sc and "Score_ShortCrowd" in sc:
            mv = sc["Score_MidCheap"]["values"][-1] / 100
            sv = sc["Score_ShortCrowd"]["values"][-1] / 100
            if mv > 0.7 and sv < 0.6: verdict, vtag = "底部区：便宜且不拥挤，战略建仓区", "buy"
            elif mv > 0.7: verdict, vtag = "便宜但拥挤：等待短期回调再建仓", "wait"
            elif mv > 0.4: verdict, vtag = "中性区", "neutral"
            else: verdict, vtag = "偏贵区：控制仓位", "sell"
            flow["scoreVerdict"] = dict(text=verdict, tag=vtag,
                                        mid=round(mv * 100, 1), short=round(sv * 100, 1),
                                        composite=sc.get("Score_Composite", {}).get("values", [None])[-1],
                                        date=sc["Score_MidCheap"]["dates"][-1])
    except Exception as e:
        print(f"WARN: scoreVerdict 生成失败: {e}")

    from datetime import datetime
    out = dict(updated=datetime.now().strftime("%Y-%m-%d %H:%M"),
               snapshot=snapshot, series=series, quotes=quotes, activity=act, flow=flow)
    p = DATA / "valuation.json"
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"导出 {p}: {len(snapshot)} 指标, {len(series)} 序列, {len(quotes)} 指数行情, "
          f"ERP {len(flow['erp'])}/国债 {len(flow['bond'])}/北向 {len(flow['north'])}/资金流 {len(flow['ff'])}/打分 {len(flow['score'])}, "
          f"{round(p.stat().st_size/1e6,2)}MB")


if __name__ == "__main__":
    main()
