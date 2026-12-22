@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
rem ============================================
rem  DevClean dependency setup (no BOM! BOM breaks @echo off)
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
  echo Please run: winget install Python.Python.3.12
  exit /b 1
)

echo [1/2] Installing DevClean and dependencies...
%PY% -m pip install -q --upgrade pip
%PY% -m pip install -q -e .
echo.
echo [2/2] Installing dev dependencies (for running tests)...
%PY% -m pip install -q -e ".[dev]"

echo.
echo All done. Try:
echo     devclean.bat --help
echo     devclean.bat scan

pause
