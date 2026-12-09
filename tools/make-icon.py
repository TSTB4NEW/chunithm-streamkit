# -*- coding: utf-8 -*-
"""生成启动器图标：深色圆角底 + Mate 黄橙 M + 直播信号弧 + LIVE 红标。
   小尺寸（<=32）去掉文字与部分装饰，只留 M + 红点，保证 16px 也认得出。"""
import os
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # 仓库根
ICO = os.path.join(OUT_DIR, "launcher", "app.ico")
PNG_DIR = os.environ.get("CSK_ICON_OUT", os.path.join(OUT_DIR, ".tmp"))  # 预览图落地处

Y1 = (255, 212, 0)      # 品牌黄
Y2 = (255, 138, 0)      # 橙
RED = (232, 62, 62)
BG_TOP = (28, 31, 40)
BG_BOT = (48, 54, 68)

FONT_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"
FONT_SEMI = r"C:\Windows\Fonts\seguisb.ttf"


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def base(size):
    grad = Image.new("RGBA", (size, size))
    gd = ImageDraw.Draw(grad)
    for y in range(size):
        t = y / max(1, size - 1)
        gd.line([(0, y), (size, y)], fill=(
            int(BG_TOP[0] + (BG_BOT[0] - BG_TOP[0]) * t),
            int(BG_TOP[1] + (BG_BOT[1] - BG_TOP[1]) * t),
            int(BG_TOP[2] + (BG_BOT[2] - BG_TOP[2]) * t), 255))
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    im.paste(grad, (0, 0), rounded_mask(size, int(size * 0.24)))
    return im


def gradient_text(size, ch, font_path, box_w_ratio=0.78, box_h_ratio=0.62):
    """在透明图上画一个黄→橙渐变的字母，返回贴图。"""
    probe = ImageFont.truetype(font_path, 200)
    l, t, r, b = probe.getbbox(ch)
    glyph = Image.new("L", (r - l + 40, b - t + 40), 0)
    ImageDraw.Draw(glyph).text((20 - l, 20 - t), ch, font=probe, fill=255, stroke_width=0, stroke_fill=0)
    bbox = glyph.getbbox()
    glyph = glyph.crop(bbox)
    target_w = int(size * box_w_ratio)
    target_h = int(size * box_h_ratio)
    s = min(target_w / glyph.width, target_h / glyph.height)
    glyph = glyph.resize((max(1, int(glyph.width * s)), max(1, int(glyph.height * s))), Image.LANCZOS)
    grad = Image.new("RGBA", glyph.size)
    gd = ImageDraw.Draw(grad)
    for y in range(glyph.height):
        t2 = y / max(1, glyph.height - 1)
        gd.line([(0, y), (glyph.width, y)], fill=(
            int(Y1[0] + (Y2[0] - Y1[0]) * t2),
            int(Y1[1] + (Y2[1] - Y1[1]) * t2), 0, 255))
    return grad, glyph


def broadcast_arcs(size):
    """右上角三道直播信号弧。"""
    lay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    cx, cy = int(size * 0.80), int(size * 0.22)
    w = max(2, int(size * 0.045))
    for i, r in enumerate((int(size * 0.14), int(size * 0.22), int(size * 0.30))):
        col = Y1 + (235,) if i < 2 else (255, 255, 255, 190)
        d.arc([cx - r, cy - r, cx + r, cy + r], start=200, end=340, fill=col, width=w)
    return lay


def live_pill(size, with_text):
    lay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    pad = int(size * 0.07)
    h = int(size * 0.175)
    dot = int(size * 0.075)
    x1 = size - pad
    y1 = size - pad
    y0 = y1 - h
    if with_text:
        f = ImageFont.truetype(FONT_BOLD, int(h * 0.62))
        tw = d.textlength("LIVE", font=f)
        w = int(dot * 2.2 + tw + h * 0.55)
        x0 = x1 - w
        d.rounded_rectangle([x0, y0, x1, y1], radius=h // 2, fill=RED + (255,))
        d.ellipse([x0 + int(h * 0.22), y0 + h // 2 - dot // 2,
                   x0 + int(h * 0.22) + dot, y0 + h // 2 + dot // 2], fill=(255, 255, 255, 255))
        d.text((x0 + int(h * 0.22) + dot + int(h * 0.18), y0 + h * 0.5), "LIVE", font=f,
               fill=(255, 255, 255, 255), anchor="lm")
    else:
        # 小尺寸：一颗红点 + 白心
        r = int(size * 0.13)
        cx, cy = size - pad - r, size - pad - r
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=RED + (255,))
        d.ellipse([cx - r * 0.42, cy - r * 0.42, cx + r * 0.42, cy + r * 0.42], fill=(255, 255, 255, 255))
    return lay


def render(size):
    im = base(size)
    # 尺寸分层：大的带全套装饰，16px 只剩一个 M（多一个元素就糊）
    if size >= 96:
        bw, bh, live, arcs = 0.56, 0.54, "text", True
    elif size >= 48:
        bw, bh, live, arcs = 0.58, 0.56, "dot", True
    elif size >= 24:
        bw, bh, live, arcs = 0.62, 0.60, "dot", False
    else:
        bw, bh, live, arcs = 0.84, 0.78, None, False

    grad, mask = gradient_text(size, "M", FONT_BOLD, box_w_ratio=bw, box_h_ratio=bh)
    if size <= 16:
        grad = Image.new("RGBA", grad.size, Y1 + (255,))
    ox = (size - grad.width) // 2 - int(size * 0.02)
    oy = (size - grad.height) // 2 + int(size * 0.01)
    ox = max(0, min(ox, size - grad.width))
    oy = max(0, min(oy, size - grad.height))
    # 橙色描边：先把字形放大一圈填橙，再叠渐变
    k = 3 if size >= 64 else (3 if size >= 32 else 1)
    outline = mask.filter(ImageFilter.MaxFilter(k)).resize(grad.size) if k > 1 else mask
    orange = Image.new("RGBA", grad.size, Y2 + (255,))
    im.paste(orange, (ox, oy), outline)
    im.paste(grad, (ox, oy), mask)
    if arcs:
        im.alpha_composite(broadcast_arcs(size))
    if live == "text":
        im.alpha_composite(live_pill(size, True))
    elif live == "dot":
        im.alpha_composite(live_pill(size, False))
    return im


sizes = [16, 24, 32, 48, 64, 128, 256]
imgs = [render(s) for s in sizes]
for s, im in zip(sizes, imgs):
    im.save(os.path.join(PNG_DIR, "icon_%d.png" % s))
imgs[-1].save(f"{PNG_DIR}\\icon_preview_256.png")
imgs[3].resize((192, 192), Image.NEAREST).save(f"{PNG_DIR}\\icon_preview_48x4.png")
imgs[2].resize((192, 192), Image.NEAREST).save(f"{PNG_DIR}\\icon_preview_32x6.png")
imgs[0].resize((192, 192), Image.NEAREST).save(f"{PNG_DIR}\\icon_preview_16x12.png")
imgs[-1].save(ICO, format="ICO", sizes=[(s, s) for s in sizes])
print("wrote", ICO, os.path.getsize(ICO), "bytes")
