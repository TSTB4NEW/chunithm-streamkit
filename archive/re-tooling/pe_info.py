import struct

p = r'X:\Game\Chunithm\SDHD - MATE\bin\music_level.asi'
d = open(p, 'rb').read()
print('size', len(d))
e = struct.unpack_from('<I', d, 0x3C)[0]
print('e_lfanew', hex(e), 'sig', d[e:e+4])
ns = struct.unpack_from('<H', d, e+6)[0]
opt = e + 24
magic = struct.unpack_from('<H', d, opt)[0]
is64 = magic == 0x20B
print('magic', hex(magic), 'is64', is64, 'sections', ns)
secoff = opt + (112 if is64 else 96) + struct.unpack_from('<I', d, opt + (108 if is64 else 92))[0]*8
for i in range(ns):
    o = secoff + i*40
    name = d[o:o+8].rstrip(b'\0').decode('ascii','replace')
    vsize, vaddr, rsize, raddr = struct.unpack_from('<IIII', d, o+8)
    chars = struct.unpack_from('<I', d, o+36)[0]
    print(f'  {name:10s} vaddr=0x{vaddr:08X} vsize=0x{vsize:08X} raddr=0x{raddr:08X} rsize=0x{rsize:08X} chars=0x{chars:08X}')
# .NET?
for kw in [b'BSJB', b'mscoree', b'_CorExeMain', b'.NET', b'CLR']:
    print(kw, hex(d.find(kw)) if d.find(kw)!=-1 else 'none')
# entry point
ep = struct.unpack_from('<I', d, opt+16)[0]
print('entry RVA', hex(ep))
# 各段熵（简单判断是否加密）
import math
for i in range(ns):
    o = secoff + i*40
    name = d[o:o+8].rstrip(b'\0').decode('ascii','replace')
    vsize, vaddr, rsize, raddr = struct.unpack_from('<IIII', d, o+8)
    if rsize and raddr + rsize <= len(d):
        seg = d[raddr:raddr+min(rsize, 1<<20)]
        if seg:
            freq = [0]*256
            for b in seg: freq[b]+=1
            H = -sum((c/len(seg))*math.log2(c/len(seg)) for c in freq if c)
            print(f'  {name:10s} entropy={H:.2f}')
