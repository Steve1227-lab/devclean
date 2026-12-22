# 在 Windows 上本地构建单文件 exe。
#
# 用法：
#   .\build.ps1
# 产物：
#   dist\devclean\devclean.exe
#
# 注意：PyInstaller 不能跨平台交叉编译，
# 必须在 Windows 上构建（CI 用 .github/workflows/release.yml）。

$ErrorActionPreference = "Stop"

Write-Host "==> 安装构建依赖" -ForegroundColor Cyan
python -m pip install --upgrade pip
python -m pip install pyinstaller

Write-Host "==> 打包" -ForegroundColor Cyan
python -m PyInstaller devclean.spec --clean --noconfirm

Write-Host ""
Write-Host "构建完成：" -ForegroundColor Green
Write-Host "  dist\devclean\devclean.exe"
Write-Host ""
Write-Host "本地试用："
Write-Host "  .\dist\devclean\devclean.exe --help"
Write-Host ""
Write-Host "发布：把 dist\devclean\devclean.exe 压缩成 zip，"
Write-Host "放到 GitHub Release 的 assets 里，install.ps1 会自动下载。"
