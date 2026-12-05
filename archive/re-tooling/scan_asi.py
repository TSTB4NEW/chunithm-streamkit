import re, os

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'

# 只扫这两个“能读出判定”的插件 + 主程序里我们已经确认的字段名
files = ['27inchChuni.asi', 'music_level.asi']

kw = ['NUM_', 'jctirical', 'ctirical', 'critical', 'justice', 'attack', 'miss',
      'music', 'Music', 'judge', 'Judge', 'combo', 'score', 'level', 'id',
      '0x238', '0x234', 'judgeCritical', 'judgeJustice', 'judgeAttack', 'judgeMiss',
      'justiceNum', 'attackNum', 'missNum', 'comboNum', 'maxComboNum', 'musicId',
      'musicDiff', 'musicLevel', 'chusanApp', '8770', '8888', 'events', '/data']

def strings_with_offsets(data, minlen=3):
    out = []
    for mm in re.finditer(rb'[\x20-\x7e]{%d,}' % minlen, data):
        out.append((mm.start(), mm.group().decode('ascii', 'replace')))
    return out

for fn in files:
    p = os.path.join(BIN, fn)
    if not os.path.exists(p):
        print(f'== {fn}: MISSING ==')
        continue
    data = open(p, 'rb').read()
    print(f'\n========== {fn} ({len(data)} bytes) ==========')
    seen = set()
    count = 0
    for off, s in strings_with_offsets(data):
        ls = s.lower()
        if any(k.lower() in ls for k in kw):
            if len(s) > 100:
                s = s[:100] + '...'
            if s in seen:
                continue
            seen.add(s)
            print(f'  0x{off:08X}  {s!r}')
            count += 1
            if count >= 500:
                print('   ...(truncated)')
                break
