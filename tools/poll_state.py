
import json, time, urllib.request
def get(p):
    return json.load(urllib.request.urlopen("http://127.0.0.1:8770" + p, timeout=3))
for i in range(8):
    try:
        j = get("/state")
    except Exception as ex:
        print("ERR", ex); break
    g = j.get("game", {})
    print("i=%d ver=%s in_game=%s track=%s raw=%s alt=%s sc=%s music=%s nt=%s" % (
        i, j.get("plugin", {}).get("version"), g.get("in_game"),
        g.get("track"), g.get("track_raw"), g.get("track_alt"),
        g.get("score_cur"), g.get("music_id"), g.get("note_total")))
    time.sleep(0.6)
try:
    d = get("/diag")
    print("diag ver=%s hooks=%s" % (d.get("version"), d.get("hooks")))
except Exception as ex:
    print("ERR diag", ex)
