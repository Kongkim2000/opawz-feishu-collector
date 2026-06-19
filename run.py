#!/usr/bin/env python3
"""
OPAWZ Phase 1 验证 - 飞书群消息轮询下载器

启动方式:
  cp .env.example .env        # 填入飞书凭证和群聊 ID
  pip install -r requirements.txt
  python run.py                # 启动轮询

运行后:
  - 每 5 秒拉取一次群聊消息
  - 文本消息 → output/texts/{chat_id}/{message_id}.json
  - 图片 → output/images/{chat_id}/{message_id}.jpg
  - 视频 → output/videos/{chat_id}/{message_id}.mp4
  - 所有消息索引 → output/index.jsonl
  - 日志 → logs/polling.log, logs/download.log, logs/error.log
"""

import os
import sys

# 确保当前目录在 path 中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv

from feishu_client import FeishuClient
from downloader import MediaDownloader
from store import FileStore
from fetcher import PollEngine
from logger import get_logger

log = get_logger("run")

# ── 默认配置 ────────────────────────────────────────
DEFAULT_INTERVAL = 5
DEFAULT_OUTPUT = "output"


def load_config() -> dict:
    """加载环境变量配置"""
    load_dotenv()

    app_id = os.getenv("FEISHU_APP_ID", "")
    app_secret = os.getenv("FEISHU_APP_SECRET", "")
    base_url = os.getenv("FEISHU_BASE_URL", "")
    chat_ids_raw = os.getenv("CHAT_IDS", "")
    interval_str = os.getenv("POLL_INTERVAL", str(DEFAULT_INTERVAL))
    output_dir = os.getenv("OUTPUT_DIR", DEFAULT_OUTPUT)

    # 校验必要配置
    errors: list[str] = []
    if not app_id:
        errors.append("缺少 FEISHU_APP_ID")
    if not app_secret:
        errors.append("缺少 FEISHU_APP_SECRET")
    if not chat_ids_raw:
        errors.append("缺少 CHAT_IDS，请至少指定一个群聊 ID")

    chat_ids = [cid.strip() for cid in chat_ids_raw.split(",") if cid.strip()]

    try:
        interval = int(interval_str)
        if interval < 1:
            interval = DEFAULT_INTERVAL
    except ValueError:
        interval = DEFAULT_INTERVAL

    if errors:
        log.fail("配置校验失败")
        for e in errors:
            log.fail(f"  - {e}")
        log.info(f"请复制 .env.example 为 .env 并填写配置")
        sys.exit(1)

    return {
        "app_id": app_id,
        "app_secret": app_secret,
        "base_url": base_url,
        "chat_ids": chat_ids,
        "interval": interval,
        "output_dir": output_dir,
    }


def main():
    print("=" * 55)
    print("  OPAWZ Phase 1 - 飞书群消息轮询下载器")
    print("  Ctrl+C 停止")
    print("=" * 55)

    config = load_config()

    # 初始化模块
    output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), config["output_dir"])
    store = FileStore(output_dir)
    store.setup()
    store.cleanup_temp()
    store.export_csv()  # 启动时生成 CSV 索引

    client = FeishuClient(config["app_id"], config["app_secret"], config.get("base_url") or None)
    downloader = MediaDownloader(client, output_dir)
    engine = PollEngine(client, downloader, store)

    log.info("初始化完成", chat_ids=config["chat_ids"],
             interval=config["interval"], output_dir=output_dir)

    try:
        engine.run(chat_ids=config["chat_ids"], interval=config["interval"])
    except KeyboardInterrupt:
        log.info("收到 Ctrl+C，正在停止...")
        print()
        log.ok("轮询已停止")
    except Exception as e:
        log.exception("运行异常退出", exc_info=e)
        sys.exit(1)


if __name__ == "__main__":
    main()
