# DevClean 发布清单

GitHub 账号：**Steve1227-lab**
仓库地址：`https://github.com/Steve1227-lab/devclean`

发布后用户安装命令：

```powershell
curl.exe -sSL https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1 | Out-String -Width 1000 | iex
```

---

## 版本号规范（只有一处要改）

版本号的**唯一来源**是 `devclean/__init__.py`：

```python
__version__ = "0.6.1"
```

`pyproject.toml` 用 `dynamic = ["version"]` 从这里读取，不会再出现
「包元数据说 0.2.0、代码里说 0.6.1」这种漂移。

发版时改三处：

1. `devclean/__init__.py` 的 `__version__`
2. 本文件里的版本号
3. `git tag v0.6.1`（标签必须和 `__version__` 一致，CI 会校验，不一致直接终止发布）

验证：

```powershell
python -c "from devclean import __version__; print(__version__)"
python -m pip install -e . -q
python -c "import importlib.metadata as m; print(m.version('devclean'))"
```

---

## 第 0 步：准备工具（一次性）

**方式一：装 Git（推荐）**

```powershell
winget install Git.Git
```

装完**关掉终端重开一个**，验证 `git --version` 有输出。

**方式二：完全不用 Git**

仓库里带了 `publish-api.ps1`，直接调 GitHub REST API 发布
（建仓库 → 上传全部源码 → 打标签 → 触发 CI），只需要 PowerShell 和网络：

```powershell
powershell -ExecutionPolicy Bypass -File publish-api.ps1 -Token ghp_xxxxxxxx
```

Token 需要 `repo` **和** `workflow` 两个权限（缺 `workflow` 的话
GitHub 会拒绝更新 `.github/workflows/` 里的文件，报
"refusing to allow a Personal Access Token to create or update workflow"）。

---

## 第 1 步：建仓库（一次性，5 分钟）

1. 打开 https://github.com/new
2. **Repository name** 填 `devclean`
3. **Public**（要给别人用就得公开）
4. 勾选 `Add a README file` → 也可以不勾，我们本地有 README
   - 勾了的话，push 时会冲突，**建议不勾**
5. 点 **Create repository**
6. 页面会提示 Quick setup，把 HTTPS 地址复制下来：
   `https://github.com/Steve1227-lab/devclean.git`

## 第 2 步：把代码推上去

在**装了 DevClean 源码**的目录（比如 `D:\code\devclean`）里开 PowerShell：

```powershell
cd D:\code\devclean

git init
git add .
git commit -m "feat: DevClean v0.6.1 - 仪表盘/长路径/安全策略"
git branch -M main
git remote add origin https://github.com/Steve1227-lab/devclean.git
git push -u origin main
```

> 推送时会要求登录。GitHub 已不支持密码，用 **Personal Access Token**：
> GitHub → 右上角头像 → Settings → Developer settings →
> Personal access tokens → Generate new token (classic) →
> 勾选 `repo` **和 `workflow`** → 生成后复制，粘贴到密码位置。

> ⚠️ Token 权限改动后 token 字符串会变，记得重新复制。
> ⚠️ 如果 remote 已经存在：`git remote set-url origin <url>`
> ⚠️ 如果远程有自动生成的 README 导致 push 被拒：`git push -u origin main --force`
> ⚠️ 推完之后记得把 token 撤销：https://github.com/settings/tokens

## 第 3 步：打标签，触发自动构建

```powershell
git tag v0.6.1
git push origin v0.6.1
```

## 第 4 步：等 CI 跑完

打开 https://github.com/Steve1227-lab/devclean/actions

会看到 **Release** 工作流在跑（约 3-5 分钟）：

1. 装依赖
2. 跑 88 个测试
3. 用 PyInstaller 打包 `devclean.exe`
4. 冒烟测试（`--version` / `--help`）
5. 校验 exe 版本号与标签一致（不一致会终止发布）
6. 压缩成 `devclean-win-x64-0.6.1.zip`
6. 发布到 Release

**失败的话**：点进失败的那步，把日志贴给我。

跑完后 https://github.com/Steve1227-lab/devclean/releases 应该能看到
`v0.6.1` 和一个 `devclean-win-x64-0.6.1.zip` 附件。

## 第 5 步：验证安装脚本

**先在你自己机器上试**（不发给别人的时候）：

```powershell
curl.exe -sSL -o install.ps1 https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1
notepad install.ps1          # 眼看一遍再执行
.\install.ps1
```

装完 **新开一个 cmd 窗口**：

```cmd
devclean --version
devclean --help
```

## 第 6 步（可选）：发 PyPI

让 `pipx install devclean` 也能用（pipx 用户多的话建议发）：

```powershell
python -m pip install build twine
python -m build
twine upload dist/*
```

需要 PyPI 账号和 API Token：
https://pypi.org/manage/account/token/

## 第 7 步（可选）：写个 Release 说明

在 Release 页面点 **Edit**，把说明改成给用户看的：

```markdown
## DevClean v0.6.1

面向程序员的 Windows 磁盘清理 CLI。

**安装（无需 Python）：**

~~~powershell
curl.exe -sSL https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1 | Out-String -Width 1000 | iex
~~~

**常用命令：**

~~~cmd
devclean              交互式清理
devclean scan         只扫描不删除
devclean clean --dry-run   演练，只看不删
devclean doctor       诊断失效引用
devclean undo         撤销上一次清理
devclean ask "只清理临时文件"
~~~

**特性**：删除进回收站可撤销 · 活跃项目默认不勾选 · 系统关键路径硬保护 ·
像素吉祥物 · 本地启发式 AI 推荐
```

---

## 日常使用

```cmd
devclean                        交互式主流程
devclean scan                   只读扫描
devclean scan --json            JSON 输出（接脚本）
devclean clean --dry-run        演练：看会删什么
devclean clean --apply --yes    非交互直接执行
devclean doctor                 只诊断失效引用
devclean undo                   撤销上一次清理
devclean ask "只清理临时文件"     自然语言描述需求
devclean explain <路径>          解释某个清理项
devclean rules                  查看规则
devclean init                   建用户规则目录
```

## 常见问题

**装完 cmd 里说找不到 devclean**
PATH 是新开的窗口才生效。关掉 cmd 重开一个。
还不行就手动加：
```powershell
$env:Path += ";$env:LOCALAPPDATA\devclean\bin"
```

**curl 说找不到 devclean 的压缩包**
说明还没发 Release。回第 3、4 步推标签。

**curl 下载失败（网络问题）**
手动去 Releases 页下载 `devclean-win-x64.zip`，解压后把
`devclean.exe` 放进任意 PATH 目录即可。

**想更新到新版本**
重新跑一次安装脚本即可（脚本会检测已安装并提示版本）。
