# -*- coding: utf-8 -*-
"""把用户画的兔耳少女图标抠成干净的应用图标：
   1) 去掉白边和投影（按"非接近白"找内容框，再向内缩一圈）
   2) 用圆角遮罩切掉四角，得到真正的透明圆角
   3) 分尺寸处理：大尺寸保留整幅画；小尺寸向脸部放大裁切，保证 16px 还看得出是人
"""
import os
from PIL import Image, ImageDraw, ImageFilter

SRC = r"C:\Users\TSTB\.dsh\attachments\v1\objects\9a\9a7f615bf4b217bb80fa59b01d027bb1b6ebe1d4dbc2897617e8a173cc3477b4"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".tmp")

im = Image.open(SRC).convert("RGB")

# ---- 1) 找内容框：离白越远越算内容 ----
small = im.resize((256, 256), Image.BILINEAR)
px = small.load()
xs, ys = [], []
for y in range(256):
    for x in range(256):
        r, g, b = px[x, y]
        if (255 - min(r, g, b)) > 14:      # 不是接近白
            xs.append(x); ys.append(y)
x0, x1 = min(xs) / 256 * im.width, (max(xs) + 1) / 256 * im.width
y0, y1 = min(ys) / 256 * im.height, (max(ys) + 1) / 256 * im.height
side = min(x1 - x0, y1 - y0)
cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
# 向内缩 1.5%：削掉外圈白色描边和投影
inset = side * 0.015
box = (cx - side / 2 + inset, cy - side / 2 + inset, cx + side / 2 - inset, cy + side / 2 - inset)
content = im.crop(tuple(int(v) for v in box))
print("content box", [int(v) for v in box], "->", content.size)


def rounded(img, radius_ratio=0.20, ss=4):
    """带超采样的圆角遮罩，边缘平滑。"""
    w, h = img.size
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1],
                                        radius=int(w * ss * radius_ratio), fill=255)
    m = m.resize((w, h), Image.LANCZOS)
    out = img.convert("RGBA")
    out.putalpha(m)
    return out


def zoom_crop(img, factor, anchor=(0.46, 0.52)):
    """以 anchor 为中心放大裁切（anchor 用 0~1 的相对坐标）。"""
    w, h = img.size
    cw, chh = int(w / factor), int(h / factor)
    ax, ay = int(w * anchor[0]), int(h * anchor[1])
    left = max(0, min(w - cw, ax - cw // 2))
    top = max(0, min(h - chh, ay - chh // 2))
    return img.crop((left, top, left + cw, top + chh))


def make(size):
    if size >= 64:
        base = content
    elif size >= 24:
        base = zoom_crop(content, 1.45, anchor=(0.47, 0.52))
    else:
        base = zoom_crop(content, 2.05, anchor=(0.47, 0.54))
    img = base.resize((size, size), Image.LANCZOS)
    if size <= 32:                     # 小尺寸补对比 + 锐化，不然缩完是一团奶油色
        from PIL import ImageEnhance, ImageFilter as _F
        img = ImageEnhance.Color(img).enhance(1.18 if size <= 24 else 1.12)
        img = ImageEnhance.Contrast(img).enhance(1.12 if size <= 24 else 1.06)
        img = img.filter(_F.UnsharpMask(radius=1.2, percent=90, threshold=2))
    out = rounded(img, 0.20 if size >= 48 else 0.24, ss=4 if size >= 48 else 8)
    if size >= 48:                     # 沿圆角描一圈极细深色：白色桌面上也看得出边界
        w, h = out.size
        ring = Image.new("L", (w, h), 0)
        ImageDraw.Draw(ring).rounded_rectangle([1, 1, w - 2, h - 2],
                                               radius=int(w * 0.19), outline=255, width=1)
        edge = Image.new("RGBA", (w, h), (24, 18, 28, 80))
        edge.putalpha(ring.point(lambda v: 80 if v else 0))
        out = out.copy(); out.alpha_composite(edge)
    return out


sizes = [256, 128, 64, 48, 32, 24, 16]
imgs = [make(s) for s in sizes]
for s, i in zip(sizes, imgs):
    i.save(os.path.join(OUT, "uicon_%d.png" % s))
imgs[0].save(os.path.join(OUT, "uicon_big.png"))

# 预览：放大看小尺寸
for s, f in ((48, 4), (32, 6), (16, 12)):
    i = dict(zip(sizes, imgs))[s]
    i.resize((s * f, s * f), Image.NEAREST).save(os.path.join(OUT, "uicon_%dx%d.png" % (s, f)))

# 模拟任务栏：深色条 + 32/24/16 各一枚
bar = Image.new("RGBA", (420, 56), (32, 34, 40, 255))
x = 16
for s in (32, 24, 16, 32):
    i = dict(zip(sizes, imgs))[s]
    bar.alpha_composite(i, (x, (56 - s) // 2))
    x += s + 22
bar.save(os.path.join(OUT, "uicon_taskbar.png"))

ico = os.path.join(OUT, "app-bunny.ico")
imgs[0].save(ico, format="ICO", sizes=[(s, s) for s in sizes])
print("ico", ico, os.path.getsize(ico))
