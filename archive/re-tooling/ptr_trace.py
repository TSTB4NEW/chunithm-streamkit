import ctypes, ctypes.wintypes as wt, sys
import numpy as np

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

MOD = 0x400000
# .data: vaddr 0x181A000 vsize 0x600000
DATA_START = MOD + 0x181A000
DATA_SIZE = 0x600000
raw = rd(DATA_START, DATA_SIZE)
print(f'.data read {len(raw)} bytes', flush=True)
usable = len(raw) - (len(raw) % 4)
arr = np.frombuffer(raw[:usable], dtype='<u4')
# 堆指针候选
mask = (arr >= 0x50000000) & (arr < 0x7FFF0000)
idx = np.nonzero(mask)[0]
print(f'heap-like pointers in .data: {len(idx)}', flush=True)
targets = np.unique(arr[idx])
print(f'unique targets: {len(targets)}', flush=True)

hits = []
for t in targets.tolist():
    d = rd(t, 0x20)
    if len(d) < 0x20: continue
    v = np.frombuffer(d, dtype='<u4')
    # 检查 [musicId, 0x50000|diff] 或 [.., musicId, 0x50000|diff]
    for off in (0, 4, 8, 0xC):
        mid = int(v[off // 4]); dv = int(v[off // 4 + 1])
        if 1 <= mid <= 8000 and 0x50000 <= dv <= 0x50004:
            hits.append((t + off, mid, dv & 0xFFFF, off))
            break

print(f'struct hits: {len(hits)}')
for a, mid, diff, off in hits[:40]:
    print(f'  struct 0x{a:08X}  musicId={mid}  diff={diff}  (ptr+0x{off:X})')
k.CloseHandle(h)
