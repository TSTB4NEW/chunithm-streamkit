"""从 jprobe 日志的栈快照里找每击都在变、量级像「毫秒/秒」的字段。"""
import re, struct, sys, collections

LOG = sys.argv[1] if len(sys.argv) > 1 else \
    r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'
pat = re.compile(r'jprobe #(\d+) ret=([0-9A-F]+).*?\|(.*)$')
rows = []
for line in open(LOG, encoding='utf-8', errors='replace'):
    m = pat.search(line)
    if m:
        st = [int(x, 16) for x in m.group(3).split()]
        if len(st) >= 40:
            rows.append(st)
print('records:', len(rows))
if not rows:
    sys.exit(0)

n = min(len(r) for r in rows)
print('\n== 每个位置的取值集合 ==')
for i in range(n):
    vals = [r[i] for r in rows]
    uniq = set(vals)
    if len(uniq) < 2:
        continue
    as_f = [struct.unpack('<f', struct.pack('<I', v))[0] for v in vals]
    small_f = [f for f in as_f if abs(f) < 1e5 and f == f]
    small_i = [v for v in vals if -5000 < v < 5000]
    tag = ''
    if small_f and len(small_f) == len(vals):
        tag = ' float 范围 %.3f..%.3f' % (min(as_f), max(as_f))
    elif small_i and len(small_i) == len(vals):
        tag = ' int 范围 %d..%d' % (min(vals), max(vals))
    print('[%02d] 变化 %d/%d 种  %s' % (i, len(uniq), len(rows), tag))
    if tag:
        print('     样本:', ' '.join('%d' % v if 'int' in tag else '%.3f' % struct.unpack('<f', struct.pack('<I', v))[0] for v in vals[:20]))
