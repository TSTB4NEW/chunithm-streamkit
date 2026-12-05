import urllib.request, json

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'csk-research/1.0'})
    return urllib.request.urlopen(req, timeout=60).read()

urls = [
    'https://listed.to/@donmai/41511/',
    'https://github.com/topics/chunithm',
]
for u in urls:
    try:
        d = get(u)
        print('====', u, '====', len(d), 'bytes')
        print(d.decode('utf-8', 'replace')[:4000])
    except Exception as e:
        print(u, 'ERR', e)
