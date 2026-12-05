"""分析判定探针日志：统计调用点、还原调用者，并把栈里的可疑浮点列出来。"""
import re, struct, sys, collections, os

LOG = sys.argv[1] if len(sys.argv) > 1 else \
    r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'
pat = re.compile(r'jprobe #(\d+) ret=([0-9A-F]+) a1=([0-9A-F]+) a2=([0-9A-F]+) '
                 r'ecx=([0-9A-F]+) esp=([0-9A-F]+) ebx=([0-9A-F]+) esi=([0-9A-F]+) '
                 r'edi=([0-9A-F]+) ebp=([0-9A-F]+) \|(.*)$')

rows = []
if not os.path.exists(LOG):
    print('no log:', LOG); sys.exit(1)
for line in open(LOG, encoding='utf-8', errors='replace'):
    m = pat.search(line)
    if m:
        vals = [int(m.group(i), 16) for i in range(2, 11)]
        stack = [int(x, 16) for x in m.group(11).split()]
        rows.append((vals, stack))

print('jprobe 记录数:', len(rows))
if not rows:
    print('探针没触发：这条指令不是每次判定都走，或 hook 未安装')
    sys.exit(0)

cnt = collections.Counter(v[0] for v, _ in rows)
print('\n== 调用者返回地址 ==')
for ret, n in cnt.most_common(10):
    print('  ret=%08X  %d 次   call site=%08X' % (ret, n, ret - 5))

print('\n== 每个返回地址的一条样本栈 ==')
seen = set()
for vals, stack in rows:
    ret = vals[0]
    if ret in seen:
        continue
    seen.add(ret)
    print('\nret=%08X  a1=%08X a2=%08X ecx=%08X ebx=%08X esi=%08X edi=%08X ebp=%08X'
          % (vals[0], vals[1], vals[2], vals[3], vals[6], vals[7], vals[8], vals[9]))
    print('  栈原始 :', ' '.join('%08X' % x for x in stack[:24]))
    fl = []
    for i, x in enumerate(stack[:32]):
        f = struct.unpack('<f', struct.pack('<I', x))[0]
        if -1e6 < f < 1e6 and abs(f) > 1e-6 and f == f:
            fl.append('  [%2d] %08X = %g' % (i, x, f))
    print('  浮点   :', '\n'.join(fl) if fl else '(无)')
