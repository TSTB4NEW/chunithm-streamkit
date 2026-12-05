import ctypes, ctypes.wintypes as wt, sys
sys.path.insert(0, r'X:\AI\DSH\chunithm tools\_archive\legacy-tools\pylibs')
from capstone import *

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
va = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0xBBB336
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

start = va - 0x80
data = rd(start, 0x140)
print(f'read {len(data)} bytes @ 0x{start:08X}')
md = Cs(CS_ARCH_X86, CS_MODE_32)
for ins in md.disasm(data, start):
    mark = '  <== SCORE WRITE' if ins.address == va else ''
    print(f'  0x{ins.address:08X}  {ins.mnemonic:8s} {ins.op_str}{mark}')
k.CloseHandle(h)
