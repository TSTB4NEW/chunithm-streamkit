"""快速查找 chusanApp.exe .text 中指向目标 RVA 的 call/jmp（E8/E9 rel32），numpy 向量化。"""
import sys
import numpy as np
import pefile

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
IB = pe.OPTIONAL_HEADER.ImageBase
with open(EXE, 'rb') as f:
    data = f.read()
text = next(s for s in pe.sections if s.Name.rstrip(b'\x00') == b'.text')
blob = np.frombuffer(data, dtype=np.uint8, count=text.SizeOfRawData, offset=text.PointerToRawData)
n = len(blob)

for arg in (sys.argv[1:] or ['7B2D40']):
    tgt = int(arg, 16)
    print('== call/jmp refs to %08X ==' % (IB + tgt), flush=True)
    found = []
    for op in (0xE8, 0xE9):
        idx = np.nonzero(blob[:-5] == op)[0]
        rel = blob[idx + 1].astype(np.int32) | (blob[idx + 2].astype(np.int32) << 8) | \
              (blob[idx + 3].astype(np.int32) << 16) | (blob[idx + 4].astype(np.int32) << 24)
        rel = rel.astype(np.int64)
        rel = np.where(rel >= 0x80000000, rel - 0x100000000, rel)
        src = idx.astype(np.int64) + text.VirtualAddress
        ok = (src + 5 + rel) == tgt
        for s in src[ok]:
            found.append((int(s), op))
    found.sort()
    for s, op in found[:80]:
        print('  %s at %08X' % ('call' if op == 0xE8 else 'jmp ', s), flush=True)
    print('  total %d' % len(found), flush=True)
