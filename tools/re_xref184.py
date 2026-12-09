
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
text = [s for s in secs if s[0]=='.text'][0]
name,va,vsz,raw,rsz = text
code = d[raw:raw+rsz]
def r2o(rva):
    for nm,v,vs,rw,rs in secs:
        if v <= rva < v+min(vs,rs): return rw + (rva-v)
    return None
def callers(target):
    res=[]
    for i in range(len(code)-5):
        if code[i]==0xE8:
            rel = struct.unpack_from('<i', code, i+1)[0]
            if va+i+5+rel == target: res.append(va+i)
    return res
md = Cs(CS_ARCH_X86, CS_MODE_32)
for t in (0x96A420,0x96A440,0x96A450,0x96A480,0x96A4B0,0x96A4E0):
    print("callers of %08X: %s" % (t, ", ".join("%08X"%x for x in callers(t)[:16]) or "(none)"))

print("\n==== all writers of disp 0x180..0x190 (mov/lea) ====")
off = r2o(va); cs = d[off:off+rsz]
want = {0x180,0x184,0x188,0x18c,0x190}
hits=[]
for ins in md.disasm(cs, va):
    if ins.mnemonic in ('mov','lea') and len(ins.operands)>=1:
        op = ins.operands[0]
        if op.type == 3:  # MEM
            m = op.mem
            if m.disp in want and ins.mnemonic=='mov':
                hits.append(ins)
for ins in hits:
    print("%08X  %-22s %s %s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str))
print("total writers", len(hits))
