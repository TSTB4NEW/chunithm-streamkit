"""分析 NUM_* 字符串的引用，找统计项构造逻辑。"""
import pefile, struct
from capstone import *

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
base = pe.OPTIONAL_HEADER.ImageBase
data = open(EXE, 'rb').read()

def off2rva(off):
    for s in pe.sections:
        p = s.PointerToRawData
        if p <= off < p + s.SizeOfRawData:
            return s.VirtualAddress + (off - p)
    return None

def rva2off(rva):
    for s in pe.sections:
        va = s.VirtualAddress
        if va <= rva < va + s.Misc_VirtualSize:
            return s.PointerToRawData + (rva - va)
    return None

# 收集 NUM_ 字符串
strs = {}
pos = 0
while True:
    i = data.find(b'NUM_', pos)
    if i < 0: break
    end = data.find(b'\x00', i)
    rva = off2rva(i)
    if 0 < end - i < 48 and rva is not None:
        strs.setdefault(data[i:end].decode('ascii', 'replace'), []).append(base + rva)
    pos = i + 1

print('=== 全部 NUM_ 字符串 ===')
for k in sorted(strs):
    print('  %-14s %d 处  VA=%s' % (k, len(strs[k]), ' '.join('0x%X' % v for v in strs[k][:3])))

# 找引用
print('\n=== 交叉引用（代码里 push/mov 立即数）===')
for name, vas in sorted(strs.items()):
    for va in vas[:2]:
        pat = struct.pack('<I', va)
        refs = []
        p2 = 0
        while True:
            j = data.find(pat, p2)
            if j < 0: break
            r = off2rva(j)
            if r is not None:
                refs.append(r)
            p2 = j + 1
        print('  %-14s VA 0x%08X <- %s' % (name, va, ', '.join('0x%08X' % r for r in refs[:8]) or '(none)'))
