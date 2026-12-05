"""分析 XMM 探针：按每条判定记录解出 XMM0~7 的浮点，找逐音符变化且量级像毫秒的通道。"""
import re, struct, sys
from collections import Counter

LOG = sys.argv[1] if len(sys.argv) > 1 else \
    r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'
pat = re.compile(r'jprobe #(\d+) tag=(\d) ret=([0-9A-F]+) ecx=([0-9A-F]+) a1=([0-9A-F]+) a2=([0-9A-F]+) '
                 r'at=(\d+)/(\d+) j=(\d+)/(\d+) jc=(\d+)/(\d+) xmm=((?: [0-9A-F]{32})+)')

rows = []
for line in open(LOG, encoding='utf-8', errors='replace'):
    m = pat.search(line)
    if m:
        xm = [h for h in m.group(13).split() if len(h) == 32]
        regs = [struct.unpack('<4f', bytes.fromhex(h)) for h in xm]
        rows.append(dict(n=int(m.group(1)), tag=int(m.group(2)), a1=m.group(5),
                         at=(int(m.group(7)), int(m.group(8))),
                         j=(int(m.group(9)), int(m.group(10))),
                         jc=(int(m.group(11)), int(m.group(12))), regs=regs))
print('records:', len(rows))
for tag in (1, 2):
    sel = [r for r in rows if r['tag'] == tag]
    print('tag=%d: %d 条' % (tag, len(sel)))
    if not sel:
        continue
    for xi in range(len(sel[0]['regs'])):
        for c in range(4):
            vals = [r['regs'][xi][c] for r in sel]
            small = [v for v in vals if 0.001 < abs(v) < 600]
            if len(small) < 5:
                continue
            u = set(round(v, 2) for v in small)
            if len(u) < 3:
                continue
            print('  XMM%d[%d] 有效%d 不同%d  %s%s' %
                  (xi, c, len(small), len(u), sorted(u)[:10],
                   ' ...' if len(u) > 10 else ''))
