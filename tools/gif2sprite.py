#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gif2sprite.py — 把 GIF（或单张静图）转成横向雪碧图 + 元数据

为什么要雪碧图：GIF 的帧率写死在文件里，网页没法改播放速度；
拆成雪碧图后，用 CSS `steps(N)` + `animation-duration` 就能让
**动画速度跟着 BPM 变**（循环时长 = 每循环拍数 × 60/BPM）。

用法：
    # 真 GIF（多帧）
    python tools/gif2sprite.py web/mascot/chibi.gif         → chibi_sheet.png + chibi.json
    # 单张静图（没有 GIF 时，合成 4 帧“呼吸/蹲跳”）
    python tools/gif2sprite.py web/mascot/chibi.webp --still
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

FFMPEG_CANDIDATES = [
    r'X:\Application\ffmpeg-2025-06-16-git-e6fb8f373e-essentials_build\bin\ffmpeg.exe',
]


def find_ffmpeg():
    for c in FFMPEG_CANDIDATES:
        if os.path.exists(c):
            return c
    return shutil.which('ffmpeg')


def from_gif_ffmpeg(path, scale=1.0):
    """用 ffmpeg 拆帧：正确处理 GIF 的 disposal / 透明，不会叠影。"""
    ff = find_ffmpeg()
    if not ff:
        return None
    tmp = tempfile.mkdtemp(prefix='g2s_')
    try:
        subprocess.run([ff, '-y', '-v', 'error', '-i', path, '-vsync', '0',
                        '-pix_fmt', 'rgba', os.path.join(tmp, 'f_%03d.png')], check=True)
        files = sorted(os.listdir(tmp))
        frames = []
        for f in files:
            im = Image.open(os.path.join(tmp, f)).convert('RGBA')
            if scale != 1.0:
                im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
            frames.append(im)
        if not frames:
            return None
        w, h = frames[0].size
        frames = [f for f in frames if f.size == (w, h)]
        return frames, [20] * len(frames), w, h
    except Exception:
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def from_gif(path, out_prefix, scale=1.0):
    im = Image.open(path)
    frames = []
    durations = []
    try:
        while True:
            rgba = im.convert('RGBA')
            if scale != 1.0:
                rgba = rgba.resize((max(1, int(rgba.width * scale)),
                                    max(1, int(rgba.height * scale))), Image.LANCZOS)
            frames.append(rgba)
            durations.append(im.info.get('duration', 80))
            im.seek(im.tell() + 1)
    except EOFError:
        pass
    if not frames:
        raise SystemExit('no frames decoded')
    w, h = frames[0].size
    for f in frames:
        if f.size != (w, h):
            raise SystemExit('非等尺寸帧，先重采样')
    return frames, durations, w, h


def from_still(path, scale=1.0):
    """没有 GIF 时：用一张图合成 4 帧蹲跳（squash → base → stretch → base）。"""
    base = Image.open(path).convert('RGBA')
    if scale != 1.0:
        base = base.resize((max(1, int(base.width * scale)),
                            max(1, int(base.height * scale))), Image.LANCZOS)
    w, h = base.size
    out = []
    # 每帧：纵向缩放、水平反向缩放、整体位移（以底边为锚点）
    specs = [(1.00, 1.00, 0), (1.04, 0.94, 2), (1.00, 1.00, 0), (0.97, 1.05, -4)]
    for sx, sy, dy in specs:
        nw, nh = int(w * sx), int(h * sy)
        f = base.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        x = (w - nw) // 2
        y = (h - nh) - dy          # 底边对齐后再上/下移
        canvas.alpha_composite(f, (x, max(0, y)))
        out.append(canvas)
    return out, [1, 1, 1, 1], w, h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('input')
    ap.add_argument('--still', action='store_true', help='输入是静图，合成 4 帧')
    ap.add_argument('--scale', type=float, default=1.0)
    ap.add_argument('--max-frames', type=int, default=32, help='超过则等间隔抽帧')
    ap.add_argument('--max-width', type=int, default=8000, help='雪碧图最大像素宽')
    ap.add_argument('--out', help='输出前缀（默认与输入同名）')
    args = ap.parse_args()

    prefix = args.out or os.path.splitext(args.input)[0]
    if args.still:
        frames, durations, w, h = from_still(args.input, args.scale)
    else:
        got = from_gif_ffmpeg(args.input, args.scale)
        if got:
            frames, durations, w, h = got
        else:
            frames, durations, w, h = from_gif(args.input, prefix, args.scale)

    # 帧数太多就等间隔抽帧（GIF 原帧率意义不大，反正由 BPM 驱动）
    if len(frames) > args.max_frames:
        step = len(frames) / float(args.max_frames)
        frames = [frames[int(i * step)] for i in range(args.max_frames)]
        durations = durations[:len(frames)]
    # 宽度超限则等比缩小
    if w * len(frames) > args.max_width:
        k = args.max_width / float(w * len(frames))
        nw, nh = max(1, int(w * k)), max(1, int(h * k))
        frames = [f.resize((nw, nh), Image.LANCZOS) for f in frames]
        w, h = nw, nh

    n = len(frames)
    sheet = Image.new('RGBA', (w * n, h), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        sheet.alpha_composite(f, (i * w, 0))

    sheet_path = prefix + '_sheet.png'
    meta_path = prefix + '.json'
    sheet.save(sheet_path)

    meta = {
        'frames': n,
        'w': w, 'h': h,
        'sheet': os.path.basename(sheet_path),
        'durations': durations,
        'source': os.path.basename(args.input),
        'mode': 'still' if args.still else 'gif',
        'loopBeats': max(1, int(round(n / 16.0))),
    }
    with open(meta_path, 'w', encoding='utf-8') as fp:
        json.dump(meta, fp, ensure_ascii=False, indent=1)

    print(f'{n} 帧 {w}x{h} → {sheet_path} ({os.path.getsize(sheet_path)//1024} KB)')
    print(f'meta → {meta_path}')


if __name__ == '__main__':
    sys.exit(main())
