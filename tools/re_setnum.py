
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
tx = [s for s in secs if s[0]=='.text'][0]
nm,va,vsz,raw,rsz = tx
code = d[raw:raw+rsz]
def callers(target):
    res=[]
    for i in range(len(code)-5):
        if code[i]==0xE8:
            rel = struct.unpack_from('<i', code, i+1)[0]
            if va+i+5+rel == target: res.append(va+i)
    return res
md = Cs(CS_ARCH_X86, CS_MODE_32); md.detail=True
def window(start, before, after, label):
    print("\n==== %s @ %08X ====" % (label, start))
    s = max(va, start-before)
    o = struct.unpack_from('<I', b'\0\0\0\0')[0]
    off = 0x400 + (s - va)
    cs = d[off:off+(start-s)+after]
    for ins in md.disasm(cs, s):
        mark = "  <<<" if ins.address==start else ""
        print("%08X  %-18s %s %s%s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str, mark))
for c in callers(0x96A540)[:6]:
    window(c, 0x40, 0x10, "SetNum caller")
print("\ncallers of 0x96A540:", ["%08X"%x for x in callers(0x96A540)])

print("\n==== base-register accesses to 0x180..0x196 ====")
GPR = {'eax','ebx','ecx','edx','esi','edi'}
want = {0x180,0x184,0x18c,0x190,0x195,0x196}
for ins in md.disasm(code, va):
    for op in ins.operands:
        if op.type==3 and op.mem.disp in want:
            b = ins.reg_name(op.mem.base)
            if b in GPR:
                print("%08X  %-18s %s %s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str))
