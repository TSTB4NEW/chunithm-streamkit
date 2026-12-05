import re, os, struct

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'

def pe_sections(path):
    d = open(path, 'rb').read()
    e = struct.unpack_from('<I', d, 0x3C)[0]
    ns = struct.unpack_from('<H', d, e + 6)[0]
    opt = e + 24
    magic = struct.unpack_from('<H', d, opt)[0]
    is64 = magic == 0x20B
    secoff = opt + (112 if is64 else 96) + 16 * 8  # after data directories (16 * 8)
    # actually data dir count = NumberOfRvaAndSizes
    ndd = struct.unpack_from('<I', d, opt + (108 if is64 else 92))[0]
    secoff = opt + (112 if is64 else 96) + ndd * 8
    print(f'  {path}: {"x64" if is64 else "x86"}, {ns} sections')
    for i in range(ns):
        off = secoff + i * 40
        name = d[off:off+8].rstrip(b'\0').decode('ascii', 'replace')
        vsize, vaddr, rsize, raddr = struct.unpack_from('<IIII', d, off + 8)
        print(f'    {name:<8} vsize=0x{vsize:<7x} vaddr=0x{vaddr:<8x} rawsize=0x{rsize:<7x} rawaddr=0x{raddr:<8x}')

for fn in ['27inchChuni.asi', 'music_level.asi', 'chusanApp.exe']:
    p = os.path.join(BIN, fn)
    print('=' * 60)
    print(fn, os.path.getsize(p), 'bytes;  head:', open(p, 'rb').read(8))
    pe_sections(p)
