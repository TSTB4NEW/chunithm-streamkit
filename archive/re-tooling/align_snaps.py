"""把栈字段的跳变时刻和音符判定时刻对齐，筛出「每次判定写一次」的字段。"""
import bisect, re, struct, statistics, sys
from collections import Counter

SNAP = r'X:\AI\DSH\chunithm tools\_archive\legacy-tools\stack_snaps2.bin'
LOG = r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'

data = open(SNAP, 'rb').read()
magic, lo, size, nframes = struct.unpack_from('<IIII', data, 0)
assert magic == 0x43534B32, hex(magic)
off = 16
ticks, snaps = [], []
for _ in range(nframes):
    (t,) = struct.unpack_from('<I', data, off)
    off += 4
    ticks.append(t)
    snaps.append(data[off:off + size])
    off += size
print('frames=%d  lo=%08X  size=%X' % (nframes, lo, size))

# 日志里的音符判定时刻（在采样窗口内）
notes = []
for line in open(LOG, encoding='utf-8', errors='replace'):
    m = re.match(r'\[(\d+)\] jprobe #\d+.*arg3=\d', line)
    if m:
        t = int(m.group(1))
        if ticks[0] - 1000 <= t <= ticks[-1] + 1000:
            notes.append(t)
notes.sort()
print('采样窗口内音符判定 %d 个, 间隔中位数 %.0fms' %
      (len(notes), statistics.median([b - a for a, b in zip(notes, notes[1:])]) if len(notes) > 1 else 0))
if len(notes) < 5:
    print('音符太少，无法对齐'); sys.exit(0)


def nearest(t):
    i = bisect.bisect_left(notes, t)
    d = 10 ** 9
    for j in (i - 1, i):
        if 0 <= j < len(notes):
            d = min(d, abs(notes[j] - t))
    return d


base = statistics.median([nearest(t) for t in ticks])
print('随机时刻到最近音符的距离中位数 %.0fms（基线）' % base)

n = size // 4
rows = []
for i in range(n):
    prev = None
    changes = []
    for t, s in zip(ticks, snaps):
        v = struct.unpack_from('<I', s, i * 4)[0]
        if prev is not None and v != prev:
            f = struct.unpack('<f', struct.pack('<I', v))[0]
            if 0.01 < abs(f) < 400:
                changes.append((t, f))
        prev = v
    if len(changes) < 4:
        continue
    ds = [nearest(t) for t, _ in changes]
    med = statistics.median(ds)
    near = sum(1 for d in ds if d <= 120)
    rows.append((med, -near, i, len(changes), near, [round(f, 1) for _, f in changes][:16]))

print('\n字段跳变与音符时刻的对齐（中位距离越小越像判定写入）：')
for med, _, i, nc, near, vals in sorted(rows)[:20]:
    print('  %08X 跳变%2d 近音符%2d 中位%4.0fms  值: %s' % (lo + i * 4, nc, near, med, vals))
