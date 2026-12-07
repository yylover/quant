# 每日自动化（P1）使用说明

## 组成

| 文件 | 作用 |
|------|------|
| `daily_pipeline.py` | 收盘管线：交易日判定 → 日线/60min 同步 → risk/bottom 导出 → 组合面板+持仓单 → 快照落盘 → 企微推送 |
| `notify_wecom.py` | 企微群机器人推送（webhook 读环境变量 `WECOM_WEBHOOK` 或 `notify.json`） |
| `~/Library/LaunchAgents/com.etfquant.daily.plist` | macOS launchd 调度（周一至五 16:30，可选） |
| WorkBuddy 内置自动化 | 周一至五 16:30 调度同一脚本（默认已启用） |

## 企微推送配置（一次性）

1. 企微群里添加"群机器人"，拿到 webhook 地址
2. 写入 `etfquant-web/notify.json`：
   ```json
   {"wecom_webhook": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxx"}
   ```
3. 验证：`python scripts/notify_wecom.py "测试"`

未配置时管线照常跑，只是不推送（日志提示"未配置"）。

## 快照内容（`data/snapshots/YYYY-MM-DD.md` + 推送）

- Regime 状态 + 全池风险分布（0/1/2/3 级计数）
- **风险升级**名单（含升级原因，来自 risk_gate，与昨日状态 diff）
- 风险降级名单
- **底部机会 ≥L2** 名单（含止损参考位，来自 bottom_hunter）
- **今日目标持仓**（portfolio_sim P3 口径：regime 帽 + risk≥2 降半仓 + 熔断复现）与**今日卖出**
- 防重复：同一天已生成快照则跳过（`--force` 可强制重跑）

## 调度（二选一即可）

**方式 A · WorkBuddy 内置自动化（默认已启用）**：周一至五 16:30，无需额外操作。

**方式 B · macOS launchd**（更省资源，启用后建议暂停方式 A）：
```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.etfquant.daily.plist
```
注意：如果 plist 是由沙箱应用写入的，先 `xattr -c` 清属性；注册成功可用 `launchctl print gui/$(id -u)/com.etfquant.daily` 验证。

## 手动运行

```bash
cd /Users/quickyang/Documents/workspace/develop/mycode/quant/etfquant-web
python scripts/daily_pipeline.py               # 完整流程（自动跳过周末/节假日）
python scripts/daily_pipeline.py --skip-sync   # 跳过数据同步（调试）
python scripts/daily_pipeline.py --force       # 周末/节假日强制试跑
python scripts/daily_pipeline.py --no-push     # 只落快照不推送
```

日志：`logs/daily_pipeline.log`（stdout）/ `logs/daily_pipeline.err.log`（stderr）。

## 依赖顺序说明

- 持仓单由 `etf-quant/etfquant/strategies/portfolio_sim` 生成（`build_panel.py` → `simulate.py`，均支持 `--date`）
- 风险/机会数据由 `export_risk.py` 注入 `data/tournament_summary.json` 与 `data/symbols/*.json`
- ⚠️ **顺序陷阱**：`export_data.py` 会**重写** `data/symbols/*.json`，把 `export_risk.py` 注入的
  `risk`/`bottom` 块冲掉（表现为 track.html 风险等级空白、机会等级 0）。全量重跑顺序必须是：
  `export_data.py` → `export_risk.py` → `export_track.py`。
  现已内置：`export_data.py` 结束时自动调用 `export_risk.py`，无需手动补跑。
- 旧 `etf-quant/scripts/run_daily.py`（paper broker 管线）与本管线互不影响
