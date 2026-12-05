"""用已知判定计数当指纹，定位对局统计对象，并 dump 出 FAST/LATE 的偏移。

用法：python find_stat_obj.py
（需在打歌过程中运行，判定计数非 0 时最准）
"""
import ctypes, ctypes.wintypes as wt, struct, sys, json, urllib.request, collections

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD),
                ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD),
                ('Protect', wt.DWORD), ('Type', wt.DWORD)]
READABLE = {0x02, 0x04, 0x20, 0x40, 0x08, 0x80}

def find_pid(name='chusanApp.exe'):
    import subprocess
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ' + name, '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == name.lower():
            return int(parts[1])
    return None

try:
    st = json.load(urllib.request.urlopen('http://127.0.0.1:8770/state', timeout=4))
    g = st['game']
except Exception as e:
    print('无法读取 /state:', e); sys.exit(1)

jc, ju = g.get('justice_crit', 0), g.get('justice', 0)
at, mi = g.get('attack', 0), g.get('miss', 0)
score = g.get('score', 0)
print('当前判定: JC=%d J=%d AT=%d MI=%d score=%d in_game=%s'
      % (jc, ju, at, mi, score, g.get('in_game')))
if jc + ju + at + mi == 0:
    print('!! 判定计数全为 0，请先打几个 NOTE 再运行'); sys.exit(2)

pid = find_pid()
if not pid:
    print('游戏没开'); sys.exit(1)
h = k32.OpenProcess(0x10 | 0x400, False, pid)

def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

# 1) 找所有出现 jc 值的位置
target = jc if jc > 0 else ju
pat = struct.pack('<I', target)
cands = []
a = 0x10000
m = MBI()
while a < 0x7FFF0000:
    if not k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(m), ctypes.sizeof(m)):
        a += 0x1000; continue
    b = m.BaseAddress or 0
    s = m.RegionSize or 0
    nxt = b + s if s else a + 0x1000
    if (m.State == 0x1000 and s and (m.Protect & 0xFF) in READABLE
            and not (m.Protect & 0x100) and b >= 0x10000 and s < (64 << 20)):
        d = rd(b, s)
        if d:
            off = d.find(pat)
            while off != -1:
                cands.append((b + off, b, s))
                off = d.find(pat, off + 1)
    a = nxt if nxt > a else a + 0x1000

print('候选位置(值=%d): %d 个' % (target, len(cands)))

# 2) 对每个候选，取所在区域，检查附近是否有其它判定计数
WANT = {'JC': jc, 'J': ju, 'AT': at, 'MI': mi}
results = []
for addr, rbase, rsize in cands:
    start = max(rbase, addr - 0x400)
    blob = rd(start, min(0x900, rbase + rsize - start))
    if not blob:
        continue
    hits = {}
    for name, val in WANT.items():
        if val <= 0:
            continue
        off = blob.find(struct.pack('<I', val))
        while off != -1:
            hits.setdefault(name, []).append(start + off)
            off = blob.find(struct.pack('<I', val), off + 1)
    if len(hits) >= 3:
        results.append((addr, start, hits))

print('包含 ≥3 种判定计数的簇: %d 个' % len(results))
for addr, start, hits in results[:8]:
    print('\n--- 候选 base 0x%08X (JC 在 0x%08X) ---' % (start, addr))
    for name in ('JC', 'J', 'AT', 'MI'):
        if name in hits:
            print('   %-3s @ %s' % (name, ', '.join('0x%08X' % x for x in hits[name][:4])))
    # dump 一个窗口
    blob = rd(addr & ~0xF, 0x120)
    for row in range(0, len(blob) - 16 + 1, 16):
        aa = (addr & ~0xF) + row
        hexs = ' '.join('%02X' % x for x in blob[row:row+16])
        vals = struct.unpack_from('<4i', blob, row)
        print('    0x%08X  %s  %s' % (aa, hexs, ' '.join('%-6d' % v for v in vals)))
k32.CloseHandle(h)
