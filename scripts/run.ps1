# AI 个性化学习规划与辅导系统 —— 启动脚本（Windows PowerShell）
#
# 用法：
#   .\scripts\run.ps1              # 默认 8000 端口，不自动重载
#   .\scripts\run.ps1 -Port 8080   # 自定义端口
#   .\scripts\run.ps1 -Reload      # 开发模式（改代码自动重载）
#
# 如果脚本执行被策略禁止，先运行一次：
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
param(
    [int]$Port = 8000,
    [switch]$Reload
)

$ErrorActionPreference = "Stop"

# 切到项目根目录（脚本在 scripts/ 下，根目录是上一级）
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# ---------- 定位 Python ----------
$python = $null
if ($env:PYTHON_BIN) {
    $python = $env:PYTHON_BIN
} elseif (Test-Path ".\\.venv\\Scripts\\python.exe") {
    $python = ".\\.venv\\Scripts\\python.exe"
} else {
    $candidates = @(
        "D:\\Anaconda\\envs\\llm_study\\python.exe",
        "$env:USERPROFILE\\anaconda3\\envs\\llm_study\\python.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { $python = $c; break }
    }
    if (-not $python) {
        $cmd = Get-Command python -ErrorAction SilentlyContinue
        if ($cmd) { $python = $cmd.Source }
    }
}

if (-not $python) {
    Write-Host "[错误] 找不到 Python 解释器。" -ForegroundColor Red
    Write-Host "请先创建虚拟环境并安装依赖：" -ForegroundColor Yellow
    Write-Host "  python -m venv .venv" -ForegroundColor Yellow
    Write-Host "  .\\.venv\\Scripts\\Activate.ps1" -ForegroundColor Yellow
    Write-Host "  pip install -r requirements.txt" -ForegroundColor Yellow
    exit 1
}

# ---------- 检查 .env ----------
if (-not (Test-Path ".env")) {
    Write-Host "[提示] 未找到 .env，正在从 .env.example 复制..." -ForegroundColor Yellow
    Copy-Item ".env.example" ".env"
    Write-Host "[提示] 请先编辑 .env 填入 API Key，再重新运行本脚本。" -ForegroundColor Yellow
    exit 1
}

Write-Host "Python : $python" -ForegroundColor Cyan
Write-Host "地址   : http://127.0.0.1:$Port" -ForegroundColor Cyan
Write-Host "文档   : http://127.0.0.1:$Port/docs" -ForegroundColor Cyan

$args = @("-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "$Port")
if ($Reload) { $args += "--reload" }

& $python @args