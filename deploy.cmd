@echo off
rem ============================================================
rem Deploy to the game folder (the ASI must sit in bin\ root)
rem   deploy.cmd             asi + web
rem   deploy.cmd web         web only
rem   deploy.cmd check       static + launcher self-checks + live asserts
rem   deploy.cmd launcher    build the launcher (C#)
rem ============================================================
setlocal
cd /d "%~dp0"
set "DEST=X:\Game\Chunithm\SDHD - MATE\bin"

if /i "%~1"=="check" goto check
if /i "%~1"=="web" goto web
if /i "%~1"=="launcher" goto launcher

copy /y "build_zig\chunithm_streamkit.asi" "%DEST%\chunithm_streamkit.asi" || goto locked

:web
if exist web\index.html (
  xcopy /y /e /i "web" "%DEST%\chunithm_streamkit\web" >nul
  rem web\demo is ~20MB of demo audio, not needed inside the game folder
  rmdir /s /q "%DEST%\chunithm_streamkit\web\demo" 2>nul
  echo web  -^> %DEST%\chunithm_streamkit\web
)
echo done
exit /b 0

:check
echo == static check ==
python "%~dp0design\check.py"
if errorlevel 1 echo [WARN] static check reported errors
echo.
echo == launcher self-check (game does NOT need to be running) ==
if exist "%~dp0launcher\dist\ChunithmStreamkit.Launcher.exe" (
  python "%~dp0launcher\check-launcher.py"
  python "%~dp0launcher\check-ui.py"
  python "%~dp0launcher\check-install.py"
) else (
  echo [skip] launcher\dist not built - run build-launcher.cmd first
)
echo.
echo == live assertions (start python serve.py 8899 first) ==
python "%~dp0design\check-live.py" 8899
if errorlevel 1 echo [WARN] live assertions failed
exit /b 0

:launcher
echo == publish launcher ==
call "%~dp0build-launcher.cmd"
if errorlevel 1 exit /b 1
exit /b 0

:locked
echo [ERROR] chunithm_streamkit.asi is locked - close the game first
exit /b 1
