import struct, os, sys
sys.path.insert(0, r'X:\AI\DSH\chunithm tools\_archive\legacy-tools\pylibs')
from capstone import *

p = r'X:\Game\Chunithm\outlay\chuni2api.asi'
data = open(p, 'rb').read()

# PE 解析
e = struct.unpack_from('<I', data, 0x3C)[0]
ns = struct.unpack_from('<H', data, e + 6)[0]
opt = e + 24
magic = struct.unpack_from('<H', data, opt)[0]
is64 = magic == 0x20B
base = struct.unpack_from('<I', data, opt + 28)[0]
secoff = opt + (112 if is64 else 96)
secoff += struct.unpack_from('<I', data, opt + (108 if is64 else 92))[0] * 8
print(f'base=0x{base:X} x86={not is64}')
sections = []
for i in range(ns):
    o = secoff + i * 40
    name = data[o:o+8].rstrip(b'\0').decode('ascii','replace')
    vsize, vaddr, rsize, raddr = struct.unpack_from('<IIII', data, o+8)
    sections.append((name, vaddr, vsize, raddr, rsize))
    print(f'  {name:10s} vaddr=0x{vaddr:X} vsize=0x{vsize:X} raddr=0x{raddr:X} rsize=0x{rsize:X}')

def off_to_va(off):
    for name, vaddr, vsize, raddr, rsize in sections:
        if raddr <= off < raddr + rsize:
            return base + vaddr + (off - raddr)
    return None

def va_to_off(va):
    rva = va - base
    for name, vaddr, vsize, raddr, rsize in sections:
        if vaddr <= rva < vaddr + rsize:
            return raddr + (rva - vaddr)
    return None

# 找字符串 "NUM_jctirical" 的 VA
sidx = data.find(b'NUM_jctirical')
sva = off_to_va(sidx)
print(f'\nNUM_jctirical file 0x{sidx:X} VA 0x{sva:X}')

# 在 .text 中找引用该字符串 VA 的指令（push imm32 / mov）
text = next(s for s in sections if s[0] == '.text')
tname, tvaddr, tvsize, traddr, trsize = text
code = data[traddr:traddr+trsize]
pat = struct.pack('<I', sva)
hits = []
i = code.find(pat)
while i != -1:
    hits.append(i)
    i = code.find(pat, i+1)
print(f'code refs to string VA: {[hex(h) for h in hits]}')

md = Cs(CS_ARCH_X86, CS_MODE_32)
for h in hits:
    start = max(0, h - 32)
    insns = list(md.disasm(code[start:h+16], base + tvaddr + start))
    print(f'\n--- ref at .text+0x{h:X} VA 0x{base+tvaddr+h:X} ---')
    for ins in insns:
        mark = '  <== STRING' if ins.address == base+tvaddr+h-4 else ''
        print(f'  0x{ins.address:08X}  {ins.mnemonic:8s} {ins.op_str}{mark}')
    break
