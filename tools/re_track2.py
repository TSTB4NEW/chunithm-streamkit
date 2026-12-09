
import struct
from capstone import Cs, CS_ARCH_X86, CS_MODE_32
PATH = r"X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe"
d = open(PATH,'rb').read()
e = struct.unpack_from('<I', d, 0x3C)[0]
nsec = struct.unpack_from('<H', d, e+6)[0]; optsz = struct.unpack_from('<H', d, e+20)[0]
secs=[]
for i in range(nsec):
    o = e+24+optsz+i*40
    nm = d[o:o+8].rstrip(b'\0').decode('latin1')
    vsz, va, rsz, raw = struct.unpack_from('<IIII', d, o+8)
    secs.append((nm,va,vsz,raw,rsz))
tx=[s for s in secs if s[0]=='.text'][0]
nm,va,vsz,raw,rsz = tx
code = d[raw:raw+rsz]
def off(rva): return raw + (rva - va)
md = Cs(CS_ARCH_X86, CS_MODE_32)

t = 0xAD4744
b = d[off(t):off(t)+7]
print("bytes @%06X: %s" % (t, b.hex(' ')))
# jump targets landing inside [t, t+7)
hits=[]
for i in range(len(code)-5):
    op = code[i]
    if op in (0xE8, 0xE9):
        dst = va+i+5+struct.unpack_from('<i', code, i+1)[0]
        if t <= dst < t+7: hits.append((va+i, hex(op), dst))
    elif op == 0xEB:
        dst = va+i+2+struct.unpack_from('<b', code, i+1)[0]
        if t <= dst < t+7: hits.append((va+i, 'EB', dst))
print("jumps into window:", hits or "none")

print("\n--- cand C around 0x6D4B86 ---")
cs = d[off(0x6D4B60):off(0x6D4B60)+0x50]
for ins in md.disasm(cs, 0x6D4B60):
    if ins.mnemonic=='int3': continue
    print("%06X  %-18s %s %s%s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str, "   <<<" if ins.address==0x6D4B86 else ""))
