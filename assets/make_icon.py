"""生成应用图标（多尺寸 .ico），用于 PyInstaller 打包。"""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
BG = (251, 114, 153)  # B 站粉
FG = (255, 255, 255)


def rounded(size: int, radius_ratio: float = 0.22) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    radius = int(size * radius_ratio)
    ImageDraw.Draw(img).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=BG + (255,))
    return img


def draw_glyph(img: Image.Image, size: int) -> None:
    d = ImageDraw.Draw(img)
    # 圆角矩形“屏幕” + 播放三角，寓意视频下载
    margin = int(size * 0.2)
    box = [margin, int(size * 0.26), size - margin, int(size * 0.74)]
    d.rounded_rectangle(box, radius=int(size * 0.06), outline=FG + (255,), width=max(3, int(size * 0.035)))

    cx, cy = size // 2, int(size * 0.5)
    tri_w, tri_h = int(size * 0.14), int(size * 0.12)
    d.polygon(
        [(cx - tri_w // 2, cy - tri_h), (cx - tri_w // 2, cy + tri_h), (cx + tri_w, cy)],
        fill=FG + (255,),
    )
    # 底部向下箭头（下载）
    ax, ay = size // 2, int(size * 0.78)
    w = int(size * 0.05)
    d.line([(ax, ay), (ax, ay + int(size * 0.08))], fill=FG + (255,), width=max(3, int(size * 0.03)))
    d.polygon(
        [
            (ax - w, ay + int(size * 0.06)),
            (ax + w, ay + int(size * 0.06)),
            (ax, ay + int(size * 0.14)),
        ],
        fill=FG + (255,),
    )


def main() -> int:
    out = Path(__file__).resolve().parent / "app.ico"
    out.parent.mkdir(parents=True, exist_ok=True)

    sizes = [256, 128, 64, 48, 32, 16]
    frames = []
    for s in sizes:
        img = rounded(s)
        draw_glyph(img, s)
        frames.append(img)

    frames[0].save(out, format="ICO", sizes=[(s, s) for s in sizes])
    print(f"已生成 {out}（{out.stat().st_size} 字节，{len(sizes)} 个尺寸）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
