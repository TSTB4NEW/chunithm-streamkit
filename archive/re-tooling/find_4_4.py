import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

targets = [('ATK', 0x7A60995C), ('JC', 0x7A60AB14), ('MISS', 0x7A60944C)]
for name, sa in targets:
    print(f'=== {name} object 0x{sa:08X} ===')
    base = sa - 0x2000
    d = rd(base, 0x4000 + 0x400)
    if not d:
        print('  unreadable'); continue
    for i in range(0, len(d) - 8, 4):
        a, b = struct.unpack_from('<II', d, i)
        if a == 4 and b == 4:
            print(f'  [4,4] @ 0x{base+i:08X}  (rel_string={base+i-sa:+#x})')
    # 也找单个 4 且前后是 0
    print('  -- single 4 with zero neighbors --')
    cnt = 0
    for i in range(4, len(d) - 8, 4):
        a = struct.unpack_from('<I', d, i)[0]
        if a != 4: continue
        prev = struct.unpack_from('<I', d, i - 4)[0]
        nxt = struct.unpack_from('<I', d, i + 4)[0]
        if prev == 0 or nxt == 0:
            print(f'  4 @ 0x{base+i:08X} (rel_string={base+i-sa:+#x}) prev={prev} next={nxt}')
            cnt += 1
            if cnt > 25: break
k.CloseHandle(h)
