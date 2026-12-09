@echo off
rem ============================================================
rem Build the portable release zip: dist\ChunithmStreamkit-<version>.zip
rem   pack.cmd                publish (framework-dependent) + zip
rem   pack.cmd full           publish self-contained (~150MB, no .NET install needed) + zip
rem   pack.cmd ziponly        zip the existing launcher\dist
rem Unzip and run. plugin\ carries the asi + ini template + full web assets,
rem so the launcher can install the plugin without any extra download.
rem NOTE: keep this file ASCII + CRLF; cmd.exe mangles UTF-8 and LF.
rem ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "SRC=launcher\dist"
set "MODE=%~1"
if /i "!MODE!"=="full" (
  call "%~dp0build-launcher.cmd" full
  if errorlevel 1 exit /b 1
  set "SRC=launcher\dist-full"
) else if /i not "!MODE!"=="ziponly" (
  call "%~dp0build-launcher.cmd"
  if errorlevel 1 exit /b 1
)

set "PROJ=launcher\ChunithmStreamkit.Launcher.csproj"
set "VER="
for /f "tokens=3 delims=<>" %%v in ('findstr /c:"<Version>" "%PROJ%"') do set "VER=%%v"
if not defined VER set "VER=0.0.0"

set "NAME=ChunithmStreamkit-!VER!"
if /i "!MODE!"=="full" set "NAME=ChunithmStreamkit-!VER!-full"
set "STAGE=pack\!NAME!"
if not exist "!SRC!\ChunithmStreamkit.Launcher.exe" (
  echo [ERROR] !SRC! missing - run build-launcher.cmd first
  exit /b 1
)

echo == staging !NAME! ==
if exist "pack" rmdir /s /q "pack"
mkdir "!STAGE!" 2>nul
rem launcher bits only: user data (data\) and the legacy top-level web\ never go into the zip
robocopy "!SRC!" "!STAGE!" /e /xd "data" "web" /xf "*.bak" /nfl /ndl /njh /njs /nc /ns /np >nul

rem plugin payload: replace the stub plugin\web with the real assets (skip demo audio)
robocopy "web" "!STAGE!\plugin\web" /e /xd "demo" /nfl /ndl /njh /njs /nc /ns /np >nul
if exist "!STAGE!\plugin\chunithm_streamkit.asi.new-best" del /q "!STAGE!\plugin\chunithm_streamkit.asi.new-best"

rem runtime data must not ship: scores / plays / prefs / accounts / dev screenshots
del /q "!STAGE!\plugin\web\best.json" 2>nul
del /q "!STAGE!\plugin\web\plays.json" 2>nul
del /q "!STAGE!\plugin\web\ui-flags.json" 2>nul
del /q "!STAGE!\plugin\web\best.json.bak-*" 2>nul
del /q "!STAGE!\plugin\web\plays_log*.jsonl" 2>nul
del /q "!STAGE!\plugin\web\_*" 2>nul
rd /s /q "!STAGE!\plugin\web\accounts" 2>nul

rem plugin version (single source: src\main.cpp app.version) -> plugin\VERSION
set "PV="
for /f "tokens=2 delims=()" %%a in ('findstr /c:"app.version = std::string(" "src\main.cpp"') do if not defined PV set "PV=%%~a"
if defined PV (
  echo|set /p="!PV!" > "!STAGE!\plugin\VERSION"
  echo plugin version !PV!
) else (
  echo [WARN] app.version not found in src\main.cpp - plugin\VERSION skipped
)

rem empty data\: the launcher creates its dirs on first run and seeds plugin\web into data\web
mkdir "!STAGE!\data" 2>nul
type nul > "!STAGE!\data\.keep"

rem docs: README + the Chinese manual only (skip AGENTS.md / HANDOFF.md)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem '*.md' | Where-Object { $_.Name -notmatch '^(AGENTS|HANDOFF)' } | Copy-Item -Destination '!STAGE!' -Force -ErrorAction SilentlyContinue"

echo == zipping ==
if not exist "dist" mkdir "dist"
if exist "dist\!NAME!.zip" del /q "dist\!NAME!.zip"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'pack\!NAME!\*' -DestinationPath 'dist\!NAME!.zip' -CompressionLevel Optimal -Force"
if errorlevel 1 exit /b 1

for %%f in ("dist\!NAME!.zip") do echo done -^> %%~ff
exit /b 0
