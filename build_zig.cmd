@echo off
rem ============================================================
rem chunithm-streamkit build script (Zig, Win32) - no MSVC needed
rem Requires: zig 0.13+ on PATH, or set ZIG env var.
rem Output: build_zig\chunithm_streamkit.asi / test_host.exe
rem ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

if defined ZIG (
    set "ZIGEXE=%ZIG%"
) else (
    where zig >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] zig not found. Install zig 0.13+ and add to PATH, or set ZIG.
        exit /b 1
    )
    set "ZIGEXE=zig"
)

if not exist build_zig mkdir build_zig
set "CFLAGS=-target x86-windows-gnu -O2 -std=c++17 -Isrc -Ibuild_zig -Ithird_party\brotli\include -D_WIN32_WINNT=0x0601 -DWIN32_LEAN_AND_MEAN -DNOMINMAX"

echo == building brotli decoder (C) ==
set "BRLI=third_party\brotli"
set "BRINC=-I%BRLI%\include -I%BRLI%"
set "BROBJ="
for %%f in (bit_reader decode huffman state) do (
    "%ZIGEXE%" cc -target x86-windows-gnu -O2 %BRINC% -c -o build_zig\br_%%f.obj %BRLI%\dec\%%f.c
    if errorlevel 1 exit /b 1
    set "BROBJ=!BROBJ! build_zig\br_%%f.obj"
)
for %%f in (constants context dictionary transform platform) do (
    "%ZIGEXE%" cc -target x86-windows-gnu -O2 %BRINC% -c -o build_zig\br_%%f.obj %BRLI%\common\%%f.c
    if errorlevel 1 exit /b 1
    set "BROBJ=!BROBJ! build_zig\br_%%f.obj"
)

rem 每次构建生成时间戳头文件：main.cpp 一重编，插件自报的版本就变，
rem 界面上「插件版本」和日志里的 plugin build 就能确认装的是哪一次编译
> build_zig\build_stamp.h echo #define CSK_BUILD_STAMP "%DATE% %TIME%"

echo == building ASI (x86) ==
"%ZIGEXE%" c++ %CFLAGS% -shared -s -o build_zig\chunithm_streamkit.asi src\main.cpp src\app.cpp src\httpd.cpp src\hook.cpp %BROBJ% -lws2_32 -lpsapi -liphlpapi -ladvapi32
if errorlevel 1 exit /b 1

echo == building test host (pure C, no C++ runtime) ==
"%ZIGEXE%" cc -target x86-windows-gnu -O2 -D_WIN32_WINNT=0x0601 -DWIN32_LEAN_AND_MEAN -DNOMINMAX -o build_zig\test_host.exe tests\host\main.c -lws2_32
if errorlevel 1 exit /b 1

echo == copying runtime files ==
if not exist build_zig\web mkdir build_zig\web
xcopy /y /q /e web\* build_zig\web\ >nul
copy /y config\chunithm_streamkit.ini.example build_zig\chunithm_streamkit.ini.example >nul

rem 启动器「安装 · 更新插件」是从 launcher\dist\plugin 取的；不铺过去就等于装旧的
if exist "launcher\dist\plugin" (
    copy /y build_zig\chunithm_streamkit.asi "launcher\dist\plugin\chunithm_streamkit.asi" >nul
    echo == synced to launcher\dist\plugin ==
)

echo.
echo done: build_zig\chunithm_streamkit.asi
