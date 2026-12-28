@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title ByeByeDima - publish to GitHub

echo ============================================================
echo  ByeByeDima: build and publish release to GitHub
echo ============================================================
echo.
echo The script will ask for the GitHub repository (if not configured)
echo and for a GitHub token (hidden input, never saved to disk).
echo.

set "RC=0"
if exist "ByeByeDima_PC\.venv\Scripts\python.exe" goto use_venv
where py >nul 2>nul
if not errorlevel 1 goto use_py
python -X utf8 tools\publish_github.py %*
set "RC=%ERRORLEVEL%"
goto done

:use_venv
"ByeByeDima_PC\.venv\Scripts\python.exe" -X utf8 tools\publish_github.py %*
set "RC=%ERRORLEVEL%"
goto done

:use_py
py -3 -X utf8 tools\publish_github.py %*
set "RC=%ERRORLEVEL%"
goto done

:done
echo.
if not "%RC%"=="0" (
  echo [ERROR] Publishing failed ^(code %RC%^). Read the messages above.
) else (
  echo [OK] Release published to GitHub.
)
echo.
pause
endlocal & exit /b %RC%
