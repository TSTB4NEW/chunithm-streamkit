#!/usr/bin/env python3
"""export_to_best.py — 把私服导出的账号数据转成覆盖层用的 best.json

用法：
    python export_to_best.py "X:\\下载\\chusan_9496470_exported.json"

输出：项目 web/best.json（键 = 歌曲id_难度，值 = [最高分, 游玩次数, 评级, 最大连击, MISS, FC, AJ]）
之后刷新 OBS 源即可生效。
"""
import json
import os
import sys

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    src = sys.argv[1]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dst = os.path.join(root, 'web', 'best.json')

    d = json.load(open(src, encoding='utf-8'))
    lst = d.get('userMusicDetailList') or []
    out = {}
    for e in lst:
        mid = e.get('musicId')
        lvl = e.get('level')
        if mid is None or lvl is None:
            continue
        out['%d_%d' % (mid, lvl)] = [
            e.get('scoreMax', 0),
            e.get('playCount', 0),
            e.get('scoreRank', 0),
            e.get('maxComboCount', 0),
            e.get('missCount', 0),
            bool(e.get('isFullCombo')),
            bool(e.get('isAllJustice')),
        ]
    json.dump(out, open(dst, 'w'), separators=(',', ':'))
    print('wrote %s : %d entries, %d bytes' % (dst, len(out), os.path.getsize(dst)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
