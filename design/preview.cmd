@echo off
rem Chunithm BililiveKit - design preview
rem usage: preview.cmd [port]
setlocal
cd /d "%~dp0"
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8899"
python "%~dp0serve.py" %PORT% --open
echo.
echo [preview stopped]  press any key to close
pause >nul
