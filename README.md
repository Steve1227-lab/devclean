# DevClean

面向程序员的 Windows 磁盘清理 CLI。

- 全盘扫描系统垃圾、开发者依赖残留、无效引用与失效路径
- Claude Code 风格终端界面 + 像素吉祥物「小扫」，键盘导航交互选择
- 删除进受管回收站，支持 `devclean undo` 真正撤销
- 内置弱 AI：自然语言描述需求、条目打分推荐、逐项解释

## 本机直接使用（不发布也能跑）

把源码包解压到任意目录，比如 `D:\code\devclean`，然后：

```cmd
cd D:\code\devclean
setup.bat          :: 首次运行，装依赖（只需一次）
devclean.bat --help
devclean.bat scan
```

或者用 Python 直接跑（不装成全局命令）：

```cmd
cd D:\code\devclean
py -m devclean scan
```

想让 `devclean` 这个命令在任何目录都能用，装成全局命令：

```cmd
py -m pip install -e .
:: 重新打开一个 cmd 窗口
devclean scan
```

> **需要管理员权限吗？**
> 清理用户目录下的东西（临时文件、node_modules、.venv 等）**不需要**。
> 但下面这些系统级项目需要以管理员身份运行 cmd / PowerShell：
> - `C:\Windows\Temp`、`C:\Windows\Minidump`、`C:\Windows\Prefetch`
> - `C:\Windows\SoftwareDistribution\Download`（Windows 更新缓存）
> - `C:\ProgramData\Microsoft\Windows\WER`
> - 组件存储（DISM）、休眠文件（powercfg）、DNS 缓存
>
> 没管理员权限时不会崩，会跳过并提示。

## 安装（发布给别人时）

### 方式一：一键脚本（推荐，普通用户）

打开 cmd 或 PowerShell：

```powershell
curl.exe -sSL https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1 | Out-String -Width 1000 | iex
```

> 在 **cmd** 里请用这一条（cmd 没有 `iex`）：
> ```cmd
> curl.exe -sSL -o %TEMP%\devclean-install.ps1 https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1 && powershell -NoProfile -ExecutionPolicy Bypass -File %TEMP%\devclean-install.ps1
> ```

> **为什么是 `curl.exe`，而不是常见的 `irm`？**
>
> `curl.exe` 从 Windows 10 1803 起就自带，用系统 TLS 栈，
> 复制即用：不需要任何前缀、不需要装 Python、不需要管理员权限。
>
> 而 PowerShell 5.1 的 `irm` 走 .NET Framework，默认不启用 TLS 1.2，
> 它自己就先挂了，报「基础连接已经关闭: 接收时发生错误」——
> 那是 `irm` 在下载脚本**之前**发生的，脚本内部救不了自己，
> 所以老写法只能挂一段很难看的前缀。我们直接不用它。
>
> 两个小提醒：
>
> - 要写全 `curl.exe`。个别机器上 `curl` 指的是 WSL 里的那个。
> - 需要 Windows 10 1803 或更新的版本（更老的系统没有 `curl.exe`）。

脚本会：

1. 问 GitHub 要最新版本，跟本地已装的版本比一比：
   已经是最新就提示后直接退出，版本旧了就升级（没装过就是全新安装）；
2. 下载 GitHub Release 里的单文件 `devclean.exe`（**不需要装 Python**），
   放到 `%LOCALAPPDATA%\devclean\bin\` 并写入用户 PATH；
3. 用 Release 附带的 `.sha256` 文件校验下载的压缩包，
   **哈希对不上直接中止，什么都不装**；
4. 最后执行 `devclean --version` 验证。

装完**新开一个 cmd 窗口**，直接就能用：

```cmd
devclean --help
devclean scan
```

> 安全提示：上面那行是「下载即执行」。
> 更稳妥的做法是先下载再检查：
> ```powershell
> curl.exe -sSL -o install.ps1 https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1
> notepad install.ps1
> .\install.ps1
> ```
> （`Out-String` 那一步只是把脚本拼回一整段，直接下文件再执行就不需要它。）

### 方式二：从源码装（需要 Python 3.10+）

```powershell
pip install https://github.com/Steve1227-lab/devclean/archive/refs/heads/main.zip
```

### ⚠️ 关于 PyPI 上的 `devclean`

安装器在 PATH 上发现旧的同名 `devclean`（pip 装的那种）时会自动
`pip uninstall` 掉它，并把我们的目录提到 PATH 最前面，
免得旧货一直抢在前面。

**PyPI 上名为 `devclean` 的项目不是我们发布的**，那是第三方包，
而且已经被报告为恶意。**不要装它。**

我们的安装脚本默认只从自己的 GitHub Release 取 exe；
万一走不到 Release，它会先尝试从我们的 GitHub 源码安装，
最后才会提示你走 PyPI 那条路——而那条路必须手动输入
`I-ACCEPT-THE-RISK` 才会真的执行。

### 方式三：源码开发

```powershell
pip install -e .          # 开发模式
pip install -e ".[dev]"   # 带测试依赖
```

依赖：typer / rich / questionary / prompt_toolkit / send2trash / pyyaml

### 自己构建 exe

```powershell
.\build.ps1
# 产物：dist\devclean.exe
```

PyInstaller 不能跨平台交叉编译，必须在 Windows 上构建。
CI 会在 `windows-latest` 上自动完成：推 `v*` 标签即发布 Release。

## 命令

```
devclean                      交互式主流程（扫描 → 选择 → 清理）
devclean scan                 只读扫描并展示
devclean scan --json          JSON 输出，便于脚本集成
devclean scan PATH            仅扫描指定路径
devclean scan --broken        同时检测失效引用（较慢）
devclean clean                交互式清理（默认干跑，确认后执行）
devclean clean --apply        跳过勾选交互，按默认勾选
devclean clean --apply --yes  非交互环境（CI/脚本）直接执行
devclean clean --dry-run      演练：只展示会删什么、什么会被拦下
devclean clean --system-recycle-bin   用系统回收站（不可 undo）
devclean clean --broken       交互时同时检测失效引用（较慢）
devclean doctor               检测无效引用与失效路径
devclean undo                 恢复最近一次清理
devclean rules                查看当前扫描规则
devclean init                 创建用户规则目录
devclean ask "只清理临时文件"   用自然语言描述你想清理什么
devclean explain <路径>        解释某个清理项
devclean --version
```

退出码：0 成功 / 1 一般错误 / 2 参数错误 / 3 安全校验拒绝 /
4 权限不足 / 5 扫描中断

## 仪表盘布局

主流程（`devclean` / `devclean clean`）使用分栏仪表盘：

```
┌──────────────┬──────────────────────────────────────────────┐
│    DevClean   │  DevClean  勾选要清理的项目                    │
│  （动态眨眼）  │  ◆ 系统常规垃圾  3 项 · 1.2 GB                │
│              │    [✓] 用户临时文件                            │
│              │      C:\Users\me\AppData\Local\Temp          │
│              │        456.0 MB  ●                            │
├──────────────┤    [ ] Windows 更新缓存                       │
│  概要         │      C:\Windows\SoftwareDistribution\Download│
│  当前操作     │        780.0 MB  ● 需注意                     │
│  进度 3/9 33% │  ◆ 开发者依赖  4 项 · 7.4 GB                 │
│  可释放 8.7GB │  › [✓] node_modules                          │
│  条目数 9     │      D:\projects\a\node_modules            │
│  已完成…      │        1.2 GB  ●                             │
└──────────────┴──────────────────────────────────────────────┘
```

- **左栏 30%**：像素吉祥物「DevClean」，实时眨眼（工作状态下动作更勤快）；
  下方是作业概要——当前正在处理什么、进度、可释放空间、已完成清单。
- **右栏 70%**：分组树主内容，带勾选框、光标、路径、体积与风险标记。
  三个分类：**系统常规垃圾**、**开发者依赖**、**无效引用与失效路径**。
  前两个默认扫描；第三个（全盘找断链）开销大，用 `--broken` 或
  `devclean doctor` 单独开启。
- 整块界面**原地刷新**，不会像以前那样一行行往下打印。
- 扫描阶段、勾选阶段、清理阶段共用同一个仪表盘。

### 扫描阶段：正在扫哪个盘、正在看哪个文件

```
┌──────────────┬──────────────────────────────────────────────┐
│    DevClean   │  DevClean  开发者依赖                         │
│  （动态眨眼）  │  正在扫描  D:\  开发者依赖                    │
│              │    当前  D:\projects\active-b\node_modules\… │
├──────────────┤    扫描期间不会删除任何东西。                   │
│  概要         │                                               │
│  当前操作     │                                               │
│  扫描 开发者依赖│                                              │
│  当前盘  D:\   │                                              │
└──────────────┴──────────────────────────────────────────────┘
```

- 扫描时右侧只显示三行，**单行动态更新**，不会刷屏：
  第 1 行是当前盘符 + 阶段，第 2 行是当前正在处理的文件路径，
  第 3 行是安全提示。
- 盘符由当前路径实时推导（`D:\projects\...` → `D:\`），
  跨盘扫描时会跟着变。
- 路径过长时保留末级目录并加 `…` 前缀，截断宽度按终端自适应。

## 交互快捷键

| 键 | 作用 |
|---|---|
| ↑ / ↓ | 移动光标（滚动列表） |
| PgUp / PgDn | 一次翻 10 条 |
| Home / End | 跳到第一条 / 最后一条 |
| 鼠标滚轮 | 滚动列表 |
| 空格 | 勾选 / 取消 |
| a | 全选 |
| i | 反选 |
| e | 展开 / 收起光标所在的分组 |
| f | 只看已勾选的条目（再按一次恢复） |
| 回车 | 确认执行 |
| Ctrl+C | 取消 |

底部实时显示「已选 N 项 · 体积」。

### 分组折叠

某个分组条目特别多时（比如全盘扫描找到几千个 `node_modules`），
默认只显示前 20 条，末尾会提示「… 本组还有 N 项，按 e 展开 / 收起」。
按 `f` 可以只看已勾选的条目，逛不动的时候很有用。

## 安全设计

删除操作三层防线：

1. **SafetyValidator**（`core/safety.py`）
   - 白名单：只有缓存/构建目录名与检测到的断链才允许删除；
   - 黑名单：`C:\Windows`、`Program Files`、`ProgramData\Package Cache`、
     盘符根、`.git` 内容一律拒绝，显式确认也不放行；
   - 用户目录保护：**不整棵保护 `C:\Users`**，只保护其中的个人资料与凭据
     子目录（`Desktop`、`Documents`、`Downloads`、`.ssh`、`.aws` 等）——
     用户目录下的 Temp、CrashDumps、pip cache、node_modules、.venv 才是
     垃圾大头，整树保护会让整批条目在清理阶段被拒；
   - 路径段保护：`site-packages`、`dist-packages`、`WinSxS` 等运行时
     安装目录拒绝删除；
   - 重解析点复查：删除前确认目标不是通向关键路径的链接；
   - 阈值保护：单次删除超过 50 GB 需二次确认。

扫描完成后会先跑一遍校验：不可清理的条目在列表里直接标成
「! 受保护 / 非清理目标」，并且**默认不勾选**，避免勾了一堆最后整批失败。
清理失败时还会按原因分类统计（受保护 / 权限不足 / 白名单等）。
2. **清理执行层**（`core/cleaner.py`）
   - 默认移入受管回收站（`%LOCALAPPDATA%\devclean\trash\<会话>\`），
     审计日志记录原始路径映射；
   - 受管回收站有 10 GB 容量上限，超限不会静默永久删除；
   - `--system-recycle-bin` 可切换为 send2trash（进系统回收站，代价是不可 undo）。
3. **审计与回滚**（`core/undo.py`）
   - 每次清理写审计日志 `%LOCALAPPDATA%\devclean\audit.jsonl`；
   - `devclean undo` 把文件移回原位。

### Windows 长路径（260 字符限制）

Windows 默认单条路径不能超过 260 字符。项目放深一点（尤其是嵌套的
`node_modules`）就会超限，此时 `os.path.exists` 会直接返回 False，
看起来像「路径不存在」，其实是路径太长读不到。

DevClean 对所有文件操作都加了 `\\?\` 长路径前缀：
存在性检查、体积统计、遍历、删除、撤销恢复全部走长路径版本，
所以深层项目一样能扫到、能清掉。

### 运行时安装目录的判定

`site-packages` / `dist-packages` / `WinSxS` / `System32` 这些目录
**本身**不能删（会破坏解释器或系统），但它们**里面**的 `__pycache__`
只是缓存，删了会自动重建 —— 所以只有当清理目标本身就是这些目录时才会拦下。

### 为什么用受管回收站而不是系统回收站

规划要求「统一走 send2trash」同时要求「undo 恢复最近一次清理」。
send2trash 不保留原始路径映射，系统回收站也没有可编程还原接口，
两者无法同时满足。本实现默认用受管回收站来保证可撤销；
需要系统回收站时用 `--system-recycle-bin`。

## 弱 AI

`core/ai.py` 是纯本地启发式引擎，不依赖任何外部 API：

- **意图解析**：把「只清理临时文件」「删掉 node_modules」「别动我正在用的项目」
  「清理大于 500MB 的」解析成过滤条件；
- **推荐排序**：按体积（对数）、风险、活跃度打分，给出推荐项与理由；
- **逐项解释**：说明这是什么、为什么建议处理。

可选接入 OpenAI 兼容接口增强文案（不配置时功能不受影响）：

```powershell
$env:DEVCLEAN_AI_BASE_URL = "https://api.example.com/v1"
$env:DEVCLEAN_AI_API_KEY = "sk-..."
$env:DEVCLEAN_AI_MODEL   = "gpt-4o-mini"
```

## 规则自定义

内置规则：`devclean/core/rules/builtin.yml`
用户规则：`%LOCALAPPDATA%\devclean\rules.d\*.yml`（先执行 `devclean init`）

用户规则按 `id` 与内置规则合并：同 id 覆盖内置项，新 id 追加。

```yaml
rules:
  - id: my.custom_temp
    label: 我自己的临时目录
    category: system
    type: path
    path: "D:\\Temp"
    risk: safe
    default_selected: true
    needs_size: true
```

可用 type：`path`（直接路径）、`glob`（通配）、`command`（系统命令）

## 目录结构

```
devclean/
├── core/                  # 纯逻辑，无终端 UI 依赖
│   ├── models.py          # ScanItem / Category / Risk
│   ├── paths.py           # %VAR% 展开、路径归一化
│   ├── walk.py            # 安全遍历（不跟随重解析点）
│   ├── safety.py          # SafetyValidator
│   ├── cleaner.py         # 受管回收站 + 审计日志 + 系统命令
│   ├── undo.py            # 回滚
│   ├── cache.py           # 扫描结果缓存
│   ├── ai.py              # 弱 AI：意图解析 / 打分 / 解释
│   ├── rules/             # 规则 YAML 与加载合并
│   └── scanner/           # system.py / dev_deps.py / broken_refs.py
├── cli/
│   ├── theme.py           # 配色、符号、样式表
│   ├── mascot.py          # 像素吉祥物「小扫」+ 动画时钟
│   ├── dashboard.py       # 仪表盘布局（左 30% / 右 70%）
│   ├── render.py          # 面板、分组树、AI 面板
│   ├── select.py          # 仪表盘版交互选择器
│   ├── main.py            # typer 入口
│   └── commands/          # scan clean doctor undo rules ask explain init
└── tests/                 # 57 个单测
```

## 开发

```bash
pip install -e ".[dev]"
pytest -q
python tools/preview.py                    # 终端预览 UI
python tools/preview.py --svg out.svg      # 导出带色 SVG
python tools/mascot_preview.py             # 吉祥物各帧
python tools/dashboard_preview.py --png out.png   # 仪表盘预览图
python tools/test_selector_pty.py          # 伪终端测试选择器
python tools/test_flow_pty.py              # 伪终端测试完整流程
```

代码可在 Linux/macOS 上跑单测：`core/paths.py` 自实现 %VAR% 展开与
反斜杠归一化，同一份 Windows 规则在两个平台行为一致。

## 终端字体

主题使用的符号（`◆` `└─` `●` `✓` `›`）在 DejaVu Sans Mono、
Noto Sans Mono CJK、Cascadia Mono 中均有字形，不会显示为豆腐块。
规划原稿的 `⏺`(U+23FA) 与 `⎿`(U+23BF) 缺字形率较高，故未采用。
