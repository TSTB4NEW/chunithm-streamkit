"""读取判定计数结构，dump 周边内存，找 FAST/LATE 的排布。"""
import ctypes, ctypes.wintypes as wt, struct, sys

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

# 找判定计数
targets = {b'NUM_jctirical': 'JC', b'NUM_ctirical': 'JUSTICE',
           b'NUM_attack': 'ATTACK', b'NUM_miss': 'MISS'}
found = {}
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
            for needle, name in targets.items():
                off = d.find(needle)
                while off != -1:
                    va = b + off
                    mk = rd(va + 0x234, 4)
                    if len(mk) == 4 and struct.unpack('<I', mk)[0] == 3:
                        val = rd(va + 0x238, 4)
                        v = struct.unpack('<I', val)[0] if len(val) == 4 else -1
                        found.setdefault(name, []).append((va, v))
                    off = d.find(needle, off + 1)
    a = nxt if nxt > a else a + 0x1000

print('=== 判定计数实例 ===')
for name, lst in found.items():
    print(' %-8s %d 个' % (name, len(lst)))
    for va, v in lst[:3]:
        print('    0x%08X  val=%d' % (va, v))

# 取 JC 的锚点，dump 前后 ±0x400
if 'JC' in found:
    anchor = found['JC'][0][0]
    base = (anchor - 0x238) & ~0xF
    print('\n=== 结构 dump  base=0x%08X (JC 字符串在 0x%08X) ===' % (base, anchor))
    blob = rd(base - 0x100, 0x800)
    for row in range(0, len(blob) - 16, 16):
        addr = base - 0x100 + row
        hexs = ' '.join('%02X' % x for x in blob[row:row + 16])
        vals = struct.unpack_from('<4I', blob, row)
        txt = ' | '.join('%d' % v for v in vals)
        print('  0x%08X  %s  %s' % (addr, hexs, txt))
k32.CloseHandle(h)
