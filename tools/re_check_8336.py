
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
tx=[s for s in secs if s[0]=='.text'][0]
nm,va,vsz,raw,rsz = tx
code = d[raw:raw+rsz]
def off(rva): return raw + (rva - va)
t = 0x7B8336
print("bytes @%08X: %s" % (t, d[off(t):off(t)+6].hex(' ')))
# any rel32/rel8 jump landing inside [t, t+6)?
hits=[]
for i in range(len(code)-5):
    b = code[i]
    if b == 0xE9:
        dst = va+i+5+struct.unpack_from('<i', code, i+1)[0]
        if t <= dst < t+6: hits.append((va+i,'E9',dst))
    elif b == 0xE8:
        dst = va+i+5+struct.unpack_from('<i', code, i+1)[0]
        if t <= dst < t+6: hits.append((va+i,'E8',dst))
    elif b == 0xEB:
        dst = va+i+2+struct.unpack_from('<b', code, i+1)[0]
        if t <= dst < t+6: hits.append((va+i,'EB',dst))
print("jumps into the 6-byte window:", [( '%08X'%a, k) for a,k,_ in hits] or "none")
