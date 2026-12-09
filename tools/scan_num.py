
import struct, re, sys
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
def o2r(off):
    for name,va,vsz,raw,rsz in secs:
        if raw <= off < raw+rsz: return va + (off-raw), name
    return 0, '?'
tok = re.compile(rb'NUM_[A-Za-z_0-9]+')
seen = {}
for m in tok.finditer(d):
    s = m.group().decode('latin1')
    prev = d[m.start()-1:m.start()]
    if prev and (prev.isalnum() or prev == b'_'):   # inside a longer identifier
        pass
    rva, sec = o2r(m.start())
    seen.setdefault(s, []).append(rva)
print("distinct NUM_ tokens:", len(seen))
for s in sorted(seen):
    print("%-28s x%d  first %08X" % (s, len(seen[s]), seen[s][0]))
