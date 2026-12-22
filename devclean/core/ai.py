"""弱 AI 模块：本地启发式分析与意图解析。

所谓「弱 AI」：不依赖任何外部模型或 API，纯本地规则 + 打分，
做三件事：

  1. 意图解析 —— 把一句自然语言（「只清理临时文件」「删掉 node_modules」
     「别动我正在用的项目」）解析成过滤条件；
  2. 推荐排序 —— 按收益、风险、活跃度给条目打分，生成推荐理由；
  3. 逐项解释 —— 用人话解释「这是什么、为什么建议删」。

设计成可插拔：若环境变量 DEVCLEAN_AI_BASE_URL / DEVCLEAN_AI_API_KEY
存在，可选接入 OpenAI 兼容接口增强文案；不存在时全部走本地启发式，
功能不受影响。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from devclean.core.models import Category, Risk, ScanItem

# --- 意图解析 ------------------------------------------------------------

# 关键词 -> 分类
CATEGORY_KEYWORDS = {
    Category.SYSTEM: ("临时", "系统", "垃圾", "缓存文件", "windows", "更新缓存", "崩溃"),
    Category.DEV_DEPS: ("依赖", "构建", "node", "npm", "python", "venv", "rust", "cargo", "gradle", "java", "包管理"),
    Category.BROKEN_REFS: ("失效", "断链", "无效", "坏掉", "无效引用", "链接", "快捷方式"),
}

# 关键词 -> 条目名（精确/包含匹配）
LABEL_KEYWORDS = {
    "node_modules": ("node_modules",),
    ".venv": (".venv", "venv", "虚拟环境"),
    "target": ("target",),
    "临时": ("临时", "temp"),
    "崩溃": ("崩溃", "dump"),
    "更新缓存": ("更新缓存", "softwaredistribution"),
    "缩略图": ("缩略图", "thumbcache"),
    "回收站": ("回收站",),
}

# 风险偏好
RISK_KEYWORDS = {
    "safe": ("安全", "保守", "只删安全"),
    "warn": ("需注意",),
}


@dataclass
class Intent:
    """解析出的清理意图。"""

    categories: set[Category] = field(default_factory=set)
    labels: list[str] = field(default_factory=list)
    risks: set[Risk] = field(default_factory=set)
    exclude_active: bool = False
    include_active: bool = False
    sort_by_size: bool = False
    min_size_mb: float = 0.0
    only_with_size: bool = False
    raw: str = ""

    @property
    def is_empty(self) -> bool:
        return not any(
            [
                self.categories,
                self.labels,
                self.risks,
                self.exclude_active,
                self.include_active,
                self.sort_by_size,
                self.min_size_mb,
                self.only_with_size,
            ]
        )

    def describe(self) -> str:
        """人话描述这个意图，用于 UI 展示。"""
        parts: list[str] = []
        if self.categories:
            names = {
                Category.SYSTEM: "系统垃圾",
                Category.DEV_DEPS: "开发者依赖",
                Category.BROKEN_REFS: "失效引用",
            }
            parts.append("限定：" + "、".join(names[c] for c in self.categories))
        if self.labels:
            parts.append("匹配：" + "、".join(self.labels))
        if self.risks:
            parts.append("风险：" + "、".join(r.value for r in self.risks))
        if self.exclude_active:
            parts.append("排除活跃项目")
        if self.include_active:
            parts.append("包含活跃项目")
        if self.sort_by_size:
            parts.append("按体积排序")
        if self.min_size_mb:
            parts.append("大于 %g MB" % self.min_size_mb)
        if self.only_with_size:
            parts.append("仅已知体积的条目")
        return "；".join(parts) if parts else "未指定条件"


def parse_intent(text: str) -> Intent:
    """把自然语言解析为 Intent。"""
    intent = Intent(raw=text)
    lowered = text.lower()

    for category, words in CATEGORY_KEYWORDS.items():
        if any(word in lowered for word in words):
            intent.categories.add(category)

    for label, words in LABEL_KEYWORDS.items():
        if any(word in lowered for word in words):
            intent.labels.append(label)

    for risk, words in RISK_KEYWORDS.items():
        if any(word in lowered for word in words):
            intent.risks.add(Risk(risk))

    if any(word in lowered for word in ("别动", "不动", "跳过", "保留", "活跃")):
        intent.exclude_active = True
    if any(word in lowered for word in ("包括活跃", "连活跃", "强制")):
        intent.include_active = True
        intent.exclude_active = False

    if any(word in lowered for word in ("最大", "最大", "大的", "从大到小", "排行")):
        intent.sort_by_size = True

    match = re.search(r"(?:大于|超过|>|超过)\s*(\d+(?:\.\d+)?)\s*(mb|gb|m|g)", lowered)
    if match:
        value = float(match.group(1))
        unit = match.group(2)
        intent.min_size_mb = value * 1024 if unit.startswith("g") else value

    if "有体积" in lowered or "知道大小" in lowered:
        intent.only_with_size = True

    return intent


def apply_intent(items: list[ScanItem], intent: Intent) -> list[ScanItem]:
    """按意图过滤并排序条目。"""
    result = list(items)

    if intent.categories:
        result = [i for i in result if i.category in intent.categories]

    if intent.labels:
        def _matches(item: ScanItem) -> bool:
            haystack = (item.label + " " + item.path).lower()
            return any(word.lower() in haystack for word in intent.labels)

        result = [i for i in result if _matches(i)]

    if intent.risks:
        result = [i for i in result if i.risk in intent.risks]

    if intent.exclude_active:
        result = [i for i in result if i.risk != Risk.ACTIVE]

    if intent.min_size_mb:
        threshold = intent.min_size_mb * 1024 ** 2
        result = [i for i in result if (i.size_bytes or 0) >= threshold]

    if intent.only_with_size:
        result = [i for i in result if i.size_bytes is not None]

    if intent.sort_by_size:
        result.sort(key=lambda i: i.size_bytes or 0, reverse=True)

    return result


# --- 打分与推荐 ----------------------------------------------------------


def score(item: ScanItem) -> float:
    """条目推荐分。分值越高越值得优先清理。"""
    size = item.size_bytes or 0
    score_value = 0.0

    # 体积贡献（对数级，避免单个巨无霸霸榜）
    if size > 0:
        import math

        score_value += min(40.0, math.log10(max(size, 1)) * 6.0)

    # 风险修正
    if item.risk == Risk.SAFE:
        score_value += 20.0
    elif item.risk == Risk.WARN:
        score_value += 5.0
    elif item.risk == Risk.ACTIVE:
        score_value -= 30.0
    elif item.risk == Risk.DANGER:
        score_value -= 50.0

    # 失效引用本身很干净，清掉即收益
    if item.category == Category.BROKEN_REFS:
        score_value += 10.0

    return score_value


def recommend(items: list[ScanItem], limit: int = 3) -> list[tuple[ScanItem, str]]:
    """给出推荐清理项与理由。"""
    scored = sorted(items, key=score, reverse=True)
    picks: list[tuple[ScanItem, str]] = []
    for item in scored:
        if len(picks) >= limit:
            break
        if item.risk == Risk.ACTIVE:
            continue
        # 无体积的命令型条目（包管理器官方清理命令）不做体积推荐
        if item.size_bytes is None and item.meta.get("is_command"):
            continue
        picks.append((item, explain(item)))
    return picks


def explain(item: ScanItem) -> str:
    """解释条目：这是什么、为什么建议处理。"""
    if item.category == Category.BROKEN_REFS:
        return "失效引用：目标已不存在，属于无效残留，可安全清理。"

    if item.risk == Risk.ACTIVE:
        return "属于近期仍在使用的项目，占用大但重建有成本，建议先确认。"

    if item.category == Category.DEV_DEPS:
        if item.meta.get("is_command"):
            return "包管理器缓存，建议用官方命令清理：" + str(item.meta.get("command", ""))
        if item.risk == Risk.SAFE:
            return "构建产物/依赖缓存，删掉后按需重新安装即可，不影响源码。"
        return "开发者依赖目录，占用较大，确认项目已废弃后可清理。"

    if item.category == Category.SYSTEM:
        if item.risk == Risk.DANGER:
            return "系统级内容，可能影响系统功能或需要管理员权限，请谨慎确认。"
        if item.risk == Risk.WARN:
            return "系统缓存，清理后系统会在需要时重新生成，属于较安全的选择。"
        return "临时文件，程序退出后通常不再需要，清理很安全。"

    return "可清理项。"


def summary(items: list[ScanItem]) -> str:
    """一句话总结扫描结果。"""
    if not items:
        return "没有发现可清理的内容。"
    total = sum(i.size_bytes or 0 for i in items)
    active = sum(1 for i in items if i.risk == Risk.ACTIVE)
    parts = ["共 %d 项" % len(items)]
    if total:
        from devclean.cli.theme import human_size

        parts.append("合计 " + human_size(total))
    if active:
        parts.append("其中 %d 项属活跃项目（默认不勾选）" % active)
    return "，".join(parts) + "。"


# --- 可选：接入外部模型增强文案 -------------------------------------------


def llm_available() -> bool:
    """是否配置了可用的外部模型。"""
    return bool(os.environ.get("DEVCLEAN_AI_BASE_URL") and os.environ.get("DEVCLEAN_AI_API_KEY"))


def llm_explain(item: ScanItem) -> str | None:
    """用外部模型生成解释；未配置或失败时返回 None。"""
    if not llm_available():
        return None
    import json
    import urllib.request

    base = os.environ["DEVCLEAN_AI_BASE_URL"].rstrip("/")
    payload = {
        "model": os.environ.get("DEVCLEAN_AI_MODEL", "gpt-4o-mini"),
        "messages": [
            {
                "role": "system",
                "content": "你是磁盘清理助手，用一句中文解释这个清理项，30 字以内。",
            },
            {
                "role": "user",
                "content": "名称：%s\n路径：%s\n风险：%s"
                % (item.label, item.path, item.risk.value),
            },
        ],
        "temperature": 0.3,
    }
    request = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["DEVCLEAN_AI_API_KEY"],
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"].strip()
    except Exception:
        return None
