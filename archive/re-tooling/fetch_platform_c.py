import os, urllib.request

BASE = 'https://raw.githubusercontent.com/google/brotli/v1.0.9/c/common/'
OUT = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli\common'

try:
    req = urllib.request.Request(BASE + 'platform.c', headers={'User-Agent': 'Mozilla/5.0'})
    d = urllib.request.urlopen(req, timeout=30).read()
    open(os.path.join(OUT, 'platform.c'), 'wb').write(d)
    print('platform.c', len(d))
except Exception as e:
    print('FAIL', e)
