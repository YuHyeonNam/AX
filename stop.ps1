$ErrorActionPreference='Stop'
$taskPidFile=Join-Path $PSScriptRoot 'data\studio-server.pid'
if (-not (Test-Path -LiteralPath $taskPidFile)) { Write-Host 'No tracked studio server.'; exit 0 }
$taskServerId=[int](Get-Content -LiteralPath $taskPidFile -Raw)
$taskProcess=Get-CimInstance Win32_Process -Filter ('ProcessId = '+$taskServerId)
if ($null -eq $taskProcess) { Write-Host 'Studio is already stopped.'; exit 0 }
if ($taskProcess.Name -notlike 'python*' -or $taskProcess.CommandLine -notmatch 'server\.py') { throw 'Tracked process identity does not match the studio server.' }
$taskPort=if($env:STUDIO_PORT){[int]$env:STUDIO_PORT}else{8765}
$taskState=Invoke-RestMethod ('http://127.0.0.1:'+$taskPort+'/api/state') -TimeoutSec 3 -Proxy $null
if($taskState.service -ne 'ax-security-studio'){throw 'The port belongs to another application.'}
if($taskState.process_id -and [int]$taskState.process_id -ne $taskServerId){throw 'The tracked PID does not match the running studio instance.'}
if(@($taskState.jobs|Where-Object {$_.status -in @('queued','running')}).Count){throw 'Production jobs are active. Cancel or finish them before stopping the server.'}
Stop-Process -Id $taskServerId
Write-Host 'AX Studio stopped.'
