import http.server, json, os, sys

ROOT = r"X:\AI\DSH\chunithm tools\chunithm-streamkit\web"
PORT = 8799

STATE = {
    "ok": True, "demo": False,
    "game": {"in_game": True, "music_id": 928, "difficulty": 3, "score": 123456,
             "combo": 42, "max_combo": 88, "note_total": 88,
             "justice_crit": 156, "justice": 18, "attack": 6, "miss": 2,
             "fast": 3, "late": 2, "fast_jc": 2, "late_jc": 1,
             "fast_attack": 1, "late_attack": 0},
    "song": {"known": True, "title": "Don't Fight The Music", "artist": "黒魔",
             "bpm": 174, "difficulty_name": "MASTER", "const": 14.9,
             "consts": [4.0, 7.0, 12.3, 14.9, None, None], "we_tag": ""},
    "plugin": {"profile": "mock", "signatures": True, "version": "1.0.4"},
    "request": {"enabled": True, "max": 12, "items": [
        {"id": 1, "song_id": 751, "title": "Grievous Lady", "artist": "Team Grimoire",
         "user": "a", "query": "Grievous Lady", "difficulty": -1, "playing": False, "t": 1},
        {"id": 2, "song_id": 203, "title": "FLOWER", "artist": "Laur",
         "user": "b", "query": "flower", "difficulty": 4, "const": 14.2, "playing": True, "t": 2},
        {"id": 3, "song_id": 478, "title": "larva", "artist": "ke-ji",
         "user": "c", "query": "larva", "difficulty": 3, "const": 13.0, "playing": False, "t": 3}]},
    "chat": {"max": 5, "items": [
        {"user": "时间beat", "text": "点歌 larva 紫", "t": 1},
        {"user": "时间beat", "text": "点歌 larva 黑", "t": 2},
        {"user": "时间beat", "text": "点歌 flower", "t": 3}]},
    "pending": {"active": True, "t": 99, "query": "flower", "difficulty": 3, "candidates": [{"song_id":203,"title":"FLOWER","artist":"DJ YOSHITAKA","consts":[3,5,9.5,13,14.2,None],"we_tag":""},{"song_id":2663,"title":"Flower","artist":"Laur","consts":[3,6,10,13.5,14.8,None],"we_tag":""},{"song_id":2598,"title":"HECATONCHEIR","artist":"Laur","consts":[4,7,11,14.5,None,None],"we_tag":""},{"song_id":2218,"title":"Re:End of a Dream","artist":"uma","consts":[3,6,10,13.7,14.9,None],"we_tag":""}]},
    "last_seq": 0,
}


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/state"):
            body = json.dumps(STATE, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/jacket/"):
            self.send_error(404)
            return
        super().do_GET()


os.chdir(ROOT)
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
print("mock on", PORT)
httpd.serve_forever()
