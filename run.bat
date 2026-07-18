@echo off
REM Wrapper: loads secrets/config from .env and runs server.py.
REM Any arguments given to this script are passed straight through to server.py,
REM e.g.: run.bat --fake-serial
REM       run.bat --port COM3 --playlist PLsomeOtherPlaylist

setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
set "ENV_FILE=%SCRIPT_DIR%.env"

if not exist "%ENV_FILE%" (
    echo Missing %ENV_FILE% ^(expected YOUTUBE_API_KEY and YOUTUBE_PLAYLIST_ID^) 1>&2
    exit /b 1
)

for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%ENV_FILE%") do (
    if not "%%A"=="" (
        set "%%A=%%B"
    )
)

python "%SCRIPT_DIR%server.py" %*

endlocal
