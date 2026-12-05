#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prepare_frames.py — 把 GIF 拆成逐帧 PNG，供网页里的"裁剪器"使用

产物：
    web/gifs/<key>.gif          原图副本
    web/frames/<key>/001.png …  逐帧（统一缩放到最长边 720）
    web/frames/index.json       {key: {frames, w, h, label}}

用法：
    python tools/prepare_frames.py                     # 用内置清单
    python tools/prepare_frames.py --add 名字=路径.gif  # 追加
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WEB = os.path.join(ROOT, 'web')
GIFS = os.path.join(WEB, 'gifs')
FRAMES = os.path.join(WEB, 'frames')
FFMPEG = r'X:\Application\ffmpeg-2025-06-16-git-e6fb8f373e-essentials_build\bin\ffmpeg.exe'
MAXSIDE = 720

BUILTIN = {
    'kirby':  r'D:\视频\中二\gif\D61E608D929A892D1EFE8F30B4D6828D.gif',
    'alice':  r'D:\视频\中二\gif\9D3C262A15B4637F7FB3D686DD711762.gif',
    'presia': r'X:\杂物\桌面\977799e2aaff06b96b18a9c98b742009107716290.gif',
    'amiya':  r'X:\杂物\桌面\a5a0a0adb386867b3f5db5713576f9f5107716290.gif',
    'amiya2': r'X:\杂物\桌面\70ee989da628f754154aee5050f36d18107716290.gif',
}


def extract(key, src):
    if not os.path.exists(src):
        print(f'[skip] {key}: {src} 不存在')
        return None
    os.makedirs(GIFS, exist_ok=True)
    dst_gif = os.path.join(GIFS, key + '.gif')
    if os.path.abspath(src) != os.path.abspath(dst_gif):
        shutil.copyfile(src, dst_gif)

    out = os.path.join(FRAMES, key)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out, exist_ok=True)

    tmp = tempfile.mkdtemp()
    subprocess.run([FFMPEG, '-y', '-v', 'error', '-i', dst_gif, '-vsync', '0',
                    '-pix_fmt', 'rgba', os.path.join(tmp, 'f_%04d.png')], check=True)
    files = sorted(os.listdir(tmp))
    w = h = 0
    for i, f in enumerate(files, 1):
        im = Image.open(os.path.join(tmp, f)).convert('RGBA')
        k = MAXSIDE / float(max(im.width, im.height))
        if k < 1:
            im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
        w, h = im.size
        im.save(os.path.join(out, f'{i:04d}.png'))
    shutil.rmtree(tmp, ignore_errors=True)
    print(f'[ok] {key}: {len(files)} 帧 {w}x{h}')
    return {'frames': len(files), 'w': w, 'h': h, 'label': key}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--add', action='append', default=[], help='名字=路径.gif')
    args = ap.parse_args()

    os.makedirs(FRAMES, exist_ok=True)
    index_path = os.path.join(FRAMES, 'index.json')
    index = {}
    if os.path.exists(index_path):
        index = json.load(open(index_path, encoding='utf-8'))

    jobs = dict(BUILTIN)
    for item in args.add:
        name, _, path = item.partition('=')
        if name and path:
            jobs[name] = path

    for key, src in jobs.items():
        meta = extract(key, src)
        if meta:
            index[key] = meta

    json.dump(index, open(index_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('index ->', len(index), '个素材')


if __name__ == '__main__':
    main()
