# 自动化执行记录：etfquant 全池数据增量入库

任务：运行 scripts/sync_hourly.py，全池日线+60分钟线增量同步到本地 MySQL。

## 历史执行

### 2026-12-07 09:32 (周一)
- 结果：成功，退出码 0
- 耗时：89s
- 新数据：有。日线 173 标的各 upsert 1 行（2026-12-04），60分钟线 167 标的各 upsert 4 行（2026-12-04 10:30~15:00）
- 错误：无（未发现 Traceback/Error/Exception）
- 备注：周一开盘前补上周五收盘数据，属正常；pandas SQLAlchemy warning 为无害警告。
