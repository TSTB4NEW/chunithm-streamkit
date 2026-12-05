#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prepare_demo_audio.py — 把游戏里的 .awb 解成网页能播的 mp3，供 tempo 试听页用

依赖：
    vgmstream-cli.exe   （解 CRI HCA / AWB）
    ffmpeg.exe          （转 mp3）

用法：
    python tools/prepare_demo_audio.py 2328 331 428 2589
    python tools/prepare_demo_audio.py --all-soflan 8      # 自动挑变速最多的 8 首

产物：
    web/demo/<musicId>.mp3
    web/demo/manifest.json   [{id,title,bpm,duration,segs}]
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GAME = r'X:\Game\Chunithm\SDHD - MATE'
CUE = os.path.join(GAME, 'data', 'A000', 'cueFile')
DB = os.path.join(GAME, 'bin', 'chunithm_streamkit', 'music_db.tsv')
OUT = os.path.join(ROOT, 'web', 'demo')

VGM = os.path.join(os.environ.get('TEMP', r'C:\Users\TSTB\AppData\Local\Temp'),
                   'vgmstream', 'vgmstream-cli.exe')
FFMPEG = r'X:\Application\ffmpeg-2025-06-16-git-e6fb8f373e-essentials_build\bin\ffmpeg.exe'


def load_titles():
    titles = {}
    if os.path.exists(DB):
        for line in open(DB, encoding='utf-8-sig', errors='replace'):
            c = line.rstrip('\n').split('\t')
            if c and c[0].isdigit():
                titles[int(c[0])] = c[1] if len(c) > 1 else ''
    return titles


def find_awb(mid):
    for name in (f'cueFile{mid:06d}', f'cueFile0{mid:05d}'):
        d = os.path.join(CUE, name)
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.lower().endswith('.awb'):
                    return os.path.join(d, f)
    # 兜底：全目录扫一遍
    if os.path.isdir(CUE):
        for name in os.listdir(CUE):
            d = os.path.join(CUE, name)
            if not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                if f.lower().endswith('.awb') and str(mid) in f:
                    return os.path.join(d, f)
    return None


def duration_of(path):
    try:
        out = subprocess.run([VGM, '-i', path], capture_output=True, text=True, timeout=60).stdout
        for line in out.splitlines():
            if 'play duration' in line and '(' in line:
                stamp = line.split('(')[1].split(' ')[0]
                parts = [float(x) for x in stamp.split(':')]
                total = 0.0
                for v in parts:
                    total = total * 60 + v
                return total
    except Exception:
        pass
    return None


def convert(mid, awb):
    os.makedirs(OUT, exist_ok=True)
    wav = os.path.join(OUT, f'_tmp_{mid}.wav')
    mp3 = os.path.join(OUT, f'{mid}.mp3')
    r = subprocess.run([VGM, '-o', wav, awb], capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not os.path.exists(wav):
        return None, (r.stderr or r.stdout)[-200:]
    r2 = subprocess.run([FFMPEG, '-y', '-v', 'error', '-i', wav,
                         '-ac', '2', '-ar', '44100', '-b:a', '160k', mp3],
                        capture_output=True, text=True, timeout=180)
    os.remove(wav)
    if r2.returncode != 0:
        return None, r2.stderr[-200:]
    return mp3, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ids', nargs='*', type=int)
    ap.add_argument('--all-soflan', type=int, default=0)
    args = ap.parse_args()

    tempo_path = os.path.join(ROOT, 'web', 'tempo_map.json')
    tempo = json.load(open(tempo_path, encoding='utf-8')) if os.path.exists(tempo_path) else {}

    ids = list(args.ids)
    if args.all_soflan:
        cand = []
        for k, v in tempo.items():
            key = (v['id'], len(v['seg']))
            cand.append((len(v['seg']), v['notes'], v['id']))
        cand.sort(reverse=True)
        seen = set()
        for segs, notes, mid in cand:
            if mid in seen:
                continue
            seen.add(mid)
            ids.append(mid)
            if len(ids) >= args.all_soflan:
                break

    titles = load_titles()
    manifest = []
    for mid in ids:
        awb = find_awb(mid)
        if not awb:
            print(f'[skip] {mid}: awb not found')
            continue
        dur = duration_of(awb)
        mp3, err = convert(mid, awb)
        if not mp3:
            print(f'[fail] {mid}: {err}')
            continue
        best = max((v for v in tempo.values() if v['id'] == mid),
                   key=lambda v: v['notes'], default=None)
        segs = best['seg'] if best else []
        manifest.append({
            'id': mid,
            'title': titles.get(mid, ''),
            'duration': round(dur, 3) if dur else None,
            'bpm': segs[0][1] if segs else None,
            'segs': len(segs),
            'key': f"{mid}_0",
        })
        print(f'[ok] {mid} {os.path.getsize(mp3)//1024} KB  segs={len(segs)}')

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'manifest.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print(f'manifest: {len(manifest)} 首 -> {os.path.join(OUT, "manifest.json")}')


if __name__ == '__main__':
    sys.exit(main())
