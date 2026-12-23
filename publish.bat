@echo off
chcp 65001 >nul
rem ============================================
rem  DevClean one-click publish (no BOM! BOM breaks @echo off)
rem  Push code to GitHub and tag a version to trigger the CI build
rem ============================================
setlocal
cd /d "%~dp0"

set "V=0.8.0"
set "REPO=https://github.com/Steve1227-lab/devclean.git"

where git >nul 2>nul || (
  echo [DevClean] git not found. Install Git for Windows first.
  exit /b 1
)

echo == 1/4 commit ==
git init
git add -A
git commit -m "release: DevClean v%V%"
git branch -M main

echo == 2/4 connect remote ==
git remote remove origin 2>nul
git remote add origin %REPO%

echo == 3/4 push main ==
git push -u origin main
if errorlevel 1 (
  echo [DevClean] push failed. You need a GitHub Personal Access Token.
  exit /b 1
)

echo == 4/4 tag and push v%V% ==
git tag -f v%V%
git push origin v%V%
if errorlevel 1 (
  echo [DevClean] tag push failed.
  exit /b 1
)

echo.
echo [OK] v%V% pushed.
echo Watch the build: https://github.com/Steve1227-lab/devclean/actions
echo Release page  : https://github.com/Steve1227-lab/devclean/releases
exit /b 0
