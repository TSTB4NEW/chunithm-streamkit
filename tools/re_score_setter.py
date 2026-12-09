
import sys, struct, json
from capstone import Cs, CS_ARCH_X86, CS_MODE_32
from capstone.x86 import X86_OP_MEM, X86_OP_REG, X86_OP_IMM

PATH = r"X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe"
d = open(PATH,'rb').read()
print("size", len(d))
e_lfanew = struct.unpack_from('<I', d, 0x3C)[0]
nsec = struct.unpack_from('<H', d, e_lfanew+6)[0]
optsz = struct.unpack_from('<H', d, e_lfanew+20)[0]
base = struct.unpack_from('<I', d, e_lfanew+52)[0]
print("imagebase %08X sections %d" % (base, nsec))
secs=[]
for i in range(nsec):
    o = e_lfanew+24+optsz+i*40
    name = d[o:o+8].rstrip(b'\0').decode('latin1')
    vsz, va, rsz, raw = struct.unpack_from('<IIII', d, o+8)
    secs.append((name,va,vsz,raw,rsz))
    print("%-8s VA %08X vsz %08X raw %08X rsz %08X" % (name,va,vsz,raw,rsz))

def r2o(rva):
    for name,va,vsz,raw,rsz in secs:
        if va <= rva < va+vsz:
            off = raw + (rva-va)
            if off < len(d): return off
    return None
def o2r(off):
    for name,va,vsz,raw,rsz in secs:
        if raw <= off < raw+rsz: return va + (off-raw)
    return None

text = [(n,va,vsz,raw,rsz) for n,va,vsz,raw,rsz in secs if n=='.text'][0]
name,va,vsz,raw,rsz = text
code = d[raw:raw+rsz]
print("text rva %08X size %08X" % (va, rsz))

md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True

def dis(rva, length):
    off = r2o(rva)
    cs = d[off:off+length]
    for ins in md.disasm(cs, rva):
        yield ins

print("\n==== window 0x6E0900..0x6E0A80 ====")
for ins in dis(0x6E0900, 0x180):
    mark = "  <<<" if ins.address in (0x6E09DA,0x6E0A4D) else ""
    print("%08X  %-24s %s %s%s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str, mark))
