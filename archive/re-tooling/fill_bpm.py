# -*- coding: utf-8 -*-
"""从 .c2s 谱面头部读取 BPM_DEF，回填到 music_db.tsv 的第 4 列 (bpm)。"""
import os, re, sys, glob

GAME = r'X:\Game\Chunithm\SDHD - MATE'
TSV = os.path.join(GAME, 'bin', 'chunithm_streamkit', 'music_db.tsv')

BPM_DEF = re.compile(rb'^BPM_DEF[ \t]+([0-9.]+)', re.M)

def find_chart(music_dir):
    """优先低难度谱面（几乎都有），否则任意 c2s。"""
    for suf in ('00', '01', '02', '03', '04'):
        p = os.path.join(music_dir, '%s_%s.c2s' % (os.path.basename(music_dir)[5:], suf))
        if os.path.isfile(p):
            return p
    cand = glob.glob(os.path.join(music_dir, '*.c2s'))
    return cand[0] if cand else None

def read_bpm(path):
    try:
        head = open(path, 'rb').read(4096)
    except OSError:
        return ''
    m = BPM_DEF.search(head)
    if not m:
        return ''
    try:
        v = float(m.group(1))
    except ValueError:
        return ''
    if v <= 0:
        return ''
    return ('%g' % v)

def main():
    # 建立 id -> music_dir 映射（先到先得，data\A000 优先）
    roots = [os.path.join(GAME, 'data', 'A000', 'music')]
    for p in sorted(glob.glob(os.path.join(GAME, 'bin', 'option', '*', 'music'))):
        roots.append(p)

    index = {}
    for root in roots:
        if not os.path.isdir(root):
            continue
        for name in os.listdir(root):
            if not name.startswith('music'):
                continue
            try:
                mid = int(name[5:])
            except ValueError:
                continue
            index.setdefault(mid, os.path.join(root, name))

    print('indexed dirs:', len(index))

    rows = open(TSV, encoding='utf-8').read().split('\n')
    out = []
    filled = 0
    missing = 0
    for line in rows:
        if not line.strip():
            out.append(line)
            continue
        cols = line.split('\t')
        while len(cols) < 11:
            cols.append('')
        try:
            mid = int(cols[0])
        except ValueError:
            out.append(line)
            continue
        if not cols[3]:
            d = index.get(mid)
            if d:
                ch = find_chart(d)
                if ch:
                    b = read_bpm(ch)
                    if b:
                        cols[3] = b
                        filled += 1
                    else:
                        missing += 1
                else:
                    missing += 1
            else:
                missing += 1
        out.append('\t'.join(cols))

    open(TSV, 'w', encoding='utf-8', newline='').write('\n'.join(out))
    print('filled:', filled, 'missing:', missing)

main()
