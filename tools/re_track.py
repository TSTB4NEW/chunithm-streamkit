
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
def off(rva):
    for nm,v,vs,rw,rs in secs:
        if v <= rva < v+min(vs,rs): return rw + (rva-v)
    return None
md = Cs(CS_ARCH_X86, CS_MODE_32)
def win(rva, back, fwd, label, mark):
    s = rva - back
    cs = d[off(s):off(s)+back+fwd]
    print("\n==== %s  RVA %06X (VA %08X) ====" % (label, rva, 0x400000+rva))
    for ins in md.disasm(cs, s):
        if ins.mnemonic == 'int3': continue
        tag = "   <<<" if ins.address == rva else ""
        print("%06X  %-20s %s %s%s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str, tag))
win(0x6D2A35, 0x40, 0x30, "cand A: mov [esi+0x38],ax  count 4", 0x6D2A35)
win(0x6D4744, 0x30, 0x24, "cand B: mov [ecx+0x130],ax count 6936", 0x6D4744)
win(0x6D4B86, 0x30, 0x24, "cand C: mov [esi+0x18],eax count 6447", 0x6D4B86)
