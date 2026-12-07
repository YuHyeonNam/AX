param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$taskRoot = $PSScriptRoot
$taskPort = if ($env:STUDIO_PORT) { [int]$env:STUDIO_PORT } else { 8765 }
$taskUrl = 'http://127.0.0.1:' + $taskPort

function Test-Studio {
    try {
        $taskState = Invoke-RestMethod "$taskUrl/api/state" -TimeoutSec 2 -Proxy $null
        return ($taskState.service -eq 'ax-security-studio' -and $null -ne $taskState.projects)
    } catch { return $false }
}

if (-not (Test-Studio)) {
    $taskPrevious=$null
    try { $taskPrevious=Invoke-RestMethod "$taskUrl/api/state" -TimeoutSec 2 -Proxy $null } catch {}
    if ($null -ne $taskPrevious) { throw 'A previous studio or another application is already using this port. Stop it before starting this version.' }
    $taskPython = Join-Path $taskRoot '.venv-tts\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $taskPython)) { $taskPython = (Get-Command python -ErrorAction Stop).Source }
    $taskData = Join-Path $taskRoot 'data'
    New-Item -ItemType Directory -Path $taskData -Force | Out-Null
    $taskProcess = Start-Process -FilePath $taskPython -ArgumentList '-u','server.py' -WorkingDirectory $taskRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $taskData 'server.stdout.log') -RedirectStandardError (Join-Path $taskData 'server.stderr.log') -PassThru
    $taskProcess.Id | Set-Content (Join-Path $taskData 'studio-server.pid')
    $taskReady = $false
    for ($taskAttempt = 0; $taskAttempt -lt 30; $taskAttempt++) {
        if (Test-Studio) { $taskReady = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $taskReady) { throw "Server did not respond. Check data/server.stderr.log and port 8765." }
}
$taskLive=Invoke-RestMethod "$taskUrl/api/state" -TimeoutSec 3 -Proxy $null
if ($taskLive.process_id) { $taskLive.process_id | Set-Content (Join-Path $taskRoot 'data\studio-server.pid') }
if (-not $NoBrowser) { Start-Process $taskUrl }
Write-Host "Security Shorts Studio is running: $taskUrl"
