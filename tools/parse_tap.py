#!/usr/bin/env python3
"""parse_tap.py — 解析 http_tap.bin，提取服务器返回的成绩 JSON

http_tap.bin 格式：[u32 长度][原始字节] 重复（WinHTTP ReadData 的每块数据）
服务器响应是 zlib 压缩的 JSON，所以：
  1. 把所有块按顺序拼起来
  2. 在流里找 zlib 头（0x78 0x9C / 0x78 0x01 / 0x78 0xDA）逐个尝试解压
  3. 解出来的文本里找 "userMusicDetailList"
  4. 转成 best.json
"""
import json
import os
import re
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_TAP = os.path.join(ROOT, 'http_tap.bin')
OUT = os.path.join(ROOT, 'web', 'best.json')


def load_records(path):
    data = open(path, 'rb').read()
    out = []
    i = 0
    while i + 4 <= len(data):
        (n,) = struct.unpack_from('<I', data, i)
        i += 4
        if n == 0 or n > (8 << 20) or i + n > len(data):
            break
        out.append(data[i:i + n])
        i += n
    return out


def try_zlib(blob, start):
    for wbits in (15, -15, 31):
        try:
            d = zlib.decompressobj(wbits)
            out = d.decompress(blob[start:], 4 << 20)
            if len(out) > 200:
                return out
        except Exception:
            continue
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_TAP
    if not os.path.exists(path):
        print('missing:', path)
        return 1
    recs = load_records(path)
    stream = b''.join(recs)
    print('%d records, %d bytes total' % (len(recs), len(stream)))

    found = []
    # 1) 已经是明文 JSON 的情况
    for m in re.finditer(rb'\{.*?"userMusicDetailList".*?\}\s*$', stream, re.S):
        found.append(('plain', m.group(0)))
    # 2) zlib 压缩流
    for idx in range(len(stream) - 2):
        if stream[idx] != 0x78 or stream[idx + 1] not in (0x01, 0x9C, 0xDA):
            continue
        out = try_zlib(stream, idx)
        if out and b'userMusicDetailList' in out:
            found.append(('zlib@%d' % idx, out))

    print('candidates: %d' % len(found))
    best = None
    for tag, blob in found:
        txt = blob.decode('utf-8', errors='replace')
        n = txt.count('"musicId"')
        print('  %-14s %7d bytes  musicId x%d' % (tag, len(blob), n))
        if best is None or n > best[0]:
            best = (n, txt)
    if not best:
        print('no userMusicDetailList found')
        return 1

    # 截取 JSON 主体
    txt = best[1]
    lo = txt.find('{')
    depth = 0
    end = None
    for i in range(lo, len(txt)):
        if txt[i] == '{':
            depth += 1
        elif txt[i] == '}':
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    obj = json.loads(txt[lo:end])
    lst = obj.get('userMusicDetailList') or []
    print('parsed entries:', len(lst))

    out = {}
    for e in lst:
        mid = e.get('musicId')
        lvl = e.get('level')
        if mid is None or lvl is None:
            continue
        out['%d_%d' % (mid, lvl)] = [
            e.get('scoreMax', 0), e.get('playCount', 0), e.get('scoreRank', 0),
            e.get('maxComboCount', 0), e.get('missCount', 0),
            bool(e.get('isFullCombo')), bool(e.get('isAllJustice')),
        ]
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, separators=(',', ':'))
    print('wrote %s: %d entries, %d bytes' % (OUT, len(out), os.path.getsize(OUT)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
