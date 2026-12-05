@echo off
rem ============================================================
rem Build the launcher (C# WinForms + WebView2)
rem Usage: build-launcher.cmd          publish -> launcher\dist
rem        build-launcher.cmd debug    quick debug build
rem Requires: .NET SDK 6 or newer.
rem ============================================================
setlocal
cd /d "%~dp0"

where dotnet >nul 2>nul
if errorlevel 1 (
  echo [ERROR] dotnet SDK not found. Install .NET SDK 6+ and retry.
  exit /b 1
)

if /i "%~1"=="debug" goto dbg
if /i "%~1"=="full" goto full

echo == publish launcher ==
dotnet publish launcher\ChunithmStreamkit.Launcher.csproj -c Release -r win-x64 --self-contained false -o launcher\dist
if errorlevel 1 exit /b 1
echo.
echo done -^> %~dp0launcher\dist\ChunithmStreamkit.Launcher.exe
exit /b 0

:full
rem self-contained .NET  ~150MB
echo == publish launcher (self-contained) ==
dotnet publish launcher\ChunithmStreamkit.Launcher.csproj -c Release -r win-x64 --self-contained true -o launcher\dist-full
if errorlevel 1 exit /b 1
echo.
echo done -^> %~dp0launcher\dist-full\ChunithmStreamkit.Launcher.exe
exit /b 0

:dbg
echo == debug build ==
dotnet build launcher\ChunithmStreamkit.Launcher.csproj -c Debug
if errorlevel 1 exit /b 1
echo.
echo done -^> %~dp0launcher\bin\Debug\net6.0-windows\ChunithmStreamkit.Launcher.exe
exit /b 0
