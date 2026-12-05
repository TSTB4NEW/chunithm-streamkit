"""读取 chusanApp 在 CE 指示的写入点附近的真实机器码并反汇编。"""
import ctypes, ctypes.wintypes as wt, struct, sys
from capstone import *

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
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

BASE = 0x400000
START = 0x7B2E00          # 从 CE 截图上方一点开始
LEN = 0x50
buf = rd(BASE + START, LEN)
print('read', len(buf), 'bytes at RVA 0x%X' % START)
if not buf:
    sys.exit(1)

print('hex:', buf[:LEN].hex(' '))
print('--- disasm ---')
md = Cs(CS_ARCH_X86, CS_MODE_32)
for ins in md.disasm(buf, BASE + START):
    b = ' '.join('%02X' % x for x in ins.bytes)
    print('  0x%08X  %-20s %-8s %s' % (ins.address, b, ins.mnemonic, ins.op_str))
