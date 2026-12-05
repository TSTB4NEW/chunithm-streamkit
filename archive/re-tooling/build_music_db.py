import os, sys, glob, xml.etree.ElementTree as ET

root = r'X:\Game\Chunithm\SDHD - MATE\bin\option'
files = glob.glob(os.path.join(root, '**', 'Music.xml'), recursive=True)
print(f'found {len(files)} Music.xml', file=sys.stderr)

DIFF_IDS = {0: 'basic', 1: 'advanced', 2: 'expert', 3: 'master', 4: 'ultima'}
songs = {}
errors = 0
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
        # 难度定数
        consts = [''] * 5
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
        if mid in songs and songs[mid][0]:
            continue
        songs[mid] = (title, artist, consts)
    except Exception:
        errors += 1

print(f'parsed {len(songs)} unique songs, {errors} errors', file=sys.stderr)
out = r'X:\Game\Chunithm\SDHD - MATE\bin\music_db.tsv'
with open(out, 'w', encoding='utf-8', newline='\n') as f:
    for mid in sorted(songs):
        title, artist, consts = songs[mid]
        title = title.replace('\t', ' ')
        artist = artist.replace('\t', ' ')
        cols = [str(mid), title, artist, ''] + consts + ['']
        f.write('\t'.join(cols) + '\n')
print(f'wrote {out}', file=sys.stderr)
