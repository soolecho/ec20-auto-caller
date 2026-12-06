"""用 Pillow 生成应用图标 (电话 + 声波造型), 输出 app.ico 与 app.png。"""
from pathlib import Path
from PIL import Image, ImageDraw

HERE = Path(__file__).parent


def make(size: int = 256) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    s = size / 256.0
    # 圆角背景
    d.rounded_rectangle(
        [8 * s, 8 * s, 248 * s, 248 * s],
        radius=48 * s,
        fill=(32, 90, 150, 255),
    )
    # 声波弧线 (右侧向外扩散)
    for r, w in [(46, 12), (70, 11), (94, 10)]:
        box = [128 * s - r * s, 128 * s - r * s,
               128 * s + r * s, 128 * s + r * s]
        d.arc(box, start=-60, end=60, fill=(180, 225, 255, 255), width=int(w * s))
    # 电话听筒 (简化为倾斜的圆角矩形组合)
    d.rounded_rectangle(
        [70 * s, 96 * s, 112 * s, 168 * s],
        radius=18 * s,
        fill=(255, 255, 255, 255),
    )
    d.rounded_rectangle(
        [148 * s, 96 * s, 190 * s, 168 * s],
        radius=18 * s,
        fill=(255, 255, 255, 255),
    )
    d.rounded_rectangle(
        [100 * s, 112 * s, 160 * s, 150 * s],
        radius=16 * s,
        fill=(255, 255, 255, 255),
    )
    return img


if __name__ == "__main__":
    img = make(256)
    ico_path = HERE / "app.ico"
    png_path = HERE / "app.png"
    img.save(ico_path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    img.save(png_path)
    print(f"已生成: {ico_path}")
    print(f"已生成: {png_path}")
