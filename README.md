# OPAWZ 飞书消息采集器

> 从飞书群聊自动采集文字、图片、文件、视频到本地，构建私有知识库基础资料。
>
> **Phase 1 验证版** — 经测试可稳定拉取 text/image/file/video 全类型消息。

---

## 功能

- 定时轮询飞书群聊（默认 5 秒），拉取新消息
- 自动下载图片、PDF、Word、视频等附件到本地目录
- 文本消息保存为 JSON 文件
- 两种索引格式：
  - `index.jsonl` — 程序读取，每行一条 JSON 记录
  - `index.csv` — **含字段中文说明**，Excel 可直接打开查看
- 运行日志：`logs/polling.log` / `logs/download.log` / `logs/error.log`
- 数据完整性保障：先下载到 `.tmp` → 校验 → 原子重命名 → 再写索引
- 无数据库依赖，纯文件系统

---

## 前置条件

| 项目 | 说明 | 费用 |
|------|------|------|
| 飞书账号 | [feishu.cn](https://www.feishu.cn) 或 [larksuite.com](https://www.larksuite.com) | 免费 |
| 飞书自建应用 | 开发者后台创建，开启机器人能力 | 免费 |
| 群聊 ID | 机器人加入目标群聊后的 chat_id | — |

### 飞书应用配置步骤

1. 打开 [飞书开发者后台](https://open.feishu.cn) → 创建企业自建应用
2. 开启**机器人能力**
3. 添加权限：
   - `im:message:readonly` — 获取单聊、群组消息
   - `im:message.group_msg` — 获取群组中所有消息
4. 发布版本 → 管理员审批
5. 将机器人加入目标群聊
6. 获取群聊 ID：群设置 → 群二维码 → URL 中 `chat_id=oc_xxx`

---

## 快速开始

### Windows

```powershell
# 一键安装启动
.\setup.ps1
```

脚本自动完成 Python 检测/安装、虚拟环境创建、依赖安装、启动服务。

### macOS / Linux

```bash
# 1. 配置
cp .env.example .env
# 编辑 .env，填入 FEISHU_APP_ID、FEISHU_APP_SECRET、CHAT_IDS

# 2. 安装依赖
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. 启动
python run.py
```

### Hermes Agent 部署

参见 [`SETUP_AGENT.md`](./SETUP_AGENT.md) — 面向 AI Agent 的详细安装步骤文档。

---

## 配置说明

编辑 `.env` 文件：

```ini
# 飞书应用凭证（必填）
FEISHU_APP_ID=cli_aab81f4f29b9dbb5
FEISHU_APP_SECRET=xxxxxxxxxxxxxxxxxxxx

# 要监听的群聊 ID（必填，多个用逗号分隔）
CHAT_IDS=oc_86403cb7c76907c3d49273115cb2a90c

# 轮询间隔（秒）
POLL_INTERVAL=5

# 下载文件存放根目录（可修改）
OUTPUT_DIR=output

# 日志级别
LOG_LEVEL=INFO
```

---

## 数据目录结构

```
{OUTPUT_DIR}/
├── index.jsonl         ← 消息索引（JSON Lines，程序用）
├── index.csv           ← 消息索引（CSV，含字段说明，Excel 可打开）
├── texts/{chat_id}/    ← 文本消息（JSON 格式）
│   └── {message_id}.json
├── images/{chat_id}/   ← 下载的图片
│   └── {message_id}_0.jpg
├── videos/{chat_id}/   ← 下载的视频
│   └── {message_id}.mp4
└── files/{chat_id}/    ← 下载的文档
    └── {message_id}.pdf
logs/
├── polling.log         ← 轮询日志
├── download.log        ← 下载日志
└── error.log           ← 错误日志
```

### CSV 索引字段说明

| 字段 | 说明 |
|------|------|
| `message_id` | 消息唯一ID，飞书分配 |
| `chat_id` | 群聊ID，标识消息来自哪个群 |
| `sender_id` | 发送者的用户ID |
| `msg_type` | 消息类型: text(文本)/image(图片)/file(文件)/video(视频)/system(系统) |
| `text` | 消息文本内容（图片/文件为 key） |
| `media_path` | 媒体文件的本地磁盘路径 |
| `download_status` | 下载状态: ok(成功)/failed(失败)/skipped(跳过)/text(纯文本) |
| `download_error` | 下载失败时的错误原因 |
| `created_at` | 消息在飞书上的创建时间（Unix时间戳） |
| `indexed_at` | 本地索引记录时间（Unix时间戳） |

---

## 验证清单

| 功能 | 状态 |
|------|------|
| 文本消息拉取 | ✅ |
| 图片下载 | ✅ |
| 文件/PDF 下载 | ✅ |
| 视频下载 | ✅ |
| CSV 索引（含字段说明） | ✅ |
| 数据完整性保障 | ✅ |
| Windows 一键安装脚本 | ✅ |
| Agent 部署文档 | ✅ |

---

## 技术栈

- Python 3.10+（标准库 + `requests` + `python-dotenv`）
- 飞书开放平台 API（消息拉取 + 资源下载）
- 纯文件系统存储（无数据库）

---

## 项目结构

```
├── run.py                ← 入口脚本
├── feishu_client.py      ← 飞书 API 封装（token/消息/下载）
├── fetcher.py            ← 5 秒轮询引擎
├── downloader.py         ← 媒体下载器（.tmp → 校验 → rename）
├── store.py              ← 文件存储 + JSONL/CSV 索引
├── logger.py             ← JSON 日志 + 终端输出
├── .env.example          ← 配置模板
├── requirements.txt      ← Python 依赖
├── setup.ps1             ← Windows 一键安装脚本
├── SETUP_AGENT.md        ← Hermes Agent 部署文档
└── README.md
```
