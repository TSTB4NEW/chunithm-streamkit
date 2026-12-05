p = r'X:\Game\Chunithm\SDHD - MATE\bin\option\A001\music\music3022\3022_03.c2s'
d = open(p, 'rb').read()
txt = d.decode('shift_jis', errors='replace')
lines = txt.split('\r\n')
print('lines', len(lines))
for i, ln in enumerate(lines[:60]):
    print(i, repr(ln[:160]))
