import ctypes, ctypes.wintypes as wt, sys, re

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
base = int(sys.argv[2], 16)
size = int(sys.argv[3], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

# 先读 PE 头拿 SizeOfImage
hdr = rd(base, 0x400)
e = int.from_bytes(hdr[0x3C:0x40], 'little')
opt = e + 24
img = int.from_bytes(hdr[opt+56:opt+60], 'little')
print(f'module base=0x{base:X} SizeOfImage=0x{img:X}', flush=True)
if size == 0:
    size = img
raw = rd(base, size)
print(f'dumped {len(raw)} bytes', flush=True)
kw = re.compile(rb'(?i)(music|score|combo|fumen|difficulty|level|title|chart|http|localhost|port|json|judge)')
pat = re.compile(rb'[ -~]{4,80}')
seen = set()
for m in pat.finditer(raw):
    st = m.group()
    if kw.search(st):
        va = base + m.start()
        key = st.decode('ascii', 'replace')
        if key in seen: continue
        seen.add(key)
        print(f'0x{va:08X}  {key}', flush=True)
        if len(seen) > 150: break
print(f'total: {len(seen)}')
k.CloseHandle(h)
