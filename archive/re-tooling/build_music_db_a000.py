import os, sys, glob, xml.etree.ElementTree as ET

# 合并两个曲库来源：bin\option（旧）+ data\A000（完整 1699 首）
ROOTS = [
    r'X:\Game\Chunithm\SDHD - MATE\bin\option',
    r'X:\Game\Chunithm\SDHD - MATE\data\A000',
]

DIFF_IDS = {0: 'basic', 1: 'advanced', 2: 'expert', 3: 'master', 4: 'ultima', 5: 'worldsend'}
songs = {}
errors = 0

for root in ROOTS:
    files = glob.glob(os.path.join(root, '**', 'Music.xml'), recursive=True)
    print(f'{root}: {len(files)} Music.xml', file=sys.stderr)
    for path in files:
        try:
            tree = ET.parse(path)
            r = tree.getroot()
            name = r.find('name')
            if name is None:
                continue
            mid_el = name.find('id')
            str_el = name.find('str')
            if mid_el is None or str_el is None:
                continue
            mid = int(mid_el.text.strip())
            title = (str_el.text or '').strip()
            artist = ''
            an = r.find('artistName/str')
            if an is not None and an.text:
                artist = an.text.strip()
            consts = [''] * 6
            # World's End 标签（exType=2 的 WE 曲目）
            we_tag = ''
            wet = r.find('worldsEndTagName')
            if wet is not None:
                wid = wet.find('id')
                wstr = wet.find('str')
                if wid is not None and (wid.text or '').strip() not in ('-1', ''):
                    if wstr is not None and wstr.text:
                        we_tag = wstr.text.strip()
            fumens = r.find('fumens')
            if fumens is not None:
                for fd in fumens.findall('MusicFumenData'):
                    t = fd.find('type/id')
                    lv = fd.find('level')
                    ld = fd.find('levelDecimal')
                    en = fd.find('enable')
                    if t is None or lv is None:
                        continue
                    try:
                        tid = int(t.text.strip())
                    except Exception:
                        continue
                    if en is not None and (en.text or '').strip().lower() != 'true':
                        continue
                    if tid not in DIFF_IDS:
                        continue
                    try:
                        level = int(lv.text.strip())
                    except Exception:
                        continue
                    dec = 0
                    if ld is not None and ld.text:
                        try: dec = int(ld.text.strip())
                        except Exception: dec = 0
                    if level > 0:
                        consts[tid] = f'{level}.{dec:02d}'
            # 去重：保留信息更全的那条
            old = songs.get(mid)
            if old and old[0] and sum(1 for c in old[2] if c) >= sum(1 for c in consts if c):
                continue
            songs[mid] = (title, artist, consts, we_tag)
        except Exception:
            errors += 1

print(f'parsed {len(songs)} unique songs, {errors} errors', file=sys.stderr)
out = r'X:\Game\Chunithm\SDHD - MATE\bin\music_db.tsv'
with open(out, 'w', encoding='utf-8', newline='\n') as f:
    for mid in sorted(songs):
        title, artist, consts, we_tag = songs[mid]
        title = title.replace('\t', ' ')
        artist = artist.replace('\t', ' ')
        cols = [str(mid), title, artist, ''] + consts + [we_tag]
        f.write('\t'.join(cols) + '\n')
print(f'wrote {out}', file=sys.stderr)
