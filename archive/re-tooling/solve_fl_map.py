import re, collections, itertools

LOG = r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'
pat = re.compile(r'flcap #(\d+) base=([0-9A-Fa-f]+) idx=(-?\d+) val=(\d+) \| jc=(\d+) ju=(\d+) at=(\d+) mi=(\d+)')

final = {}
last = None
rows = []
for line in open(LOG, encoding='utf-8', errors='replace'):
    m = pat.search(line)
    if not m:
        continue
    seq, base, idx, val = int(m.group(1)), m.group(2).upper(), int(m.group(3)), int(m.group(4))
    jc, ju, at, mi = (int(m.group(i)) for i in range(5, 9))
    final[(base, idx)] = val
    last = (jc, ju, at, mi)
    rows.append((seq, base, idx, val, jc, ju, at, mi))

if not last:
    print('no data'); raise SystemExit

jc, ju, at, mi = last
print('最终判定: JC=%d J=%d AT=%d MI=%d   命中次数=%d' % (jc, ju, at, mi, len(rows)))
print('应满足: fast_jc+late_jc=%d  fast_j+late_j=%d  fast_at+late_at=%d' % (jc, ju, at))

print('\n=== 各 (base,idx) 最终值 ===')
for (b, i), v in sorted(final.items(), key=lambda kv: -kv[1]):
    print('  base=%s idx=%-2d -> %d' % (b, i, v))

items = [(k, v) for k, v in final.items()]
print('\n=== 配对求解 ===')
for target, label in ((jc, 'JC'), (ju, 'J'), (at, 'AT')):
    hits = []
    for (k1, v1), (k2, v2) in itertools.combinations(items, 2):
        if v1 + v2 == target:
            hits.append((k1, v1, k2, v2))
    print('\n%s = %d : 找到 %d 组' % (label, target, len(hits)))
    for k1, v1, k2, v2 in hits[:12]:
        same = '同对象' if k1[0] == k2[0] else '跨对象'
        print('   %s base=%s idx=%d(%d) + base=%s idx=%d(%d)'
              % (same, k1[0], k1[1], v1, k2[0], k2[1], v2))
