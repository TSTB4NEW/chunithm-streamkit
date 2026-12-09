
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
md = Cs(CS_ARCH_X86, CS_MODE_32); md.detail = True
want = {0x180,0x184,0x188,0x18c,0x190,0x194,0x195,0x196}
ins_list = []
for ins in md.disasm(code, va):
    ins_list.append(ins)
print("instructions disassembled:", len(ins_list))
idx = {ins.address: i for i, ins in enumerate(ins_list)}
hits = []
for i, ins in enumerate(ins_list):
    if len(ins.operands) == 0: continue
    for op in ins.operands:
        if op.type == 3 and op.mem.disp in want:
            hits.append(i); break
print("hits:", len(hits))
for i in hits:
    ins = ins_list[i]
    print("--- %08X %-18s %s %s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str))
    for j in range(i+1, min(i+4, len(ins_list))):
        j2 = ins_list[j]
        print("      %08X %-18s %s %s" % (j2.address, j2.bytes.hex(), j2.mnemonic, j2.op_str))
