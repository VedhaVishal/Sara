# One-time setup on a new machine.
#   powershell -ExecutionPolicy Bypass -File setup.ps1               # daily fetch at 09:00
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Time 07:30
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -NoSchedule
param(
    [string]$Time = "09:00",
    [switch]$NoSchedule
)
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

Write-Host "== Sara setup in $Root" -ForegroundColor Cyan

# 1. Python
$py = $null
foreach ($cmd in @("py -3", "python")) {
    try {
        $v = & ([scriptblock]::Create("$cmd --version")) 2>$null
        if ($v -match "Python 3\.(\d+)" -and [int]$Matches[1] -ge 10) { $py = $cmd; break }
    } catch {}
}
if (-not $py) { throw "Python 3.10+ not found. Install it from https://www.python.org/downloads/ (tick 'Add to PATH') and re-run." }
Write-Host "Using $py ($v)"

# 2. Virtual env + packages + browser
if (-not (Test-Path "$Root\.venv")) { & ([scriptblock]::Create("$py -m venv `"$Root\.venv`"")) }
$venvPy = "$Root\.venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip -q
& $venvPy -m pip install -r "$Root\requirements.txt" -q
& $venvPy -m playwright install chromium

# 3. Daily job fetch (Windows Task Scheduler). Runs missed fetches when the laptop wakes up.
if (-not $NoSchedule) {
    # pythonw has no window, so the fetch can't be cut off by closing one.
    $action = New-ScheduledTaskAction -Execute "$Root\.venv\Scripts\pythonw.exe" -Argument "-m sara.ingest" -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -Daily -At $Time
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
    Register-ScheduledTask -TaskName "Sara Daily Job Fetch" -Action $action -Trigger $trigger -Settings $settings `
        -Description "Fetch new job postings for Sara (duplicates are skipped)" -Force | Out-Null
    Write-Host "Scheduled daily fetch at $Time (task: 'Sara Daily Job Fetch')." -ForegroundColor Green
}

if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    Write-Host ""
    Write-Host "Optional: install Claude Code (https://claude.com/claude-code) and run 'claude' once to sign in." -ForegroundColor Yellow
    Write-Host "Sara uses it to read your resume, tailor it per job and draft HR emails."
}

Write-Host ""
Write-Host "Done. Start Sara with start.bat (or: .venv\Scripts\python -m sara)" -ForegroundColor Green
Write-Host "First launch opens a short profile setup; fill it in once."
