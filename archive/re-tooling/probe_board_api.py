import re, urllib.request

BASE = 'http://127.0.0.1:13985'

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read(4 * 1024 * 1024).decode('utf-8', 'replace')

html = get(BASE + '/')
files = sorted(set(re.findall(r'(/js/[A-Za-z0-9_.\-]+\.js)', html)))
print('js files:', len(files))

pat = re.compile(r'.{25}(?:ws{1,2}:\/\/|new WebSocket|\/api\/[A-Za-z0-9_/\-]+|WebSocket\().{60}')
for f in files:
    try:
        t = get(BASE + f)
    except Exception as e:
        print(f, 'ERR', e)
        continue
    seen = set()
    out = []
    for m in pat.finditer(t):
        v = m.group(0).replace('\n', ' ')
        if v[:36] in seen:
            continue
        seen.add(v[:36])
        out.append(v)
    if out:
        print('\n=== %s (len=%d) ===' % (f, len(t)))
        for v in out[:10]:
            print('  ', v)
