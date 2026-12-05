import ctypes, ctypes.wintypes as wt, sys

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])

# 先看进程是否还活着 + 完整性级别
flags = {
    'VM_READ': 0x0010,
    'QUERY': 0x0400,
    'QUERY_LIMITED': 0x1000,
    'VM_READ|QUERY': 0x0010 | 0x0400,
    'VM_READ|QUERY|QUERY_LIMITED': 0x0010 | 0x0400 | 0x1000,
}
for name, access in flags.items():
    h = k32.OpenProcess(access, False, pid)
    print(f'OpenProcess({name}) -> handle={h} err={k32.GetLastError()}')
    if h:
        k32.CloseHandle(h)

# 完整性级别查询（需要 TOKEN 信息）
advapi = ctypes.windll.advapi32
h = k32.OpenProcess(0x0400, False, pid)  # QUERY_INFORMATION
if h:
    token = wt.HANDLE()
    if advapi.OpenProcessToken(h, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        # 读 TokenIntegrityLevel 的 SID
        # 简化：直接打 GetTokenInformation 拿 Label
        TokenIntegrityLevel = 25
        size = wt.DWORD(0)
        advapi.GetTokenInformation(token, TokenIntegrityLevel, None, 0, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value)
        advapi.GetTokenInformation(token, TokenIntegrityLevel, buf, size.value, ctypes.byref(size))
        # SID 在 TOKEN_MANDATORY_LABEL: {SID_AND_ATTRIBUTES}
        import struct
        sid_ptr = struct.unpack_from('<Q', buf, 0)[0]
        # SID subauthority count at sid_ptr+1, last subauth is RID
        subauth_count = buf[sid_ptr + 1] if sid_ptr < len(buf) else 0
        # 用字符串 SID 更稳
        ssid = ctypes.wintypes.LPWSTR()
        if advapi.ConvertSidToStringSidW(sid_ptr, ctypes.byref(ssid)):
            print('integrity SID:', ssid.value)
        advapi.CloseHandle(token)
    k32.CloseHandle(h)
