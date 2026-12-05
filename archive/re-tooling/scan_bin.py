import re, sys, os

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'

files = ['chusanApp.exe', '27inchChuni.asi', 'music_level.asi', 'cg.dll']

# 关键字符串关键词（大小写不敏感）
kw = ['NUM_', 'jctirical', 'ctirical', 'critical', 'justice', 'attack', 'miss',
      'music', 'Music', 'JUDGE', 'judge', 'tap', 'hold', 'slide', 'air',
      'combo', 'score', 'level']

def strings_with_offsets(data, minlen=4):
    out = []
    m = re.finditer(rb'[\x20-\x7e]{%d,}' % minlen, data)
    for mm in m:
        out.append((mm.start(), mm.group().decode('ascii', 'replace')))
    return out

for fn in files:
    p = os.path.join(BIN, fn)
    if not os.path.exists(p):
        print(f'== {fn}: MISSING ==')
        continue
    data = open(p, 'rb').read()
    print(f'\n== {fn} ({len(data)} bytes) ==')
    hits = []
    for off, s in strings_with_offsets(data):
        ls = s.lower()
        for k in kw:
            if k.lower() in ls:
                hits.append((off, s))
                break
    # 去重打印，限制条数
    seen = set()
    for off, s in hits:
        if len(s) > 120:
            s = s[:120] + '...'
        key = (off, s)
        if key in seen:
            continue
        seen.add(key)
        print(f'  0x{off:08X}  {s!r}')
        if len(seen) >= 400:
            print('   ...(truncated)')
            break
