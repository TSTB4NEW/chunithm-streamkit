"""查找 chusanApp.exe 中指向目标 RVA 的 call/jmp 引用（E8/E9 rel32）。"""
import sys, struct
import pefile

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
IB = pe.OPTIONAL_HEADER.ImageBase
data = open(EXE, 'rb').read()
for s in pe.sections:
    if s.Name.rstrip(b'\x00') == b'.text':
        text_va, text_off, text_size = s.VirtualAddress, s.PointerToRawData, s.Misc_VirtualSize
        break

targets = [int(x, 16) for x in sys.argv[1:]] or [0x7B2D40]
blob = data[text_off:text_off + text_size]
for tgt in targets:
    print('== refs to %08X ==' % (IB + tgt))
    hits = []
    pos = 0
    while True:
        i = blob.find(b'\xe8', pos)
        if i < 0:
            break
        if i + 5 <= len(blob):
            rel = struct.unpack_from('<i', blob, i + 1)[0]
            src = text_va + i
            if src + 5 + rel == tgt:
                hits.append(src)
        i += 1
    for h in hits:
        print('  call at %08X' % (IB + h))
    if not hits:
        print('  (none)')
