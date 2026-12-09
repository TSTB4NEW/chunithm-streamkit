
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
tva, vsz, raw, rsz = tx[1], tx[2], tx[3], tx[4]
code = d[raw:raw+rsz]
def off(rva): return raw + (rva - tva)
md = Cs(CS_ARCH_X86, CS_MODE_32)

t = 0x6D4744
print("bytes @RVA %06X: %s" % (t, d[off(t):off(t)+7].hex(' ')))
hits=[]
for i in range(len(code)-5):
    op = code[i]
    if op in (0xE8,0xE9):
        dst = tva+i+5+struct.unpack_from('<i', code, i+1)[0]
        if t <= dst < t+7: hits.append((hex(tva+i), 'E8/E9', hex(dst)))
    elif op == 0xEB:
        dst = tva+i+2+struct.unpack_from('<b', code, i+1)[0]
        if t <= dst < t+7: hits.append((hex(tva+i), 'EB', hex(dst)))
print("jumps into 7-byte window:", hits or "none")

print("\n--- cand C, disasm from jump target 0x6D4B3E ---")
cs = d[off(0x6D4B3E):off(0x6D4B3E)+0x60]
for ins in md.disasm(cs, 0x6D4B3E):
    if ins.mnemonic=='int3': continue
    print("%06X  %-18s %s %s%s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str, "   <<<" if ins.address==0x6D4B86 else ""))
