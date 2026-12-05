"""昨晚那套：NUM_ 字符串 + marker(+0x234)==3 + 值(+0x238)。
打印 Fast/Late 相关及其它判定的【全部】实例，区分模板值和实时值。"""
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

KEYS = ['NUM_Fast', 'NUM_Late', 'NUM_Fast_JC', 'NUM_Late_JC',
        'NUM_Fast_Attack', 'NUM_Late_Attack',
        'NUM_jctirical', 'NUM_ctirical', 'NUM_attack', 'NUM_miss']

print('=== 关键项全部实例 ===')
for k in KEYS:
    ins = [x for x in hits if x[0] == k]
    print('\n%s  (%d 个)' % (k, len(ins)))
    for name, va, v in ins:
        print('    0x%08X = %d' % (va, v))

print('\n=== 全部 NUM_Fast*/NUM_Late* 汇总 ===')
for name, va, v in sorted([x for x in hits if 'Fast' in x[0] or 'Late' in x[0]]):
    print('  %-22s 0x%08X = %d' % (name, va, v))
k32.CloseHandle(h)
