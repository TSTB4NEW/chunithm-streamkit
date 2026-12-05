import re, json, urllib.request, collections, sys, os

LOG = r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'

pat = re.compile(r'flcap #(\d+) base=([0-9A-Fa-f]+) idx=(-?\d+) val=(\d+)')
groups = collections.OrderedDict()
rows = []
for line in open(LOG, encoding='utf-8', errors='replace'):
    m = pat.search(line)
    if not m:
        continue
    seq, base, idx, val = int(m.group(1)), m.group(2).upper(), int(m.group(3)), int(m.group(4))
    rows.append((seq, base, idx, val))

print('命中总数:', len(rows))
if not rows:
    sys.exit(0)

# 每个 (base, idx) 的最终值
final = {}
for seq, base, idx, val in rows:
    final[(base, idx)] = val

print('\n=== (base, idx) 最终值 ===')
for (base, idx), v in sorted(final.items(), key=lambda kv: kv[1], reverse=True):
    print('  base=%s idx=%d  -> %d' % (base, idx, v))

# 当前判定数
try:
    st = json.load(urllib.request.urlopen('http://127.0.0.1:8770/state', timeout=4))
    g = st['game']
    jc, ju, at, mi = g.get('justice_crit',0), g.get('justice',0), g.get('attack',0), g.get('miss',0)
    print('\n当前判定: JC=%d J=%d AT=%d MI=%d  in_game=%s' % (jc, ju, at, mi, g.get('in_game')))
    total = jc + ju + at
    print('JC+J+AT =', total)

    vals = set(final.values())
    print('\n=== 尝试配对 (fast+late 应等于 %d) ===' % total)
    found = False
    items = list(final.items())
    for i in range(len(items)):
        for j in range(i+1, len(items)):
            a, b = items[i], items[j]
            if a[1] + b[1] == total and a[0][0] == b[0][0]:
                print('   同对象: base=%s idx=%d(%d) + idx=%d(%d) = %d ✔'
                      % (a[0][0], a[0][1], a[1], b[0][1], b[1], total))
                found = True
    if not found:
        for i in range(len(items)):
            for j in range(i+1, len(items)):
                a, b = items[i], items[j]
                if a[1] + b[1] == total:
                    print('   跨对象: base=%s idx=%d(%d) + base=%s idx=%d(%d) = %d'
                          % (a[0][0], a[0][1], a[1], b[0][0], b[0][1], b[1], total))
                    found = True
    if not found:
        print('   没有找到和为 %d 的组合' % total)
except Exception as e:
    print('state 读取失败:', e)
