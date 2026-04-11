param(
    [string]$ServiceName = "WeComABSync",
    [string]$NssmPath = "C:\nssm\nssm.exe"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $NssmPath)) {
    throw "未找到 nssm.exe：$NssmPath"
}

$serviceExists = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if (-not $serviceExists) {
    Write-Host "服务不存在：$ServiceName"
    exit 0
}

& $NssmPath stop $ServiceName | Out-Null
& $NssmPath remove $ServiceName confirm | Out-Null
Write-Host "服务已移除：$ServiceName"
