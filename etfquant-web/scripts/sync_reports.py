# -*- coding: utf-8 -*-
"""同步 follow_pool 最新回测报告到 web 静态目录（reports/）。

从 etf-quant 的 reports/ 目录取最新日期的 HTML，拷贝为固定文件名，
NAV 里的「跟随策略」永远指向最新版：
  reports/follow_pool.html      champ 等权回测主报告
  reports/bpoint_audit.html     B点审判报告（存在时）
  reports/portfolio.html        组合模拟最新报告（存在时）

用法：python3 scripts/sync_reports.py
"""
import shutil
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1]
QUANT_ROOT = Path("/Users/quickyang/Documents/workspace/develop/mycode/quant/etf-quant")

# (源目录 glob, 目标固定文件名)
MAP = [
    (QUANT_ROOT / "etfquant/strategies/follow_pool/reports", "*_follow_pool.html",
     "follow_pool.html"),
    (QUANT_ROOT / "etfquant/strategies/follow_pool/reports", "*_follow_pool_60min.html",
     "follow_pool_60min.html"),
    (QUANT_ROOT / "etfquant/strategies/follow_pool/reports", "*_bpoint_audit.html",
     "bpoint_audit.html"),
    (QUANT_ROOT / "etfquant/strategies/portfolio_sim/reports", "*_portfolio*.html",
     "portfolio.html"),
]


def main() -> None:
    out_dir = WEB_ROOT / "reports"
    out_dir.mkdir(exist_ok=True)
    for src_dir, pattern, dst_name in MAP:
        cands = sorted(src_dir.glob(pattern), key=lambda p: p.stat().st_mtime)
        if not cands:
            continue
        shutil.copy2(cands[-1], out_dir / dst_name)
        print(f"synced {dst_name} <- {cands[-1].name}")


if __name__ == "__main__":
    main()
