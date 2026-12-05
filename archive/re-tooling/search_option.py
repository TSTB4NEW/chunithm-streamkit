import os

ROOT = r'X:\Game\Chunithm\SDHD - MATE\bin\option'
keys = [b'jctirical', b'ctirical', b'justice', b'attack', b'judgeCritical',
        b'judgeJustice', b'judgeAttack', b'missNum', b'justiceNum', b'attackNum',
        b'comboNum', b'NUM_', b'judge', b'miss', b'critical']

hits = {}   # key -> [(file, count)]
files_scanned = 0
for dirpath, dirs, files in os.walk(ROOT):
    dirs[:] = [d for d in dirs if not d.startswith('.')]
    for fn in files:
        p = os.path.join(dirpath, fn)
        # 只看文本/XML 类型，避免二进制大文件
        if fn.lower().endswith(('.png', '.dds', '.bin', '.dat', '.aif', '.wav', '.ogg')):
            continue
        try:
            data = open(p, 'rb').read(4096 * 1024)
        except Exception:
            continue
        files_scanned += 1
        for k in keys:
            c = data.count(k)
            if c:
                hits.setdefault(k, []).append((os.path.relpath(p, ROOT), c))

print(f'scanned {files_scanned} files under {ROOT}')
for k in keys:
    if k in hits:
        total = sum(c for _, c in hits[k])
        print(f'\n== {k.decode()}  ({total} total) ==')
        for f, c in sorted(hits[k], key=lambda x: -x[1])[:10]:
            print(f'  {c:4d}  {f}')
