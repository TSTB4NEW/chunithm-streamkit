
import struct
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
tva, vsz, raw, rsz = [s for s in secs if s[0]=='.text'][0][1:]
code = d[raw:raw+rsz]
pat = b'\x89\x46\x18'
found=[]
i = 0
while True:
    i = code.find(pat, i)
    if i < 0: break
    found.append(tva+i); i += 1
print("89 46 18 occurrences near 0x6D4Bxx:", [hex(x) for x in found if 0x6D4000 <= x < 0x6D6000] or "none in that range")
print("total occurrences:", len(found), "first few:", [hex(x) for x in found[:6]])
print("bytes at 0x6D4B86:", d[raw+(0x6D4B86-tva):raw+(0x6D4B86-tva)+3].hex(' '))
