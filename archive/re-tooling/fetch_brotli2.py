import os, urllib.request

BASE = 'https://raw.githubusercontent.com/google/brotli/master/'
OUT = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli'

# 补齐缺失的头文件和实现
FILES = [
    ('c/include/brotli/shared_dictionary.h', 'include/brotli/shared_dictionary.h'),
]

for src, dst in FILES:
    url = BASE + src
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(req, timeout=20).read()
        p = os.path.join(OUT, dst.replace('/', os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').write(data)
        print('%-46s %7d' % (dst, len(data)))
    except Exception as e:
        print('%-46s FAIL %s' % (dst, e))
