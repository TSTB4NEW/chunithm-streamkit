#!/usr/bin/env python3
"""fetch_dashboard.py — 从「成绩面板」的网页 API 批量拉取最佳成绩

用法：
    set CSK_DASHBOARD_BASE=https://<你的面板域名>
    python fetch_dashboard.py <token> <session_id> <userId> [--out web/best.json]

    CSK_DASHBOARD_BASE 必须自己给：这个仓库不预置任何服务器地址。
    面板域名/接口路径以你所用服务端为准，形状一般是：
        GET /api/chunithm/music                      曲目列表
        GET /api/chunithm/music/{id}/scores?userId=  某曲各难度成绩
    token / session_id 从浏览器登录面板后，在 DevTools 的 localStorage / Cookie 里取。
"""
import json
import os
import sys
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor

BASE = os.environ.get('CSK_DASHBOARD_BASE', '').rstrip('/')
if not BASE:
    print('[!] 需要先设 CSK_DASHBOARD_BASE=https://<你的面板域名>')
    sys.exit(2)
DIFFS = ['basic', 'advanced', 'expert', 'master', 'ultima']


def make_headers(token, sid):
    return {
        'Authorization': 'Bearer ' + token,
        'Cookie': 'session_id=' + sid,
        'Accept': 'application/json',
        'User-Agent': 'Mozilla/5.0',
    }


def get(url, headers, retry=3):
    for i in range(retry):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise
            time.sleep(0.5)
        except Exception:
            time.sleep(0.5)
    return None


def list_music(headers):
    """分页拉全部曲目，返回 {musicId: title}"""
    ids = {}
    offset = 0
    while True:
        j = get('%s/api/chunithm/music?offset=%d&limit=200' % (BASE, offset), headers)
        if not j or not j.get('success'):
            break
        data = j.get('data') or []
        if not isinstance(data, list) or not data:
            break
        for it in data:
            sid = it.get('songId') or it.get('musicId')
            if sid:
                ids[sid] = it.get('title', '')
        if len(data) < 200:
            break
        offset += 200
        if offset > 20000:
            break
    return ids


def fetch_scores(mid, headers, uid):
    j = get('%s/api/chunithm/music/%d/scores?userId=%d' % (BASE, mid, uid), headers)
    out = {}
    if not j or not j.get('success'):
        return out
    data = j.get('data') or {}
    for name, rec in data.items():
        if name not in DIFFS or not isinstance(rec, dict):
            continue
        lvl = DIFFS.index(name)
        out[lvl] = [
            rec.get('score', 0), rec.get('playCount', 0), rec.get('rank', 0),
            rec.get('maxCombo', 0), rec.get('missCount', 0),
            bool(rec.get('isFullCombo')), bool(rec.get('isAllJustice')),
        ]
    return out


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 1
    token, sid, uid = sys.argv[1], sys.argv[2], int(sys.argv[3])
    out_path = sys.argv[5] if len(sys.argv) > 5 and sys.argv[4] == '--out' else 'web/best.json'
    headers = make_headers(token, sid)

    print('拉取曲目列表...')
    music = list_music(headers)
    print('曲目数: %d' % len(music))
    if not music:
        return 1

    result = {}
    done = 0
    t0 = time.time()

    def work(mid):
        return mid, fetch_scores(mid, headers, uid)

    with ThreadPoolExecutor(max_workers=8) as ex:
        for mid, scores in ex.map(work, list(music)):
            done += 1
            for lvl, rec in scores.items():
                result['%d_%d' % (mid, lvl)] = rec
            if done % 100 == 0:
                print('  %d/%d  已得 %d 条  %.0fs' % (done, len(music), len(result), time.time() - t0))

    with open(out_path, 'w', encoding='utf-8') as fh:
        json.dump(result, fh, separators=(',', ':'), ensure_ascii=False)
    print('写入 %s: %d 条, %d 字节, 用时 %.0fs'
          % (out_path, len(result), os.path.getsize(out_path), time.time() - t0))
    return 0


if __name__ == '__main__':
    sys.exit(main())
