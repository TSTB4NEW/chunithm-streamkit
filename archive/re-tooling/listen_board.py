"""监听本地点歌板 WS 30 秒，打印每条消息的 action 和内容摘要。"""
import socket, base64, os, struct, json, time

HOST, PORT, PATH = '127.0.0.1', 11451, '/ws'
key = base64.b64encode(os.urandom(16)).decode()
req = ('GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
       'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (PATH, HOST, PORT, key))

s = socket.create_connection((HOST, PORT), timeout=6)
s.sendall(req.encode())
buf = b''
while b'\r\n\r\n' not in buf:
    d = s.recv(4096)
    if not d:
        raise SystemExit('closed')
    buf += d
head, rest = buf.split(b'\r\n\r\n', 1)
print(head.split(b'\r\n')[0].decode())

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

s.settimeout(1.0)
pre = rest
end = time.time() + 40
print('listening 40s ... (请现在发弹幕)')
while time.time() < end:
    try:
        op, pl, pre = frame(pre)
    except socket.timeout:
        continue
    except Exception as e:
        print('stop:', e); break
    if op != 1:
        continue
    try:
        j = json.loads(pl.decode('utf-8'))
        act = j.get('action')
        data = j.get('data')
        head = ''
        if isinstance(data, dict):
            keys = list(data.keys())[:6]
            head = 'keys=' + ','.join(keys)
            for k in ('comment', 'content', 'text', 'msg'):
                if k in data:
                    head += ' %s=%r' % (k, str(data[k])[:80])
        elif isinstance(data, list):
            head = 'list len=%d' % len(data)
            if data:
                head += ' first=%r' % (str(data[0])[:120],)
        else:
            head = str(data)[:100]
        print('[%s] %s' % (act, head))
    except Exception:
        print('RAW', pl[:120])
s.close()
