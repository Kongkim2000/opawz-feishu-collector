"""
纯文件存储模块

职责:
  - 写入文本消息 JSON 到 output/texts/{chat_id}/{message_id}.json
  - 管理 output/index.jsonl（消息索引，含 download_status）
  - 同步生成 output/index.csv（带字段说明，供非技术用户阅读）
  - 启动时清理 output/ 下的残留 .tmp 文件

写入顺序保证:
  1. 先写文本 JSON / 媒体文件
  2. 再追加 index.jsonl 和 index.csv
  → 确保 index 中每一条记录对应的文件一定在磁盘上

index.jsonl / index.csv 字段说明:
  message_id      消息的唯一 ID，飞书分配
  chat_id         群聊 ID，标识消息来自哪个群
  sender_id       发送者的用户 ID（open_id）
  msg_type        消息类型: text(文本) / image(图片) / file(文件) / video(视频) / system(系统)
  text            消息的文本内容（图片/文件为 key）
  media_path      媒体文件的本地磁盘路径（文本消息为空）
  download_status 下载状态: ok(成功) / failed(失败) / skipped(跳过) / text(纯文本)
  download_error  下载失败时的错误原因
  created_at      消息在飞书上的创建时间（Unix 时间戳，秒）
  indexed_at      本地索引记录时间（Unix 时间戳，秒）

用法:
  store = FileStore("output")
  store.save_text(msg_id, chat_id, ...)
  store.append_index(...)
  store.export_csv()     # 从现有 index.jsonl 生成 CSV
  store.cleanup_temp()   # 启动时调用
"""

import csv
import json
import os
import time

from logger import get_logger

log = get_logger("store")

# CSV 列定义（含字段说明）
CSV_FIELDS = [
    ("message_id",       "消息唯一ID"),
    ("chat_id",          "群聊ID"),
    ("sender_id",        "发送者ID"),
    ("msg_type",         "消息类型(text/image/file/video/system)"),
    ("text",             "文本内容"),
    ("media_path",       "媒体文件本地路径"),
    ("download_status",  "下载状态(ok/failed/skipped/text)"),
    ("download_error",   "下载错误信息"),
    ("created_at",       "消息创建时间(Unix秒)"),
    ("indexed_at",       "本地索引时间(Unix秒)"),
]


class FileStore:
    def __init__(self, output_dir: str):
        self._output_dir = output_dir
        self._index_path = os.path.join(output_dir, "index.jsonl")
        self._csv_path = os.path.join(output_dir, "index.csv")

    # ── 初始化 ───────────────────────────────────────

    def setup(self):
        """创建 output 目录结构"""
        for sub in ["texts", "images", "videos", "files"]:
            os.makedirs(os.path.join(self._output_dir, sub), exist_ok=True)
        # 确保 index.jsonl 存在
        if not os.path.exists(self._index_path):
            with open(self._index_path, "w", encoding="utf-8") as f:
                pass

    def cleanup_temp(self):
        """启动时清理所有残留 .tmp 文件"""
        removed = 0
        for root, dirs, files in os.walk(self._output_dir):
            for f in files:
                if f.startswith(".") and (f.endswith(".tmp") or f.endswith(".part")):
                    path = os.path.join(root, f)
                    try:
                        os.remove(path)
                        removed += 1
                    except OSError:
                        pass
        if removed:
            log.ok(f"清理残留临时文件 {removed} 个")

    # ── 文本消息写入 ────────────────────────────────

    def save_text(self, message_id: str, chat_id: str, sender_id: str,
                  msg_type: str, text_content: str,
                  create_time: int) -> str:
        """
        保存文本消息到 JSON 文件

        返回: 文件路径
        """
        sub_dir = os.path.join(self._output_dir, "texts", chat_id)
        os.makedirs(sub_dir, exist_ok=True)

        file_path = os.path.join(sub_dir, f"{message_id}.json")
        record = {
            "message_id": message_id,
            "chat_id": chat_id,
            "sender_id": sender_id,
            "msg_type": msg_type,
            "text": text_content,
            "created_at": create_time,
            "indexed_at": int(time.time()),
        }
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)

        return file_path

    # ── 构造 index 记录 ─────────────────────────────

    @staticmethod
    def make_text_record(message_id: str, chat_id: str, sender_id: str,
                         msg_type: str, text: str, create_time: int) -> dict:
        """构造文本消息的 index 记录"""
        return {
            "message_id": message_id,
            "chat_id": chat_id,
            "sender_id": sender_id,
            "msg_type": msg_type,
            "text": text,
            "download_status": "text",  # 文本消息，无需下载
            "created_at": create_time,
        }

    @staticmethod
    def make_media_record(message_id: str, chat_id: str, sender_id: str,
                          msg_type: str, text: str, create_time: int,
                          media_path: str, download_status: str = "ok",
                          download_error: str | None = None) -> dict:
        """构造媒体消息的 index 记录"""
        record = {
            "message_id": message_id,
            "chat_id": chat_id,
            "sender_id": sender_id,
            "msg_type": msg_type,
            "text": text,
            "media_path": media_path,
            "download_status": download_status,
            "created_at": create_time,
        }
        if download_error:
            record["download_error"] = download_error
        return record

    # ── 已存在的 message_id 集合（用于去重）───────────

    def get_existing_ids(self) -> set[str]:
        """从已有的 index.jsonl 中读取所有 message_id，用于去重"""
        ids: set[str] = set()
        if not os.path.exists(self._index_path):
            return ids
        try:
            with open(self._index_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            record = json.loads(line)
                            mid = record.get("message_id")
                            if mid:
                                ids.add(mid)
                        except json.JSONDecodeError:
                            continue
        except OSError:
            pass
        return ids

    # ── 工具 ─────────────────────────────────────────

    def get_output_dir(self) -> str:
        return self._output_dir

    def get_index_path(self) -> str:
        return self._index_path

    def get_csv_path(self) -> str:
        return self._csv_path

    # ── CSV 导出 ─────────────────────────────────────

    def export_csv(self):
        """
        从 index.jsonl 读取所有记录，生成 index.csv（含字段说明头行）

        CSV 文件字段：
          第一行: 字段名
          第二行: 字段说明（中文，供非技术用户查阅）
          后续行: 数据
        """
        if not os.path.exists(self._index_path):
            return

        records: list[dict] = []
        with open(self._index_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

        if not records:
            return

        field_names = [f[0] for f in CSV_FIELDS]
        field_descs = [f[1] for f in CSV_FIELDS]

        with open(self._csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            # 第一行: 字段名
            writer.writerow(field_names)
            # 第二行: 字段中文说明
            writer.writerow(field_descs)
            # 后续行: 数据
            for rec in records:
                row = []
                for fn in field_names:
                    val = rec.get(fn, "")
                    row.append(str(val) if val is not None else "")
                writer.writerow(row)

        log.ok(f"CSV 索引已导出: {self._csv_path} ({len(records)} 条)")

    def append_index(self, record: dict):
        """
        追加一条记录到 index.jsonl 和 index.csv

        记录必须已包含完整信息，包括 download_status。
        此方法在文件已写入磁盘后调用。
        """
        record["indexed_at"] = int(time.time())
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with open(self._index_path, "a", encoding="utf-8") as f:
            f.write(line)

        # 同步追加到 CSV
        self._append_csv_row(record)

    def _append_csv_row(self, record: dict):
        """追加单行到 CSV 文件"""
        file_exists = os.path.exists(self._csv_path)
        field_names = [f[0] for f in CSV_FIELDS]
        field_descs = [f[1] for f in CSV_FIELDS]

        with open(self._csv_path, "a", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(field_names)
                writer.writerow(field_descs)
            row = [str(record.get(fn, "")) for fn in field_names]
            writer.writerow(row)
