import re, os

BIN = r'X:\Game\Chunithm\SDHD - MATE\bin'
data = open(os.path.join(BIN, 'chusanApp.exe'), 'rb').read()

# 找所有包含 judge/note/justice/critical/attack/miss 的 ASCII 字符串（可能是类名/函数名/枚举名）
kw = re.compile(rb'[A-Za-z0-9_:<>]*[Jj]udge[A-Za-z0-9_:<>]*')
seen = set()
for m in kw.finditer(data):
    s = m.group().decode('ascii', 'replace')
    if len(s) < 4 or s in seen:
        continue
    # 只看像类名/函数名的（含大写或下划线或 AV/RTTI）
    if any(c.isupper() for c in s) or 'judge' in s.lower():
        seen.add(s)
        off = m.start()
        va = 0x400000 + off + 0xC00 if off < 0x132B400 else 0
        print(f'0x{off:08X} (VA 0x{va:08X})  {s!r}')
