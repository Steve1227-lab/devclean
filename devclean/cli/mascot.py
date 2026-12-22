"""DevClean 吉祥物：像素小怪。

参考 Claude Code 的像素风吉祥物，做了一个橙色方块小怪：
圆角身体、两只大眼睛、三对小腿。像素用字符画描述，
渲染时用 rich Text 上色，不依赖任何图片资源。

像素图字符含义：
  .  透明
  O  主体色（Claude 橙）
  L  主体高光
  P  主体暗部
  E  眼白高光
  D  眼睛 / 瞳孔
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

from rich.text import Text

# 基础造型（16 宽 x 11 高）
BASE_ART = (
    "................",
    ".....OOOOOO.....",
    "...OOLLLLLLOO...",
    "..OLLLLLLLLLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLLLLLLLLLO..",
    "...OLLLLLLLLO...",
    "...OOO....OOO...",
    "...OO......OO...",
    "................",
)

# 眨眼帧：眼睛闭合成一条线
BLINK_ART = (
    "................",
    ".....OOOOOO.....",
    "...OOLLLLLLOO...",
    "..OLLLLLLLLLLO..",
    "..OLLLLLLLLLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLLLLLLLLLO..",
    "...OLLLLLLLLO...",
    "...OOO....OOO...",
    "...OO......OO...",
    "................",
)

# 工作帧：身体下沉一行，腿分开
WORK_ART = (
    "................",
    "................",
    ".....OOOOOO.....",
    "...OOLLLLLLOO...",
    "..OLLLLLLLLLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLLLLLLLLLO..",
    "...OLLLLLLLLO...",
    "..OOOO....OOOO..",
    ".OOOO......OOOO.",
)

# 开心帧（清理完成）：眼睛上移，像在欢呼
HAPPY_ART = (
    "................",
    ".....OOOOOO.....",
    "...OOLLLLLLOO...",
    "..OLDDDLLDDDLO..",
    "..OLLLLLLLLLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLLLLLLLLLO..",
    "...OLLLLLLLLO...",
    "...OOO....OOO...",
    "...OO......OO...",
)

# 擦地帧：身体前倾，右侧带一块抹布
MOPPING_ART = (
    "................",
    ".....OOOOOO.....",
    "...OOLLLLLLOO...",
    "..OLLLLLLLLLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLLLLLLLLLO..",
    "...OLLLLLLLLO...",
    "..OOOO....OOOOEE",
    "..OOO......OOOEE",
    "................",
    "................",
    "................",
)

# 举拖把帧：右侧竖着一根拖把
MOP_ART = (
    "................",
    ".....OOOOOO.....",
    "...OOLLLLLLOO...",
    "..OLLLLLLLLLLOP.",
    "..OLLDDLLDDLLOP.",
    "..OLLDDLLDDLLOP.",
    "..OLLLLLLLLLLOP.",
    "...OLLLLLLLLO.P.",
    "...OOO....OOO.P.",
    "...OO......OO.P.",
    "..............P.",
    ".............PPP",
    ".............PPP",
    "............PPPP",
    "................",
)

# 睡觉帧：闭眼 + zzz
SLEEP_ART = (
    "................",
    "................",
    ".....OOOOOO.....",
    "...OOLLLLLLOO...",
    "..OLLDDLLDDLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLLLLLLLLLO..",
    "...OLLLLLLLLO...",
    "...OOO....OOO...",
)

# 思考帧：眼睛上看，头顶一个问号
THINK_ART = (
    "................",
    ".......DDD......",
    "........D.......",
    ".......DDD......",
    ".....OOOOOO.....",
    "...OOLLLLLLOO...",
    "..OLLDDLLDDLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLDDLLDDLLO..",
    "..OLLLLLLLLLLO..",
    "...OLLLLLLLLO...",
    "...OOO....OOO...",
)

PALETTE = {
    "O": "mascot.body",
    "L": "mascot.light",
    "P": "mascot.dark",
    "E": "mascot.eye",
    "D": "mascot.pupil",
}

# 姿态名 -> 中文说明
POSES = {
    "idle": "待机",
    "blink": "眨眼",
    "working": "工作中",
    "happy": "完成",
    "mopping": "擦地中",
    "mop": "举拖把",
    "sleeping": "睡着了",
    "thinking": "思考中",
}


@dataclass
class Mascot:
    """吉祥物渲染器。"""

    art: tuple[str, ...] = BASE_ART
    pixel: str = "█"

    @classmethod
    def idle(cls) -> "Mascot":
        return cls(BASE_ART)

    @classmethod
    def blink(cls) -> "Mascot":
        return cls(BLINK_ART)

    @classmethod
    def working(cls) -> "Mascot":
        return cls(WORK_ART)

    @classmethod
    def happy(cls) -> "Mascot":
        return cls(HAPPY_ART)

    @classmethod
    def mopping(cls) -> "Mascot":
        """擦地中。"""
        return cls(MOPPING_ART)

    @classmethod
    def with_mop(cls) -> "Mascot":
        """举着拖把。"""
        return cls(MOP_ART)

    @classmethod
    def sleeping(cls) -> "Mascot":
        """睡着了。"""
        return cls(SLEEP_ART)

    @classmethod
    def thinking(cls) -> "Mascot":
        """思考中。"""
        return cls(THINK_ART)

    def render(self, indent: str = "") -> Text:
        """渲染为单个 rich Text。"""
        text = Text()
        for row in self.art:
            for char in row:
                if char == ".":
                    text.append(" ")
                else:
                    text.append(self.pixel, style=PALETTE.get(char, "mascot.body"))
            text.append("\n")
        return Text(indent + str(text), style="mascot.body")

    def lines(self, indent: str = "") -> list[Text]:
        """逐行渲染，便于与其他内容拼接。"""
        result: list[Text] = []
        for row in self.art:
            line = Text(indent)
            for char in row:
                if char == ".":
                    line.append(" ")
                else:
                    line.append(self.pixel, style=PALETTE.get(char, "mascot.body"))
            result.append(line)
        return result

    def height(self) -> int:
        return len(self.art)

    def width(self) -> int:
        return len(self.art[0]) if self.art else 0


def mascot_with_caption(art: Mascot, caption: str, indent: str = "") -> list[Text]:
    """吉祥物 + 一行说明文字。"""
    lines = art.lines(indent)
    if caption:
        lines.append(Text(indent + caption, style="mascot.caption"))
    return lines


class MascotAnimator:
    """吉祥物动画时钟。

    按时间推进帧：大部分时间保持待机，偶尔眨一下眼。
    工作状态下帧切换更快。

    用法：
        animator = MascotAnimator()
        while True:
            art = animator.next()
            render(art)
            time.sleep(0.12)
    """

    def __init__(
        self,
        *,
        blink_every: float = 3.0,
        blink_duration: float = 0.22,
        work_every: float = 0.9,
        seed: int | None = None,
    ) -> None:
        self.blink_every = blink_every
        self.blink_duration = blink_duration
        self.work_every = work_every
        self._random = random.Random(seed)
        self._last_blink = time.monotonic()
        self._blink_until = 0.0
        self._last_work = time.monotonic()
        self._working = False

    def set_working(self, working: bool) -> None:
        """切换工作状态：工作时动作更勤快。"""
        self._working = working

    def next(self, now: float | None = None) -> Mascot:
        """返回下一帧。"""
        moment = time.monotonic() if now is None else now

        # 眨眼中
        if moment < self._blink_until:
            return Mascot.blink()

        # 该眨了？
        if moment - self._last_blink >= self.blink_every:
            self._last_blink = moment
            self._blink_until = moment + self.blink_duration
            return Mascot.blink()

        # 工作状态：偶尔切到工作帧
        if self._working and moment - self._last_work >= self.work_every:
            self._last_work = moment
            return Mascot.working()

        return Mascot.idle()
