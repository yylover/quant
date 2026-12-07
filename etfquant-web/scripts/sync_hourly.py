# -*- coding: utf-8 -*-
"""全池定时入库：所有标的的日线 + 60min 分钟线增量同步（盘中每 60 分钟一次）。

调度：工作日 9:35 / 10:35 / 11:35 / 13:35 / 14:35 / 15:35（WorkBuddy automation）。
  - 盘中 baostock 通常不更新分钟数据，多数时段为空跑（快速 no-op）；
    真正的数据落地发生在收盘后，由 16:30 的每日管线做全量同步兜底。
  - 保留盘中任务的意义：数据源一旦升级为盘中可用（P4 数据冗余），
    本任务立即生效，无需改动代码。
  - 文件锁保证与 signal60_pipeline 的小池同步互斥。

用法：python3 scripts/sync_hourly.py
"""
import fcntl
import sys
import time
from pathlib import Path

QUANT_ROOT = Path("/Users/quickyang/Documents/workspace/develop/mycode/quant/etf-quant")
sys.path.insert(0, str(QUANT_ROOT))

LOCK_PATH = Path("/tmp/etfquant_sync.lock")


def main() -> int:
    from etfquant.data import sync

    t0 = time.time()
    with open(LOCK_PATH, "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)  # 阻塞等锁（与 signal 管线互斥）
        try:
            sync.sync_daily()
            n_min = sync.sync_minute(60)
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)
    print(f"全池入库完成，耗时 {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
