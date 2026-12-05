import os
BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'
data = open(os.path.join(BIN, 'chusanApp.exe'), 'rb').read()

def dump(base, nbytes, label):
    print(f'\n===== {label} @ 0x{base:X} =====')
    for row in range(0, nbytes, 16):
        off = base + row
        b = data[off:off+16]
        hexs = ' '.join(f'{x:02X}' for x in b)
        asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in b)
        print(f'  0x{off:08X}  {hexs:<47}  {asc}')

dump(0x14F0474, 0x90, 'judge cluster (judgePos/judgeCritical/judgeJustice/judgeAttack)')
dump(0x14ED854, 0x60, 'result cluster (missNum/jhComboNum/comboNum)')
dump(0x14EDD04, 0x60, 'maxCombo/attackNum/justiceNum')
dump(0x14F1CB4, 0x70, 'musicId/scoreMax/missCount/maxComboCount')
