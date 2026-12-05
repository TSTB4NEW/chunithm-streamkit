import os, glob, re
GAME = r'X:\Game\Chunithm\SDHD - MATE'
# 找 Colossus / 加藤浩義
roots = [os.path.join(GAME, 'data', 'A000', 'music')]
roots += sorted(glob.glob(os.path.join(GAME, 'bin', 'option', '*', 'music')))

found = []
for root in roots:
    if not os.path.isdir(root): continue
    for d in os.listdir(root):
        if not d.startswith('music'): continue
        p = os.path.join(root, 'Music.xml')
        x = os.path.join(root, d, 'Music.xml')
        if not os.path.isfile(x): continue
        try:
            t = open(x, 'rb').read()
        except OSError:
            continue
        if b'Colossus' in t or '加藤'.encode('utf-8') in t:
            files = os.listdir(os.path.join(root, d))
            found.append((d, root, [f for f in files if f.lower().endswith('.dds') or 'jacket' in f.lower()]))
print('matches:', len(found))
for d, root, jack in found[:10]:
    print(' ', d, '|', root.replace(GAME, '.'), '| jacket files:', jack)

# 统计所有 music 目录里封面文件名模式
print('\n=== 封面文件名模式统计 ===')
from collections import Counter
c = Counter()
nod = []
for root in roots:
    if not os.path.isdir(root): continue
    for d in os.listdir(root):
        if not d.startswith('music'): continue
        dd = os.path.join(root, d)
        if not os.path.isdir(dd): continue
        dds = [f for f in os.listdir(dd) if f.lower().endswith('.dds')]
        if not dds:
            nod.append(os.path.join(root, d))
            continue
        for f in dds:
            c[re.sub(r'\d+', '#', f)] += 1
for k, v in c.most_common(10):
    print('  %-40s %d' % (k, v))
print('  无 dds 的目录:', len(nod))
for x in nod[:10]:
    print('   ', x.replace(GAME, '.'))
