import struct, sys

def parse(path):
    d = open(path, 'rb').read()
    e_lfanew = struct.unpack_from('<I', d, 0x3C)[0]
    machine, nsections, _, _, _, opt_size, chars = struct.unpack_from('<HHIIIHH', d, e_lfanew + 4)
    opt = e_lfanew + 24
    magic = struct.unpack_from('<H', d, opt)[0]
    is64 = magic == 0x20B
    entry = struct.unpack_from('<I', d, opt + 16)[0]
    # data directories start at opt+96 (PE32) / opt+112 (PE32+)
    dd = opt + (112 if is64 else 96)
    def dir_(i):
        rva, size = struct.unpack_from('<II', d, dd + i * 8)
        return rva, size
    tls = dir_(9)
    iat = dir_(12)
    print(path)
    print('  machine=0x%04X sections=%d entry=0x%X opt_magic=0x%X' % (machine, nsections, entry, magic))
    print('  TLS dir rva=0x%X size=0x%X | IAT rva=0x%X size=0x%X' % (tls[0], tls[1], iat[0], iat[1]))
    print('  size=%d' % len(d))

for p in sys.argv[1:]:
    parse(p)
