# Changelog

## 未发布（仅安装器改动，exe 版本仍为 0.8.5）

安装器改动的生效方式是直接读 main 分支的 install.ps1，
所以推上去就生效，不需要重新发 Release。

- **三个分支说清楚**：
  - 什么都没装 → `No devclean found, installing v0.8.5`
  - 装了旧版本 → `Found devclean v0.8.4, upgrading to v0.8.5`（删掉旧的换新的）
  - 已经是最新 → `Already up to date`，跳过下载
- **PATH 上有旧的同名 devclean 就真的删掉**：装在 Python Scripts 目录里的
  那个是 pip 装的第三方包（实测报 v0.2.0），它排在 PATH 前面会一直
  抢在前面，用户敲 devclean 跑到的还是旧货。现在安装器会自动
  `pip uninstall -y devclean` 把它清掉；不是 pip 装的则只警告，不乱删
- **我们的目录插到 PATH 最前面**，不再是追加到末尾（追加会让先存在的
  同名程序永远赢）
- **已经是最新时也会修 PATH**，不再直接 return 掉

## v0.8.5

安装入口改成一条干净的命令，并修掉一个让用户根本装不上的语法错误。

- **入口改用 `curl.exe`**：
  ```powershell
  curl.exe -sSL https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1 | Out-String -Width 1000 | iex
  ```
  不再需要 `[Net.ServicePointManager]::SecurityProtocol = ...` 这种前缀。
  原因：Windows PowerShell 5.1 走 .NET Framework，默认不启用 TLS 1.2，
  `irm` 自己就死在「基础连接已经关闭」，而它是在脚本下载**之前**执行的，
  脚本内部救不了。`curl.exe` 从 Windows 10 1803 起自带，用系统 TLS 栈，
  不需要任何额外依赖或管理员权限
- **入口里保留 `Out-String -Width 1000`**：PowerShell 会把原生命令的
  输出按行拆开，`iex` 会逐行执行，函数定义和 trap 块直接炸；
  `Out-String` 把它们拼回一整段，`-Width 1000` 防止长行被折断
- **安装器内部也全部改用 curl.exe**：删掉 `Invoke-WebRequest` /
  `Invoke-RestMethod`，不再依赖 .NET 的 TLS 默认值
- **修复 install.ps1 的语法错误**：从「# --- verify ---」往后被整段
  粘贴了两遍，多出一个 `}`，用户一复制就报语法错误。现在用
  tree-sitter 真解析器校验，CI 和发布流程都会卡住坏脚本
- **cmd 用户的等价命令**：
  ```cmd
  curl.exe -sSL -o %TEMP%\devclean-install.ps1 https://raw.githubusercontent.com/Steve1227-lab/devclean/main/install.ps1 && powershell -NoProfile -ExecutionPolicy Bypass -File %TEMP%\devclean-install.ps1
  ```
- **新增 `tools/check_ps1.py`**：无依赖的括号配平检查 +
  可选的 tree-sitter 真实语法树解析
- 测试从 119 增加到 124

## v0.8.4

- 修 CI 同步 assets 分支时产物没进去：dist/ 在 .gitignore 里，
  `git add -A` 不会带上，需要 `git add -f dist`

## v0.8.3

针对实机反馈的「装不上」和「装完却报别人的版本」。

- **多源下载**：有些网络连不上 github.com（连接超时），但
  raw.githubusercontent.com 是通的。安装器现在依次尝试
  raw 资源分支 / 官方 Release / 两个镜像，逐个重试
- **优先用 curl.exe**：curl 走系统 TLS 栈，可以强制 IPv4
  （`-4`），还能自己控制超时和重试；没有 curl 时退回
  Invoke-WebRequest
- **SHA256 校验跟着源走**：每个源都先取校验文件，下载完
  对不上就换下一个源，不会拿未经验证的文件安装
- **CI 同步产物到 assets 分支**：发布后把 zip 与 .sha256
  推到 assets 分支，raw 通道就能直接拉到
- **只认我们自己的安装目录**：以前会拿 PATH 上任意一个叫
  devclean 的程序当成本次安装结果（用户机器上就出现过
  「安装失败却打印 v0.2.0」的情况）
- **PATH 上有别的 devclean 时给出警告**：提醒可能是
  PyPI 上的第三方同名包

## v0.8.2

修「安装器拿不到版本号」。

- **主路径不再依赖 api.github.com**：改用 `releases/latest` 的重定向地址
  解析版本号，API 降级为次要路径。有些网络环境下 API 会返回空响应，
  而 github.com 本身是通的
- **下载链接按版本号直接拼**：资产名有固定规则
  （`devclean-win-x64-<版本>.zip`），拿到 tag 就能拼出 zip 和 .sha256
  的地址，不必再问 API 要资产列表
- **失败时给出可读的原因**：重定向失败、API 失败会分别说明原因
- 删掉两个已经用不到的辅助函数

## v0.8.1

修「运行 install.ps1 后窗口直接闪退」。

- **不再用 `exit`**：`irm | iex` 场景下 `exit` 会直接结束用户的
  PowerShell 会话，窗口当场关闭，错误信息根本来不及看。
  现在所有分支都改成 `return`
- **强制 TLS 1.2**：Windows PowerShell 5.1 默认协商 TLS 1.0，
  GitHub API 会直接失败。脚本开头显式启用 TLS 1.2 / 1.3
- **API 挂了也能装**：拿不到 Release 元数据时，改用
  `releases/latest` 的重定向地址解析版本号，直接拼出下载链接
- **出错不再闪退**：脚本顶层加 `trap`，以文件方式运行时
  出错会停在窗口里等你按回车
- **下载更快**：关掉 Invoke-WebRequest 的进度条

## v0.8.0

安装器与发布链路的安全加固。

- **安装器按版本升级**：以前只要检测到 devclean 就直接退出，
  老版本永远升不上。现在比对 `releases/latest` 的版本号，
  本地版本低于最新才升级，已是最新则提示后退出
- **下载后校验 SHA256**：Release 附带同名 `.sha256` 文件，
  安装器比对哈希，不一致直接中止并且什么都不装
- **危险回退加二次确认**：PyPI 上的 `devclean` 是第三方包
  （已被报告为恶意），现在这条路径会先打警告，
  并且必须手动输入 `I-ACCEPT-THE-RISK` 才会执行
- **补一条安全回退**：从我们自己的 GitHub 源码装（不碰 PyPI）
- **安装器改成纯英文**：PowerShell 5.1 按 ANSI 读无 BOM 的 .ps1，
  中文会变乱码；顺带修掉「升级时旧 exe 被占用导致覆盖失败」
- 新增 `tests/test_installer.py`：安装器的这些不变量都有回归测试

## v0.7.0

针对实机反馈的「清理卡在准备中」和「光标滚动还是不对」。

### 清理不再像卡死

- **清理阶段有实时进度**：显示 `清理 37/120`、进度条、当前正在删的条目。
  之前整个清理过程完全不回报进度，界面上的「准备中…」会一直挂着，
  几千项要删好几分钟，用户只会觉得程序死了
- **回收站占用不再每项重算**：以前每删一项都要 `rglob` 整个受管回收站，
  几千项就是 O(n²) 次 stat。现在只统计一次，之后增量维护
- **复用扫描时已知的体积**：以前每次删除前都重新遍历目标目录统计大小，
  `node_modules` 这种几万文件的目录会被反复扫。现在直接用扫描结果
- **受管回收站按盘符分目录**：回收站和目标同盘时移动就是改名（瞬间完成），
  跨盘才需要真复制。以前所有盘都堆到 C 盘，D 盘的东西要整个拷过去
- **系统命令切断 stdin**：某些系统命令会等一个确认输入，
  而 stdin 被界面占着，等下去就是永久卡死
- **清理途中可以 ESC 中止**：剩余项跳过，已处理的照样能 `devclean undo`

### 光标与滚动

- **渲染只画可视窗口**：以前每帧都要给几千个条目各造两个 rich.Text
  （还造了两遍），10fps 下界面直接变成幻灯片，光标和滚动看着像失灵。
  现在把行结构和行内容拆开，只渲染屏幕上的几十行（3500 项约 4ms/帧）
- **滚轮改为滚视图**：以前滚轮被绑成「光标跳三条」，
  加上视图又会被强行拉回光标处，表现为怎么滚都弹回去
- **上下键移动光标并让视图跟随**，光标永远在屏幕内
- **PgUp / PgDn 翻页**，Home / End 跳首尾
- 行结构缓存按 `plan_version` 失效，光标移动不再重建整个列表

## v0.6.1

- **Windows 长路径支持**：所有文件操作加长路径前缀（\\?\），
  超过 260 字符的深层项目不再被误判成「路径不存在」
- **运行时目录判定收窄**：只保护 site-packages 等目录**本身**，
  里面的 __pycache__ 放行
- **光标不再跑出可见区**：折叠 / 过滤后光标只在可见条目间移动，
  到头后继续按方向键改为滚动视图
- **分组折叠**（e 键）与**只看已选**（f 键）
- **鼠标滚轮 / PgUp / PgDn / Home / End** 支持
- **缩略图缓存等同目录多文件聚合**成一条，不再刷屏
- **不可清理原因分类显示**（受保护 / 非清理目标 / 权限不足…）
- **版本号单一来源**：devclean/__init__.py，pyproject 动态读取
- 补上 prompt-toolkit 依赖（漏了会导致主流程没有界面）
- exe 图标（像素吉祥物，多尺寸 ico）
- devclean clean --broken 支持交互式检测失效引用
- bat 启动脚本去掉 BOM（之前会让 cmd 回显一堆命令）

## v0.6.0

- 仪表盘交互重做：滚动、折叠、过滤、footer 提示钉底
- 用户目录保护策略修正：只保护敏感子目录，不整棵保护 C:\Users
- 扫描后预检，不可清理项默认不勾选并标注原因
- 清理失败按原因分类统计

## v0.5.1

- 修复「清理大部分失败：受保护路径」：C:\Users 整树保护改为按子目录保护

## v0.5.0

- 统一 prompt_toolkit 仪表盘应用，界面原地重绘不跳动
- 扫描阶段显示当前盘符与当前文件（单行动态更新）
- 吉祥物改名 DevClean

## v0.4.0

- 分栏仪表盘：左侧吉祥物 + 作业概要，右侧分组树

## v0.3.0

- --dry-run 演练模式、PyInstaller 打包、GitHub Actions 发布、一键安装脚本

## v0.2.0

- 扫描器 / 安全校验 / 受管回收站 / 撤销 / 弱 AI / 像素吉祥物

## v0.1.0

- 项目骨架、CLI、主题系统
