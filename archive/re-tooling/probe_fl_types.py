"""读 NUM_Fast/Late 及其细分项的原始字节，确认类型和含义。"""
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

names = [b'NUM_Fast\x00', b'NUM_Late\x00', b'NUM_Fast_JC\x00', b'NUM_Late_JC\x00',
         b'NUM_Fast_Attack\x00', b'NUM_Late_Attack\x00', b'NUM_jctirical\x00', b'NUM_miss\x00']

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
            for n in names:
                off = d.find(n)
                while off != -1:
                    # 必须正好是完整字符串（前一字节不是标识符字符）
                    prev_ok = (off == 0) or not (48 <= d[off-1] <= 57 or 65 <= d[off-1] <= 90 or 97 <= d[off-1] <= 122 or d[off-1] == 95)
                    if prev_ok:
                        va = b + off
                        mk = rd(va + 0x234, 4)
                        if len(mk) == 4 and struct.unpack('<I', mk)[0] == 3:
                            hits.setdefault(n.rstrip(b'\x00').decode(), []).append(va)
                    off = d.find(n, off + 1)
    a = nxt if nxt > a else a + 0x1000

for name in sorted(hits):
    for va in hits[name][:2]:
        raw = rd(va + 0x238, 8)
        if len(raw) < 8: continue
        u16 = struct.unpack_from('<H', raw, 0)[0]
        u32 = struct.unpack_from('<I', raw, 0)[0]
        f32 = struct.unpack_from('<f', raw, 0)[0]
        nxt32 = struct.unpack_from('<I', raw, 4)[0]
        print('%-18s 0x%08X  u16=%-6d u32=%-12d f32=%-14.4f  next32=%d'
              % (name, va, u16, u32, f32, nxt32))
k32.CloseHandle(h)
