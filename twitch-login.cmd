@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo.
echo   Twitch login helper (device code) - OPTIONAL
echo.
echo   Read-only chat: no need for this script.
echo       just fill  [twitch] channel=  in the ini
echo.
echo   Send chat (needs OAuth token):
echo       1) register an app at https://dev.twitch.tv/console/apps
echo          (redirect URL can be left EMPTY - device flow has no callback)
echo       2) put the Client ID into  [twitch] client_id=  in the ini
echo       3) run this script again
echo.
if not "%~1"=="" (
  python "%~dp0tools\twitch_login.py" "%~1"
) else (
  python "%~dp0tools\twitch_login.py"
)

echo.
if /i "%~2"=="nopause" exit /b 0
pause
