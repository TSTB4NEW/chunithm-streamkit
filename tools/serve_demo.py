#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""serve_demo.py — 带 no-store 的静态服务器，避免改完页面看不到变化

    python tools/serve_demo.py 8844
"""
import functools
import http.server
import json
import os
import sys
import urllib.request

from PIL import Image

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')


STATE_UPSTREAMS = ['http://127.0.0.1:8770/state', 'http://127.0.0.1:8811/state']


def proxy_state():
    for u in STATE_UPSTREAMS:
        try:
            with urllib.request.urlopen(u, timeout=1.2) as r:
                return r.read()
        except Exception:
            continue
    return None


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.split('?')[0] == '/state':
            body = proxy_state()
            if body is None:
                self.send_error(502, 'no upstream state')
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def do_POST(self):
        if not self.path.startswith('/api/cut'):
            self.send_error(404)
            return
        try:
            n = int(self.headers.get('Content-Length') or 0)
            req = json.loads(self.rfile.read(n) or b'{}')
            out = cut_frames(req)
            body = json.dumps(out, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            body = json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False).encode('utf-8')
            self.send_response(500)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate, max-age=0')
        self.send_header('Pragma', 'no-cache')
        self.send_header('Expires', '0')
        super().end_headers()

    def log_message(self, *a):
        pass


def cut_frames(req):
    """把 frames/<source>/<start>..<end> 拼成一张雪碧图，写进 mascot/<name>*"""
    source = str(req.get('source') or '').strip()
    name = str(req.get('name') or '').strip()
    start = int(req.get('start') or 1)
    end = int(req.get('end') or 0)
    loop_beats = float(req.get('loopBeats') or 1)
    max_width = int(req.get('maxWidth') or 8000)
    if not source or not name:
        raise ValueError('source / name 必填')
    if not name.replace('_', '').isalnum():
        raise ValueError('name 只能是字母数字下划线')
    if end < start:
        raise ValueError('end 必须 >= start')

    src_dir = os.path.join(ROOT, 'frames', source)
    files = sorted(f for f in os.listdir(src_dir) if f.endswith('.png'))
    picked = files[start - 1:end]
    if not picked:
        raise ValueError('帧范围为空')
    frames = [Image.open(os.path.join(src_dir, f)).convert('RGBA') for f in picked]
    w, h = frames[0].size
    if w * len(frames) > max_width:
        k = max_width / float(w * len(frames))
        nw, nh = max(1, int(w * k)), max(1, int(h * k))
        frames = [f.resize((nw, nh), Image.LANCZOS) for f in frames]
        w, h = nw, nh

    sheet = Image.new('RGBA', (w * len(frames), h), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        sheet.alpha_composite(f, (i * w, 0))
    out_dir = os.path.join(ROOT, 'mascot')
    os.makedirs(out_dir, exist_ok=True)
    sheet_name = f'{name}_sheet.png'
    sheet.save(os.path.join(out_dir, sheet_name))
    meta = {'frames': len(frames), 'w': w, 'h': h, 'sheet': sheet_name,
            'durations': [100] * len(frames), 'source': f'{source}[{start}-{end}]',
            'mode': 'gif', 'loopBeats': loop_beats}
    with open(os.path.join(out_dir, f'{name}.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return {'ok': True, 'name': name, 'frames': len(frames), 'w': w, 'h': h,
            'sheet': sheet_name, 'loopBeats': loop_beats}


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8844
    handler = functools.partial(Handler, directory=ROOT)
    with http.server.ThreadingHTTPServer(('127.0.0.1', port), handler) as httpd:
        print(f'serving {ROOT} at http://127.0.0.1:{port}/ (no-store)')
        httpd.serve_forever()


if __name__ == '__main__':
    main()
