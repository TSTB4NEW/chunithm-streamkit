"""在 FAST/LATE 集群附近 dump 字符串，找 JUSTICE 级别的 fast/late。"""
import ctypes, ctypes.wintypes as wt, struct, re, sys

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

# 大范围抓 ASCII 字符串，重点看 Fast/Late/Justice
pat = re.compile(rb'[A-Za-z][A-Za-z0-9_]{3,40}')
hits = {}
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
                t = mt.group()
                low = t.lower()
                if b'fast' in low or b'late' in low or b'early' in low or b'justic' in low or b'juctic' in low:
                    # 后面必须紧跟 NUL（完整字符串）
                    if d[mt.end():mt.end()+1] == b'\x00':
                        key = t.decode('ascii','replace')
                        hits.setdefault(key, []).append(b + mt.start())
    a = nxt if nxt > a else a + 0x1000

print('=== FAST/LATE/JUSTICE 相关字符串 ===')
for k in sorted(hits):
    print('  %-26s x%-3d %s' % (k, len(hits[k]), ' '.join('0x%X' % x for x in hits[k][:3])))
k32.CloseHandle(h)
