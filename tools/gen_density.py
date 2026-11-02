#!/usr/bin/env python3
"""gen_density.py — 从谱面文件计算「音符密度分布」

输出 web/density.json：
  "<歌曲id>_<难度>": {"n":判定音符数,"dur":秒,"seg":[10段0..100],"lab":"标签","pk":峰值位置0..100}

谱面格式（.c2s，纯文本 tab 分隔）：
  TAP/SLD/HLD/CHR/AHD/AIR/SLC/FLK  小节  小节内tick  轨道  宽度
  BPM  小节  tick  bpm
  MET  小节  tick  拍数  单位
  RESOLUTION / BPM_DEF / MET_DEF / T_JUDGE_ALL
"""
import json
import os
import re
import sys

ROOT = r'X:\Game\Chunithm\SDHD - MATE\data\A000\music'
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web', 'density.json')

NOTE_KINDS = {'TAP', 'SLD', 'HLD', 'CHR', 'AHD', 'AIR', 'SLC', 'FLK'}
SEGMENTS = 10


def parse_chart(path):
    raw = open(path, 'rb').read()
    lines = [l.split(b'\t') for l in raw.replace(b'\r\n', b'\n').split(b'\n') if l.strip()]
    hdr = {}
    notes = []          # (measure, tick_in_measure)
    bpm_ev = []         # (measure, tick, bpm)
    met_ev = []         # (measure, tick, beats)
    judge_total = 0
    for p in lines:
        k = p[0].decode('latin1')
        try:
            if k in NOTE_KINDS:
                notes.append((int(p[1]), int(p[2])))
            elif k == 'BPM':
                bpm_ev.append((int(p[1]), int(p[2]), float(p[3])))
            elif k == 'MET':
                met_ev.append((int(p[1]), int(p[2]), int(p[3])))
            elif k in ('RESOLUTION', 'BPM_DEF', 'MET_DEF', 'T_JUDGE_ALL', 'T_FINAL_MSEC'):
                hdr[k] = p[1:]
        except (ValueError, IndexError):
            continue
    if not notes:
        return None
    res = int(hdr.get('RESOLUTION', [b'384'])[0])
    beats_def = int(hdr.get('MET_DEF', [b'4'])[0])
    bpm_def = float(hdr.get('BPM_DEF', [b'120'])[0])
    judge_total = int(hdr.get('T_JUDGE_ALL', [b'0'])[0])

    max_measure = max(m for m, _ in notes)
    bpm_at = {}
    cur = bpm_def
    bpm_ev.sort()
    bi = 0
    for m in range(max_measure + 1):
        while bi < len(bpm_ev) and bpm_ev[bi][0] <= m:
            cur = bpm_ev[bi][2]
            bi += 1
        bpm_at[m] = cur

    met_at = {}
    cur_beats = beats_def
    met_ev.sort()
    mi = 0
    for m in range(max_measure + 1):
        while mi < len(met_ev) and met_ev[mi][0] <= m:
            cur_beats = met_ev[mi][2]
            mi += 1
        met_at[m] = cur_beats

    # 每小节起始时间
    start = [0.0] * (max_measure + 2)
    t = 0.0
    for m in range(max_measure + 1):
        start[m] = t
        t += met_at[m] * 60.0 / bpm_at[m]
    start[max_measure + 1] = t
    dur = t

    times = []
    for m, tk in notes:
        times.append(start[m] + (tk / float(res)) * (60.0 / bpm_at[m]))
    times.sort()

    seg = [0] * SEGMENTS
    for x in times:
        seg[min(SEGMENTS - 1, int(x / dur * SEGMENTS))] += 1
    peak = max(seg) or 1
    seg_pct = [int(round(v * 100.0 / peak)) for v in seg]

    first = sum(seg[:3]) / 3.0
    last = sum(seg[-3:]) / 3.0
    avg = sum(seg) / float(SEGMENTS)
    if last > first * 1.45:
        lab = '後半型'
    elif first > last * 1.45:
        lab = '前半型'
    elif seg[4] >= peak or seg[5] >= peak:
        lab = '中盤型'
    elif peak > avg * 1.8:
        lab = '局部型'
    else:
        lab = '均一型'
    pk_at = int(seg.index(peak) * 100 / SEGMENTS + 5)

    return {
        'n': judge_total or len(notes),
        'dur': round(dur, 1),
        'seg': seg_pct,
        'lab': lab,
        'pk': pk_at,
    }


def main():
    out = {}
    for d in sorted(os.listdir(ROOT)):
        m = re.match(r'music(\d{4})$', d)
        if not m:
            continue
        mid = int(m.group(1))
        for f in os.listdir(os.path.join(ROOT, d)):
            mm = re.match(r'(\d{4})_(\d{2})\.c2s$', f)
            if not mm:
                continue
            diff = int(mm.group(2))
            r = parse_chart(os.path.join(ROOT, d, f))
            if r:
                out['%d_%d' % (mid, diff)] = r
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, separators=(',', ':'), ensure_ascii=False)
    print('wrote %s: %d charts, %d bytes' % (OUT, len(out), os.path.getsize(OUT)))
    for k in list(out)[:4]:
        print('  ', k, out[k])
    return 0


if __name__ == '__main__':
    sys.exit(main())
