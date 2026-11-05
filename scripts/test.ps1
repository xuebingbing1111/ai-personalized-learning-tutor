# AI 个性化学习规划与辅导系统 —— 测试脚本（Windows PowerShell）
#
# 用法：
#   .\scripts\test.ps1            # 跑全部用例
#   .\scripts\test.ps1 -Filter chat   # 只跑名字含 chat 的用例
#   .\scripts\test.ps1 -- -x -vv      # 透传任意 pytest 参数
param(
    [string]$Filter = "",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Extra
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = $null
if ($env:PYTHON_BIN) {
    $python = $env:PYTHON_BIN
} elseif (Test-Path ".\\.venv\\Scripts\\python.exe") {
    $python = ".\\.venv\\Scripts\\python.exe"
} else {
    foreach ($c in @("D:\\Anaconda\\envs\\llm_study\\python.exe",
                     "$env:USERPROFILE\\anaconda3\\envs\\llm_study\\python.exe")) {
        if (Test-Path $c) { $python = $c; break }
    }
    if (-not $python) {
        $cmd = Get-Command python -ErrorAction SilentlyContinue
        if ($cmd) { $python = $cmd.Source }
    }
}

if (-not $python) {
    Write-Host "[错误] 找不到 Python 解释器。" -ForegroundColor Red
    exit 1
}

$pytestArgs = @("-m", "pytest")
if ($Filter) { $pytestArgs += "-k"; $pytestArgs += $Filter }
if ($Extra)  { $pytestArgs += $Extra }

Write-Host "启动测试：$python $($pytestArgs -join ' ')" -ForegroundColor Cyan
& $python @pytestArgs
exit $LASTEXITCODE