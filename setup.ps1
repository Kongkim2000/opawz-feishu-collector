<#
.SYNOPSIS
  OPAWZ Feishu Message Collector — Windows 一键安装与启动脚本
.DESCRIPTION
  自动检测 Python 环境，缺失则下载安装，创建虚拟环境，安装依赖，启动采集服务。
  适用于 Hermes Agent 自动执行或人工双击运行。
#>

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  OPAWZ 飞书消息采集器 - Windows 安装脚本" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# ── 1. 检查 Python ──────────────────────────────────
$python = $null
try {
    $python = (Get-Command "python" -ErrorAction Stop).Source
    $ver = & $python --version 2>&1
    Write-Host "[1/4] ✅ Python 已安装: $ver" -ForegroundColor Green
} catch {
    Write-Host "[1/4] ⏳ Python 未安装，开始下载..." -ForegroundColor Yellow
    $url = "https://www.python.org/ftp/python/3.12.3/python-3.12.3-amd64.exe"
    $installer = "$env:TEMP\python-installer.exe"
    try {
        Invoke-WebRequest -Uri $url -OutFile $installer -UseBasicParsing
    } catch {
        Write-Host "❌ 下载失败，请手动安装 Python 3.10+ https://python.org" -ForegroundColor Red
        exit 1
    }
    Write-Host "     安装 Python 3.12 (静默安装)..." -ForegroundColor Yellow
    Start-Process -Wait -FilePath $installer -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1"
    Remove-Item $installer -Force
    try {
        $python = (Get-Command "python" -ErrorAction Stop).Source
        $ver = & $python --version 2>&1
        Write-Host "      ✅ 安装完成: $ver" -ForegroundColor Green
    } catch {
        Write-Host "❌ 安装后仍找不到 python，请手动重启终端后重试" -ForegroundColor Red
        exit 1
    }
}

# ── 2. 创建虚拟环境 ─────────────────────────────────
$venvDir = Join-Path $ProjectDir ".venv"
if (-not (Test-Path $venvDir)) {
    Write-Host "[2/4] ⏳ 创建虚拟环境..." -ForegroundColor Yellow
    & $python -m venv $venvDir
    if ($LASTEXITCODE -ne 0) {
        Write-Host "❌ 虚拟环境创建失败" -ForegroundColor Red
        exit 1
    }
    Write-Host "      ✅ 虚拟环境已创建: .venv" -ForegroundColor Green
} else {
    Write-Host "[2/4] ✅ 虚拟环境已存在" -ForegroundColor Green
}

# 激活虚拟环境
$pip = Join-Path $venvDir "Scripts\pip.exe"
$pythonVenv = Join-Path $venvDir "Scripts\python.exe"

# ── 3. 安装依赖 ─────────────────────────────────────
Write-Host "[3/4] ⏳ 安装依赖..." -ForegroundColor Yellow
& $pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ 依赖安装失败" -ForegroundColor Red
    exit 1
}
Write-Host "      ✅ 依赖安装完成" -ForegroundColor Green

# ── 4. 检查配置 ─────────────────────────────────────
$envFile = Join-Path $ProjectDir ".env"
if (-not (Test-Path $envFile)) {
    Write-Host "[4/4] ⚠️  .env 文件不存在" -ForegroundColor Yellow
    Write-Host "      复制 .env.example 为 .env 并填入飞书凭证:" -ForegroundColor Yellow
    Write-Host "        cp .env.example .env" -ForegroundColor Gray
    Write-Host "      或者手动创建 .env，填入:" -ForegroundColor Yellow
    Write-Host "        FEISHU_APP_ID=cli_xxx" -ForegroundColor Gray
    Write-Host "        FEISHU_APP_SECRET=xxx" -ForegroundColor Gray
    Write-Host "        CHAT_IDS=oc_xxx" -ForegroundColor Gray
    exit 1
} else {
    Write-Host "[4/4] ✅ .env 配置已存在" -ForegroundColor Green
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  所有就绪！启动服务..." -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# ── 启动 ─────────────────────────────────────────────
& $pythonVenv run.py
