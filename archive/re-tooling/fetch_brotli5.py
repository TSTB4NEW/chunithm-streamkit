import os, urllib.request

BASE = 'https://raw.githubusercontent.com/google/brotli/master/'
OUT = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli'
os.makedirs(os.path.join(OUT, 'common'), exist_ok=True)

for n in ['static_init.h', 'bits.h', 'fast_log.h', 'log.h', 'memory.h',
          'types.h', 'platform.h']:
    for d in ('c/common/',):
        url = BASE + d + n
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            data = urllib.request.urlopen(req, timeout=20).read()
            p = os.path.join(OUT, 'common', n)
            if not os.path.exists(p):
                open(p, 'wb').write(data)
                print('%-18s %7d' % (n, len(data)))
            else:
                print('%-18s (exists)' % n)
        except Exception as e:
            print('%-18s FAIL' % n)
