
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
def dump(start, length, label, marks=()):
    print("\n==== %s  %08X..%08X ====" % (label, start, start+length))
    off = r2o(start); cs = d[off:off+length]
    for ins in md.disasm(cs, start):
        m = "  <<<" if ins.address in marks else ""
        print("%08X  %-22s %s %s%s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str, m))
dump(0x96A3C0, 0x140, "around max_score write 0x96A427", (0x96A427,))
dump(0x7FA000, 0xC0, "around result write 0x7FA06E", (0x7FA06E,))
