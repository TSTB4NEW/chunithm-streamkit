"""列出内存里所有 NUM_* 字符串实例及其 +0x234 marker / +0x238 值。"""
import ctypes, ctypes.wintypes as wt, struct, sys, re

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

pid = find_pid()
if not pid:
    print('game not running'); sys.exit(1)
h = k32.OpenProcess(0x10 | 0x400, False, pid)

def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

pat = re.compile(rb'NUM_[A-Za-z0-9_]+')
hits = []
a = 0x10000
m = MBI()
while a < 0x7FFF0000:
    if not k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(m), ctypes.sizeof(m)):
        a += 0x1000; continue
    b = m.BaseAddress or 0
    s = m.RegionSize or 0
    nxt = b + s if s else a + 0x1000
    if (m.State == 0x1000 and s and (m.Protect & 0xFF) in READABLE
            and not (m.Protect & 0x100) and b >= 0x10000):
        d = rd(b, s)
        if d:
            for mt in pat.finditer(d):
                va = b + mt.start()
                name = mt.group().decode('ascii', 'replace')
                mk = rd(va + 0x234, 4)
                mkv = struct.unpack('<I', mk)[0] if len(mk) == 4 else None
                if mkv != 3:
                    continue
                val = rd(va + 0x238, 4)
                v = struct.unpack('<I', val)[0] if len(val) == 4 else -1
                hits.append((name, va, v))
    a = nxt if nxt > a else a + 0x1000

print('=== 所有 marker==3 的 NUM_ 实例 ===')
by = {}
for name, va, v in hits:
    by.setdefault(name, []).append((va, v))
for name in sorted(by):
    lst = by[name]
    print('  %-24s x%d   %s' % (name, len(lst),
          ', '.join('0x%X=%d' % (a, v) for a, v in lst[:4])))
k32.CloseHandle(h)
