"""从像素吉祥物生成 exe 图标 assets/devclean.ico。

像素风要保持硬边，所以自己写 ICO 文件（内嵌 PNG，不做抗锯齿缩放）。
ICO 结构：ICONDIR + ICONDIRENTRY[] + 各图像数据（PNG）。
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from devclean.cli.mascot import Mascot

SIZES = [16, 24, 32, 48, 64, 128, 256]
BG = (26, 25, 23)
FG = (217, 119, 87)


def build_image(size: int) -> Image.Image:
    """把 idle 姿态的像素图画到 size x size 的画布上（最近邻，不模糊）。"""
    lines = [line.plain for line in Mascot.idle().lines("")]
    width = max((len(line) for line in lines), default=0)
    grid = [
        [0 if ch == " " else 1 for ch in line.ljust(width)]
        for line in lines
    ]
    rows = len(grid)
    img = Image.new("RGBA", (size, size), BG + (0,))
    if not rows or not width:
        return img

    scale = max(1, min(size // width, size // rows))
    draw_w = width * scale
    draw_h = rows * scale
    offset_x = (size - draw_w) // 2
    offset_y = (size - draw_h) // 2

    pixels = img.load()
    for y, row in enumerate(grid):
        for x, cell in enumerate(row):
            if not cell:
                continue
            for dy in range(scale):
                for dx in range(scale):
                    px = offset_x + x * scale + dx
                    py = offset_y + y * scale + dy
                    if 0 <= px < size and 0 <= py < size:
                        pixels[px, py] = FG + (255,)
    return img


def save_ico(images: list[Image.Image], out: Path) -> None:
    """手写 ICO（每个尺寸内嵌一张 PNG）。"""
    blobs = []
    for image in images:
        import io

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        blobs.append(buffer.getvalue())

    header = struct.pack("<HHH", 0, 1, len(images))
    entries = []
    offset = len(header) + 16 * len(images)
    for image, blob in zip(images, blobs):
        width = image.size[0]
        entries.append(
            struct.pack(
                "<BBBBHHII",
                0 if width >= 256 else width,
                0 if width >= 256 else width,
                0,
                0,
                1,
                32,
                len(blob),
                offset,
            )
        )
        offset += len(blob)

    out.write_bytes(header + b"".join(entries) + b"".join(blobs))


def main() -> None:
    out = Path(__file__).resolve().parent.parent / "assets" / "devclean.ico"
    out.parent.mkdir(parents=True, exist_ok=True)
    images = [build_image(size) for size in SIZES]
    save_ico(images, out)
    print("图标已导出：" + str(out))
    print("包含尺寸：" + ", ".join(str(s) for s in SIZES))


if __name__ == "__main__":
    main()
