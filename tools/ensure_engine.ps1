# Starts the demo engine's supervisor when no engine is running. Run by the scheduled task
# "JARVIS engine watchdog" (at logon and every 5 minutes). The switch on System > Engine controls
# writes data\engine_keepalive.off, which makes this script do nothing.
$repo = Split-Path -Parent $PSScriptRoot
if (Test-Path (Join-Path $repo 'data\engine_keepalive.off')) { exit 0 }
$running = Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -match 'hm_supervisor\.py|HM_start\.py' }
if ($running) { exit 0 }
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { $py = 'C:\Python314\python.exe' }
# Created through WMI so the engine is not a child of this task (or of any app that updates itself).
# Always "demo": with no argument HM_start.py picks the account itself and can pick live.
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = "cmd.exe /c `"`"$py`" tools\hm_supervisor.py demo > NUL 2>&1`""
    CurrentDirectory = $repo
} | Out-Null
