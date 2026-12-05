@echo off
rem ============================================================
rem TEST BUILD launcher: behaves like a brand-new user on every launch.
rem   --fresh -> state dir = %TEMP%\ChunithmStreamkit-fresh, wiped at start
rem   no game_bin memory, no auth.txt (B站/Twitch 凭据都不读), no queue,
rem   fresh WebView2 profile (guide card and switch memory reset too)
rem NOTE: keep this file ASCII + CRLF.
rem ============================================================
setlocal
cd /d "%~dp0"
set "EXE=launcher\dist\ChunithmStreamkit.Launcher.exe"
if not exist "%EXE%" (
  echo [ERROR] launcher\dist not built - run build-launcher.cmd first
  pause
  exit /b 1
)
echo.
echo   TEST MODE  --  fresh user on every start
echo   state dir: %TEMP%\ChunithmStreamkit-fresh  (deleted at startup)
echo   account / queue / switch memory are NOT loaded
echo.
start "" "%EXE%" --fresh %*
exit /b 0
