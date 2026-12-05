import os, glob, re
GAME = r'X:\Game\Chunithm\SDHD - MATE'
TSV = os.path.join(GAME, 'bin', 'chunithm_streamkit', 'music_db.tsv')
rows = [l for l in open(TSV, encoding='utf-8').read().split('\n') if l.strip()]
empty = [l.split('\t')[0] for l in rows if len(l.split('\t')) > 3 and not l.split('\t')[3]]
print('missing ids:', len(empty), empty[:15])

# 找这些 id 的目录
roots = [os.path.join(GAME, 'data', 'A000', 'music')]
roots += sorted(glob.glob(os.path.join(GAME, 'bin', 'option', '*', 'music')))
for mid in empty[:5]:
    d = 'music%04d' % int(mid)
    hits = [os.path.join(r, d) for r in roots if os.path.isdir(os.path.join(r, d))]
    print(mid, 'dirs:', len(hits), hits[:1])
    if hits:
        files = os.listdir(hits[0])
        c2s = [f for f in files if f.endswith('.c2s')]
        print('   files:', files[:8], 'c2s:', c2s[:4])
        if c2s:
            head = open(os.path.join(hits[0], c2s[0]), 'rb').read(300)
            print('   head:', head[:120])
