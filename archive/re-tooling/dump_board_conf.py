import socket, base64, os, struct, json

HOST, PORT, PATH = '127.0.0.1', 11451, '/ws'
key = base64.b64encode(os.urandom(16)).decode()
req = ('GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
       'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (PATH, HOST, PORT, key))
s = socket.create_connection((HOST, PORT), timeout=8)
s.sendall(req.encode())
buf = b''
while b'\r\n\r\n' not in buf:
    d = s.recv(4096)
    if not d: raise SystemExit('closed')
    buf += d
_, rest = buf.split(b'\r\n\r\n', 1)

def rd(n, pre):
    d = pre
    while len(d) < n:
        c = s.recv(n - len(d))
        if not c: raise EOFError
        d += c
    return d[:n], d[n:]

def frame(pre):
    h, pre = rd(2, pre)
    ln = h[1] & 0x7F
    if ln == 126:
        e, pre = rd(2, pre); ln = struct.unpack('>H', e)[0]
    elif ln == 127:
        e, pre = rd(8, pre); ln = struct.unpack('>Q', e)[0]
    pl, pre = rd(ln, pre)
    return h[0] & 0x0F, pl, pre

s.settimeout(6)
pre = rest
for _ in range(8):
    try:
        op, pl, pre = frame(pre)
    except Exception as e:
        print('end', e); break
    if op != 1:
        continue
    try:
        j = json.loads(pl.decode('utf-8'))
    except Exception:
        continue
    act = j.get('action')
    if act == 'setConf':
        d = j.get('data', {})
        print('--- setConf ---')
        print('roomInfo =', json.dumps(d.get('roomInfo'), ensure_ascii=False)[:600])
        cfg = d.get('config', {})
        for k in ('roomId', 'codeId', 'isShowOldApi', 'gameName', 'gameNameFull'):
            print('%-14s = %r' % (k, cfg.get(k)))
        break
s.close()
