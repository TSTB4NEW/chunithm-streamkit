import struct, sys
sys.path.insert(0, r'X:\AI\DSH\chunithm tools\_archive\legacy-tools\pylibs')
from capstone import *

p = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
d = open(p, 'rb').read()
# .text: RVA 0x1000 -> file 0x400
RVA = 0x7BB336
foff = RVA - 0x1000 + 0x400
print(f'RVA 0x{RVA:X} -> file 0x{foff:X}')
seg = d[foff - 0x60:foff + 0x60]
md = Cs(CS_ARCH_X86, CS_MODE_32)
base = 0x400000 + RVA - 0x60
for ins in md.disasm(seg, base):
    mark = '  <== WRITE SCORE' if ins.address == 0x400000 + RVA else ''
    print(f'  0x{ins.address:08X}  {ins.mnemonic:8s} {ins.op_str}{mark}')
