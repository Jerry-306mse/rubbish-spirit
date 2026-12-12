"""素材预处理：裁掉透明留白，统一高度，导出网页可直接用的 PNG。

用法： python tools/prep_assets.py
原图放在 assets/raw/，结果写到 assets/。
"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "assets" / "raw"
OUT = ROOT / "assets"
BODY_H = 470  # 角色本体高度


def trim(im: Image.Image, pad: int = 10) -> Image.Image:
    bbox = im.getchannel("A").getbbox()
    if not bbox:
        return im
    left, top, right, bottom = bbox
    left, top = max(0, left - pad), max(0, top - pad)
    right, bottom = min(im.width, right + pad), min(im.height, bottom + pad)
    return im.crop((left, top, right, bottom))


def main() -> None:
    items = []
    for src in sorted(RAW.glob("*.png")):
        im = trim(Image.open(src).convert("RGBA"))
        scale = BODY_H / im.height
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        items.append((src.stem, im))

    if not items:
        print("assets/raw 下没有 PNG")
        return

    canvas_w = max(im.width for _, im in items)
    canvas_h = max(im.height for _, im in items)
    for stem, im in items:
        canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        canvas.alpha_composite(im, ((canvas_w - im.width) // 2, canvas_h - im.height))
        dst = OUT / f"{stem}.png"
        canvas.save(dst, optimize=True)
        print(f"{stem}: {im.size} -> {canvas.size}")


if __name__ == "__main__":
    main()