import urllib.request, re

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'csk-research/1.0'})
    return urllib.request.urlopen(req, timeout=60).read()

html = get('https://listed.to/@donmai/41511/gekichumai-timing-windows-and-offsets').decode('utf-8', 'replace')
# 找文章正文：通常是 JSON 里嵌的 HTML 或 <div class="content">
for kw in ['0x', 'offset', 'Offset', 'chusan', 'Chusan', 'critical', 'justice', 'Judgment', 'judge']:
    idxs = [m.start() for m in re.finditer(re.escape(kw), html)]
    print(f'{kw}: {len(idxs)} hits')
    if idxs:
        print('   context:', re.sub(r'\s+', ' ', html[idxs[0]-200:idxs[0]+300])[:500])
