@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem ============================================================
rem  danmaku probe: connect Bili/Twitch without starting the game
rem  usage: double-click, or  probe.cmd "other.ini" 30
rem ============================================================

set "INI=X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\chunithm_streamkit.ini"
if not "%~1"=="" set "INI=%~1"
set "SECS=%~2"
if "%SECS%"=="" set "SECS=20"

echo.
echo   ini : %INI%
echo   run : %SECS% seconds
echo ------------------------------------------------------------
echo.
"%~dp0tests\bin\danmaku_probe.exe" "%INI%" %SECS%

echo.
echo ------------------------------------------------------------
if /i "%~3"=="nopause" exit /b 0
echo.
pause
