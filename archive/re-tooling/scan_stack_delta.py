"""在游玩过程中高频采样「判定调用者栈区」，找出每次判定都在变、量级像毫秒的字段。

不依赖重新构建 ASI：直接用 ReadProcessMemory 读栈。
栈地址从插件日志里最近一条 jprobe 的 arg1 推出来。
"""
import ctypes, ctypes.wintypes as wt, json, re, struct, sys, time, urllib.request
from collections import defaultdict

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
LOG = r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'


def find_pid(name='chusanApp.exe'):
    import subprocess
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ' + name, '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    for line in out.splitlines():
        p = [x.strip('"') for x in line.split('","')]
        if len(p) > 1 and p[0].lower() == name.lower():
            return int(p[1])
    return None


def state():
    return json.load(urllib.request.urlopen('http://127.0.0.1:8770/state', timeout=2))


def recent_arg1():
    try:
        lines = open(LOG, encoding='utf-8', errors='replace').read().splitlines()[-400:]
    except OSError:
        return None
    for line in reversed(lines):
        m = re.search(r'jprobe #\d+ .*?arg1=([0-9A-F]{8})', line)
        if m:
            return int(m.group(1), 16)
    return None


pid = None
for _ in range(1200):
    pid = find_pid()
    if pid:
        break
    time.sleep(1)
if not pid:
    print('game not running'); sys.exit(1)
print('pid', pid, flush=True)
h = k32.OpenProcess(0x10 | 0x400, False, pid)


def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''


print('等待进入游玩…', flush=True)
for _ in range(1200):
    try:
        if state()['game']['in_game']:
            break
    except Exception:
        pass
    time.sleep(1)
else:
    print('timeout waiting for play'); sys.exit(1)

base_a1 = recent_arg1() or 0x1AF69C
lo = (base_a1 - 0x1000) & ~0xF
hi = lo + 0x4000
print('采样栈区 %08X..%08X (arg1=%08X)' % (lo, hi, base_a1), flush=True)

snaps = []
t0 = time.time()
while time.time() - t0 < 45:
    d = rd(lo, hi - lo)
    if len(d) != hi - lo:
        break
    snaps.append(d)
    time.sleep(0.04)
print('采样 %d 帧，用时 %.1fs' % (len(snaps), time.time() - t0), flush=True)
with open(r'X:\AI\DSH\chunithm tools\_archive\legacy-tools\stack_snaps.bin', 'wb') as fp:
    fp.write(struct.pack('<III', lo, hi - lo, len(snaps)))
    for s_ in snaps:
        fp.write(s_)
print('已保存快照', flush=True)

n = (hi - lo) // 4
scores = []
for i in range(n):
    prev = None
    changes = 0
    small = 0
    for s in snaps:
        v = struct.unpack_from('<I', s, i * 4)[0]
        if prev is not None and v != prev:
            changes += 1
            f = struct.unpack('<f', struct.pack('<I', v))[0]
            if -300 < f < 300:
                small += 1
        prev = v
    if changes >= 8 and small == changes:
        scores.append((changes, i))

print('\n候选字段（每帧变动的浮点，|v|<300）：')
for changes, i in sorted(scores, reverse=True)[:25]:
    vals = [struct.unpack('<f', s[i * 4:i * 4 + 4])[0] for s in snaps]
    seq = []
    for v in vals:
        if not seq or abs(v - seq[-1]) > 1e-6:
            seq.append(round(v, 1))
    print('  %08X 变化%d次  序列前20: %s' % (lo + i * 4, changes, seq[:20]))
