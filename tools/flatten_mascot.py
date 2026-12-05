#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""flatten_mascot.py — 皮肤展平 + 压缩（WebP + 限宽）

为什么要做：
  · 插件 httpd 不支持子目录（/mascot/x 直接 404），只能放 web/ 根目录；
  · 原始雪碧图 720px/帧、单张最多 1.2MB，OBS 里当纹理太占显存，会拖慢游戏；
    这里把单帧限宽到 480px 并转成带透明通道的 WebP，体积通常降到 1/6。

产物：web/mascot_<名字>.webp + web/mascot_<名字>.json + web/mascot_index.json
"""
import json
import os

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(os.path.dirname(HERE), 'web')
SRC = os.path.join(WEB, 'mascot')
MAX_FRAME = 480          # 单帧最大宽度
QUALITY = 92


def main():
    items = []
    for fn in sorted(os.listdir(SRC)):
        if not fn.endswith('.json') or fn == 'index.json':
            continue
        name = fn[:-5]
        meta = json.load(open(os.path.join(SRC, fn), encoding='utf-8-sig'))
        sheet_path = os.path.join(SRC, meta['sheet'])
        if not os.path.exists(sheet_path):
            continue

        frames = int(meta['frames'])
        img = Image.open(sheet_path).convert('RGBA')
        fw = img.width // frames

        if fw > MAX_FRAME:
            k = MAX_FRAME / float(fw)
            img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
            meta['w'] = img.width // frames
            meta['h'] = img.height

        out_img = os.path.join(WEB, f'mascot_{name}.webp')
        img.save(out_img, 'WEBP', quality=QUALITY, method=6)

        meta['sheet'] = f'mascot_{name}.webp'
        with open(os.path.join(WEB, f'mascot_{name}.json'), 'w', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)

        # 清掉同名的旧 png，避免 httpd 目录里堆积
        old_png = os.path.join(WEB, f'mascot_{name}.png')
        if os.path.exists(old_png):
            os.remove(old_png)

        items.append({'name': name, 'frames': frames, 'w': meta['w'], 'h': meta['h'],
                      'loopBeats': meta.get('loopBeats'), 'sheet': meta['sheet']})
        print(f'{name:8} {frames:3}帧 {meta["w"]}x{meta["h"]} {os.path.getsize(out_img)//1024} KB')

    with open(os.path.join(WEB, 'mascot_index.json'), 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    total = sum(os.path.getsize(os.path.join(WEB, it['sheet'])) for it in items) / 1024.0 / 1024.0
    print(f'\n{len(items)} 个皮肤，合计 {total:.1f} MB')


if __name__ == '__main__':
    main()
