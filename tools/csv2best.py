#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""chunithm-datasync 的 scores_named.csv -> 叠层用的 best.json

为什么要这个：
  叠层显示的 BEST 只认本地真值表（best.json / plays.json / harvest.json）。
  游戏内存里那条 0x6E031A 读指令会命中内嵌模板记录（555555 这类整齐数），不可用。
  datasync 抓的是账号真实成绩，转进来就是权威数据。

用法：
  python tools/csv2best.py <scores_named.csv> [best.json]
  不给 best.json 路径时，默认改 launcher/dist/data/web/best.json（会先留 .bak）

rules:
  - 按 (music_id, level) 生成键，level 列是 0..5 的难度序号（BASIC..ULTIMA）
  - 值 = [score, play_count, score_rank_id, max_combo, miss, full_combo, all_justice]
    和现有 best.json 的 7 元组完全对齐
  - 合并而不是覆盖：同键取分数更高的一条；表里没有的旧键保留（本机 plays/harvest 补进来的）
"""
import csv, json, os, shutil, sys

def load_existing(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

def convert(csv_path):
    out = {}
    with open(csv_path, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            try:
                mid = int(r['music_id']); diff = int(r['level']); score = int(r['score'])
            except Exception:
                continue
            if mid == 0 or score <= 0:
                continue
            row = [
                score,
                int(r.get('play_count') or 0),
                int(r.get('score_rank_id') or 0),
                int(r.get('max_combo') or 0),
                int(r.get('miss') or 0),
                (r.get('full_combo') or '').strip().lower() == 'true',
                (r.get('all_justice') or '').strip().lower() == 'true',
            ]
            out[f'{mid}_{diff}'] = row
    return out

def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    csv_path = sys.argv[1]
    here = os.path.dirname(os.path.abspath(__file__))
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        here, '..', 'launcher', 'dist', 'data', 'web', 'best.json')
    dst = os.path.abspath(dst)

    fresh = convert(csv_path)
    old = load_existing(dst)
    merged = dict(old)
    added = replaced = 0
    for k, v in fresh.items():
        if k not in merged:
            merged[k] = v; added += 1
        elif v[0] > (merged[k][0] or 0):
            merged[k] = v; replaced += 1

    if os.path.exists(dst):
        shutil.copyfile(dst, dst + '.bak')
    tmp = dst + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(merged, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, dst)
    print(f'csv {len(fresh)} keys, +{added} new, {replaced} upgraded, total {len(merged)} -> {dst}')

if __name__ == '__main__':
    main()
