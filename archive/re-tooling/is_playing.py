import ctypes, ctypes.wintypes as wt, struct, time, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]
def u32(a):
    d = rd(a, 4); return struct.unpack('<I', d)[0] if len(d) == 4 else None

# 检查是否真在打歌：读分数结构（记录数组）+ 判定链 + 一个音符位置信号
print('=== 判断是否真在打歌 ===')
# 1) 记录数组 [0x08111264]
arr = u32(0x08111264)
print(f'[0x08111264] = {arr:#x}' if arr else 'unreadable')
if arr:
    # 分数在 rec[2]+0x2C
    for rec in range(7):
        s1 = u32(arr + rec*0x68 + 0x2C)
        print(f'  rec{rec} score(+0x2C) = {s1}')
# 2) 判定链中间指针
p1 = u32(0x01C2F068)
p2 = u32(p1 + 0x1C3E0C) if p1 else None
print(f'chain: [0x01C2F068]={p1:#x}  ->  [++0x1C3E0C]={p2:#x}' if p1 else 'chain base unreadable')

# 3) 读两个疑似"当前音符计数/时间"信号看是否变化（判断是否在歌中）
# 之前 diff 见过 0x0255xxxx 区域的计数在涨
print('=== 2 秒内变化检测（几个已知活跃地址）===')
watch = [0x025500C0, 0x025500E0, 0x02550160, 0x025507E0, 0x025520CC]
a = {x: u32(x) for x in watch}
time.sleep(2)
for x in watch:
    b = u32(x)
    print(f'  0x{x:08X}  {a[x]} -> {b}  ({"变" if a[x]!=b else "不变"})')
k.CloseHandle(h)
