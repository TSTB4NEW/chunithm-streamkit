"""零依赖探测：直连 blivechat 的 WSS，dump 前若干帧的原始字节。
只用 Python 标准库（ssl/socket/base64）。
"""
import socket, ssl, base64, os, struct, sys, time

HOST = 'ws.huixinghao.cn'
PATH = '/ws?code=' + (sys.argv[1] if len(sys.argv) > 1 else 'C7B176PY9VY89') + '&plug_id=255'

key = base64.b64encode(os.urandom(16)).decode()
req = (
    'GET %s HTTP/1.1\r\n'
    'Host: %s\r\n'
    'Connection: Upgrade\r\n'
    'Pragma: no-cache\r\n'
    'Cache-Control: no-cache\r\n'
    'User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36\r\n'
    'Upgrade: websocket\r\n'
    'Origin: https://blc.huixinghao.cn\r\n'
    'Sec-WebSocket-Version: 13\r\n'
    'Accept-Encoding: gzip, deflate, br\r\n'
    'Accept-Language: zh-CN,zh;q=0.9\r\n'
    'Sec-WebSocket-Key: %s\r\n'
    'Sec-WebSocket-Extensions: permessage-deflate; client_max_window_bits\r\n'
    'Referer: https://blc.huixinghao.cn/\r\n'
    '\r\n' % (PATH, HOST, key)
)

ctx = ssl.create_default_context()
raw = socket.create_connection((HOST, 443), timeout=15)
s = ctx.wrap_socket(raw, server_hostname=HOST)
s.sendall(req.encode())

# 读握手响应
buf = b''
while b'\r\n\r\n' not in buf:
    d = s.recv(4096)
    if not d:
        print('closed during handshake'); sys.exit(1)
    buf += d
head, rest = buf.split(b'\r\n\r\n', 1)
print('--- handshake ---')
print(head.decode('latin1')[:400])
if b'101' not in head.split(b'\r\n')[0]:
    sys.exit(1)

def read_exact(n, pre=b''):
    data = pre
    while len(data) < n:
        d = s.recv(n - len(data))
        if not d:
            raise EOFError
        data += d
    return data[:n], data[n:]

def read_frame(pre=b''):
    h, pre = read_exact(2, pre)
    b1, b2 = h[0], h[1]
    opcode = b1 & 0x0F
    masked = b2 & 0x80
    ln = b2 & 0x7F
    if ln == 126:
        ext, pre = read_exact(2, pre); ln = struct.unpack('>H', ext)[0]
    elif ln == 127:
        ext, pre = read_exact(8, pre); ln = struct.unpack('>Q', ext)[0]
    mask = b''
    if masked:
        mask, pre = read_exact(4, pre)
    payload, pre = read_exact(ln, pre)
    if masked:
        payload = bytes(payload[i] ^ mask[i % 4] for i in range(len(payload)))
    return opcode, payload, pre

s.settimeout(12)
pre = rest
for i in range(6):
    try:
        op, pl, pre = read_frame(pre)
    except Exception as e:
        print('frame read end:', e); break
    print('\n--- frame %d opcode=%d len=%d ---' % (i, op, len(pl)))
    print('hex :', pl[:160].hex(' '))
    try:
        print('text:', pl[:300].decode('utf-8'))
    except Exception:
        asc = ''.join(chr(c) if 32 <= c < 127 else '.' for c in pl[:160])
        print('ascii:', asc)
s.close()
