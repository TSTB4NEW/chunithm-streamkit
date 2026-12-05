"""分析「每次判定」探针：用计数器增量确定判定类型/早晚，检验候选字段是不是时机差值。"""
import re, struct, sys
from collections import Counter, defaultdict

LOG = sys.argv[1] if len(sys.argv) > 1 else \
    r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'
pat = re.compile(r'jprobe #(\d+) this=([0-9A-F]+) ret=([0-9A-F]+) arg1=([0-9A-F]+) arg3=(\d+) '
                 r'f0c=([0-9A-F]+) f10=([0-9A-F]+) f20=([0-9A-F]+) f40=([0-9A-F]+) '
                 r'at=(\d+)/(\d+) j=(\d+)/(\d+) jc=(\d+)/(\d+)')


def f(v):
    return struct.unpack('<f', struct.pack('<I', int(v, 16)))[0]


rows = []
for line in open(LOG, encoding='utf-8', errors='replace'):
    m = pat.search(line)
    if m:
        g = m.groups()
        rows.append(dict(n=int(g[0]), a1=g[3], arg3=int(g[4]),
                         f0c=f(g[5]), f10=f(g[6]), f20=f(g[7]), f40=f(g[8]),
                         at=(int(g[9]), int(g[10])), j=(int(g[11]), int(g[12])),
                         jc=(int(g[13]), int(g[14]))))
print('records:', len(rows))
if not rows:
    sys.exit(0)

# 计数器增量 → 判定事件
events = []
prev = None
for r in rows:
    if prev:
        for key, lab in (('jc', 'JC'), ('j', 'J'), ('at', 'AT')):
            df = r[key][0] - prev[key][0]
            dl = r[key][1] - prev[key][1]
            for _ in range(max(0, min(df, 8))):
                events.append((lab, 'FAST', r))
            for _ in range(max(0, min(dl, 8))):
                events.append((lab, 'LATE', r))
    prev = r

print('判定事件:', len(events), Counter((e[0], e[1]) for e in events))

print('\n%5s %4s %9s %9s %9s %9s | %s' % ('n', 'arg3', 'f0c', 'f10', 'f20', 'f40', '事件'))
for lab, side, r in events[:80]:
    print('%5d %4d %9.2f %9.2f %9.2f %9.2f | %s %s' %
          (r['n'], r['arg3'], r['f0c'], r['f10'], r['f20'], r['f40'], lab, side))

print('\n== 各判定类型下 f20 的分布 ==')
for lab in ('JC', 'J', 'AT'):
    vals = [r['f20'] for l, s, r in events if l == lab]
    if vals:
        c = Counter(round(v) for v in vals)
        print('  %s n=%d  范围 %.1f..%.1f  %s' % (lab, len(vals), min(vals), max(vals),
                                                   dict(sorted(c.items())[:12])))

print('\n== 命中行里 f20 与 FAST/LATE 的关系 ==')
for lab, side in (('JC', 'FAST'), ('JC', 'LATE'), ('J', 'FAST'), ('J', 'LATE')):
    vals = [r['f20'] for l, s, r in events if l == lab and s == side]
    if vals:
        print('  %s %s: n=%d  f20 %.1f..%.1f  负:%d 正:%d 零:%d' %
              (lab, side, len(vals), min(vals), max(vals),
               sum(1 for v in vals if v < 0), sum(1 for v in vals if v > 0),
               sum(1 for v in vals if v == 0)))
