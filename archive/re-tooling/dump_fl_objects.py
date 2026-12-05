"""从日志取最近的统计对象基址，dump 每个对象的全部槽位。"""
import re, ctypes, ctypes.wintypes as wt, sys, os

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
LOG = r'X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\logs\chunithm_streamkit.log'

def find_pid(name='chusanApp.exe'):
    import subprocess
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ' + name, '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == name.lower():
            return int(parts[1])
    return None

pat = re.compile(r'flcap #(\d+) base=([0-9A-Fa-f]+) idx=(-?\d+) val=(\d+)')
bases = []
if os.path.isfile(LOG):
    for line in open(LOG, encoding='utf-8', errors='replace'):
        m = pat.search(line)
        if m:
            b = int(m.group(2), 16)
            if b not in bases:
                bases.append(b)
print('日志中的基址:', [hex(b) for b in bases])

pid = find_pid()
if not pid:
    print('游戏没开'); sys.exit(1)
h = k32.OpenProcess(0x10 | 0x400, False, pid)

def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

import struct
for b in bases:
    print('\n=== base 0x%08X ===' % b)
    for idx in range(0, 16):
        off = 0x58 + idx * 4
        raw = rd(b + off, 4)
        if len(raw) == 4:
            print('   idx=%-2d [%02X] = %d' % (idx, off, struct.unpack('<I', raw)[0]))
k32.CloseHandle(h)
