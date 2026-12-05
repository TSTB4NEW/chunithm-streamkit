import re, urllib.request

BASE = 'http://127.0.0.1:13985'

def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read(8 * 1024 * 1024).decode('utf-8', 'replace')

html = get(BASE + '/')
files = sorted(set(re.findall(r'(/js/[A-Za-z0-9_.\-]+\.js)', html)))
print('files', len(files))
kw = ['房间', '身份码', '旧API', '旧版', '开放平台', 'roomId', 'codeId', 'isShowOldApi']
for f in files:
    try:
        t = get(BASE + f)
    except Exception:
        continue
    found = []
    for k in kw:
        idx = t.find(k)
        if idx >= 0:
            found.append((k, t[max(0, idx - 90): idx + 110].replace('\n', ' ')))
    if found:
        print('\n=== %s ===' % f)
        for k, ctx in found:
            print(' [%s] %s' % (k, ctx))
