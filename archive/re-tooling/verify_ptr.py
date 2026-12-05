import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]
def u32(a):
    d = rd(a, 4); return struct.unpack('<I', d)[0] if len(d) == 4 else None

# chusanApp.exe 固定基址 0x400000（无 .reloc）
base = 0x400000
# 校验 MZ
if rd(base, 2) != b'MZ':
    print('base 0x400000 does not look like MZ; trying EnumProcessModules')
    psapi = ctypes.windll.psapi
    hmods = (ctypes.c_void_p * 1024)()
    cb = wt.DWORD(0)
    psapi.EnumProcessModulesEx(h, hmods, ctypes.sizeof(hmods), ctypes.byref(cb), 0x03)
    cnt = cb.value // ctypes.sizeof(ctypes.c_void_p)
    for i in range(cnt):
        name = ctypes.create_string_buffer(260)
        psapi.GetModuleBaseNameA(h, hmods[i], name, 260)
        if name.value.lower() == b'chusanapp.exe':
            base = hmods[i]
            break
print(f'base = 0x{base:X}')

# 候选路径: (base_off, off0, off1)   CE 语义: p=[base+base_off]; p=[p+off0]; target=[p+off1]? 两种都试
paths = [
    (0x8A4D0, 0x2C, 0x3E4),
    (0x1483EC, 0x2C, 0x3E4),
    (0xDF274, 0x38, 0x20, 0x3E4),
]
for pth in paths:
    bo = pth[0]; offs = pth[1:]
    print(f'\n=== path +0x{bo:X} {[hex(o) for o in offs]} ===')
    # 解释A: 逐级 deref，最后加 offset
    p = u32(base + bo)
    print(f'  [base+0x{bo:X}] = {hex(p) if p else None}')
    ok = p is not None
    for i, o in enumerate(offs):
        if not ok: break
        if i == len(offs) - 1:
            target = p + o
            v = u32(target)
            print(f'  last: 0x{p:X}+0x{o:X} = 0x{target:X}  value={v}')
        else:
            p2 = u32(p + o)
            print(f'  p=0x{p:X}+0x{o:X} -> [.]= {hex(p2) if p2 else None}')
            p = p2
            ok = p is not None
k.CloseHandle(h)
