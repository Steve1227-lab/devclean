# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。

用法：
    pyinstaller devclean.spec --clean --noconfirm
产物：
    dist/devclean/devclean.exe
"""

from pathlib import Path

# SPECPATH 就是 spec 文件所在目录，也就是仓库根
# （之前写成 .parent 会多退一层，找不到 devclean/__main__.py）
ROOT = Path(SPECPATH)

block_cipher = None

a = Analysis(
    [str(ROOT / "devclean" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "devclean" / "core" / "rules" / "builtin.yml"), "devclean/core/rules"),
    ],
    hiddenimports=[
        "devclean.core.scanner.system",
        "devclean.core.scanner.dev_deps",
        "devclean.core.scanner.broken_refs",
        "devclean.core.scanner",
        "devclean.cli.commands.scan",
        "devclean.cli.commands.clean",
        "devclean.cli.commands.doctor",
        "devclean.cli.commands.undo",
        "devclean.cli.commands.rules",
        "devclean.cli.commands.ask",
        "devclean.cli.commands.explain",
        "devclean.cli.commands.flow",
        # 交互界面：prompt_toolkit 内部是动态导入，必须显式列出
        "prompt_toolkit",
        "prompt_toolkit.key_binding",
        "prompt_toolkit.mouse_events",
        "prompt_toolkit.formatted_text",
        "prompt_toolkit.layout",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "pandas",
        "IPython",
        "pytest",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="devclean",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "devclean.ico") if (ROOT / "assets" / "devclean.ico").exists() else None,
)
