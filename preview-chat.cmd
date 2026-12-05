@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem ============================================================
rem  Preview the danmaku overlay WITHOUT starting the game.
rem  Uses the real Bili/Twitch sources from the ini.
rem  usage: double-click            (real sources + demo filler)
rem         preview-chat.cmd real    (real sources only)
rem ============================================================

set "INI=X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\chunithm_streamkit.ini"
set "WEB=%~dp0web"
set "DEMO=--demo"
if /i "%~1"=="real" set "DEMO="

echo.
echo   ini : %INI%
echo   page: http://127.0.0.1:8770/chat.html
if not "%DEMO%"=="" echo   demo: on  (fake lines every 2.5s so you can see layout)
echo.
echo   NOTE: port 8770 is the plugin port - close the game first.
echo ------------------------------------------------------------

start "" http://127.0.0.1:8770/chat.html
"%~dp0tests\bin\chatd.exe" "%INI%" "%WEB%" %DEMO%

echo.
pause
