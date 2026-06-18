# Hermes Agent 安装指南

> 目标：在 Windows 主机上部署 OPAWZ 飞书消息采集器。
> 主机环境：无 Python、无开发工具。
> 执行方式：Hermes Agent 自动执行以下全部步骤。

---

## 步骤 1：克隆仓库

```powershell
git clone https://github.com/Kongkim2000/opawz-feishu-collector.git
cd opawz-feishu-collector
```

如果目标主机没有 git，直接下载 ZIP 并解压到目标目录。

---

## 步骤 2：配置飞书凭证

```powershell
# 复制配置模板
copy .env.example .env

# 编辑 .env，填入实际值（Hermes Agent 需从用户处获取）
```

`.env` 文件内容：

```ini
FEISHU_APP_ID=cli_xxxxxxxxxxxxxx       # 从飞书开发者后台获取
FEISHU_APP_SECRET=xxxxxxxxxxxxxxxxxxxx # 从飞书开发者后台获取
CHAT_IDS=oc_xxxxxxxxxxxxx              # 目标群聊 ID，多个用逗号分隔
POLL_INTERVAL=5                        # 轮询间隔（秒）
OUTPUT_DIR=output                      # 下载文件存放目录
LOG_LEVEL=INFO                         # 日志级别
```

### 前置条件（需要用户完成）

1. 注册飞书账号 → [feishu.cn](https://www.feishu.cn) 或 [larksuite.com](https://www.larksuite.com)
2. 创建自建应用 → 飞书开发者后台 → 创建企业自建应用
3. 开启机器人能力 → 应用功能 → 机器人 → 开启
4. 添加权限：
   - `im:message:readonly` — 获取单聊、群组消息
   - `im:message.group_msg` — 获取群组中所有消息
5. 发布应用（需管理员审批）
6. 将机器人加入目标群聊（在群中添加成员）
7. 获取群聊 ID：群设置 → 群二维码 → URL 中的 `chat_id=oc_xxx`

---

## 步骤 3：运行安装脚本

```powershell
# 一键安装（自动检测/下载 Python、创建虚拟环境、安装依赖、启动）
.\setup.ps1
```

脚本自动完成：
1. 检测 Python → 未安装则下载 Python 3.12 并静默安装
2. 创建 `.venv` 虚拟环境
3. 安装 `requirements.txt` 中的依赖
4. 检查 `.env` 配置是否存在
5. 启动采集服务

---

## 步骤 4：验证运行

启动后终端输出示例：

```
========================================
  OPAWZ Phase 1 - 飞书群消息轮询下载器
  Ctrl+C 停止
========================================
[14:30:00] ℹ️  初始化完成
[14:30:00] ℹ️  轮询引擎启动，监听 1 个群聊: [...]
[14:30:01] ✅ token 获取成功
[14:30:02] ✅ 群聊 ...: 0 条新消息
[14:30:07] ✅ 群聊 ...: 0 条新消息
```

- 首次运行会拉取所有历史消息
- 后续每 5 秒轮询一次
- 按 `Ctrl+C` 停止

---

## 步骤 5：数据产出

```
output/
├── index.jsonl       ← 消息索引（JSON Lines 格式，程序读取）
├── index.csv         ← 【新增】消息索引（CSV 格式，Excel 可打开，含字段说明）
├── texts/{chat_id}/   ← 文本消息 JSON 文件
├── images/{chat_id}/  ← 下载的图片
├── videos/{chat_id}/  ← 下载的视频
└── files/{chat_id}/   ← 下载的文件（PDF、文档等）
logs/
├── polling.log       ← 轮询日志
├── download.log     ← 下载日志
└── error.log        ← 错误日志
```

---

## 常见问题

### Q: Python 安装失败
手动下载 https://www.python.org/downloads/ 安装 Python 3.10+，勾选"Add Python to PATH"

### Q: 飞书 API 返回权限错误
检查机器人是否已加入群聊，应用是否已发布，"im:message.group_msg" 权限是否开启

### Q: 下载的文件在哪
默认在 `{OUTPUT_DIR}/` 下，可通过 `.env` 中的 `OUTPUT_DIR` 修改

### Q: 如何修改轮询间隔
修改 `.env` 中的 `POLL_INTERVAL`（单位：秒），最小建议 3 秒

### Q: CSV vs JSONL 区别
- `index.csv` — 可用 Excel/WPS 打开，第一行字段名，第二行中文说明
- `index.jsonl` — 每行一条 JSON 记录，适合程序批量处理

---

## 卸载

```powershell
# 停止服务：按 Ctrl+C
# 删除整个目录
rm -r opawz-feishu-collector
```
