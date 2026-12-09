
import struct
PATH = r"X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe"
d = open(PATH,'rb').read()
e = struct.unpack_from('<I', d, 0x3C)[0]
nsec = struct.unpack_from('<H', d, e+6)[0]; optsz = struct.unpack_from('<H', d, e+20)[0]
IB = struct.unpack_from('<I', d, e+52)[0]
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
def o2r(off):
    for nm,v,vs,rw,rs in secs:
        if rw <= off < rw+rs: return v + (off-rw)
    return None
def u32(rva):
    o = r2o(rva)
    return struct.unpack_from('<I', d, o)[0] if o is not None else 0
def cstr(rva, n=120):
    o = r2o(rva)
    if o is None: return ""
    return d[o:o+n].split(b'\x00')[0].decode('latin1')
print("imagebase %08X" % IB)
targets = [0x96A420,0x96A440,0x96A450,0x96A480,0x96A4B0,0x96A4D0,0x96A4E0,0x96A540]
for t in targets:
    pat = struct.pack('<I', IB+t)
    idx=0; found=[]
    while True:
        i = d.find(pat, idx)
        if i < 0: break
        idx=i+1; found.append(o2r(i))
    print("RVA %08X (VA %08X) slots: %s" % (t, IB+t, ", ".join("%08X"%x for x in found[:8]) or "-"))
    for f in found[:3]:
        start=f
        while True:
            if r2o(start-4) is None: break
            prev=u32(start-4)
            if IB+0x1000 <= prev < IB+0x1F00000: start-=4
            else: break
        col = u32(start-4)
        nm="?"
        try:
            o=r2o(col); td=struct.unpack_from('<I', d, o+12)[0]; nm=cstr(td+16); 
        except Exception as ex: nm="?"
        print("     vtable@%08X slot %d rtti@%08X name=%s" % (start,(f-start)//4,col,nm))
