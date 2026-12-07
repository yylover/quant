# -*- coding: utf-8 -*-
"""企业微信群机器人推送。

webhook 地址读取顺序（任一存在即用）：
  1. 环境变量 WECOM_WEBHOOK
  2. etfquant-web/notify.json 的 {"wecom_webhook": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx"}

未配置时 send_markdown 返回 (False, "未配置 webhook")，管线降级为仅本地快照，不报错。
"""
import json
import os
import urllib.request
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1]


def load_webhook() -> str | None:
    url = os.getenv("WECOM_WEBHOOK", "").strip()
    if url:
        return url
    cfg = WEB_ROOT / "notify.json"
    if cfg.exists():
        try:
            url = json.loads(cfg.read_text(encoding="utf-8")).get("wecom_webhook", "")
            return url.strip() or None
        except Exception:
            return None
    return None


def send_markdown(text: str) -> tuple[bool, str]:
    """推 markdown 消息（企微限制 4096 字节，超长自动截断）。"""
    webhook = load_webhook()
    if not webhook:
        return False, "未配置企微 webhook（设 WECOM_WEBHOOK 环境变量或写 notify.json）"
    payload = json.dumps({"msgtype": "markdown",
                          "markdown": {"content": text[:4000]}}).encode("utf-8")
    req = urllib.request.Request(webhook, data=payload,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if body.get("errcode") == 0:
            return True, "ok"
        return False, f"企微返回 errcode={body.get('errcode')} errmsg={body.get('errmsg')}"
    except Exception as e:
        return False, f"推送失败: {e}"


if __name__ == "__main__":
    import sys
    msg = sys.argv[1] if len(sys.argv) > 1 else "etfquant 管线测试消息 ✅"
    ok, info = send_markdown(msg)
    print(("已推送" if ok else "未推送") + f"：{info}")
