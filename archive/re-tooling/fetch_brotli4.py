import os, urllib.request

BASE = 'https://raw.githubusercontent.com/google/brotli/master/'
OUT = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli'

NAMES = ['dictionary_inc.h', 'dictionary.bin', 'dictionary_bin.inc',
         'transform_inc.h', 'transform.bin', 'transform_bin.inc']

for d in ('c/common/', 'c/'):
    for n in NAMES:
        url = BASE + d + n
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            data = urllib.request.urlopen(req, timeout=25).read()
            p = os.path.join(OUT, 'common', n)
            open(p, 'wb').write(data)
            print('%-24s %8d bytes  <- %s' % (n, len(data), d))
        except Exception as e:
            pass
