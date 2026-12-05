import re, os, struct

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'
exe = os.path.join(BIN, 'chusanApp.exe')
data = open(exe, 'rb').read()

# .text: rawaddr=0x400, vaddr=0x1000 => RVA = off + 0xC00, VA = 0x400000 + RVA
# .rdata: rawaddr=0x132B400, vaddr=0x132C000 => RVA = off + 0xC00 (same +0xC00? check)
# 0x132C000 - 0x132B400 = 0xC00, yes same.
def va(off):
    return 0x400000 + off + 0xC00 if off < len(data) else 0

# 找 RTTI 类名（.?AV...Judge...）
print('=== Judge class RTTI names ===')
for m in re.finditer(rb'\.\?AV[A-Za-z0-9_@?$]*[Jj]udge[A-Za-z0-9_@?$]*', data):
    off = m.start()
    print(f'  file=0x{off:08X} VA=0x{va(off):08X}  {m.group().decode("ascii","replace")}')
