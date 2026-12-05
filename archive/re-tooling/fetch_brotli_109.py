"""改用 brotli v1.0.9 稳定版解码器源码（无 static_init 机制）。"""
import os, shutil, urllib.request

TAG = 'v1.0.9'
BASE = 'https://raw.githubusercontent.com/google/brotli/%s/' % TAG
OUT = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli'

# 清空重来
if os.path.isdir(OUT):
    shutil.rmtree(OUT)
for d in ('dec', 'common', os.path.join('include', 'brotli')):
    os.makedirs(os.path.join(OUT, d), exist_ok=True)

FILES = [
    ('c/dec/bit_reader.c', 'dec/bit_reader.c'),
    ('c/dec/bit_reader.h', 'dec/bit_reader.h'),
    ('c/dec/decode.c', 'dec/decode.c'),
    ('c/dec/huffman.c', 'dec/huffman.c'),
    ('c/dec/huffman.h', 'dec/huffman.h'),
    ('c/dec/prefix.h', 'dec/prefix.h'),
    ('c/dec/state.c', 'dec/state.c'),
    ('c/dec/state.h', 'dec/state.h'),
    ('c/common/constants.c', 'common/constants.c'),
    ('c/common/constants.h', 'common/constants.h'),
    ('c/common/context.c', 'common/context.c'),
    ('c/common/context.h', 'common/context.h'),
    ('c/common/dictionary.c', 'common/dictionary.c'),
    ('c/common/dictionary.h', 'common/dictionary.h'),
    ('c/common/dictionary_inc.h', 'common/dictionary_inc.h'),
    ('c/common/platform.h', 'common/platform.h'),
    ('c/common/transform.c', 'common/transform.c'),
    ('c/common/transform.h', 'common/transform.h'),
    ('c/common/version.h', 'common/version.h'),
    ('c/include/brotli/decode.h', 'include/brotli/decode.h'),
    ('c/include/brotli/port.h', 'include/brotli/port.h'),
    ('c/include/brotli/types.h', 'include/brotli/types.h'),
    ('LICENSE', 'LICENSE'),
]

ok = fail = 0
for src, dst in FILES:
    try:
        req = urllib.request.Request(BASE + src, headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(req, timeout=25).read()
        p = os.path.join(OUT, dst.replace('/', os.sep))
        open(p, 'wb').write(data)
        print('%-30s %8d' % (dst, len(data)))
        ok += 1
    except Exception as e:
        print('%-30s FAIL' % dst)
        fail += 1
print('\nok=%d fail=%d' % (ok, fail))
