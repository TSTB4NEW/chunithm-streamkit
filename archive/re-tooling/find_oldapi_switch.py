import re, urllib.request

BASE = 'http://127.0.0.1:13985'
def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read(8 * 1024 * 1024).decode('utf-8', 'replace')

t = get(BASE + '/js/chunk-4c52b4d5.2546aa9e.js')
print('len', len(t))

# 所有出现 isShowOldApi 的位置，打印更宽上下文
for m in re.finditer('isShowOldApi', t):
    a = max(0, m.start() - 400)
    seg = t[a:m.start() + 200].replace('\n', ' ')
    print('\n--- @%d ---' % m.start())
    print(seg)
    if m.start() > 200000:
        break
