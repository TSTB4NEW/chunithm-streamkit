import ctypes, ctypes.wintypes as wt

k32 = ctypes.windll.kernel32
snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
class PE(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", wt.ULONG),
                ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG),
                ("dwFlags", wt.DWORD), ("szExeFile", ctypes.c_char * 260)]
pe = PE()
pe.dwSize = ctypes.sizeof(PE)
names = []
if k32.Process32First(snap, ctypes.byref(pe)):
    while True:
        names.append((pe.th32ProcessID, pe.szExeFile.decode('mbcs', 'ignore')))
        if not k32.Process32Next(snap, ctypes.byref(pe)):
            break
k32.CloseHandle(snap)
names.sort(key=lambda x: x[1].lower())
print(f'total processes via toolhelp: {len(names)}')
for pid, n in names:
    print(f'  {pid:6d}  {n}')
