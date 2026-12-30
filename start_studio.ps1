<#
.SYNOPSIS
    Launches Story-to-Video AI Studio (FastAPI backend + Flutter Windows desktop app).
.DESCRIPTION
    Checks prerequisites (backend\.venv, ffmpeg on PATH, Release frontend.exe),
    reuses an existing healthy backend on -Port if already running, otherwise starts
    a hidden uvicorn process, waits for /health, runs the desktop app, and stops
    only the backend process started by this launcher when the app exits.
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [int]$HealthTimeoutSeconds = 20
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = $PSScriptRoot
$BackendDir = Join-Path $RepoRoot 'backend'
$PythonExe = Join-Path $BackendDir '.venv\Scripts\python.exe'
$FrontendExe = Join-Path $RepoRoot 'frontend\build\windows\x64\runner\Release\frontend.exe'
$LogPath = Join-Path $RepoRoot 'storage\logs\backend.log'
$HealthUrl = "http://127.0.0.1:$Port/health"

if (-not (Test-Path -LiteralPath $PythonExe)) {
    Write-Error "Backend Python venv not found at: $PythonExe"
    exit 1
}

if (-not (Test-Path -LiteralPath $FrontendExe)) {
    Write-Error "Windows Release executable not found at: $FrontendExe`nBuild it first with: Set-Location frontend; flutter build windows --release"
    exit 1
}

$FfmpegCmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
if ($null -eq $FfmpegCmd) {
    Write-Warning "FFmpeg was not found on PATH. Story editing and uploads will work, but local video rendering/export requires FFmpeg."
} else {
    Write-Host "FFmpeg detected: $($FfmpegCmd.Source)" -ForegroundColor DarkGray
}

function Test-BackendHealth {
    param([string]$Url)
    try {
        $resp = Invoke-RestMethod -Uri $Url -Method Get -TimeoutSec 2
        return ($null -ne $resp -and $resp.status -eq 'ok')
    } catch {
        return $false
    }
}

$StartedBackend = $false
$BackendProc = $null

try {
    if (Test-BackendHealth -Url $HealthUrl) {
        Write-Host "Backend already running and healthy on $HealthUrl (reusing existing process)." -ForegroundColor Cyan
    } else {
        Write-Host "Starting FastAPI backend on http://127.0.0.1:$Port ..." -ForegroundColor Gray
        $UvicornArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port")
        $BackendProc = Start-Process -FilePath $PythonExe `
            -ArgumentList $UvicornArgs `
            -WorkingDirectory $BackendDir `
            -WindowStyle Hidden `
            -PassThru
        $StartedBackend = $true

        $Deadline = (Get-Date).AddSeconds([Math]::Max(5, $HealthTimeoutSeconds))
        $Ready = $false
        while ((Get-Date) -lt $Deadline) {
            if ($BackendProc.HasExited) {
                break
            }
            if (Test-BackendHealth -Url $HealthUrl) {
                $Ready = $true
                break
            }
            Start-Sleep -Milliseconds 500
        }

        if (-not $Ready) {
            Write-Error "Backend failed to become healthy at $HealthUrl within ${HealthTimeoutSeconds}s. Check logs at: $LogPath"
            exit 1
        }
        Write-Host "Backend ready at $HealthUrl (PID $($BackendProc.Id))." -ForegroundColor Green
    }

    Write-Host "Launching Story-to-Video AI Studio..." -ForegroundColor Gray
    $FrontendProc = Start-Process -FilePath $FrontendExe -WorkingDirectory (Split-Path $FrontendExe -Parent) -Wait -PassThru
    exit $FrontendProc.ExitCode
} finally {
    if ($StartedBackend -and $null -ne $BackendProc -and -not $BackendProc.HasExited) {
        Write-Host "Stopping backend process started by launcher (PID $($BackendProc.Id))..." -ForegroundColor DarkGray
        try {
            Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
        } catch {
            Write-Warning "Could not stop backend PID $($BackendProc.Id): $($_.Exception.Message)"
        }
    }
}
