"""生成应用图标 assets/app.ico。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "app.ico"


def draw(size: int = 256) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    radius = int(size * 0.25)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=(47, 109, 246, 255))
    # 闪电
    points = [
        (0.58, 0.10),
        (0.28, 0.56),
        (0.46, 0.56),
        (0.40, 0.90),
        (0.72, 0.42),
        (0.52, 0.42),
    ]
    polygon = [(x * size, y * size) for x, y in points]
    draw.polygon(polygon, fill=(255, 255, 255, 255))
    return image


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    base = draw(256)
    base.save(OUT, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(OUT)


if __name__ == "__main__":
    main()
