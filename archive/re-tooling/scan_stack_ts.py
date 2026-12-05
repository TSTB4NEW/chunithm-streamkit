"""带时间戳的栈采样：用于把「字段跳变」和「音符判定时刻」对齐。

输出 _tools/stack_snaps2.bin:
  magic(4) lo(4) size(4) nframes(4) 然后每帧: tick(4) + size 字节
tick = GetTickCount()，和插件日志里的 [时间戳] 同一时钟。
"""
import ctypes, ctypes.wintypes as wt, json, re, struct, sys, time, urllib.request

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
LOG = r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'
OUT = r'X:\AI\DSH\chunithm tools\_archive\legacy-tools\stack_snaps2.bin'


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


pid = None
for _ in range(1800):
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
for _ in range(1800):
    try:
        if state()['game']['in_game']:
            break
    except Exception:
        pass
    time.sleep(1)
else:
    print('timeout waiting for play'); sys.exit(1)

# 用最近一条探针的 arg1 定位栈区
base_a1 = 0x1AF69C
try:
    for line in reversed(open(LOG, encoding='utf-8', errors='replace').read().splitlines()[-500:]):
        m = re.search(r'jprobe #\d+ .*?arg1=([0-9A-F]{8})', line)
        if m:
            base_a1 = int(m.group(1), 16)
            break
except OSError:
    pass
lo = (base_a1 - 0x1000) & ~0xF
hi = lo + 0x4000
print('栈区 %08X..%08X (arg1=%08X)' % (lo, hi, base_a1), flush=True)

frames = []
t0 = time.time()
while time.time() - t0 < 50:
    d = rd(lo, hi - lo)
    if len(d) != hi - lo:
        break
    frames.append((k32.GetTickCount() & 0xFFFFFFFF, d))
    time.sleep(0.03)
print('采样 %d 帧 %.1fs' % (len(frames), time.time() - t0), flush=True)

with open(OUT, 'wb') as fp:
    fp.write(struct.pack('<IIII', 0x43534B32, lo, hi - lo, len(frames)))
    for tick, d in frames:
        fp.write(struct.pack('<I', tick))
        fp.write(d)
print('saved', OUT, flush=True)
