import re, os

p = r'X:\Game\Chunithm\outlay\chuni2api.asi'
data = open(p, 'rb').read()
print('size', len(data))

# 所有可打印 ASCII 字符串（>=4）
print('\n=== strings matching judge/num/offset/justice/attack/miss ===')
kw = ['NUM_', 'jctirical', 'ctirical', 'justice', 'attack', 'miss', 'judge', 'Judge',
      '0x', 'offset', 'Offset', 'chusanApp', '8770', '8888', 'events', '/data',
      'chuni', 'Chuni', 'music']
seen = set()
for m in re.finditer(rb'[\x20-\x7e]{4,}', data):
    s = m.group().decode('ascii', 'replace')
    if any(k in s for k in kw) and s not in seen:
        seen.add(s)
        print(f'  0x{m.start():06X}  {s!r}')
        if len(seen) >= 300:
            break
