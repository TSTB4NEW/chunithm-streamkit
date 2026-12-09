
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
def r2o(rva):
    for nm,v,vs,rw,rs in secs:
        if v <= rva < v+min(vs,rs): return rw + (rva-v)
    return None
md = Cs(CS_ARCH_X86, CS_MODE_32)
start = 0x7B82E0
cs = d[r2o(start):r2o(start)+0xA0]
for ins in md.disasm(cs, start):
    if ins.mnemonic=='int3': continue
    m = "   <<<" if ins.address==0x7B8336 else ""
    print("%08X  %-20s %s %s%s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str, m))
