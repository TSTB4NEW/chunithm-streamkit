import pefile, struct

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
data = open(EXE, 'rb').read()

def off2rva(off):
    for s in pe.sections:
        p = s.PointerToRawData
        if p <= off < p + s.SizeOfRawData:
            return s.VirtualAddress + (off - p)
    return None

for n in [b'NUM_', b'NUM_jctirical', b'ctirical', b'jctirical', b'attack', b'_JC', b'Fast', b'Late', b'Early']:
    cnt = data.count(n)
    print('%-16s count=%d' % (n.decode(), cnt))

# 看看 NUM_ 出现的地方
print('=== NUM_ 样例 ===')
pos = 0; shown = 0
while shown < 20:
    i = data.find(b'NUM_', pos)
    if i < 0: break
    end = data.find(b'\x00', i)
    rva = off2rva(i)
    if 0 < end - i < 48 and rva is not None:
        print('  RVA 0x%08X  %s' % (rva, data[i:end].decode('ascii','replace')))
        shown += 1
    pos = i + 1
