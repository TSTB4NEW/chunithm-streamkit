import urllib.request, zipfile, os, shutil, json

base = r'X:\AI\DSH\chunithm tools\_archive\legacy-tools'
os.makedirs(base, exist_ok=True)
whl = os.path.join(base, 'ziglang-0.13.0-py3-none-win_amd64.whl')
if not os.path.exists(whl):
    d = json.load(urllib.request.urlopen('https://pypi.org/pypi/ziglang/0.13.0/json', timeout=60))
    url = None
    for u in d['urls']:
        if u['filename'].endswith('win_amd64.whl'):
            url = u['url']
            break
    if url is None:
        raise SystemExit('no win_amd64 wheel found')
    print('downloading', url)
    urllib.request.urlretrieve(url, whl)
print('whl size', os.path.getsize(whl))
dest = os.path.join(base, 'ziglang')
if os.path.exists(dest):
    shutil.rmtree(dest, ignore_errors=True)
os.makedirs(dest, exist_ok=True)
with zipfile.ZipFile(whl) as z:
    z.extractall(dest)
print('extracted:', len(os.listdir(dest)))
