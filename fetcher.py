"""
轮询引擎 - 核心编排逻辑

运行流程:
  1. 加载已存在的 message_id 集合（用于去重）
  2. 每 5 秒循环:
     a. 获取 token → 拉取群聊最新消息
     b. 跳过已存在的 message_id
     c. 对每条新消息:
        - 文本消息 → 写 JSON → 记入 index
        - 图片消息 → 下载 → 校验 → 写 index (含 download_status)
        - 视频消息 → 下载 → 校验 → 写 index (含 download_status)
        - 其他消息 → 按类型处理
     d. 记录轮询日志（成功条数 / 失败条数 / 耗时）

用法:
  from fetcher import PollEngine
  engine = PollEngine(client, downloader, store)
  engine.run(chat_ids=["oc_xxx", "oc_yyy"])
"""

import json
import time
from typing import Any

from feishu_client import FeishuClient
from downloader import MediaDownloader
from store import FileStore
from logger import get_logger

log = get_logger("polling")

POLL_INTERVAL = 5  # 轮询间隔（秒）


class PollEngine:
    def __init__(self, client: FeishuClient, downloader: MediaDownloader, store: FileStore):
        self._client = client
        self._downloader = downloader
        self._store = store

    def run(self, chat_ids: list[str], interval: int = POLL_INTERVAL):
        """启动轮询主循环"""
        log.info(f"轮询引擎启动，监听 {len(chat_ids)} 个群聊: {chat_ids}，间隔 {interval}s")

        # 加载已有 ID 用于去重
        self._known_ids = self._store.get_existing_ids()
        log.info(f"已加载 {len(self._known_ids)} 条历史消息索引")

        # 每个群聊的最后时间戳
        last_times: dict[str, int] = {cid: 0 for cid in chat_ids}

        cycle = 0
        while True:
            cycle += 1
            for chat_id in chat_ids:
                self._poll_chat(chat_id, last_times)
            time.sleep(interval)

    def _poll_chat(self, chat_id: str, last_times: dict[str, int]):
        """轮询单个群聊"""
        start = time.time()
        try:
            msgs = self._client.get_messages(chat_id, start_time=last_times.get(chat_id))
        except Exception as e:
            log.fail(f"轮询群聊 {chat_id} 失败", error=str(e), elapsed_ms=0)
            return

        new_msgs = [m for m in msgs if m.get("message_id") not in self._known_ids]
        if not new_msgs:
            elapsed = int((time.time() - start) * 1000)
            log.ok(f"群聊 {chat_id}: 0 条新消息", elapsed_ms=elapsed)
            if msgs:
                last_times[chat_id] = self._client.parse_create_time(msgs[-1])
            return

        # 更新最新时间戳
        last_times[chat_id] = self._client.parse_create_time(msgs[-1])

        success = 0
        failed = 0
        for msg in new_msgs:
            msg_id = msg.get("message_id", "")
            try:
                self._process_message(msg, chat_id)
                self._known_ids.add(msg_id)
                success += 1
            except Exception as e:
                self._log_exception(msg, e)
                failed += 1

        elapsed = int((time.time() - start) * 1000)
        log.ok(f"群聊 {chat_id}: {success} 条成功, {failed} 条失败",
               new_msgs=len(new_msgs), elapsed_ms=elapsed)

    # ── 消息处理 ─────────────────────────────────────

    def _process_message(self, msg: dict, chat_id: str):
        """处理单条消息：分类 → 下载 → 存储 → 索引"""
        msg_id = msg.get("message_id", "")
        msg_type = msg.get("msg_type", "unknown")
        sender_id = self._client.parse_sender_id(msg)
        content = self._client.parse_content(msg)
        create_time = self._client.parse_create_time(msg)

        # 提取文本内容
        text = self._extract_text(msg_type, content)

        if msg_type in ("text", "post", "system"):
            # ── 文本类消息 ────────────────────────
            self._store.save_text(msg_id, chat_id, sender_id, msg_type, text, create_time)
            record = self._store.make_text_record(msg_id, chat_id, sender_id,
                                                  msg_type, text, create_time)
            self._store.append_index(record)

        elif msg_type == "image":
            # ── 图片 ─────────────────────────────
            image_keys = self._client.extract_image_keys(content)
            media_paths: list[str] = []
            all_ok = True

            for idx, image_key in enumerate(image_keys):
                result = self._downloader.download_image(msg_id, image_key, chat_id, idx)
                if result["status"] == "ok":
                    media_paths.append(str(result["path"]))
                else:
                    all_ok = False

            if media_paths:
                media_path = ";".join(media_paths)
            else:
                media_path = ""

            record = self._store.make_media_record(
                msg_id, chat_id, sender_id, msg_type, text, create_time,
                media_path,
                download_status="ok" if all_ok else "failed",
                download_error=None if all_ok else "部分图片下载失败",
            )
            self._store.append_index(record)

        elif msg_type == "file":
            # ── 文件（含视频） ────────────────────
            file_keys = self._client.extract_file_keys(content)
            # 判断是否为视频（通过 msg_type 子类型或文件后缀推测）
            is_video = self._is_video_message(content)

            for fk in file_keys:
                if is_video:
                    result = self._downloader.download_video(msg_id, fk, chat_id)
                else:
                    # 尝试获取扩展名
                    ext = self._guess_file_ext(content)
                    result = self._downloader.download_file(msg_id, fk, chat_id, ext)

                record = self._store.make_media_record(
                    msg_id, chat_id, sender_id, msg_type, text, create_time,
                    str(result.get("path", "")),
                    download_status=str(result.get("status", "failed")),
                    download_error=str(result.get("error", None)),
                )
                self._store.append_index(record)

        elif msg_type == "audio":
            # ── 语音 ─────────────────────────────
            file_keys = self._client.extract_file_keys(content)
            for fk in file_keys:
                result = self._downloader.download_file(msg_id, fk, chat_id, ".ogg")
                record = self._store.make_media_record(
                    msg_id, chat_id, sender_id, msg_type, text, create_time,
                    str(result.get("path", "")),
                    download_status=str(result.get("status", "failed")),
                    download_error=str(result.get("error", None)),
                )
                self._store.append_index(record)

        else:
            # ── 其他消息类型（卡片/系统消息等）────
            record = self._store.make_text_record(msg_id, chat_id, sender_id,
                                                  msg_type, text, create_time)
            self._store.append_index(record)

    @staticmethod
    def _extract_text(msg_type: str, content: dict) -> str:
        """从消息内容中提取可读文本"""
        if msg_type == "text":
            return content.get("text", "")
        elif msg_type == "post":
            # 富文本消息：提取所有文本片段
            parts = []
            post_content = content.get("content", [])
            for paragraph in post_content:
                if isinstance(paragraph, list):
                    for elem in paragraph:
                        if isinstance(elem, dict):
                            parts.append(elem.get("text", ""))
            return " ".join(parts)
        elif msg_type == "image":
            return content.get("image_key", "")  # 无文本内容
        else:
            return json.dumps(content, ensure_ascii=False)

    @staticmethod
    def _is_video_message(content: dict) -> bool:
        """判断是否为视频消息"""
        # 飞书视频消息 subtype 为 5
        file_type = content.get("file_type", "")
        return file_type == "5" or content.get("file_name", "").lower().endswith((".mp4", ".mov"))

    @staticmethod
    def _guess_file_ext(content: dict) -> str:
        """从消息内容中推测文件扩展名"""
        fname = content.get("file_name", "")
        if "." in fname:
            return fname[fname.rindex("."):]
        mime = content.get("mime_type", "")
        mime_map = {
            "application/pdf": ".pdf",
            "application/msword": ".doc",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
            "application/vnd.ms-excel": ".xls",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
            "application/zip": ".zip",
            "text/plain": ".txt",
        }
        return mime_map.get(mime, ".bin")

    @staticmethod
    def _log_exception(msg: dict, exc: Exception):
        """记录处理消息时的异常"""
        import traceback
        msg_id = msg.get("message_id", "unknown")
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        log.exception(f"处理消息 {msg_id} 异常", exc_info=exc)
