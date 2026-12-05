import ctypes, ctypes.wintypes as wt, subprocess, struct

k32 = ctypes.windll.kernel32

# 1) 用 NtQuerySystemInformation 枚举（PowerShell Get-Process 用的就是它）
def enum_pids_nt():
    ntdll = ctypes.windll.ntdll
    SystemProcessInformation = 5
    # 先查大小
    size = ctypes.c_ulong(0)
    ntdll.NtQuerySystemInformation(SystemProcessInformation, None, 0, ctypes.byref(size))
    buf = ctypes.create_string_buffer(size.value)
    status = ntdll.NtQuerySystemInformation(SystemProcessInformation, buf, size.value, ctypes.byref(size))
    if status != 0:
        print('NtQuerySystemInformation status', hex(status))
        return []
    # 解析 SYSTEM_PROCESS_INFORMATION 链表（64 位布局）
    pids = []
    off = 0
    while True:
        # UNICODE_STRING ImageName: len(2) maxlen(2) padding(4) ptr(8)  -> 16 bytes
        name_len = struct.unpack_from('<H', buf, off)[0]
        name_ptr = struct.unpack_from('<Q', buf, off + 8)[0]
        name = ctypes.wstring_at(name_ptr, name_len // 2) if name_ptr else ''
        # UniqueProcessId 在偏移 64+8? 实际：ProcessId 在结构体偏移 64 (x64) 之后?
        # x64 SYSTEM_PROCESS_INFORMATION: 
        #   0x00 NextEntryOffset
        #   0x08 NumberOfThreads
        #   ... ImageName at 0x38 (us) / 0x40 (ptr)
        #   UniqueProcessId at 0x50 (8 bytes)
        next_off = struct.unpack_from('<I', buf, off)[0]
        pid = struct.unpack_from('<Q', buf, off + 0x50)[0]
        pids.append((pid, name))
        if next_off == 0:
            break
        off += next_off
    return pids

pids = enum_pids_nt()
print('NtQuerySystemInformation processes:', len(pids))
for pid, name in pids:
    if name:
        print(f'  {pid:6d}  {name}')

# 2) 测试 OpenProcess + ReadProcessMemory（对 chrome 或任意可见进程）
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
target = None
for pid, name in pids:
    if 'chrome' in name.lower() or 'explorer' in name.lower() or 'edge' in name.lower():
        target = (pid, name)
        break
if target:
    pid, name = target
    h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    print(f'\nOpenProcess({name}, pid={pid}) -> handle={h} err={k32.GetLastError()}')
    if h:
        # 读 PE 头验证
        base = 0
        buf = ctypes.create_string_buffer(8)
        n = ctypes.c_size_t(0)
        ok = k32.ReadProcessMemory(h, wt.LPVOID(base), buf, 8, ctypes.byref(n))
        print(f'ReadProcessMemory(0) ok={ok} bytes={n.value} first16={buf.raw[:8].hex()}')
        k32.CloseHandle(h)
