
import re, struct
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
        if raw <= off < raw+rsz: return va + (off-raw)
    return None
pat = re.compile(rb'[\x20-\x7e]{4,80}')
hits = []
for m in pat.finditer(d):
    s = m.group()
    t = s.decode('latin1')
    if t.startswith('NUM_') or ('score' in t.lower() and len(t) < 60):
        hits.append((o2r(m.start()), t))
print("total hits", len(hits))
seen = set()
for rva, t in hits:
    if t in seen: continue
    seen.add(t)
    print("%08X  %s" % (rva, t))
