import re, collections

LOG = r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'
pat = re.compile(r'flcap #(\d+) base=([0-9A-Fa-f]+) idx=(-?\d+) val=(\d+) \| jc=(\d+) ju=(\d+) at=(\d+) mi=(\d+)')

rows = []
for line in open(LOG, encoding='utf-8', errors='replace'):
    m = pat.search(line)
    if m:
        rows.append((m.group(2).upper(), int(m.group(3)), int(m.group(4)),
                     int(m.group(5)), int(m.group(6)), int(m.group(7)), int(m.group(8))))

print('记录数:', len(rows))
# 每条记录相对上一条的判定增量 → 推断本条 NOTE 的判定类型
assoc = collections.defaultdict(collections.Counter)
prev = None
for base, idx, val, jc, ju, at, mi in rows:
    if prev is not None:
        d = (jc - prev[0], ju - prev[1], at - prev[2], mi - prev[3])
        kind = None
        if d[0] > 0: kind = 'JC'
        elif d[1] > 0: kind = 'J'
        elif d[2] > 0: kind = 'AT'
        elif d[3] > 0: kind = 'MISS'
        else: kind = '?'
        assoc[(base, idx)][kind] += 1
    prev = (jc, ju, at, mi)

print('\n=== 每个 (base,idx) 被哪种判定命中 ===')
for key in sorted(assoc, key=lambda k: -sum(assoc[k].values())):
    c = assoc[key]
    total = sum(c.values())
    detail = ', '.join('%s:%d' % (k, v) for k, v in c.most_common())
    print('  base=%s idx=%-2d  共%-4d  %s' % (key[0], key[1], total, detail))
