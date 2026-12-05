import urllib.request, json, sys

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'csk-research/1.0'})
    return urllib.request.urlopen(req, timeout=60).read()

repo = json.loads(get('https://api.github.com/repos/iyxddw/Chuni2Api'))
print('REPO:', repo.get('full_name'), repo.get('default_branch'), repo.get('description'))
branch = repo.get('default_branch', 'master')
tree = json.loads(get(f'https://api.github.com/repos/iyxddw/Chuni2Api/git/trees/{branch}?recursive=1'))
paths = [t['path'] for t in tree.get('tree', []) if t['type'] == 'blob']
print('FILES:')
for p in paths:
    print(' ', p)
# save readme
for p in paths:
    if p.lower().endswith(('.md', '.txt')):
        try:
            data = get(f'https://raw.githubusercontent.com/iyxddw/Chuni2Api/{branch}/{p}')
            print(f'===== {p} =====')
            print(data.decode('utf-8', 'replace')[:8000])
        except Exception as e:
            print(p, 'ERR', e)
