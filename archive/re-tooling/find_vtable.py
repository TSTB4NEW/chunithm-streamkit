import struct, os, re

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'
data = open(os.path.join(BIN, 'chusanApp.exe'), 'rb').read()

def off_to_va(off):
    return 0x400000 + off + 0xC00

def va_to_off(va):
    return va - 0x400000 - 0xC00

# 目标 RTTI 名：Singleton<JudgeTimingManager>
name = b'.?AV?$Singleton@VJudgeTimingManager@projView@@@earth@@'
idx = data.find(name)
if idx < 0:
    print('name not found')
    raise SystemExit
name_va = off_to_va(idx)
td_va = name_va - 8           # 32-bit MSVC: TypeDescriptor { pVFTable(4), spare(4), name[] }
print(f'name @ file 0x{idx:X} VA 0x{name_va:X}; TD VA 0x{td_va:X}')

# 1) 找指向 TD 的指针（COL.pTypeDescriptor，通常在 COL+12）
td_le = struct.pack('<I', td_va)
cols = []
i = data.find(td_le)
while i != -1:
    col_va = off_to_va(i) - 12
    cols.append(col_va)
    i = data.find(td_le, i + 1)
print(f'COL candidates: {[hex(c) for c in cols]}')

# 2) 找指向 COL 的指针（vtable[-1]）
for col_va in cols:
    col_le = struct.pack('<I', col_va)
    j = data.find(col_le)
    while j != -1:
        vt_va = off_to_va(j) + 4
        print(f'\nvtable @ VA 0x{vt_va:X} (file 0x{va_to_off(vt_va):X})')
        # 打印前 20 个方法指针
        for k in range(20):
            voff = va_to_off(vt_va + k*4)
            if 0 <= voff < len(data) - 4:
                fn = struct.unpack_from('<I', data, voff)[0]
                print(f'  [{k:2d}] 0x{fn:08X}')
        j = data.find(col_le, j + 1)
