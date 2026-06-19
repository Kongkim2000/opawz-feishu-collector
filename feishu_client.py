"""
飞书 API 客户端封装

职责:
  - 获取 tenant_access_token（自动续期）
  - 拉取群聊历史消息列表
  - 获取单条消息详情
  - 下载消息中的资源文件（图片/视频）

用法:
  client = FeishuClient(APP_ID, APP_SECRET)
  msgs = client.get_messages(chat_id, start_time=1718550000)
  data = client.download_resource(message_id, file_key, "image")
"""

import json
import time
import urllib.request
import urllib.error
import urllib.parse
from typing import Any

from logger import get_logger

log = get_logger("feishu_api")

# 飞书国内版 / Lark 国际版 API 地址
#   国内版: https://open.feishu.cn/open-apis
#   国际版: https://open.larksuite.com/open-apis
DEFAULT_BASE_URL = "https://open.feishu.cn/open-apis"

# 飞书 API 返回结果体中字段 -> 名称映射
_API_FIELDS = {
    "message_id": "message_id",
    "chat_id": "chat_id",
    "sender_id": "sender.id",
    "msg_type": "msg_type",
    "content": "content",
    "create_time": "create_time",
}


class FeishuError(Exception):
    """飞书 API 错误"""
    def __init__(self, code: int, msg: str):
        self.code = code
        super().__init__(f"[{code}] {msg}")


class FeishuClient:
    def __init__(self, app_id: str, app_secret: str, base_url: str | None = None):
        self._app_id = app_id
        self._app_secret = app_secret
        self._base_url = base_url or DEFAULT_BASE_URL
        self._token: str | None = None
        self._token_expires_at: float = 0

    # ── 凭证管理 ──────────────────────────────────────

    def _get_token(self) -> str:
        """获取 tenant_access_token，自动续期（有效期 2 小时，提前 10 分钟刷新）"""
        if self._token and time.time() < self._token_expires_at - 600:
            return self._token

        url = f"{self._base_url}/auth/v3/tenant_access_token/internal"
        body = json.dumps({"app_id": self._app_id, "app_secret": self._app_secret}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise FeishuError(e.code, f"token 请求失败: {e.reason}") from e

        if data.get("code") != 0:
            raise FeishuError(data.get("code", -1), data.get("msg", "未知错误"))

        self._token = data["tenant_access_token"]
        self._token_expires_at = time.time() + data.get("expire", 7200)
        log.ok(f"token 获取成功，有效期 {data.get('expire', 7200)}s")
        return self._token

    # ── 通用请求 ──────────────────────────────────────

    def _request(self, method: str, path: str, params: dict | None = None, raw: bool = False) -> Any:
        """发起到飞书 API 的请求，自动重试 3 次（指数退避）"""
        token = self._get_token()
        url = f"{self._base_url}{path}"
        if params:
            qs = urllib.parse.urlencode(params, doseq=True)
            url = f"{url}?{qs}"

        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        })
        req.method = method

        max_retries = 3
        for attempt in range(max_retries):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    if raw:
                        return resp.read()
                    return json.loads(resp.read())
            except urllib.error.HTTPError as e:
                body = e.read().decode(errors="replace")
                if attempt < max_retries - 1:
                    wait = 2 ** attempt
                    log.warn(f"API 请求失败，{wait}s 后重试 (attempt {attempt + 1}/{max_retries})",
                             path=path, status=e.code, body=body[:200])
                    time.sleep(wait)
                    # token 可能过期，强制刷新
                    self._token = None
                    continue
                raise FeishuError(e.code, f"API 请求失败: {e.reason} | {body[:300]}") from e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if attempt < max_retries - 1:
                    wait = 2 ** attempt
                    log.warn(f"网络错误，{wait}s 后重试 (attempt {attempt + 1}/{max_retries})",
                             path=path, error=str(e))
                    time.sleep(wait)
                    continue
                raise FeishuError(-1, f"网络错误: {e}") from e

    # ── 消息相关 ──────────────────────────────────────

    def get_messages(self, chat_id: str, start_time: int | None = None,
                     page_size: int = 50) -> list[dict]:
        """
        拉取群聊消息列表

        参数:
          chat_id:    群聊 ID
          start_time: 起始时间戳（秒），不传则拉最近消息
          page_size:  每页条数 (1-50)
        返回:
          消息列表，按时间升序（旧→新）
        """
        params = {
            "container_id_type": "chat",
            "container_id": chat_id,
            "page_size": str(page_size),
            "sort_type": "ByCreateTimeAsc",
        }
        if start_time:
            params["start_time"] = str(start_time)

        all_msgs: list[dict] = []
        page_token: str | None = None

        while True:
            if page_token:
                params["page_token"] = page_token
            data = self._request("GET", "/im/v1/messages", params)
            body = data.get("data", {})
            items = body.get("items", [])
            all_msgs.extend(items)

            if not body.get("has_more"):
                break
            page_token = body.get("page_token")

        return all_msgs

    def get_message_detail(self, message_id: str) -> dict:
        """获取单条消息内容"""
        data = self._request("GET", f"/im/v1/messages/{message_id}")
        return data.get("data", {}).get("items", [{}])[0]

    # ── 资源下载 ──────────────────────────────────────

    def download_resource(self, message_id: str, file_key: str,
                          resource_type: str = "image") -> bytes:
        """
        下载消息中的资源文件（图片/视频/文件）

        参数:
          message_id:     消息 ID
          file_key:       资源 Key（消息内容 JSON 中的 image_key / file_key）
          resource_type:  资源类型: image / file
        返回:
          文件二进制内容
        抛出:
          FeishuError: 下载失败（HTTP 4xx/5xx）
        """
        path = f"/im/v1/messages/{message_id}/resources/{file_key}?type={resource_type}"
        return self._request("GET", path, raw=True)

    # ── 工具方法 ──────────────────────────────────────

    @staticmethod
    def parse_content(msg: dict) -> dict:
        """解析消息 body.content 字段（JSON 字符串 → dict）"""
        body = msg.get("body", {})
        raw = body.get("content", "{}") if isinstance(body, dict) else "{}"
        try:
            return json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            return {"text": raw}

    @staticmethod
    def extract_image_keys(content: dict) -> list[str]:
        """从消息内容中提取所有 image_key"""
        keys = []
        # 单图消息
        if "image_key" in content:
            keys.append(content["image_key"])
        # 合并消息中的多图
        if "items" in content:
            for item in content["items"]:
                if isinstance(item, dict):
                    ikey = item.get("image_key") or item.get("file_key", "")
                    if ikey:
                        keys.append(ikey)
        return keys

    @staticmethod
    def extract_file_keys(content: dict) -> list[str]:
        """从消息内容中提取 file_key（视频/文件）"""
        keys = []
        if "file_key" in content:
            keys.append(content["file_key"])
        return keys

    @staticmethod
    def get_chat_ids_from_config(config: dict) -> list[str]:
        """从配置中解析要监听的群聊 ID 列表"""
        raw = config.get("CHAT_IDS", "")
        return [cid.strip() for cid in raw.split(",") if cid.strip()]

    @staticmethod
    def parse_create_time(msg: dict) -> int:
        """解析消息创建时间（毫秒→秒）"""
        t = msg.get("create_time", "0")
        try:
            ms = int(t)
            return ms // 1000 if ms > 1e11 else ms
        except (ValueError, TypeError):
            return 0

    @staticmethod
    def parse_sender_id(msg: dict) -> str:
        """解析发送者 ID，兼容 sender 为 dict、string、或缺失的情况"""
        sender = msg.get("sender", {})
        if not sender:
            return ""
        if isinstance(sender, str):
            return sender
        # sender 是 dict
        sender_id = sender.get("id", "")
        if isinstance(sender_id, dict):
            return sender_id.get("open_id", "") or sender_id.get("user_id", "")
        return str(sender_id)
