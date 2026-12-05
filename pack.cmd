@echo off
rem ============================================================
rem Build the portable release zip: dist\ChunithmStreamkit-<version>.zip
rem   pack.cmd            publish the launcher, then zip
rem   pack.cmd ziponly    zip the existing launcher\dist
rem Unzip and run. plugin\ is inside, so the launcher can install
rem the plugin without any extra download.
rem NOTE: keep this file ASCII + CRLF; cmd.exe mangles UTF-8 and LF.
rem ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

if /i not "%~1"=="ziponly" (
  call "%~dp0build-launcher.cmd"
  if errorlevel 1 exit /b 1
)

set "PROJ=launcher\ChunithmStreamkit.Launcher.csproj"
set "VER="
for /f "tokens=3 delims=<>" %%v in ('findstr /c:"<Version>" "%PROJ%"') do set "VER=%%v"
if not defined VER set "VER=0.0.0"

set "NAME=ChunithmStreamkit-!VER!"
set "STAGE=pack\!NAME!"
if not exist "launcher\dist\ChunithmStreamkit.Launcher.exe" (
  echo [ERROR] launcher\dist missing - run build-launcher.cmd first
  exit /b 1
)

echo == staging !NAME! ==
if exist "pack" rmdir /s /q "pack"
mkdir "!STAGE!" 2>nul
robocopy "launcher\dist" "!STAGE!" /e /nfl /ndl /njh /njs /nc /ns /np >nul
rem docs: README + the Chinese manual only (skip AGENTS.md / HANDOFF.md)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem '*.md' | Where-Object { $_.Name -notmatch '^(AGENTS|HANDOFF)' } | Copy-Item -Destination '!STAGE!' -Force -ErrorAction SilentlyContinue"

echo == zipping ==
if not exist "dist" mkdir "dist"
if exist "dist\!NAME!.zip" del /q "dist\!NAME!.zip"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'pack\!NAME!\*' -DestinationPath 'dist\!NAME!.zip' -CompressionLevel Optimal -Force"
if errorlevel 1 exit /b 1

for %%f in ("dist\!NAME!.zip") do echo done -^> %%~ff
exit /b 0
