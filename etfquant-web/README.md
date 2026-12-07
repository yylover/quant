# ETFOuant Web · 量化研究静态站

把 `etf-quant` 项目的全池研究数据（164 标的 × 14 策略锦标赛（v2 含挑战者族：turtle/vol_break/squeeze/rsi_rev）、买卖点、K线）展示为可独立部署的静态网站。

## 目录结构

```
etfquant-web/
├── index.html            # 仪表盘：KPI、冠军 TOP、策略分布
├── symbols.html          # 标的池：搜索/筛选/排序，跳详情
├── symbol.html           # 标的详情：K线 + 任意策略买卖点叠加 + 风险状态机板块（?code=sh.515450）
├── strategies.html       # 策略库：规则/参数/适用画像/锦标赛战绩/最适配标的
├── tournament.html       # 全池策略锦标赛总览（164 标的 × 14 策略）
├── risk.html             # 全池风险监测：risk_gate 状态机当前等级/支撑/考验，按等级筛选排序
├── assets/
│   ├── style.css         # 全站样式
│   └── app.js            # 导航/格式化/公共工具/风险徽章（ECharts 页面各自内联逻辑）
├── data/                 # ← 由导出脚本生成（全站唯一数据入口）
│   ├── symbols.json              # 冠军汇总（标的清单）
│   ├── strategies.json           # 策略元数据 + 锦标赛统计
│   ├── tournament_summary.json   # 同 symbols.json + risk_level/bull_level 等风险字段
│   └── symbols/<code>.json       # 单标的：60min收盘/14策略买卖点 + risk 块（日线风险序列/事件）
└── scripts/
    ├── export_data.py    # 策略数据导出（需要 etf-quant 项目与 MySQL）
    └── export_risk.py    # risk_gate 风险数据导出（增量合并进上述 JSON，不重跑回测）
```

## 本地预览

```bash
cd etfquant-web
python3 -m http.server 8765
# 打开 http://localhost:8765
```

> 必须通过 HTTP 访问（fetch 加载 JSON），直接双击 file:// 会被浏览器 CORS 拦截。

## 部署到自己的网站

整个目录是**纯静态站**（HTML + CSS + JS + JSON，外链仅 ECharts CDN），
把 `etfquant-web/` 上传到任意静态托管（Nginx 目录 / GitHub Pages / OSS + CDN）即可。

数据更新：在 etf-quant 环境重跑导出脚本，再把 `data/` 重新上传即可，页面无需改动：

```bash
cd etfquant-web
python3 scripts/export_data.py            # 全量（约 164 标的，3 分钟）
python3 scripts/export_data.py --only sh.515450   # 单标的
python3 scripts/export_risk.py            # 风险数据全量（约 10 秒，增量合并不重跑回测）
python3 scripts/export_risk.py --only sz.002460   # 单标的风险数据
```

## 数据口径

- 数据源：Baostock → 本地 MySQL（含官方 preclose 校验层，ETF 份额折算已修正）
- 引擎：决策 bar 收盘出信号 → 下一根 bar 开盘成交；含手续费、T+1、无未来函数
- 候选族：bs_gate / jq_mom / redlow×3 / ma_wide×3 / dip_trail×2（chan_gate 已搁置、jq_t0 已淘汰，不参选）
- 冠军 = 收益/回撤比最优；**样本内选优存在选择偏差，仅供研究**
