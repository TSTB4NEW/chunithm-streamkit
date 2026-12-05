"""离线分析栈快照：找出「每次判定写入一个毫秒量级数值」的字段。"""
import struct, sys
from collections import Counter

F = r'X:\AI\DSH\chunithm tools\_archive\legacy-tools\stack_snaps.bin'
data = open(F, 'rb').read()
lo, size, nframes = struct.unpack_from('<III', data, 0)
off = 12
snaps = []
for _ in range(nframes):
    snaps.append(data[off:off + size])
    off += size
print('lo=%08X size=%X frames=%d' % (lo, size, nframes))

n = size // 4
cands = []
for i in range(n):
    raws = [struct.unpack_from('<I', s, i * 4)[0] for s in snaps]
    # 只保留判定时刻写入的值：非零且浮点落在 0.5..300
    vals = []
    for v in raws:
        f = struct.unpack('<f', struct.pack('<I', v))[0]
        if 0.5 < abs(f) < 300 and abs(f - round(f)) < 0.01:
            vals.append(f)
    if len(vals) < 5:
        continue
    c = Counter(vals)
    if len(c) < 5:
        continue
    cands.append((len(c), len(vals), i, sorted(c.items(), key=lambda kv: -kv[1])))

print('\n候选（不同取值 >=5 个，整数值浮点）：')
for nv, total, i, c in sorted(cands, reverse=True)[:20]:
    print('  %08X  不同%d 出现%d  %s' % (lo + i * 4, nv, total, c[:12]))

# 额外：按原始 int 找小整数频繁变化的字段
print('\n整数候选（|v|<300 的 int，取值 >=8 种）：')
out2 = []
for i in range(n):
    raws = [struct.unpack_from('<i', s, i * 4)[0] for s in snaps]
    vals = [v for v in raws if 0 < abs(v) < 300]
    if len(vals) < 8:
        continue
    c = Counter(vals)
    if len(c) >= 8:
        out2.append((len(c), i, c))
for nv, i, c in sorted(out2, reverse=True)[:15]:
    print('  %08X  取值%d: %s' % (lo + i * 4, nv, c.most_common(10)))
