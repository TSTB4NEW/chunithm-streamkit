import os, urllib.request

BASE = 'https://raw.githubusercontent.com/google/brotli/master/'
OUT = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli'

for n in ['static_init.c', 'shared_dictionary.c', 'constants.c', 'context.c',
          'dictionary.c', 'transform.c']:
    url = BASE + 'c/common/' + n
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(req, timeout=20).read()
        p = os.path.join(OUT, 'common', n)
        open(p, 'wb').write(data)
        print('%-24s %7d' % (n, len(data)))
    except Exception as e:
        print('%-24s FAIL' % n)
