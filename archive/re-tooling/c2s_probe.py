import sys, struct, zlib, re

p = r'X:\Game\Chunithm\SDHD - MATE\bin\option\A001\music\music3022\3022_03.c2s'
d = open(p, 'rb').read()
print('size', len(d))
print('head', d[:32].hex(' '))
print('ascii', ''.join(chr(c) if 32 <= c < 127 else '.' for c in d[:64]))

# 常见压缩头
for name, sig in [('zlib', b'\x78'), ('gzip', b'\x1f\x8b'), ('MZ', b'MZ')]:
    if d.startswith(sig):
        print('possible', name)

# 尝试 zlib 解压（跳过可能的 0 偏移）
for off in (0, 2, 4, 8, 16):
    try:
        out = zlib.decompress(d[off:])
        print('zlib ok at', off, 'decompressed', len(out))
        print('out head', out[:64])
        break
    except Exception as e:
        pass

# 找 bpm 相关文本
for kw in (b'bpm', b'BPM', b'<', b'xml'):
    idx = d.find(kw)
    print(kw, 'at', idx)
