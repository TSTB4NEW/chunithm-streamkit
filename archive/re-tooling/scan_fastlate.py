"""扫描 chusanApp 进程内存里所有 FAST/LATE 相关字符串，看它们周围的数据结构。"""
import ctypes, ctypes.wintypes as wt, sys, struct

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
PROCESS_VM_READ = 0x10
PROCESS_QUERY_INFORMATION = 0x400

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

pid = find_pid()
if not pid:
    print('game not running')
    sys.exit(1)
print('pid', pid, hex(pid))

h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
if not h:
    print('OpenProcess failed', ctypes.get_last_error())
    sys.exit(1)

READABLE = {0x02, 0x04, 0x20, 0x40, 0x08, 0x80}
KEYS = [b'NUM_Fast', b'NUM_Late', b'NUM_Early', b'Fast', b'Late', b'FAST', b'LATE']
pat = [k for k in KEYS]

addr = 0x10000
MAX = 0x7FFF0000
found = []
mbi = MBI()
while addr < MAX:
    if not k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        addr += 0x1000
        continue
    base = mbi.BaseAddress or 0
    size = mbi.RegionSize or 0
    nxt = base + size if size else addr + 0x1000
    if mbi.State == 0x1000 and size and (mbi.Protect & 0xFF) in READABLE and base >= 0x10000:
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t(0)
        if k32.ReadProcessMemory(h, ctypes.c_void_p(base), buf, ctypes.c_size_t(size), ctypes.byref(got)):
            data = buf.raw[:got.value]
            for k in pat:
                pos = 0
                while True:
                    i = data.find(k, pos)
                    if i < 0:
                        break
                    # 只关心以 NUL 结尾的短字符串
                    end = data.find(b'\x00', i)
                    if 0 < end - i < 40:
                        s = data[i:end]
                        if s.startswith(b'NUM_'):
                            found.append((base + i, s))
                    pos = i + 1
    addr = nxt if nxt > addr else addr + 0x1000

print('hits', len(found))
seen = set()
for a, s in sorted(found):
    key = s
    if key in seen:
        continue
    seen.add(key)
    print(hex(a), s.decode('ascii', 'replace'))
