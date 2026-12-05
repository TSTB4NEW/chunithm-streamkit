"""找出所有 NUM_* 的完整清单，重点区分「模板值」和「真实计数值」。
模板值特征：123456 / 88888 / 9999 / 5555555 这类整齐数字。
"""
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

TEMPLATE_VALS = {123456, 88888, 9999, 5555555, 999999, 1234567, 9999999, 100, 999999999}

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
                mk = rd(va + 0x234, 4)
                if len(mk) == 4 and struct.unpack('<I', mk)[0] == 3:
                    val = rd(va + 0x238, 4)
                    v = struct.unpack('<I', val)[0] if len(val) == 4 else -1
                    hits.append((mt.group().decode(), va, v))
    a = nxt if nxt > a else a + 0x1000

print('=== 非模板值（可能是真实计数） ===')
real = [x for x in hits if x[2] not in TEMPLATE_VALS]
for name, va, v in sorted(real, key=lambda x: x[0]):
    print('  %-24s 0x%08X = %d' % (name, va, v))
print('\n=== 模板值数量统计 ===')
from collections import Counter
c = Counter(x[0] for x in hits if x[2] in TEMPLATE_VALS)
print('  模板实例名:', ', '.join(sorted(c)[:20]))
print('  共 %d 个模板实例 / %d 个总实例' % (sum(c.values()), len(hits)))
k32.CloseHandle(h)
