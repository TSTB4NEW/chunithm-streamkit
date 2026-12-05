#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_tempo_map.py — 从 CHUNITHM 谱面 .c2s 提取「每段 BPM」时间轴

数据来源（不需要读内存、不需要抓包）：
    <game>\\data\\A000\\music\\musicXXXX\\XXXX_NN.c2s

.c2s 是纯文本：
    RESOLUTION  384            每小节 tick 数
    MET_DEF     4  4           默认拍号
    BPM_DEF     130 130 130 130
    BPM  <measure> <tick> <bpm>     ← 变速点（soflan）
    MET  <measure> <tick> <num> <den>
    TAP/SLC/HLD/... <measure> <tick> ...

时间换算：
    一小节秒数 = (num/den * 4) * 60 / bpm
    每 tick 秒数 = 小节秒数 / RESOLUTION
    BPM/MET 事件在 tick 处生效，逐段积分得到绝对秒数。

用法：
    python tools/gen_tempo_map.py --scan 60          # 抽 60 首统计
    python tools/gen_tempo_map.py --id 2328 --diff 3 # 单曲详情
    python tools/gen_tempo_map.py --build            # 全量生成 web/tempo_map.json
"""
import argparse
import json
import os
import random
import sys

NOTE_TYPES = {
    'TAP', 'CHR', 'HLD', 'SLD', 'SLC', 'FLK', 'AIR', 'AHD', 'ALD', 'AUL',
    'AUR', 'ASC', 'SXC', 'SXD', 'XCR', 'XHR', 'XBR', 'XSL', 'XSC', 'XMD',
    'TAP2', 'HLD2',
}

DEFAULT_ROOT = r'X:\Game\Chunithm\SDHD - MATE\data\A000\music'


def _compact(seg):
    """合并相邻的同 BPM 段（BPM 事件与 MET 事件会重复切段）。"""
    out = []
    for t, b in seg:
        if not out or abs(out[-1][1] - b) > 1e-6:
            out.append([t, b])
    return out


def parse_chart(path):
    raw = open(path, 'rb').read()
    txt = raw.decode('utf-8', 'replace')
    lines = txt.splitlines()

    res = 384
    met = (4, 4)
    bpm_def = []
    bpm_ev = []
    met_ev = []
    note_ticks = []

    for ln in lines:
        if not ln:
            continue
        f = ln.split('\t')
        k = f[0]
        try:
            if k == 'RESOLUTION':
                res = int(float(f[1]))
            elif k == 'MET_DEF':
                met = (int(float(f[1])), int(float(f[2])))
            elif k == 'BPM_DEF':
                bpm_def = [float(x) for x in f[1:] if x.strip()]
            elif k == 'BPM' and len(f) >= 4:
                v = float(f[3])
                if v > 0:
                    bpm_ev.append((int(float(f[1])) * res + int(float(f[2])), v))
            elif k == 'MET' and len(f) >= 5:
                n, d = int(float(f[3])), int(float(f[4]))
                # 少数谱面会写 4/0、16/15 这类异常值，回退到 4/4，避免时间轴炸掉
                if n <= 0 or d <= 0 or n > 32 or d > 32 or abs(n * 4.0 / d) < 0.25:
                    n, d = 4, 4
                met_ev.append((int(float(f[1])) * res + int(float(f[2])), n, d))
            elif k in NOTE_TYPES and len(f) >= 3:
                note_ticks.append(int(float(f[1])) * res + int(float(f[2])))
        except (ValueError, IndexError):
            continue

    if not bpm_def:
        return None

    cur_bpm = bpm_def[0]
    cur_met = met
    events = [(t, 0 if kind == 'met' else 1, kind, v) for t, kind, v in
              ([(t, 'bpm', v) for t, v in bpm_ev] + [(t, 'met', (n, d)) for t, n, d in met_ev])]
    events.sort(key=lambda e: (e[0], e[1]))

    segs_raw = [(0, cur_bpm, cur_met)]
    for tick, _order, kind, val in events:
        if kind == 'bpm':
            cur_bpm = val
        else:
            cur_met = val
        if segs_raw[-1][0] == tick:
            segs_raw[-1] = (tick, cur_bpm, cur_met)
        elif abs(segs_raw[-1][1] - cur_bpm) < 1e-6 and segs_raw[-1][2] == cur_met:
            pass  # 同 BPM 同拍号的事件不切段
        else:
            segs_raw.append((tick, cur_bpm, cur_met))

    segments = []
    now = 0.0
    for i, (tick, bpm, m) in enumerate(segs_raw):
        segments.append({'t': round(now, 4), 'bpm': round(bpm, 3),
                         'tick': tick, 'met': list(m)})
        if i + 1 >= len(segs_raw):
            break
        end_tick = segs_raw[i + 1][0]
        # 固定 4 拍/小节；BPM 若连续逐拍变化（Aleph-0 式加速），
        # 用「起点/终点 BPM 的均值」积分（梯形），避免阶梯式积分累计超前。
        nxt_bpm = segs_raw[i + 1][1] if i + 1 < len(segs_raw) else bpm
        bpm_eff = (bpm + nxt_bpm) / 2.0 if abs(nxt_bpm - bpm) < 20 else bpm
        now += (end_tick - tick) / float(res) * 4.0 * 60.0 / max(bpm_eff, 1e-6)

    def tick_to_sec(t):
        acc = 0.0
        for i, (tick, bpm, m) in enumerate(segs_raw):
            nxt = segs_raw[i + 1][0] if i + 1 < len(segs_raw) else 1 << 60
            if t <= nxt:
                return acc + (t - tick) / float(res) * 4.0 * 60.0 / max(bpm, 1e-6)
            acc += (nxt - tick) / float(res) * 4.0 * 60.0 / max(bpm, 1e-6)
        return acc

    return {
        'resolution': res,
        'met': list(met),
        'bpm_def': bpm_def,
        'segments': segments,
        'notes': len(note_ticks),
        'first_tick': min(note_ticks) if note_ticks else 0,
        'last_tick': max(note_ticks) if note_ticks else 0,
        'first_note': round(tick_to_sec(min(note_ticks)), 3) if note_ticks else None,
        'last_note': round(tick_to_sec(max(note_ticks)), 3) if note_ticks else None,
    }


def chart_paths(root, only_id=None):
    out = []
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        if not name.startswith('music'):
            continue
        d = os.path.join(root, name)
        if not os.path.isdir(d):
            continue
        try:
            mid = int(name[5:])
        except ValueError:
            continue
        if only_id is not None and mid != only_id:
            continue
        for f in sorted(os.listdir(d)):
            if f.endswith('.c2s'):
                try:
                    diff = int(f.rsplit('_', 1)[1].split('.')[0])
                except (ValueError, IndexError):
                    diff = -1
                out.append((mid, diff, os.path.join(d, f)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=DEFAULT_ROOT)
    ap.add_argument('--id', type=int)
    ap.add_argument('--diff', type=int)
    ap.add_argument('--scan', type=int, default=0, help='随机抽 N 张谱做统计')
    ap.add_argument('--build', action='store_true', help='全量生成 web/tempo_map.json')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'web', 'tempo_map.json'))
    args = ap.parse_args()

    if args.scan:
        paths = chart_paths(args.root)
        pick = random.sample(paths, min(args.scan, len(paths)))
        ok = 0
        soflan = 0
        rows = []
        for mid, diff, p in pick:
            r = parse_chart(p)
            if not r:
                continue
            ok += 1
            if len(r['segments']) > 1:
                soflan += 1
                rows.append((len(r['segments']), mid, diff, r['bpm_def'][0], r['last_note']))
        print('样本 %d 张谱：可变 BPM %d 张（%.1f%%）'
              % (ok, soflan, 100.0 * soflan / max(ok, 1)))
        rows.sort(reverse=True)
        for n, mid, diff, bd, ln in rows[:8]:
            print('   music%04d_%d  段数=%d  初始BPM=%s  时长≈%ss' % (mid, diff, n, bd, ln))
        return

    if args.id is not None:
        for mid, diff, p in chart_paths(args.root, args.id):
            if args.diff is not None and diff != args.diff:
                continue
            r = parse_chart(p)
            if not r:
                continue
            print('== music%04d_%02d ==' % (mid, diff))
            print('  音符 %d  时长 %.2fs  首音符 %.3fs' % (r['notes'], r['last_note'] or 0, r['first_note'] or 0))
            print('  BPM 段 %d 个：' % len(r['segments']))
            for s in r['segments'][:24]:
                print('    %8.3fs  BPM %-7s  拍号 %d/%d' % (s['t'], s['bpm'], s['met'][0], s['met'][1]))
        return

    if args.build:
        out = {}
        # 每首歌只取**最低难度**谱面：BPM 事件是曲子层面的，各难度一致；
        # 低难度 MET（变拍号）少，时间轴更干净。
        best = {}
        for mid, diff, p in chart_paths(args.root):
            if mid not in best or diff < best[mid][0]:
                best[mid] = (diff, p)
        for mid, (diff, p) in sorted(best.items()):
            r = parse_chart(p)
            if not r:
                continue
            out['%d_%d' % (mid, diff)] = {
                'id': mid, 'diff': diff, 'bpm': r['bpm_def'][0],
                'first_note': r['first_note'], 'last_note': r['last_note'],
                'notes': r['notes'],
                'seg': _compact([[s['t'], s['bpm']] for s in r['segments']]),
            }
        d = os.path.dirname(args.out)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(args.out, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
        print('写出 %s，共 %d 张谱，%.1f KB'
              % (args.out, len(out), os.path.getsize(args.out) / 1024.0))
        return

    ap.print_help()


if __name__ == '__main__':
    sys.exit(main())
