import os, glob, re, sys, json, urllib.request

GAME = r'X:\Game\Chunithm\SDHD - MATE'
DB = os.path.join(GAME, 'bin', 'chunithm_streamkit', 'music_db.tsv')

rows = [l for l in open(DB, encoding='utf-8').read().split('\n') if l.strip()]
print('db rows', len(rows))

KEY = 'Kenji Mizuno'
hits = [l for l in rows if KEY.lower() in l.lower()]
print('=== DB 匹配 ===')
for l in hits:
    c = l.split('\t')
    print('  id=%s  %s  |  %s  | bpm=%s' % (c[0], c[1], c[2], c[3] if len(c) > 3 else ''))

# 当前游戏状态
try:
    st = json.load(urllib.request.urlopen('http://127.0.0.1:8770/state', timeout=4))
    mid = st.get('game', {}).get('music_id')
    print('\n=== 游戏当前 music_id =', mid, '===')
except Exception as e:
    print('\n(state unavailable:', e, ')')
    mid = None

roots = [os.path.join(GAME, 'data', 'A000', 'music')]
roots += sorted(glob.glob(os.path.join(GAME, 'bin', 'option', '*', 'music')))

def inspect(music_id):
    d4 = 'music%04d' % int(music_id)
    found = False
    for r in roots:
        p = os.path.join(r, d4)
        if os.path.isdir(p):
            found = True
            files = sorted(os.listdir(p))
            print('  dir:', p.replace(GAME, '.'))
            print('  files:', files)
    if not found:
        print('  (no dir named %s)' % d4)

if hits:
    for l in hits:
        print('\n--- id %s ---' % l.split('\t')[0])
        inspect(l.split('\t')[0])
if mid:
    print('\n--- 当前曲 %s ---' % mid)
    inspect(mid)
