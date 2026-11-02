"""本地 mock 服务：按 streamkit 的接口形状提供 /state 与 /events，用于前端离线预览。"""
import http.server, json, os, socketserver, sys, time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.join(BASE, 'web')
STATE = os.path.join(BASE, 'tests', 'fixtures', 'mock_state.json')
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8811


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, *a):
        pass

    def _json(self, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/state':
            with open(STATE, encoding='utf-8') as f:
                return self._json(json.load(f))
        if p == '/events':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            with open(STATE, encoding='utf-8') as f:
                data = f.read().strip()
            try:
                self.wfile.write(('event: state\ndata: ' + data + '\n\n').encode())
                self.wfile.flush()
                for _ in range(600):
                    time.sleep(1)
                    self.wfile.write(b': ping\n\n')
                    self.wfile.flush()
            except Exception:
                pass
            return
        if p.startswith('/jacket/'):
            # 预览用：web/_j/<id>.png 存在就直接返回真实曲绘
            import os
            sid = p[len('/jacket/'):].split('.')[0]
            fp = os.path.join(ROOT, '_j', sid + '.png')
            if os.path.isfile(fp):
                data = open(fp, 'rb').read()
                self.send_response(200)
                self.send_header('Content-Type', 'image/png')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_error(404)
            return
        return super().do_GET()


socketserver.ThreadingTCPServer.allow_reuse_address = True
srv = socketserver.ThreadingTCPServer(('127.0.0.1', PORT), H)
srv.daemon_threads = True
print('mock on http://127.0.0.1:%d/' % PORT, flush=True)
srv.serve_forever()
