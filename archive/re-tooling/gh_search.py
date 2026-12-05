import urllib.request, json

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'csk-research/1.0',
                                               'Accept': 'application/vnd.github+json'})
    return urllib.request.urlopen(req, timeout=60).read()

queries = ['chunithm overlay', 'chunithm memory', 'chusanApp', 'chunithm music id',
           'chunithm song info api', 'chunithm obs', 'chunithm api']
for q in queries:
    try:
        d = json.loads(get(f'https://api.github.com/search/repositories?q={urllib.parse.quote(q)}&per_page=10'))
        print(f'--- query: {q} (total {d.get("total_count")}) ---')
        for it in d.get('items', [])[:10]:
            print(f"  {it['full_name']} | {it.get('language')} | {it.get('description')}")
    except Exception as e:
        print(q, 'ERR', e)
