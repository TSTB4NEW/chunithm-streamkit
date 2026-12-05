"""查找 .text 中对某个绝对地址（VA）的 32 位立即数引用（浮点常量/全局变量）。"""
import sys
import numpy as np
import pefile

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
with open(EXE, 'rb') as f:
    data = f.read()
text = next(s for s in pe.sections if s.Name.rstrip(b'\x00') == b'.text')
blob = np.frombuffer(data, dtype=np.uint8, count=text.SizeOfRawData, offset=text.PointerToRawData)

for arg in sys.argv[1:]:
    va = int(arg, 16)
    print('== refs to VA %08X ==' % va, flush=True)
    pat = np.array([va & 0xFF, (va >> 8) & 0xFF, (va >> 16) & 0xFF, (va >> 24) & 0xFF], dtype=np.uint8)
    hits = []
    # 向量化 4 字节匹配
    m = (blob[:-3] == pat[0]) & (blob[1:-2] == pat[1]) & (blob[2:-1] == pat[2]) & (blob[3:] == pat[3])
    idx = np.nonzero(m)[0]
    for i in idx:
        hits.append(text.VirtualAddress + int(i))
    for h in hits[:40]:
        print('  at RVA %08X' % h, flush=True)
    print('  total %d' % len(hits), flush=True)
