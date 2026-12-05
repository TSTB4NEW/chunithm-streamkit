import urllib.request, json, sys

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'csk-research/1.0'})
    return urllib.request.urlopen(req, timeout=60).read()

branch = 'main'
for p in ['chuni2api.cpp', 'chuni2api.py', 'examples/web.html']:
    data = get(f'https://raw.githubusercontent.com/iyxddw/Chuni2Api/{branch}/{p}')
    out = rf'X:\AI\DSH\chunithm tools\_archive\research\chuni2api_{p.replace("/", "_")}'
    with open(out, 'wb') as f:
        f.write(data)
    print('saved', out, len(data))
