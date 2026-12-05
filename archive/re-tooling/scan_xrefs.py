import os, struct

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'
data = open(os.path.join(BIN, 'chusanApp.exe'), 'rb').read()

# .rdata: rawaddr 0x132B400, vaddr 0x132C000 -> RVA = file_off + 0xC00
# VA = 0x400000 + RVA = file_off + 0x400C00
names = {
    'missNum': 0x14ED854,
    'jhComboNum': 0x14ED860,
    'comboNum': 0x14ED870,
    'chainNum': 0x14ED878,
    'chainCut': 0x14ED880,
    'award': 0x14ED888,
    'time': 0x14ED890,
    'judgeAlways': 0x14ED8A4,
    'maxCombo': 0x14EDD04,
    'maxChain': 0x14EDD0C,
    'ajc': 0x14EDD14,
    'attackNum': 0x14EDD1C,
    'justiceNum': 0x14EDD24,
    'musicId': 0x14F1CB4,
    'scoreMax': 0x14F1CC0,
    'missCount': 0x14F1CCC,
    'maxComboCount': 0x14F1CD8,
    'isFullCombo': 0x14F1CE8,
    'isAllJustice': 0x14F1CF8,
}

vas = {}
for n, off in names.items():
    va = off + 0x400C00
    vas[n] = va
    print(f'{n:16s} file=0x{off:08X}  RVA=0x{off+0xC00:08X}  VA=0x{va:08X}')

# 在文件中搜索这些 VA 的 4 字节小端（即指向这些字符串的指针）
print('\n=== pointer references (to name strings) in file ===')
targets = sorted(vas.items(), key=lambda kv: kv[1])
for n, va in targets:
    pat = struct.pack('<I', va)
    hits = []
    idx = data.find(pat)
    while idx != -1:
        hits.append(idx)
        idx = data.find(pat, idx + 1)
    if hits:
        print(f'{n:16s} VA=0x{va:08X}: {len(hits)}x  ' + ' '.join(f'0x{h:X}' for h in hits[:8]))
