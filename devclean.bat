@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
rem ============================================
rem  DevClean launcher (no BOM! BOM breaks @echo off)
rem  Usage:  devclean.bat scan
rem          devclean.bat clean --dry-run
rem ============================================
setlocal
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo [DevClean] No Python found.
  echo.
  echo Please install Python 3.10 or newer:
  echo     winget install Python.Python.3.12
  echo.
  echo Then run this script again.
  exit /b 1
)

%PY% -c "import typer, rich, yaml" >nul 2>nul
if errorlevel 1 (
  echo [DevClean] Installing dependencies...
  %PY% -m pip install -q -e .
  if errorlevel 1 (
    echo [DevClean] Dependency install failed. Check your network, or run:
    echo     %PY% -m pip install -e .
    exit /b 1
  )
)

%PY% -m devclean %*
exit /b %errorlevel%
