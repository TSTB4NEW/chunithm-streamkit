import os, urllib.request

BASE = 'https://raw.githubusercontent.com/google/brotli/master/'
OUT = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli'

FILES = [
    ('c/common/shared_dictionary_internal.h', 'common/shared_dictionary_internal.h'),
    ('c/common/shared_dictionary.c', 'common/shared_dictionary.c'),
    ('c/common/dictionary_bin.inc', 'common/dictionary.bin'),
    ('c/common/transform_bin.inc', 'common/transform.bin'),
]

for src, dst in FILES:
    url = BASE + src
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(req, timeout=25).read()
        p = os.path.join(OUT, dst.replace('/', os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').write(data)
        print('%-48s %8d' % (dst, len(data)))
    except Exception as e:
        print('%-48s FAIL %s' % (dst, e))
