
import struct
from capstone import Cs, CS_ARCH_X86, CS_MODE_32
PATH = r"X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe"
d = open(PATH,'rb').read()
e = struct.unpack_from('<I', d, 0x3C)[0]
nsec = struct.unpack_from('<H', d, e+6)[0]; optsz = struct.unpack_from('<H', d, e+20)[0]
secs=[]
for i in range(nsec):
    o = e+24+optsz+i*40
    name = d[o:o+8].rstrip(b'\0').decode('latin1')
    vsz, va, rsz, raw = struct.unpack_from('<IIII', d, o+8)
    secs.append((name,va,vsz,raw,rsz))
def r2o(rva):
    for name,va,vsz,raw,rsz in secs:
        if va <= rva < va+min(vsz,rsz): return raw + (rva-va)
    return None
md = Cs(CS_ARCH_X86, CS_MODE_32)
off = r2o(0x96A400); cs = d[off:off+0x400]
print("==== thunk family 0x96A400..0x96A800 (non-int3 only) ====")
for ins in md.disasm(cs, 0x96A400):
    if ins.mnemonic == 'int3': continue
    print("%08X  %-20s %s %s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str))

# find callers of given targets
text = [(n,va,vsz,raw,rsz) for n,va,vsz,raw,rsz in secs if n=='.text'][0]
name,va,vsz,raw,rsz = text
code = d[raw:raw+rsz]
def callers(target):
    res=[]
    hi = target
    for i in range(len(code)-5):
        if code[i] == 0xE8:
            rel = struct.unpack_from('<i', code, i+1)[0]
            dst = va + i + 5 + rel
            if dst == target:
                res.append(va+i)
    return res
for t in (0x96A420, 0x96A440, 0x96A450, 0x96A480, 0x96A4B0, 0x96A4D0):
    cs_ = callers(t)
    print("callers of %08X: %s" % (t, ", ".join("%08X"%x for x in cs_[:12]) or "(none)"))
