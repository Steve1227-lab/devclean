"""默认交互式主流程：扫描 -> 勾选 -> 确认 -> 清理。

整个流程跑在同一个仪表盘应用里，界面始终原地重绘。
"""

from __future__ import annotations

import sys

from devclean.cli.app import DashboardApp
from devclean.cli.dashboard import DashboardState
from devclean.cli.mascot import Mascot
from devclean.cli.render import ai_panel, dry_run_panel, render_results, summary_panel
from devclean.cli.theme import console, human_size
from devclean.core.ai import apply_intent, parse_intent, recommend, summary
from devclean.core.cleaner import Cleaner
from devclean.core.models import Risk, ScanItem
from devclean.core.safety import (
    SafetyDecision,
    SafetyValidator,
    classify_failure,
)


def _check_item(validator: SafetyValidator, item: ScanItem) -> SafetyDecision:
    """校验一个条目。

    聚合条目（同一目录下的一堆小文件）要逐个文件校验：
    目录名本身（如 Explorer）不在白名单，但里面的 thumbcache_*.db 是允许的。
    """
    files = item.meta.get("files")
    if files:
        for file_path in files:
            decision = validator.check(file_path, size_bytes=0)
            if not decision.allowed:
                return decision
        return SafetyDecision(True)
    return validator.check(
        item.path,
        size_bytes=item.size_bytes or 0,
        is_broken_ref=item.category.value == "broken_refs",
    )


def run(
    apply_: bool = False,
    *,
    path: str | None = None,
    intent_text: str | None = None,
    with_broken_refs: bool = False,
    system_recycle_bin: bool = False,
    assume_yes: bool = False,
    dry_run: bool = False,
) -> None:
    """执行完整清理流程。"""
    from devclean.core.scanner import scan_all

    intent = None
    if intent_text:
        intent = parse_intent(intent_text)

    state = DashboardState(title="DevClean", phase="扫描中")
    validator = SafetyValidator()
    cleaner = Cleaner(
        validator,
        use_system_recycle_bin=system_recycle_bin,
    )

    def do_scan(progress):
        items = scan_all(
            path,
            include_broken_refs=with_broken_refs,
            on_progress=progress,
        )
        if intent is not None:
            items = apply_intent(items, intent)

        # 扫描完先做一次安全校验：不可清理的条目标出来并默认不勾选，
        # 免得用户勾了一堆最后整批失败。
        blocked = 0
        buckets: dict[str, int] = {}
        for item in items:
            decision = _check_item(validator, item)
            if not decision.allowed:
                item.meta["reject_code"] = decision.code
                item.meta["reject_reason"] = decision.reason
                item.meta["reject_label"] = decision.short_reason
                item.default_selected = False
                blocked += 1
                key = decision.short_reason
                if decision.code == "PROTECTED_DIR":
                    # 细分到具体目录，方便一眼看出是哪里的东西不能删
                    key = "受保护:" + decision.reason.split("：")[-1]
                buckets[key] = buckets.get(key, 0) + 1
        if blocked:
            state.counters["不可清理"] = "%d 项" % blocked
            top = sorted(buckets.items(), key=lambda kv: -kv[1])[:3]
            state.counters["· 原因"] = " · ".join(
                "%s %d" % (name, count) for name, count in top
            )
        if not with_broken_refs:
            state.counters["未扫描"] = "无效引用（加 --broken 开启）"
        return items

    def do_clean(
        selected: list[ScanItem],
        progress=None,
        abort=None,
    ):
        """执行清理。

        progress(done, total, label, freed) 每处理一项回调一次，
        让界面能显示「清理 37/120」和当前在删什么；
        不回调的话界面会一直停在「准备中…」，几千项要删好几分钟，
        用户只会觉得卡死了。

        abort 是一个带 is_set() 的事件，按 ESC 置位后剩余项跳过。
        """
        cleaned = 0
        freed = 0
        failed = 0
        failures: list[str] = []
        total = len(selected)

        for index, item in enumerate(selected):
            if abort is not None and abort.is_set():
                failures.append("已中止：剩余 %d 项未处理" % (total - index))
                break

            label = item.label
            if progress is not None:
                # 删除前先报一次：大目录可能要几十秒，
                # 否则用户只看到进度条不动。
                progress(index + 1, total, "正在删除 " + label, freed)

            try:
                # 聚合条目（同一目录的一堆小文件）：逐个删
                files = item.meta.get("files")
                if files:
                    ok_files = 0
                    last_message = ""
                    for file_path in files:
                        ok, message = cleaner.delete(file_path, size_bytes=0)
                        if ok:
                            ok_files += 1
                        else:
                            last_message = message
                    cleaned += ok_files
                    failed += len(files) - ok_files
                    if ok_files:
                        display = "✓ " + label + "（%d 个文件）" % ok_files
                    else:
                        failures.append(label + "：" + last_message)
                        display = "✗ " + label + "：" + last_message
                elif item.meta.get("is_command"):
                    command = item.meta.get("command", "")
                    ok, message = cleaner.run_system_command(command)
                    if ok:
                        cleaned += 1
                        display = "✓ " + label
                    else:
                        failed += 1
                        failures.append(label + "：" + message)
                        display = "✗ " + label + "：" + message
                else:
                    ok, message = cleaner.delete(
                        item.path,
                        size_bytes=item.size_bytes or 0,
                        is_broken_ref=item.category.value == "broken_refs",
                    )
                    if ok:
                        cleaned += 1
                        freed += item.size_bytes or 0
                        display = "✓ " + label
                    else:
                        failed += 1
                        failures.append(label + "：" + message)
                        display = "✗ " + label + "：" + message
            except Exception as exc:
                failed += 1
                failures.append(label + "：" + str(exc))
                display = "✗ " + label + "：" + str(exc)

            if progress is not None:
                progress(index + 1, total, display, freed)

        return cleaned, freed, failed, failures

    if not sys.stdin.isatty():
        _run_headless(
            do_scan,
            do_clean,
            cleaner,
            apply_=apply_,
            dry_run=dry_run,
            assume_yes=assume_yes,
            intent=intent,
        )
        return

    app = DashboardApp(state, scan=do_scan, clean=do_clean)
    result = app.run()

    if result.get("action") == "cancel":
        console.print("已取消。", style="muted")
        return

    selected = app.selected
    if not selected:
        console.print("没有选中任何项目。", style="muted")
        return

    if dry_run:
        _dry_run(selected)
        return

    if apply_:
        render_results(console, app.items)
        ai_panel(console, summary(app.items), recommend(app.items))

    summary_data = result.get("summary")
    if summary_data:
        cleaned, freed, failed = summary_data
        console.print("")
        for line in Mascot.happy().lines("  "):
            console.print(line)
        summary_panel(
            console, cleaned, freed, str(cleaner.audit_path), failed=failed
        )
        failures = result.get("failures") or []
        if failures:
            console.print("")
            buckets: dict[str, int] = {}
            for line in failures:
                key = classify_failure(line.split("：", 1)[-1])
                buckets[key] = buckets.get(key, 0) + 1
            console.print("失败原因统计：", style="muted")
            for key, count in sorted(buckets.items(), key=lambda kv: -kv[1]):
                console.print("  %s：%d 项" % (key, count), style="warning")
            if "权限不足（需管理员）" in buckets:
                console.print(
                    "  提示：以管理员身份运行可以清理系统目录（WindowsTemp 等）。",
                    style="hint",
                )
            console.print("")
            for line in failures[:8]:
                console.print("  " + line, style="error")
            if len(failures) > 8:
                console.print(
                    "  …另有 %d 项失败" % (len(failures) - 8), style="muted"
                )


def _run_headless(
    do_scan,
    do_clean,
    cleaner,
    *,
    apply_: bool,
    dry_run: bool,
    assume_yes: bool,
    intent,
) -> None:
    """非交互环境（CI / 脚本）：没有 TTY 时走这条路径。"""
    from devclean.core.scanner import scan_all

    items = do_scan(lambda phase, current: None)
    if intent is not None:
        items = apply_intent(items, intent)

    if not items:
        console.print("没有符合条件的可清理项。", style="muted")
        return

    render_results(console, items)
    ai_panel(console, summary(items), recommend(items))

    selected = [i for i in items if i.default_selected]
    if not selected:
        console.print("没有默认勾选的项目。", style="muted")
        return

    if dry_run:
        _dry_run(selected)
        return

    if not assume_yes:
        console.print(
            "非交互环境下未执行删除。需要确认请加 --yes。",
            style="warning",
        )
        return

    cleaned, freed, failed, failures = do_clean(selected)
    console.print("")
    for line in Mascot.happy().lines("  "):
        console.print(line)
    summary_panel(
        console, cleaned, freed, str(cleaner.audit_path), failed=failed
    )
    for line in failures[:8]:
        console.print("  " + line, style="error")


def _dry_run(selected: list[ScanItem]) -> None:
    """演练：只做安全校验并展示计划，不删除任何东西。"""
    validator = SafetyValidator()
    allowed: list[tuple[ScanItem, str]] = []
    rejected: list[tuple[ScanItem, str]] = []

    for item in selected:
        decision = _check_item(validator, item)
        if decision.allowed:
            allowed.append((item, decision.reason))
        else:
            rejected.append((item, decision.reason))

    dry_run_panel(console, allowed, rejected)

    total = sum(item.size_bytes or 0 for item, _ in allowed)
    console.print(
        "演练完成：将会清理 %d 项，释放 %s。什么也没删。"
        % (len(allowed), human_size(total)),
        style="hint",
    )
