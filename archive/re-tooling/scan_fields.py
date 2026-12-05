import re, os

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'
p = os.path.join(BIN, 'chusanApp.exe')
data = open(p, 'rb').read()
print('file size', len(data))

# 1) 找所有 NUM_ 出现
print('\n=== NUM_ occurrences ===')
for m in re.finditer(rb'NUM_[ -~]{0,40}', data):
    print(f'  0x{m.start():08X}  {m.group()!r}')
    if m.start() > 0x200000:
        break

# 2) 关键字段名定位
targets = [b'judgeCritical', b'judgeJustice', b'judgeAttack', b'judgeMiss',
           b'justiceNum', b'attackNum', b'missNum', b'comboNum', b'maxComboNum',
           b'jhComboNum', b'musicId', b'musicDiff', b'musicID', b'musicDifID',
           b'judgeCritical', b'judgeGuilty', b'judgeHeaven', b'fullCombo',
           b'missCount', b'maxComboCount', b'score']
print('\n=== target field names ===')
locs = {}
for t in targets:
    idx = data.find(t)
    while idx != -1:
        locs.setdefault(t.decode(), []).append(idx)
        idx = data.find(t, idx + 1)
for name, offs in sorted(locs.items(), key=lambda kv: kv[1][0]):
    print(f'  {name!r}: {len(offs)}x  first={offs[0]:#x}  ' + ' '.join(f'{o:#x}' for o in offs[:6]))
