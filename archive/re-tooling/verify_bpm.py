p = r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\music_db.tsv'
rows = [l for l in open(p, encoding='utf-8').read().split('\n') if l.strip()]
print('rows', len(rows))
print('--- 前 4 行 (id|title|artist|bpm|const0) ---')
for l in rows[:4]:
    c = l.split('\t')
    print(' | '.join(c[0:5]))
empty = [l for l in rows if len(l.split('\t')) > 3 and not l.split('\t')[3]]
print('--- 未填 bpm:', len(empty), '---')
for l in empty[:8]:
    c = l.split('\t')
    print(' | '.join(c[0:3]))
