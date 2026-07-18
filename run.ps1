# Wrapper: loads secrets/config from .env and runs server.py.
# Any arguments given to this script are passed straight through to server.py,
# e.g.: .\run.ps1 --fake-serial
#       .\run.ps1 --port COM3 --playlist PLsomeOtherPlaylist

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$EnvFile = Join-Path $ScriptDir ".env"

if (-not (Test-Path $EnvFile)) {
    Write-Error "Missing $EnvFile (expected YOUTUBE_API_KEY and YOUTUBE_PLAYLIST_ID)"
    exit 1
}

Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -eq "" -or $line.StartsWith("#")) { return }
    $key, $value = $line.Split("=", 2)
    [System.Environment]::SetEnvironmentVariable($key.Trim(), $value.Trim(), "Process")
}

python "$ScriptDir\server.py" @args
