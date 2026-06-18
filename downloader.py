"""
媒体文件下载器

下载流程（保证数据完整性）:
  1. 下载到 .tmp 临时文件
  2. 校验文件完整性（大小 > 0）
  3. os.rename() 原子重命名为正式文件
  4. 返回文件信息

如果下载或校验失败，自动清理 .tmp 文件，不会留下脏数据。

用法:
  dl = MediaDownloader(client, output_dir)
  result = dl.download_image(message_id, image_key)
  # → {"status": "ok", "path": "output/images/...", "size": 182340, "elapsed_ms": 234}
"""

import os
import time
from typing import Literal

from feishu_client import FeishuClient, FeishuError
from logger import get_logger

log = get_logger("download")

DownloadResult = dict[
    Literal["status", "path", "size", "elapsed_ms", "error"],
    str | int | None,
]


class MediaDownloader:
    def __init__(self, client: FeishuClient, output_dir: str):
        self._client = client
        self._output_dir = output_dir

    def download_image(self, message_id: str, image_key: str,
                       chat_id: str = "", index: int = 0) -> DownloadResult:
        """下载图片"""
        ext = ".jpg"
        sub_dir = os.path.join(self._output_dir, "images", chat_id)
        filename = f"{message_id}_{index}{ext}"
        return self._download(message_id, image_key, "image", sub_dir, filename)

    def download_video(self, message_id: str, file_key: str,
                       chat_id: str = "") -> DownloadResult:
        """下载视频"""
        sub_dir = os.path.join(self._output_dir, "videos", chat_id)
        filename = f"{message_id}.mp4"
        return self._download(message_id, file_key, "file", sub_dir, filename)

    def download_file(self, message_id: str, file_key: str,
                      chat_id: str = "", ext: str = ".bin") -> DownloadResult:
        """下载其他文件"""
        sub_dir = os.path.join(self._output_dir, "files", chat_id)
        filename = f"{message_id}{ext}"
        return self._download(message_id, file_key, "file", sub_dir, filename)

    # ── 核心下载逻辑 ──────────────────────────────────

    def _download(self, message_id: str, file_key: str,
                  resource_type: str, sub_dir: str, filename: str) -> DownloadResult:
        """
        核心下载方法

        流程:
          1. 创建目标目录
          2. 下载到 .tmp 临时文件
          3. 校验文件完整性 (>0 字节)
          4. os.rename() 原子重命名
          5. 返回成功结果

        任何步骤失败 → 清理 .tmp → 返回失败结果
        """
        os.makedirs(sub_dir, exist_ok=True)
        tmp_path = os.path.join(sub_dir, f".{filename}.tmp")
        final_path = os.path.join(sub_dir, filename)
        start = time.time()

        try:
            # ── 1. 下载到临时文件 ────────────────────
            data = self._client.download_resource(message_id, file_key, resource_type)

            with open(tmp_path, "wb") as f:
                f.write(data)
            file_size = len(data)

            # ── 2. 完整性校验 ────────────────────────
            if file_size == 0:
                self._clean_tmp(tmp_path)
                elapsed = int((time.time() - start) * 1000)
                log.fail("下载文件为空", file=filename, elapsed_ms=elapsed)
                return {"status": "failed", "path": "", "size": 0,
                        "elapsed_ms": elapsed, "error": "empty file"}

            # ── 3. 原子重命名 ────────────────────────
            os.rename(tmp_path, final_path)

            elapsed = int((time.time() - start) * 1000)
            log.ok("下载完成", file=filename, size=file_size, elapsed_ms=elapsed)
            return {"status": "ok", "path": final_path, "size": file_size,
                    "elapsed_ms": elapsed, "error": None}

        except FeishuError as e:
            self._clean_tmp(tmp_path)
            elapsed = int((time.time() - start) * 1000)
            log.fail("下载失败", file=filename, error=str(e), elapsed_ms=elapsed)
            return {"status": "failed", "path": "", "size": 0,
                    "elapsed_ms": elapsed, "error": str(e)}

        except (OSError, IOError) as e:
            self._clean_tmp(tmp_path)
            elapsed = int((time.time() - start) * 1000)
            log.fail("文件写入失败", file=filename, error=str(e), elapsed_ms=elapsed)
            return {"status": "failed", "path": "", "size": 0,
                    "elapsed_ms": elapsed, "error": str(e)}

    @staticmethod
    def _clean_tmp(tmp_path: str):
        """安全清理临时文件"""
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
