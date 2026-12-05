import os, struct

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'
data = open(os.path.join(BIN, 'chusanApp.exe'), 'rb').read()

# (name, VA) —— 引用点：VA 的 4 字节小端在文件中的位置
refs = [
    ('missNum', 0x018EE454),
    ('jhComboNum', 0x018EE460),
    ('comboNum', 0x018EE470),
    ('maxCombo', 0x018EE904),
    ('attackNum', 0x018EE91C),
    ('justiceNum', 0x018EE924),
    ('musicId', 0x018F28B4),
    ('scoreMax', 0x018F28C0),
    ('missCount', 0x018F28CC),
    ('maxComboCount', 0x018F28D8),
    ('isFullCombo', 0x018F28E8),
    ('isAllJustice', 0x018F28F8),
]

def find_refs(va):
    pat = struct.pack('<I', va)
    out = []
    i = data.find(pat)
    while i != -1:
        out.append(i)
        i = data.find(pat, i + 1)
    return out

def dump_ctx(off, label):
    print(f'\n--- {label} (file 0x{off:X}) ---')
    start = max(0, off - 0x14)
    b = data[start:off + 0x18]
    # 逐字节打印，并注释 push 指令
    for i in range(0, len(b), 1):
        pass
    hs = ' '.join(f'{x:02X}' for x in b)
    asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in b)
    print(f'  0x{start:08X}  {hs}')
    print(f'                {asc}')
    # 解释: 找 push imm 指令
    print('   (bytes:', ' '.join(f'{x:02X}' for x in b), ')')

# 打印每个 name 的每个引用点上下文
for name, va in refs:
    for off in find_refs(va):
        dump_ctx(off, name)
