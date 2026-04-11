param(
    [string]$ServiceName = "WeComABSync",
    [string]$DisplayName = "WeCom A-B Sync Service",
    [string]$Description = "Enterprise WeCom A/B SmartSheet sync service",
    [string]$NssmPath = "C:\nssm\nssm.exe",
    [string]$PythonExe = "python",
    [string]$AppDir = "D:\wechat swap",
    [string]$DbPath = "D:\wechat-data\wecom_sync.sqlite3",
    [string]$AdminHost = "127.0.0.1",
    [string]$AdminPort = "8765",
    [string]$PollIntervalSeconds = "30",
    [string]$CorpId = "",
    [string]$AppSecret = "",
    [string]$BDocId = "",
    [string]$BSheetId = "",
    [string]$BViewId = "",
    [string]$DefaultSpaceId = "",
    [string]$DefaultFatherId = ""
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $NssmPath)) {
    throw "未找到 nssm.exe：$NssmPath"
}

if (-not (Test-Path -LiteralPath $AppDir)) {
    throw "未找到应用目录：$AppDir"
}

$resolvedPython = (Get-Command $PythonExe -ErrorAction Stop).Source
$serviceExists = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue

if ($serviceExists) {
    Write-Host "服务已存在，先停止并移除旧服务：$ServiceName"
    & $NssmPath stop $ServiceName | Out-Null
    & $NssmPath remove $ServiceName confirm | Out-Null
}

$stdoutLog = Join-Path $AppDir "service.stdout.log"
$stderrLog = Join-Path $AppDir "service.stderr.log"

& $NssmPath install $ServiceName $resolvedPython "-m" "wecom_sync" | Out-Null
& $NssmPath set $ServiceName AppDirectory $AppDir | Out-Null
& $NssmPath set $ServiceName DisplayName $DisplayName | Out-Null
& $NssmPath set $ServiceName Description $Description | Out-Null
& $NssmPath set $ServiceName Start SERVICE_AUTO_START | Out-Null
& $NssmPath set $ServiceName AppStdout $stdoutLog | Out-Null
& $NssmPath set $ServiceName AppStderr $stderrLog | Out-Null
& $NssmPath set $ServiceName AppRotateFiles 1 | Out-Null
& $NssmPath set $ServiceName AppRotateOnline 1 | Out-Null
& $NssmPath set $ServiceName AppRotateSeconds 86400 | Out-Null
& $NssmPath set $ServiceName AppRotateBytes 10485760 | Out-Null

$envPairs = @(
    "PYTHONDONTWRITEBYTECODE=1",
    "WECOM_DB_PATH=$DbPath",
    "WECOM_ADMIN_HOST=$AdminHost",
    "WECOM_ADMIN_PORT=$AdminPort",
    "WECOM_POLL_INTERVAL_SECONDS=$PollIntervalSeconds"
)

if ($CorpId) { $envPairs += "WECOM_CORP_ID=$CorpId" }
if ($AppSecret) { $envPairs += "WECOM_APP_SECRET=$AppSecret" }
if ($BDocId) { $envPairs += "WECOM_B_DOCID=$BDocId" }
if ($BSheetId) { $envPairs += "WECOM_B_SHEET_ID=$BSheetId" }
if ($BViewId) { $envPairs += "WECOM_B_VIEW_ID=$BViewId" }
if ($DefaultSpaceId) { $envPairs += "WECOM_DEFAULT_SPACE_ID=$DefaultSpaceId" }
if ($DefaultFatherId) { $envPairs += "WECOM_DEFAULT_FATHER_ID=$DefaultFatherId" }

$envBlock = [string]::Join("`0", $envPairs) + "`0"
& $NssmPath set $ServiceName AppEnvironmentExtra $envBlock | Out-Null

Write-Host "服务安装完成：$ServiceName"
Write-Host "启动命令：nssm start $ServiceName"
Write-Host "查看状态：Get-Service -Name $ServiceName"
