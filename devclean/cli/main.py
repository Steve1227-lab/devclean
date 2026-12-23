"""DevClean CLI 入口。

子命令：
  devclean            默认：交互式主流程
  devclean scan       只读扫描并展示
  devclean clean      交互式清理
  devclean doctor     检测无效引用与失效路径
  devclean undo       恢复最近一次清理
  devclean rules      查看当前扫描规则
  devclean ask        用自然语言描述你想清理什么
"""

from __future__ import annotations

import typer

from devclean import __version__
from devclean.cli.utf8 import force_utf8_console

# 必须在创建 rich Console 之前把控制台切到 UTF-8
force_utf8_console()

from devclean.cli.theme import console  # noqa: E402

app = typer.Typer(
    name="devclean",
    help="面向程序员的 Windows 磁盘清理工具：全盘扫描 · 交互清理 · 可撤销",
    add_completion=True,
    no_args_is_help=False,
    invoke_without_command=True,
)


def _version_callback(value: bool) -> None:
    if value:
        console.print("DevClean v" + __version__, style="banner.title")
        raise typer.Exit()


@app.callback()
def main_callback(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        help="显示版本号",
        callback=_version_callback,
        is_eager=True,
    ),
) -> None:
    """DevClean 主入口。"""
    if ctx.invoked_subcommand is None and not version:
        ctx.invoke(default_flow)


@app.command("scan")
def scan_cmd(
    path: str = typer.Argument(None, help="仅扫描指定路径，缺省为全盘扫描"),
    json_output: bool = typer.Option(False, "--json", help="JSON 输出，便于脚本集成"),
    broken: bool = typer.Option(False, "--broken", help="同时检测失效引用（较慢）"),
    no_dev_deps: bool = typer.Option(False, "--no-dev-deps", help="跳过开发者依赖扫描"),
) -> None:
    """只读扫描并展示结果，不进入选择流程。"""
    from devclean.cli.commands import scan as scan_mod

    scan_mod.run(
        path=path,
        json_output=json_output,
        with_dev_deps=not no_dev_deps,
        with_broken_refs=broken,
    )


@app.command("clean")
def clean_cmd(
    apply_: bool = typer.Option(False, "--apply", help="跳过交互，按默认勾选执行"),
    system_recycle_bin: bool = typer.Option(
        False,
        "--system-recycle-bin",
        help="使用系统回收站（不可用 undo 撤销）",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="非交互环境下跳过确认",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="演练：只展示将会删除什么，不做任何改动",
    ),
    broken: bool = typer.Option(
        False,
        "--broken",
        help="同时检测失效引用与断链（较慢）",
    ),
) -> None:
    """交互式清理（默认干跑，确认后执行）。"""
    from devclean.cli.commands import clean as clean_mod

    clean_mod.run(
        apply_=apply_,
        system_recycle_bin=system_recycle_bin,
        assume_yes=yes,
        dry_run=dry_run,
        with_broken_refs=broken,
    )


@app.command("doctor")
def doctor_cmd(
    path: str = typer.Argument(None, help="仅检查指定路径"),
) -> None:
    """仅检测无效引用与失效路径。"""
    from devclean.cli.commands import doctor as doctor_mod

    doctor_mod.run(path=path)


@app.command("undo")
def undo_cmd() -> None:
    """恢复最近一次清理。"""
    from devclean.cli.commands import undo as undo_mod

    undo_mod.run()


@app.command("rules")
def rules_cmd(
    json_output: bool = typer.Option(False, "--json", help="JSON 输出"),
) -> None:
    """查看当前扫描规则。"""
    from devclean.cli.commands import rules as rules_mod

    rules_mod.run(json_output=json_output)


@app.command("ask")
def ask_cmd(
    text: str = typer.Argument(..., help="用一句话描述你想清理什么"),
) -> None:
    """用自然语言描述你想清理什么，例如「只清理临时文件」。"""
    from devclean.cli.commands import ask as ask_mod

    ask_mod.run(text)


@app.command("explain")
def explain_cmd(
    path: str = typer.Argument(..., help="要解释的路径或名称"),
) -> None:
    """解释某个清理项：是什么、为什么建议处理。"""
    from devclean.cli.commands import explain as explain_mod

    explain_mod.run(path)


@app.command("init")
def init_cmd() -> None:
    """初始化用户规则目录（%LOCALAPPDATA%/devclean/rules.d）。"""
    from devclean.cli.commands import rules as rules_mod

    rules_mod.init_user_rules()


def default_flow() -> None:
    """默认交互式主流程（扫描 -> 选择 -> 清理）。"""
    from devclean.cli.commands import flow as flow_mod

    flow_mod.run()


if __name__ == "__main__":
    app()
