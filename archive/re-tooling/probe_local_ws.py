"""连本地点歌板后端 ws://127.0.0.1:11451/ws，dump 收到的帧（明文 WS，无需 TLS）。"""
import socket, base64, os, struct, sys, json

HOST, PORT, PATH = '127.0.0.1', 11451, '/ws'
key = base64.b64encode(os.urandom(16)).decode()
req = ('GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
       'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\nOrigin: http://127.0.0.1:13985\r\n\r\n'
       % (PATH, HOST, PORT, key))

s = socket.create_connection((HOST, PORT), timeout=8)
s.sendall(req.encode())
buf = b''
while b'\r\n\r\n' not in buf:
    d = s.recv(4096)
    if not d:
        print('closed'); sys.exit(1)
    buf += d
head, rest = buf.split(b'\r\n\r\n', 1)
print(head.decode('latin1').split('\r\n')[0])
if b'101' not in head.split(b'\r\n')[0]:
    sys.exit(1)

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

s.settimeout(10)
pre = rest
for i in range(5):
    try:
        op, pl, pre = frame(pre)
    except Exception as e:
        print('end:', e); break
    print('\n--- frame %d op=%d len=%d ---' % (i, op, len(pl)))
    try:
        print(pl.decode('utf-8')[:400])
    except Exception:
        print(pl[:200].hex(' '))
s.close()
