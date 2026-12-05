import struct, os

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'
data = open(os.path.join(BIN, 'chusanApp.exe'), 'rb').read()

# .text: rawaddr=0x400, vaddr=0x1000 -> RVA = file_off + 0xC00, VA = 0x400000 + RVA
def file_to_va(off):
    return 0x400000 + off + 0xC00

# 判定计数偏移：0xFF7C0, 0xFF7C8, 0xFF7D0, 0xFF7D8
offsets = [0xFF7C0, 0xFF7C8, 0xFF7D0, 0xFF7D8]
for off in offsets:
    pat = struct.pack('<I', off)
    hits = []
    i = data.find(pat)
    while i != -1:
        hits.append(i)
        i = data.find(pat, i + 1)
    print(f'\n=== disp32 0x{off:X} ({off}) : {len(hits)} 处 ===')
    for h in hits[:20]:
        va = file_to_va(h)
        # 打印上下文字节（前 8 后 8）
        ctx = data[h-6:h+6]
        hexs = ' '.join(f'{b:02X}' for b in ctx)
        print(f'  file=0x{h:X}  VA=0x{va:X}  ctx: {hexs}')
