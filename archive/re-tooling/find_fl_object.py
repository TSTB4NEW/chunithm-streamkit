"""在运行中的 chusanApp.exe 里定位 FAST/LATE 统计对象，并转储其内容。

思路：插件 /state 已给出六个计数器（fast/late 的 AT/J/JC），
它们在主统计对象里的偏移固定（0x68/0x6C/0x74/0x78/0x80/0x84）。
在可写私有内存里搜这个六元组，唯一命中即为对象基址。
"""
import ctypes, ctypes.wintypes as wt, json, struct, sys, time, urllib.request

k32 = ctypes.WinDLL('kernel32', use_last_error=True)


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD),
                ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD),
                ('Protect', wt.DWORD), ('Type', wt.DWORD)]


def find_pid(name='chusanApp.exe'):
    import subprocess
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ' + name, '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == name.lower():
            return int(parts[1])
    return None


def state():
    return json.load(urllib.request.urlopen('http://127.0.0.1:8770/state', timeout=2))


pid = find_pid()
if not pid:
    print('game not running'); sys.exit(1)
h = k32.OpenProcess(0x10 | 0x400, False, pid)
print('pid', pid, 'handle', h)


def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

print('等待游玩中出现足够判定…')
for _ in range(600):
    s = state()['game']
    n = s['fast_jc'] + s['late_jc'] + s['fast_attack'] + s['late_attack']
    if n >= 5:
        break
    time.sleep(1)
else:
    print('超时：没有判定数据'); sys.exit(1)

print('计数:', {k: s[k] for k in ('fast', 'late', 'fast_jc', 'late_jc',
                                  'fast_attack', 'late_attack')})
vals = [s['fast_attack'], s['late_attack'], None, None, s['fast_jc'], s['late_jc']]
offs = [0x68, 0x6C, 0x74, 0x78, 0x80, 0x84]

# 选一个非零计数器做主键（早期可能还没有 JC）
koff, kval = max(zip(offs, vals), key=lambda kv: (kv[1] is not None, kv[1] or 0))
key = struct.pack('<I', kval)
hits = []
m = MBI()
a = 0x10000
scanned = 0
t0 = time.time()
while a < 0x7FFF0000:
    if not k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(m), ctypes.sizeof(m)):
        a += 0x1000
        continue
    b = m.BaseAddress or 0
    sz = m.RegionSize or 0
    nxt = b + sz if sz else a + 0x1000
    if (m.State == 0x1000 and sz and (m.Protect & 0xFF) in (0x04, 0x40, 0x08, 0x80)
            and not (m.Protect & 0x100) and b >= 0x10000 and b < 0x80000000):
        off = 0
        while off < sz:
            chunk = min(sz - off, 1 << 20)
            d = rd(b + off, chunk)
            scanned += len(d)
            pos = 0
            while True:
                i = d.find(key, pos)
                if i < 0:
                    break
                base = b + off + i - koff
                if base >= 0x10000 and base + 0x90 < 0x80000000:
                    ok = True
                    for v, o in zip(vals, offs):
                        if v is None:
                            continue
                        got = rd(base + o, 4)
                        if len(got) != 4 or struct.unpack('<I', got)[0] != v:
                            ok = False
                            break
                    if ok:
                        hits.append(base)
                pos = i + 1
            off += chunk
    a = nxt if nxt > a else a + 0x1000

print('扫描 %.1f MB, 用时 %.1fs, 命中 %d 个基址' % (scanned / 1e6, time.time() - t0, len(hits)))
for base in sorted(set(hits)):
    print('  base=0x%08X' % base)
    d = rd(base - 0x20, 0x120)
    for j in range(0, len(d), 16):
        chunk = d[j:j + 16]
        print('    %08X  %-47s | %s' % (base - 0x20 + j, chunk.hex(' '),
                                        ' '.join('%g' % x for x in struct.unpack('<4f', chunk))))
