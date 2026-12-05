"""下载 google/brotli 的解码器源码到 third_party/brotli/"""
import os, urllib.request, sys

BASE = 'https://raw.githubusercontent.com/google/brotli/master/'
FILES = [
    ('c/dec/bit_reader.c', 'bit_reader.c'),
    ('c/dec/bit_reader.h', 'bit_reader.h'),
    ('c/dec/decode.c', 'decode.c'),
    ('c/dec/huffman.c', 'huffman.c'),
    ('c/dec/huffman.h', 'huffman.h'),
    ('c/dec/prefix.h', 'prefix.h'),
    ('c/dec/state.c', 'state.c'),
    ('c/dec/state.h', 'state.h'),
    ('c/common/constants.c', 'constants.c'),
    ('c/common/constants.h', 'constants.h'),
    ('c/common/context.c', 'context.c'),
    ('c/common/context.h', 'context.h'),
    ('c/common/dictionary.c', 'dictionary.c'),
    ('c/common/dictionary.h', 'dictionary.h'),
    ('c/common/platform.h', 'platform.h'),
    ('c/common/transform.c', 'transform.c'),
    ('c/common/transform.h', 'transform.h'),
    ('c/common/version.h', 'version.h'),
    ('c/include/brotli/decode.h', 'brotli_decode.h'),
    ('c/include/brotli/port.h', 'brotli_port.h'),
    ('c/include/brotli/types.h', 'brotli_types.h'),
    ('LICENSE', 'LICENSE'),
]

OUT = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli'
os.makedirs(OUT, exist_ok=True)

ok = fail = 0
for src, dst in FILES:
    url = BASE + src
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(req, timeout=20).read()
        path = os.path.join(OUT, dst)
        open(path, 'wb').write(data)
        print('%-22s %6d bytes' % (dst, len(data)))
        ok += 1
    except Exception as e:
        print('%-22s FAIL %s' % (dst, e))
        fail += 1
print('\ndownloaded %d, failed %d' % (ok, fail))
