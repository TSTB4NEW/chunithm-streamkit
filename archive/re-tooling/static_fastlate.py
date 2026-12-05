"""静态分析：在 chusanApp.exe 里定位 NUM_Fast*/NUM_Late* 字符串，并找所有引用它们的代码。"""
import pefile, struct, sys, os

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
image_base = pe.OPTIONAL_HEADER.ImageBase
print('ImageBase 0x%08X' % image_base)
print('SizeOfImage 0x%X' % pe.OPTIONAL_HEADER.SizeOfImage)

# 建立 RVA <-> 文件偏移
def rva2off(rva):
    for s in pe.sections:
        va = s.VirtualAddress
        if va <= rva < va + s.Misc_VirtualSize:
            return s.PointerToRawData + (rva - va)
    return None

def off2rva(off):
    for s in pe.sections:
        p = s.PointerToRawData
        if p <= off < p + s.SizeOfRawData:
            return s.VirtualAddress + (off - p)
    return None

data = open(EXE, 'rb').read()
print('file size', len(data))

NEEDLES = [b'NUM_Fast', b'NUM_Late', b'NUM_Early']
hits = []
for n in NEEDLES:
    pos = 0
    while True:
        i = data.find(n, pos)
        if i < 0:
            break
        end = data.find(b'\x00', i)
        if 0 < end - i < 48:
            s = data[i:end]
            rva = off2rva(i)
            if rva is not None:
                hits.append((rva, s))
        pos = i + 1

print('=== 字符串 ===')
for rva, s in sorted(set(hits)):
    print('  RVA 0x%08X  VA 0x%08X  %s' % (rva, image_base + rva, s.decode('ascii', 'replace')))

# 找引用（32 位绝对地址：字符串 VA）
print('=== 交叉引用 ===')
str_vas = {image_base + rva: s for rva, s in hits}
for va, s in sorted(str_vas.items()):
    pat = struct.pack('<I', va)
    refs = []
    pos = 0
    while True:
        i = data.find(pat, pos)
        if i < 0:
            break
        r = off2rva(i)
        if r is not None:
            refs.append(r)
        pos = i + 1
    if refs:
        print('  %s (VA 0x%08X) <- %s' % (s.decode('ascii', 'replace'), va,
                                          ', '.join('0x%08X' % r for r in refs[:12])))
    else:
        print('  %s (VA 0x%08X) <- (no direct ref)' % (s.decode('ascii', 'replace'), va))
